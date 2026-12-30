"""
Mixin de búsqueda y navegación para MainFrame.
"""

from datetime import datetime, timezone
import os
import re
import sys
import threading
import time
import wx

import accessibility
import sound_manager
from config_manager import cargar_configuracion, get_docs_dir
from media_utils import identificar_tipo_url, formatear_visitas
from downloader import YouTubeDownloader
from downloader_search import _parse_views_number


class MainSearchMixin:
    CATALOG_CHUNK_SIZE = 350
    CATALOG_MAX_ITEMS = 1500

    @staticmethod
    def _formatear_cantidad(n):
        """Formatea un entero con separador de miles español (ej. 10.912.707)."""
        try:
            return f"{int(n):,}".replace(",", ".")
        except Exception:
            return str(n)

    @staticmethod
    def _atajo_siguientes_texto():
        """Texto descriptivo del atajo de 'Siguientes resultados' adaptado al sistema operativo."""
        return "Option+S o Cmd+Shift+N" if sys.platform == 'darwin' else "Alt+S"

    def _asegurar_visible_fila(self, row_idx):
        """Asegura el desplazamiento, foco y repintado de una fila (crucial para VoiceOver en wxOSX/Cocoa)."""
        try:
            if hasattr(self, 'lista_resultados') and self.lista_resultados and 0 <= row_idx < self.lista_resultados.GetItemCount():
                if sys.platform == 'darwin':
                    prev_sel = self.lista_resultados.GetFirstSelected()
                    if prev_sel != -1 and prev_sel != row_idx:
                        self.lista_resultados.Select(prev_sel, 0)
                    self.lista_resultados.Select(row_idx)
                    self.lista_resultados.Focus(row_idx)
                self.lista_resultados.EnsureVisible(row_idx)
                self.lista_resultados.Refresh()
                self.lista_resultados.Update()
        except Exception:
            pass

    def _insertar_filas_append(self, nuevos, prev_count, es_musica=False):
        """
        Añade los nuevos elementos a self.lista_resultados y enfoca prev_count.
        En macOS (wxGenericListCtrl + VoiceOver), reconstruye la tabla completa tras anexar
        para que NSAccessibility actualice el recuento real de filas y no anuncie índices obsoletos.
        """
        if sys.platform == 'darwin':
            self.lista_resultados.DeleteAllItems()
            for idx, r in enumerate(self.resultados, 1):
                r['index'] = idx
                titulo_text, img_idx = self._get_item_display_title_and_image(r, is_fav_view=False)
                item_row = self.lista_resultados.InsertItem(self.lista_resultados.GetItemCount(), titulo_text, img_idx)
                col1, col2, col3 = self._obtener_textos_columnas_item(r, modo_musica=es_musica)
                self.lista_resultados.SetItem(item_row, 1, col1)
                self.lista_resultados.SetItem(item_row, 2, col2)
                self.lista_resultados.SetItem(item_row, 3, col3)
            try:
                self.lista_resultados.SendSizeEvent()
            except Exception:
                pass
        else:
            for r in nuevos:
                titulo_text, img_idx = self._get_item_display_title_and_image(r, is_fav_view=False)
                item_row = self.lista_resultados.InsertItem(self.lista_resultados.GetItemCount(), titulo_text, img_idx)
                col1, col2, col3 = self._obtener_textos_columnas_item(r, modo_musica=es_musica)
                self.lista_resultados.SetItem(item_row, 1, col1)
                self.lista_resultados.SetItem(item_row, 2, col2)
                self.lista_resultados.SetItem(item_row, 3, col3)

        prev_sel = self.lista_resultados.GetFirstSelected()
        if prev_sel != -1 and prev_sel != prev_count:
            self.lista_resultados.Select(prev_sel, 0)
        self.lista_resultados.Select(prev_count)
        self.lista_resultados.Focus(prev_count)
        self.lista_resultados.EnsureVisible(prev_count)
        self.lista_resultados.Refresh()
        self.lista_resultados.Update()
        self.lista_resultados.SetFocus()
        wx.CallAfter(self._asegurar_visible_fila, prev_count)

    def _cancelar_carga_catalogo(self):
        """Invalida cualquier carga en segundo plano del catálogo completo anterior."""
        self._catalog_generation = getattr(self, '_catalog_generation', 0) + 1
        self._catalog_loading = False
        self._pending_sort_after_catalog = None

    def _asegurar_orig_order(self, lista=None):
        """Garantiza que cada elemento de la lista conserve su índice original de llegada."""
        objetivo = lista if lista is not None else getattr(self, 'resultados', None)
        if not objetivo:
            return
        max_existing = -1
        for r in objetivo:
            val = r.get('_orig_order')
            if isinstance(val, int) and val > max_existing:
                max_existing = val
        next_ord = max_existing + 1
        for r in objetivo:
            if not isinstance(r.get('_orig_order'), int):
                orig = r.get('orig_index')
                if isinstance(orig, int) and orig > max_existing:
                    r['_orig_order'] = orig
                    max_existing = orig
                    next_ord = orig + 1
                else:
                    r['_orig_order'] = next_ord
                    next_ord += 1

    @staticmethod
    def _clave_visitas_item(item):
        """Extrae el valor numérico de visitas de un elemento o None si no está disponible."""
        vc = item.get('view_count')
        if isinstance(vc, (int, float)) and vc > 0:
            return int(vc)
        parsed = _parse_views_number(item.get('views'))
        if parsed is not None and parsed > 0:
            return parsed
        if isinstance(vc, (int, float)) and vc == 0 and str(item.get('views', '')).strip() not in ('', '--'):
            return 0
        return None

    @staticmethod
    def _clave_fecha_item(item):
        """Extrae la marca temporal numérica (timestamp UTC) de un elemento o None si no está disponible."""
        ts = item.get('timestamp') or item.get('release_timestamp')
        if isinstance(ts, (int, float)) and ts > 0:
            return float(ts)
        ud = str(item.get('upload_date') or item.get('release_date') or '').strip()
        if len(ud) >= 8 and ud[:8].isdigit():
            try:
                return float(datetime(int(ud[:4]), int(ud[4:6]), int(ud[6:8]), tzinfo=timezone.utc).timestamp())
            except Exception:
                pass
        yr = str(item.get('year') or '').strip()
        if len(yr) == 4 and yr.isdigit():
            try:
                return float(datetime(int(yr), 1, 1, tzinfo=timezone.utc).timestamp())
            except Exception:
                pass
        return None

    def _actualizar_controles_orden(self):
        """Actualiza estado habilitado y etiquetas de los botones y menús de ordenación."""
        num_items = len(self.resultados) if hasattr(self, 'resultados') and self.resultados else 0
        hay_multiples = (num_items > 1)
        crit = getattr(self, 'sort_criterion', 'original')
        desc = getattr(self, 'sort_descending', False)

        btn_map = [
            ('btn_orden_original', 'original', 'Original'),
            ('btn_orden_visitas', 'views', 'Por visitas'),
            ('btn_orden_fecha', 'date', 'Por fecha'),
        ]
        for attr, key, base_lbl in btn_map:
            btn = getattr(self, attr, None)
            if btn:
                btn.Enable(hay_multiples)
                if hay_multiples and crit == key:
                    arrow = " ↓" if desc else " ↑"
                    btn.SetLabel(f"{base_lbl}{arrow}")
                else:
                    btn.SetLabel(base_lbl)
                if hasattr(btn, 'InvalidateBestSize'):
                    btn.InvalidateBestSize()

        menu_map = [
            ('item_orden_original', 'original', "Orden &original", "Ctrl+Shift+1"),
            ('item_orden_visitas', 'views', "Por &visitas", "Ctrl+Shift+2"),
            ('item_orden_fecha', 'date', "Por &fecha", "Ctrl+Shift+3"),
        ]
        for attr, key, base_lbl, accel in menu_map:
            it = getattr(self, attr, None)
            if it:
                it.Enable(hay_multiples)
                if crit == key:
                    if key == 'original':
                        suf = " (Invertido)" if desc else " (Actual)"
                    elif key == 'views':
                        suf = " (Mayor a menor)" if desc else " (Menor a mayor)"
                    else:
                        suf = " (Más recientes)" if desc else " (Más antiguos)"
                    it.SetItemLabel(f"{base_lbl}{suf}\t{accel}")
                else:
                    it.SetItemLabel(f"{base_lbl}\t{accel}")

        try:
            if hasattr(self, 'row_results_header') and self.row_results_header:
                self.row_results_header.Layout()
            if hasattr(self, 'panel') and self.panel:
                self.panel.Layout()
        except Exception:
            pass

    def _iniciar_carga_catalogo_completo(self):
        """
        Carga en segundo plano el resto de vídeos/listas del canal o playlist actual en
        self.resultados_completos para que la ordenación y paginación operen sobre el catálogo real.
        """
        kind = getattr(self, 'last_search_kind', '')
        target_url = (getattr(self, 'last_target_url', '') or '').strip()
        if kind not in ('canal_videos', 'canal_playlists', 'playlist_videos') or not target_url:
            self._catalog_complete = True
            self._catalog_loading = False
            return
        if getattr(self, '_is_shutting_down', False) or getattr(self, '_catalog_loading', False):
            return
        if getattr(self, '_catalog_complete', False):
            return

        gen_id = getattr(self, '_catalog_generation', 0)
        self._catalog_loading = True
        start_from = len(getattr(self, 'resultados_completos', []) or self.resultados) + 1
        known_total = getattr(self, 'last_total_results', None)
        ch_title = getattr(self, 'current_channel_title', '')
        max_cap = self.CATALOG_MAX_ITEMS
        chunk_default = self.CATALOG_CHUNK_SIZE

        def _bg_worker():
            cur_start = start_from
            try:
                while cur_start <= max_cap:
                    if gen_id != getattr(self, '_catalog_generation', -1) or getattr(self, '_is_shutting_down', False):
                        return
                    remaining_cap = max_cap - cur_start + 1
                    if known_total is not None and known_total >= cur_start:
                        remaining_known = known_total - cur_start + 1
                        if remaining_known <= 500:
                            chunk_sz = min(remaining_known, remaining_cap)
                        else:
                            chunk_sz = min(chunk_default, remaining_cap)
                    else:
                        chunk_sz = min(chunk_default, remaining_cap)

                    if chunk_sz <= 0:
                        break

                    if kind == 'canal_videos':
                        batch = self.downloader.buscar_canal_videos(
                            target_url, max_results=chunk_sz, start_index=cur_start, channel_title=ch_title
                        )
                        if ch_title and batch:
                            for r in batch:
                                if r.get('channel') in ('Desconocido', '', None):
                                    r['channel'] = ch_title
                    elif kind == 'canal_playlists':
                        batch = self.downloader.buscar_canal_playlists(
                            target_url, max_results=chunk_sz, start_index=cur_start
                        )
                    else:
                        batch = self.downloader.buscar_playlist_videos(
                            target_url, max_results=chunk_sz, start_index=cur_start
                        )

                    if gen_id != getattr(self, '_catalog_generation', -1) or getattr(self, '_is_shutting_down', False):
                        return

                    if not batch:
                        wx.CallAfter(self._on_catalog_chunk_loaded, gen_id, [], True)
                        return

                    cur_start += len(batch)
                    reached_end = (
                        len(batch) < chunk_sz
                        or cur_start > max_cap
                        or (known_total is not None and cur_start > known_total)
                    )
                    wx.CallAfter(self._on_catalog_chunk_loaded, gen_id, batch, reached_end)
                    if reached_end:
                        return
                wx.CallAfter(self._on_catalog_chunk_loaded, gen_id, [], True)
            except Exception:
                wx.CallAfter(self._on_catalog_chunk_loaded, gen_id, [], True)

        threading.Thread(target=_bg_worker, daemon=True).start()

    def _on_catalog_chunk_loaded(self, gen_id, chunk_items, is_finished):
        """Integra un bloque del catálogo completo en memoria y aplica cualquier ordenación pendiente."""
        if gen_id != getattr(self, '_catalog_generation', -1) or getattr(self, '_is_shutting_down', False):
            return

        if not hasattr(self, 'resultados_completos') or not self.resultados_completos:
            self.resultados_completos = list(getattr(self, 'resultados', []))
        self._asegurar_orig_order(self.resultados_completos)

        existing_ids = {r.get('id') for r in self.resultados_completos if r.get('id')}
        existing_urls = {r.get('url') for r in self.resultados_completos if r.get('url')}
        max_orig = max((r.get('_orig_order', 0) for r in self.resultados_completos), default=-1)

        added = 0
        for r in (chunk_items or []):
            rid = r.get('id')
            rurl = r.get('url')
            if (rid and rid in existing_ids) or (rurl and rurl in existing_urls):
                continue
            max_orig += 1
            r['_orig_order'] = max_orig
            self.resultados_completos.append(r)
            if rid:
                existing_ids.add(rid)
            if rurl:
                existing_urls.add(rurl)
            added += 1

        if added > 0 and self.last_total_results is not None and len(self.resultados_completos) > self.last_total_results:
            self.last_total_results = len(self.resultados_completos)

        if is_finished:
            self._catalog_complete = True
            self._catalog_loading = False
            if self.last_total_results is None:
                self.last_total_results = len(self.resultados_completos)
            elif len(self.resultados_completos) < self.last_total_results and len(self.resultados_completos) < self.CATALOG_MAX_ITEMS:
                # Si la extracción terminó antes del límite de seguridad, conocemos el total real exacto
                self.last_total_results = len(self.resultados_completos)

            pending = getattr(self, '_pending_sort_after_catalog', None)
            if pending is not None:
                self._pending_sort_after_catalog = None
                sound_manager.stop_waiting_sound()
                if hasattr(self, 'btn_buscar'):
                    self.btn_buscar.Enable(True)
                if hasattr(self, 'txt_busqueda'):
                    self.txt_busqueda.Enable(True)
                crit, target_desc = pending
                self._aplicar_orden_en_memoria(crit, target_desc)

    def _aplicar_orden_en_memoria(self, criterio: str, target_desc: bool, anuncio_extra: str = ""):
        """
        Ordena el catálogo completo en memoria (self.resultados_completos) y actualiza
        la ventana visible self.resultados (mostrando del 1 al N actual).
        """
        if not hasattr(self, 'resultados') or len(self.resultados) <= 1:
            return

        if not hasattr(self, 'resultados_completos') or len(self.resultados_completos) < len(self.resultados):
            self.resultados_completos = list(self.resultados)

        visible_count = len(self.resultados)
        self._asegurar_orig_order(self.resultados_completos)

        self.sort_criterion = criterio
        self.sort_descending = bool(target_desc)
        desc = self.sort_descending

        if criterio == 'original':
            self.resultados_completos.sort(key=lambda r: r.get('_orig_order', 0), reverse=desc)
            base_anuncio = "Orden original invertido" if desc else "Orden original restaurado"
        elif criterio == 'views':
            con_valor = [r for r in self.resultados_completos if self._clave_visitas_item(r) is not None]
            sin_valor = [r for r in self.resultados_completos if self._clave_visitas_item(r) is None]
            con_valor.sort(key=lambda r: (self._clave_visitas_item(r), -r.get('_orig_order', 0) if desc else r.get('_orig_order', 0)), reverse=desc)
            sin_valor.sort(key=lambda r: r.get('_orig_order', 0))
            self.resultados_completos = con_valor + sin_valor
            base_anuncio = "Ordenado por visitas, de mayor a menor" if desc else "Ordenado por visitas, de menor a mayor"
        else:
            con_valor = [r for r in self.resultados_completos if self._clave_fecha_item(r) is not None]
            sin_valor = [r for r in self.resultados_completos if self._clave_fecha_item(r) is None]
            con_valor.sort(key=lambda r: (self._clave_fecha_item(r), -r.get('_orig_order', 0) if desc else r.get('_orig_order', 0)), reverse=desc)
            sin_valor.sort(key=lambda r: r.get('_orig_order', 0))
            self.resultados_completos = con_valor + sin_valor
            base_anuncio = "Ordenado por fecha, más recientes primero" if desc else "Ordenado por fecha, más antiguos primero"

        self.resultados = list(self.resultados_completos[:visible_count])
        self.next_start_index = 1 + len(self.resultados)

        is_fav = getattr(self, 'is_showing_favorites', False) and not getattr(self, 'is_showing_fav_lists', False)
        col1_obj = self.lista_resultados.GetColumn(1) if self.lista_resultados.GetColumnCount() > 1 else None
        col1_header = col1_obj.GetText() if col1_obj else ""
        es_musica = (col1_header == "Artista")
        es_mixto = (col1_header == "Canal / Artista")

        self.lista_resultados.DeleteAllItems()
        for idx, r in enumerate(self.resultados, 1):
            r['index'] = idx
            titulo_text, img_idx = self._get_item_display_title_and_image(r, is_fav_view=is_fav)
            item_row = self.lista_resultados.InsertItem(self.lista_resultados.GetItemCount(), titulo_text, img_idx)
            col1, col2, col3 = self._obtener_textos_columnas_item(r, modo_musica=es_musica, modo_favoritos_mixto=es_mixto)
            self.lista_resultados.SetItem(item_row, 1, col1)
            self.lista_resultados.SetItem(item_row, 2, col2)
            self.lista_resultados.SetItem(item_row, 3, col3)

        # Actualizar estado de paginación y etiqueta de resultados
        total_cat = len(self.resultados_completos)
        total_disp = getattr(self, 'last_total_results', None)
        if not is_fav and not getattr(self, 'is_showing_fav_lists', False):
            es_album = (getattr(self, 'last_search_kind', '') == 'album_canciones')
            puede_paginar = (not es_album) and (
                (visible_count < total_cat)
                or (not getattr(self, '_catalog_complete', True))
                or (total_disp is not None and visible_count < total_disp)
                or (getattr(self, 'last_has_more_results', False) is True)
            )
            if hasattr(self, 'btn_siguientes'):
                self.btn_siguientes.Enable(puede_paginar)
            if hasattr(self, 'item_siguientes'):
                self.item_siguientes.Enable(puede_paginar)

            if total_disp is not None:
                total_str = self._formatear_cantidad(max(total_disp, total_cat))
                self.lbl_results_info.SetLabel(f"&Lista de resultados (encontrados {total_str}, mostrando del 1 al {visible_count}):")
            elif total_cat > visible_count:
                total_str = self._formatear_cantidad(total_cat)
                self.lbl_results_info.SetLabel(f"&Lista de resultados (encontrados {total_str}, mostrando del 1 al {visible_count}):")

        if anuncio_extra:
            anuncio = f"{base_anuncio}{anuncio_extra}."
        elif total_cat > visible_count:
            cat_str = self._formatear_cantidad(total_cat)
            if total_disp is not None and total_disp > total_cat:
                tot_str = self._formatear_cantidad(total_disp)
                anuncio = f"{base_anuncio} (sobre {cat_str} de {tot_str} resultados, mostrando del 1 al {visible_count})."
            else:
                anuncio = f"{base_anuncio} (sobre {cat_str} resultados, mostrando del 1 al {visible_count})."
        else:
            anuncio = f"{base_anuncio}."

        self._actualizar_controles_orden()
        if self.lista_resultados.GetItemCount() > 0:
            self.lista_resultados.Select(0)
            self.lista_resultados.Focus(0)
            self.lista_resultados.EnsureVisible(0)
            self.lista_resultados.Refresh()
            self.lista_resultados.Update()
            self.lista_resultados.SetFocus()

        self.set_status(anuncio, field=0, announce=True)
        self.lbl_progreso_detalle.SetLabel(anuncio)
        self._actualizar_contador_seleccion()

    def _on_search_sort_views_completed(self, gen_id, resultados, total_res, has_more):
        """Callback al completar la re-consulta ordenada por visitas en YouTube."""
        if gen_id != getattr(self, '_catalog_generation', -1) or getattr(self, '_is_shutting_down', False):
            return
        sound_manager.stop_waiting_sound()
        self.is_searching = False
        if hasattr(self, 'btn_buscar'):
            self.btn_buscar.Enable(True)
        if hasattr(self, 'txt_busqueda'):
            self.txt_busqueda.Enable(True)

        if not resultados:
            self._aplicar_orden_en_memoria('views', True)
            return

        for idx_i, r_it in enumerate(resultados):
            r_it['_orig_order'] = idx_i
        self._search_sort_by = 'views'
        self.resultados_completos = list(resultados)
        self.resultados = list(resultados)
        if total_res is not None:
            self.last_total_results = max(int(total_res), len(resultados))
        if has_more is not None:
            self.last_has_more_results = bool(has_more)
        self._catalog_complete = False
        self._aplicar_orden_en_memoria('views', True, anuncio_extra=" en YouTube")

    def ordenar_resultados(self, criterio: str, event=None):
        """
        Ordena los resultados según el criterio indicado sobre el catálogo completo cuando está disponible:
        - 'original': orden original de llegada (pulsar dos veces invierte el orden).
        - 'views': por número de visitas (mayor a menor; pulsar dos veces invierte a menor a mayor).
        - 'date': por fecha de publicación (más recientes primero; pulsar dos veces invierte a más antiguos).
        """
        if criterio not in ('original', 'views', 'date'):
            return
        if not hasattr(self, 'resultados') or len(self.resultados) <= 1:
            accessibility.speak("No hay suficientes resultados para ordenar.")
            return
        if getattr(self, 'is_searching', False):
            return

        pending_prev = getattr(self, '_pending_sort_after_catalog', None)
        if pending_prev is not None:
            cur_crit, cur_desc = pending_prev
        else:
            cur_crit = getattr(self, 'sort_criterion', 'original')
            cur_desc = getattr(self, 'sort_descending', False)
        if criterio == cur_crit:
            target_desc = not cur_desc
        else:
            target_desc = (False if criterio == 'original' else True)

        kind = getattr(self, 'last_search_kind', '')
        is_fav = getattr(self, 'is_showing_favorites', False) or getattr(self, 'is_showing_fav_lists', False)

        # 1. En canales y listas de reproducción: si el catálogo completo aún no terminó de cargarse,
        # completarlo primero para ordenar sobre TODOS los resultados reales (no solo los 25 mostrados).
        if (
            not is_fav
            and kind in ('canal_videos', 'canal_playlists', 'playlist_videos')
            and bool((getattr(self, 'last_target_url', '') or '').strip())
            and not getattr(self, '_catalog_complete', True)
        ):
            self._pending_sort_after_catalog = (criterio, target_desc)
            if hasattr(self, 'btn_buscar'):
                self.btn_buscar.Enable(False)
            if hasattr(self, 'btn_siguientes'):
                self.btn_siguientes.Enable(False)
            msg_wait = "Cargando todos los resultados para ordenar..."
            self.set_status(msg_wait, field=0, announce=True)
            self.lbl_progreso_detalle.SetLabel(msg_wait)
            sound_manager.start_waiting_sound(interval=1.2)
            if not getattr(self, '_catalog_loading', False):
                self._iniciar_carga_catalogo_completo()
            return

        # 2. En búsqueda estándar de vídeos en YouTube:
        # - 'views' (mayor a menor) consulta globalmente a YouTube (sp=CAMSAhAB) para obtener los más vistos reales.
        # - 'original' restaura al instante el catálogo original guardado en caché.
        query = (getattr(self, 'last_search_query', '') or '').strip()
        is_yt_video_search = (
            not is_fav
            and kind == 'search'
            and getattr(self, 'last_search_engine', 'ytsearch') == 'ytsearch'
            and getattr(self, 'last_search_type', 'video') == 'video'
            and bool(query)
            and identificar_tipo_url(query) == 'texto'
        )
        if is_yt_video_search:
            if criterio == 'views' and target_desc and getattr(self, '_search_sort_by', None) != 'views':
                if getattr(self, '_search_original_cache', None) is None:
                    self._search_original_cache = (
                        list(getattr(self, 'resultados_completos', []) or self.resultados),
                        getattr(self, 'last_total_results', None),
                        getattr(self, 'last_has_more_results', None),
                        getattr(self, 'next_start_index', 1),
                    )
                gen_id = getattr(self, '_catalog_generation', 0)
                max_results = max(len(self.resultados), int(self.config.get('max_results', 25)))
                self.is_searching = True
                if hasattr(self, 'btn_buscar'):
                    self.btn_buscar.Enable(False)
                if hasattr(self, 'btn_siguientes'):
                    self.btn_siguientes.Enable(False)
                msg_wait = "Ordenando resultados por visitas en YouTube..."
                self.set_status(msg_wait, field=0, announce=True)
                self.lbl_progreso_detalle.SetLabel(msg_wait)
                sound_manager.start_waiting_sound(interval=1.2)

                def _sort_views_worker():
                    try:
                        res_v = self.downloader.buscar(
                            query, max_results=max_results, engine='ytsearch', search_type='video', start_index=1, sort_by='views'
                        )
                        tot_v = getattr(self.downloader, 'last_total_results', None)
                        more_v = getattr(self.downloader, 'last_has_more_results', None)
                        wx.CallAfter(self._on_search_sort_views_completed, gen_id, res_v, tot_v, more_v)
                    except Exception:
                        wx.CallAfter(self._on_search_sort_views_completed, gen_id, [], None, None)

                threading.Thread(target=_sort_views_worker, daemon=True).start()
                return

            if criterio == 'original' and getattr(self, '_search_sort_by', None) is not None and getattr(self, '_search_original_cache', None) is not None:
                orig_cat, orig_tot, orig_more, orig_next = self._search_original_cache
                self._search_sort_by = None
                self.resultados_completos = list(orig_cat)
                self.resultados = list(orig_cat[:len(self.resultados)])
                self.last_total_results = orig_tot
                self.last_has_more_results = orig_more
                self.next_start_index = orig_next
                self._aplicar_orden_en_memoria('original', target_desc)
                return

        # 3. Ordenación inmediata sobre el catálogo completo en memoria (canales/listas ya cargados, favoritos, álbumes o inversión)
        self._aplicar_orden_en_memoria(criterio, target_desc)

    def set_modo_boton_buscar(self, modo: str):
        """Cambia el modo y la etiqueta del botón de búsqueda ('buscar' o 'limpiar')."""
        self.modo_boton_buscar = modo
        if not hasattr(self, 'btn_buscar') or not self.btn_buscar:
            return
        if modo == 'limpiar':
            self.btn_buscar.SetLabel("&Limpiar resultados")
            self.btn_buscar.SetToolTip("Borra la lista de resultados, elimina el campo de búsqueda y lo focaliza (Alt+L)")
        else:
            self.modo_boton_buscar = 'buscar'
            self.btn_buscar.SetLabel("&Buscar")
            self.btn_buscar.SetToolTip("Busca vídeos, canales o listas de reproducción según los términos introducidos (Alt+B)")
        try:
            if hasattr(self.btn_buscar, 'InvalidateBestSize'):
                self.btn_buscar.InvalidateBestSize()
            if hasattr(self, 'panel') and self.panel:
                self.panel.Layout()
            else:
                parent = self.btn_buscar.GetParent()
                if parent:
                    grandparent = parent.GetParent()
                    if grandparent:
                        grandparent.Layout()
                    parent.Layout()
            self.Layout()
        except Exception:
            pass

    def actualizar_columnas_tabla(self, modo_musica=False, modo_favoritos_mixto=False):
        """
        Adapta dinámicamente los encabezados y anchos de columna de lista_resultados
        según el tipo de contenido:
        - Estándar: Título (440), Canal (220), Duración (120), Visitas (140).
        - YouTube Music: Título (400), Artista (220), Álbum (220), Duración (100).
        - Favoritos Mixtos: Título (380), Canal / Artista (220), Duración (120), Detalle / Álbum (200).
        """
        if not hasattr(self, 'lista_resultados') or not self.lista_resultados:
            return
        num_cols = self.lista_resultados.GetColumnCount()
        if num_cols < 4:
            return

        cols_actuales = [self.lista_resultados.GetColumn(i).GetText() for i in range(num_cols)]
        if modo_musica:
            if len(cols_actuales) > 1 and cols_actuales[1] == "Artista":
                return
            nuevas = [("Título", 400), ("Artista", 220), ("Álbum", 220), ("Duración", 100)]
        elif modo_favoritos_mixto:
            if len(cols_actuales) > 1 and cols_actuales[1] == "Canal / Artista":
                return
            nuevas = [("Título", 380), ("Canal / Artista", 220), ("Duración", 120), ("Detalle / Álbum", 200)]
        else:
            if len(cols_actuales) > 1 and cols_actuales[1] == "Canal":
                return
            nuevas = [("Título", 440), ("Canal", 220), ("Duración", 120), ("Visitas", 140)]

        for i, (nombre, ancho) in enumerate(nuevas):
            if i < num_cols:
                col = self.lista_resultados.GetColumn(i)
                col.SetText(nombre)
                col.SetWidth(ancho)
                self.lista_resultados.SetColumn(i, col)

    def _obtener_textos_columnas_item(self, r, modo_musica=False, modo_favoritos_mixto=False):
        """
        Retorna las 3 cadenas para las columnas 1, 2 y 3 de lista_resultados.
        - En modo normal: Canal, Duración, Visitas.
        - En modo música pura: Artista, Álbum (con año si procede), Duración.
        - En modo favoritos mixtos: Canal / Artista, Duración, Detalle / Álbum (o Visitas).
        """
        if modo_musica:
            artista = r.get('artist') or r.get('channel') or 'Desconocido'
            album = r.get('album') or ''
            year = str(r.get('year') or '').strip()
            if year and year not in album:
                album = f"{album} ({year})" if album else year
            album = album or '--'
            duracion = r.get('duration', '--:--')
            return artista, album, duracion
        elif modo_favoritos_mixto:
            is_item_music = (
                r.get('is_music') or
                r.get('tipo_item') == 'music' or
                'music.youtube.com' in str(r.get('url', '')) or
                bool(r.get('album'))
            )
            canal_artista = r.get('artist') or r.get('channel') or 'Desconocido'
            duracion = r.get('duration', '--:--')
            if is_item_music:
                album = r.get('album') or ''
                year = str(r.get('year') or '').strip()
                if year and year not in album:
                    album = f"{album} ({year})" if album else year
                detalle = album or 'Canción'
            else:
                detalle = str(r.get('views', '--'))
                if detalle != '--' and not detalle.endswith('visitas') and not detalle.endswith('vídeos') and not detalle.endswith('suscriptores'):
                    detalle = f"{detalle} visitas"
            return canal_artista, duracion, detalle
        else:
            canal = r.get('channel', 'Desconocido')
            duracion = r.get('duration', '--:--')
            visitas = str(r.get('views', '--'))
            return canal, duracion, visitas

    def limpiar_resultados(self, event=None):
        """
        Borra la lista de resultados, elimina el campo de edición de búsqueda,
        focaliza dicho campo y cambia el botón de nuevo a 'Buscar'.
        Si no hay nada que limpiar, no realiza ninguna acción ni emite locución.
        """
        hay_que_limpiar = (
            (hasattr(self, 'resultados') and len(self.resultados) > 0)
            or (hasattr(self, 'lista_resultados') and self.lista_resultados.GetItemCount() > 0)
            or (hasattr(self, 'txt_busqueda') and bool(self.txt_busqueda.GetValue()))
            or getattr(self, 'is_showing_favorites', False)
            or getattr(self, 'modo_boton_buscar', 'buscar') == 'limpiar'
        )
        if not hay_que_limpiar:
            return

        self._cancelar_carga_catalogo()
        self.lista_resultados.DeleteAllItems()
        self.actualizar_columnas_tabla(modo_musica=False)
        self.resultados = []
        self.resultados_completos = []
        self._catalog_complete = True
        self._search_sort_by = None
        self._search_original_cache = None
        self._cancelar_carga_catalogo()
        self.is_showing_favorites = False
        self.is_showing_fav_lists = False
        self.last_search_query = ""
        self.last_target_url = ""
        self.current_playlist_title = ""
        self.current_channel_title = ""
        self.next_start_index = 1
        self.last_total_results = None
        self.last_has_more_results = None
        self.sort_criterion = 'original'
        self.sort_descending = False
        self.col_activa_resultados = 0

        self.btn_siguientes.Enable(False)
        if hasattr(self, 'item_siguientes'):
            self.item_siguientes.Enable(False)

        if getattr(self, '_pending_nav_state', None) is None:
            if hasattr(self, 'navigation_stack'):
                self.navigation_stack.clear()
            self._pending_nav_state = None

        self.lbl_results_info.SetLabel("&Lista de resultados (0 ítems):")
        self.lbl_progreso_detalle.SetLabel("Resultados limpiados. Campo de búsqueda listo.")
        self.set_status("Resultados limpiados.", field=0, announce=True)
        self._actualizar_contador_seleccion()
        self._actualizar_controles_orden()

        # Eliminar el texto del campo de edición de búsqueda y focalizar dicho campo
        self.txt_busqueda.Clear()
        self.txt_busqueda.SetFocus()

        # Ahora se llamará de nuevo buscar
        self.set_modo_boton_buscar('buscar')

    def _capturar_estado_navegacion(self):
        """Captura una instantánea del estado actual de la vista para la pila de navegación."""
        if not hasattr(self, 'resultados') or not self.resultados:
            return None
        idx_sel = self._get_current_index()
        btn_sig_en = hasattr(self, 'btn_siguientes') and self.btn_siguientes.IsEnabled()
        return {
            'resultados': [dict(r) for r in self.resultados],
            'resultados_completos': [dict(r) for r in (getattr(self, 'resultados_completos', []) or self.resultados)],
            'catalog_complete': getattr(self, '_catalog_complete', True),
            'search_sort_by': getattr(self, '_search_sort_by', None),
            'is_showing_favorites': getattr(self, 'is_showing_favorites', False),
            'is_showing_fav_lists': getattr(self, 'is_showing_fav_lists', False),
            'current_fav_name': getattr(self, 'current_fav_name', 'Principal'),
            'current_fav_tag': getattr(self, 'current_fav_tag', ''),
            'current_playlist_title': getattr(self, 'current_playlist_title', ''),
            'current_channel_title': getattr(self, 'current_channel_title', ''),
            'last_search_query': getattr(self, 'last_search_query', ''),
            'last_search_engine': getattr(self, 'last_search_engine', 'ytsearch'),
            'last_search_type': getattr(self, 'last_search_type', 'video'),
            'last_search_kind': getattr(self, 'last_search_kind', ''),
            'last_target_url': getattr(self, 'last_target_url', ''),
            'next_start_index': getattr(self, 'next_start_index', 1),
            'last_total_results': getattr(self, 'last_total_results', None),
            'last_has_more_results': getattr(self, 'last_has_more_results', None),
            'sort_criterion': getattr(self, 'sort_criterion', 'original'),
            'sort_descending': getattr(self, 'sort_descending', False),
            'lbl_results_info': self.lbl_results_info.GetLabel() if hasattr(self, 'lbl_results_info') else "",
            'lbl_progreso_detalle': self.lbl_progreso_detalle.GetLabel() if hasattr(self, 'lbl_progreso_detalle') else "",
            'selected_index': idx_sel if idx_sel >= 0 else 0,
            'btn_siguientes_enabled': btn_sig_en
        }

    def _generar_mensaje_retorno_nivel(self, estado):
        """Genera el mensaje accesible para anunciar el retorno de nivel al usuario."""
        cant = len(self.resultados)
        cant_str = f" ({cant} elemento)" if cant == 1 else f" ({cant} elementos)"
        if estado.get('is_showing_fav_lists'):
            cant_listas = f" ({cant} lista)" if cant == 1 else f" ({cant} listas)"
            return f"Regresando a Mis listas de favoritos{cant_listas}."
        if estado.get('is_showing_favorites'):
            tag = estado.get('current_fav_tag', '')
            return f"Regresando a Favoritos{tag}{cant_str}."
        k = estado.get('last_search_kind', '')
        if k == 'canal_playlists':
            return f"Regresando a listas de reproducción del canal{cant_str}."
        elif k == 'canal_videos':
            return f"Regresando a vídeos del canal{cant_str}."
        elif k == 'playlist_videos':
            return f"Regresando a vídeos de la lista{cant_str}."
        elif k == 'search':
            q = estado.get('last_search_query', '')
            return f"Regresando a resultados de búsqueda '{q}'{cant_str}." if q else f"Regresando a resultados de búsqueda{cant_str}."
        elif k == 'historial':
            return f"Regresando a Historial de reproducciones{cant_str}."
        elif k == 'ver_mas_tarde':
            return f"Regresando a Ver más tarde{cant_str}."
        elif k == 'mis_playlists':
            return f"Regresando a Mis listas de reproducción{cant_str}."
        return f"Regresando al nivel anterior{cant_str}."

    def _restaurar_estado_navegacion(self, estado):
        """Restaura la vista y controles de un nivel de navegación previo."""
        self._cancelar_carga_catalogo()
        self.is_showing_favorites = estado.get('is_showing_favorites', False)
        self.is_showing_fav_lists = estado.get('is_showing_fav_lists', False)
        self.current_fav_name = estado.get('current_fav_name', 'Principal')
        self.current_fav_tag = estado.get('current_fav_tag', '')
        self.current_playlist_title = estado.get('current_playlist_title', '')
        self.current_channel_title = estado.get('current_channel_title', '')
        self.resultados = estado.get('resultados', [])
        self.resultados_completos = estado.get('resultados_completos') or list(self.resultados)
        self._catalog_complete = estado.get('catalog_complete', True)
        self._search_sort_by = estado.get('search_sort_by', None)
        self._search_original_cache = None
        self.last_search_query = estado.get('last_search_query', '')
        self.last_search_engine = estado.get('last_search_engine', 'ytsearch')
        self.last_search_type = estado.get('last_search_type', 'video')
        self.last_search_kind = estado.get('last_search_kind', '')
        self.last_target_url = estado.get('last_target_url', '')
        self.next_start_index = estado.get('next_start_index', 1)
        self.last_total_results = estado.get('last_total_results', None)
        self.last_has_more_results = estado.get('last_has_more_results', None)
        self.sort_criterion = estado.get('sort_criterion', 'original')
        self.sort_descending = estado.get('sort_descending', False)
        self.col_activa_resultados = 0

        if self.is_showing_fav_lists:
            try:
                from favorites_manager import cargar_favoritos, obtener_favoritos, obtener_nombres_listas_favoritos
                favs_dict_act = cargar_favoritos()
                todos_total_act = len(obtener_favoritos())
                nombres = obtener_nombres_listas_favoritos()

                self.resultados = []
                self.resultados.append({
                    'index': 1,
                    'id': 'fav_list_all',
                    'title': 'Todas las listas',
                    'channel': 'Colección completa de favoritos',
                    'duration': f"{todos_total_act} elementos" if todos_total_act != 1 else "1 elemento",
                    'duration_seconds': 0,
                    'views': '--',
                    'url': '',
                    'selected': False,
                    'list_name': 'Todas las listas',
                    'is_channel': False,
                    'is_playlist': True,
                    'is_fav_list': True,
                    'tipo_item': 'fav_list',
                    'type': 'fav_list'
                })

                for idx, n in enumerate(nombres, 2):
                    cant = len(favs_dict_act.get(n, []))
                    cant_str = f"{cant} elementos" if cant != 1 else "1 elemento"
                    desc_canal = "Lista principal de favoritos" if n == 'Principal' else f"Lista temática '{n}'"
                    self.resultados.append({
                        'index': idx,
                        'id': f"fav_list_{n}",
                        'title': n,
                        'channel': desc_canal,
                        'duration': cant_str,
                        'duration_seconds': 0,
                        'views': '--',
                        'url': '',
                        'selected': False,
                        'list_name': n,
                        'is_channel': False,
                        'is_playlist': True,
                        'is_fav_list': True,
                        'tipo_item': 'fav_list',
                        'type': 'fav_list'
                    })
                total = len(self.resultados)
                item_str = f"{total} listas"
                estado['lbl_results_info'] = f"&Mis listas de favoritos ({item_str}):"
            except Exception:
                pass

        self.lista_resultados.DeleteAllItems()
        is_fav = self.is_showing_favorites and not self.is_showing_fav_lists
        es_musica = False
        es_mixto = False
        if is_fav:
            hay_musica = any(r.get('is_music') for r in self.resultados)
            hay_videos = any(not r.get('is_music') for r in self.resultados)
            es_musica = (hay_musica and not hay_videos)
            es_mixto = (hay_musica and hay_videos)
        else:
            if estado.get('last_search_type') == 'music':
                es_musica = True
            elif self.resultados and any(r.get('is_music') for r in self.resultados):
                es_musica = True

        self.actualizar_columnas_tabla(modo_musica=es_musica, modo_favoritos_mixto=es_mixto)

        for idx, r in enumerate(self.resultados):
            titulo_text, img_idx = self._get_item_display_title_and_image(r, is_fav_view=is_fav)
            item_row = self.lista_resultados.InsertItem(self.lista_resultados.GetItemCount(), titulo_text, img_idx)
            col1, col2, col3 = self._obtener_textos_columnas_item(r, modo_musica=es_musica, modo_favoritos_mixto=es_mixto)
            self.lista_resultados.SetItem(item_row, 1, col1)
            self.lista_resultados.SetItem(item_row, 2, col2)
            self.lista_resultados.SetItem(item_row, 3, col3)

        lbl_info = estado.get('lbl_results_info', '')
        if lbl_info:
            self.lbl_results_info.SetLabel(lbl_info)
        else:
            total = len(self.resultados)
            item_str = "1 ítem" if total == 1 else f"{total} ítems"
            self.lbl_results_info.SetLabel(f"&Lista de resultados ({item_str}):")

        lbl_prog = estado.get('lbl_progreso_detalle', '')
        if lbl_prog:
            self.lbl_progreso_detalle.SetLabel(lbl_prog)

        btn_sig_en = estado.get('btn_siguientes_enabled', False)
        if hasattr(self, 'btn_siguientes'):
            self.btn_siguientes.Enable(btn_sig_en)
        if hasattr(self, 'item_siguientes'):
            self.item_siguientes.Enable(btn_sig_en)

        self.set_modo_boton_buscar('limpiar')

        sel_idx = estado.get('selected_index', 0)
        count = self.lista_resultados.GetItemCount()
        if count > 0:
            sel_idx = max(0, min(sel_idx, count - 1))
            self.lista_resultados.Select(sel_idx)
            self.lista_resultados.Focus(sel_idx)
            self.lista_resultados.EnsureVisible(sel_idx)
            self.lista_resultados.SetFocus()

        msg_anuncio = self._generar_mensaje_retorno_nivel(estado)
        self.set_status(msg_anuncio, field=0, announce=True)
        self._actualizar_contador_seleccion()
        self._actualizar_controles_orden()

    def retroceder_nivel_o_limpiar(self, event=None):
        """
        Retrocede un nivel en la jerarquía de navegación con la tecla Escape
        (vídeos -> listas de reproducción -> canal -> favoritos/búsqueda).
        Si no hay niveles previos acumulados, limpia los resultados y vuelve al campo de búsqueda.
        """
        if hasattr(self, 'navigation_stack') and self.navigation_stack:
            estado = self.navigation_stack.pop()
            self._restaurar_estado_navegacion(estado)
        elif (getattr(self, 'is_showing_favorites', False) and 
              not getattr(self, 'is_showing_fav_lists', False)):
            try:
                from favorites_manager import obtener_nombres_listas_favoritos
                if len(obtener_nombres_listas_favoritos()) > 1:
                    self.mostrar_listas_favoritos()
                    return
            except Exception:
                pass
            self.limpiar_resultados(event)
        else:
            self.limpiar_resultados(event)

    def on_busqueda_enter(self, event=None):
        """Al pulsar Enter en el campo de búsqueda se ejecuta siempre la búsqueda."""
        self.ejecutar_busqueda()

    def on_btn_buscar(self, event=None):
        if getattr(self, 'modo_boton_buscar', 'buscar') == 'limpiar':
            self.limpiar_resultados(event)
            return
        self.ejecutar_busqueda(event)

    def ejecutar_busqueda(self, event=None):
        if not self.verificar_libreria_ytdlp():
            return
        if self.is_searching:
            return
        query = self.txt_busqueda.GetValue().strip()
        if not query:
            wx.MessageBox(
                "Por favor, escribe términos de búsqueda o introduce una URL válida.",
                "Búsqueda vacía",
                wx.OK | wx.ICON_INFORMATION,
                self
            )
            self.txt_busqueda.SetFocus()
            return

        tipo_sel_idx = self.choice_tipo_busqueda.GetSelection() if self.choice_tipo_busqueda.IsEnabled() else 0
        tipo_busqueda_map = {0: 'video', 1: 'channel', 2: 'playlist', 3: 'music'}
        search_type = tipo_busqueda_map.get(tipo_sel_idx, 'video')

        max_results = int(self.config.get('max_results', 25))
        engine = self.current_engine

        if getattr(self, '_pending_nav_state', None) is None:
            if hasattr(self, 'navigation_stack'):
                self.navigation_stack.clear()
            self._pending_nav_state = None
        self.current_playlist_title = ""
        self.current_channel_title = ""

        self._cancelar_carga_catalogo()
        self.resultados_completos = []
        self._catalog_complete = False
        self._search_sort_by = None
        self._search_original_cache = None
        self.is_searching = True
        self.last_search_query = query
        self.last_search_engine = engine
        self.last_search_type = search_type
        self.last_search_kind = 'search'
        self.last_target_url = ""
        self.next_start_index = 1
        self.last_total_results = None
        self.last_has_more_results = None

        self.btn_buscar.Enable(False)
        self.btn_siguientes.Enable(False)
        if hasattr(self, 'item_siguientes'):
            self.item_siguientes.Enable(False)

        msg_status = f"Buscando {query}." if query else "Buscando."
        accessibility.silence()
        accessibility.speak(msg_status, interrupt=True)
        if hasattr(self, 'status_bar') and self.status_bar:
            self.status_bar.SetStatusText(msg_status, 0)
        msg_detalle = "Consultando información en línea..."
        self.lbl_progreso_detalle.SetLabel(msg_detalle)
        sound_manager.start_waiting_sound(interval=1.2)

        def _worker():
            try:
                resultados = self.downloader.buscar(query, max_results=max_results, engine=engine, search_type=search_type, start_index=1)
                total_res = getattr(self.downloader, 'last_total_results', None)
                has_more = getattr(self.downloader, 'last_has_more_results', None)
                wx.CallAfter(self._on_search_completed, resultados, query, False, total_res, has_more)
            except Exception as e:
                wx.CallAfter(self._on_search_error, str(e))

        threading.Thread(target=_worker, daemon=True).start()

    def ejecutar_busqueda_canal_videos(self, channel_url, channel_title=""):
        if self.is_searching:
            return
        if hasattr(self, 'resultados') and self.resultados:
            self._pending_nav_state = self._capturar_estado_navegacion()
        max_results = int(self.config.get('max_results', 25))
        self._cancelar_carga_catalogo()
        self.resultados_completos = []
        self._catalog_complete = False
        self._search_sort_by = None
        self._search_original_cache = None
        self.is_searching = True
        self.last_search_query = channel_url
        self.last_search_kind = 'canal_videos'
        self.last_target_url = channel_url
        self.current_channel_title = channel_title or ""
        self.current_playlist_title = ""
        self.next_start_index = 1
        self.last_total_results = None
        self.last_has_more_results = None

        self.btn_buscar.Enable(False)
        self.btn_siguientes.Enable(False)
        if hasattr(self, 'item_siguientes'):
            self.item_siguientes.Enable(False)
        accessibility.silence()
        accessibility.speak("Buscando.", interrupt=True)
        if hasattr(self, 'status_bar') and self.status_bar:
            self.status_bar.SetStatusText("Buscando...", 0)
        lbl_canal = f" del canal {self.current_channel_title}" if self.current_channel_title else ""
        self.lbl_progreso_detalle.SetLabel(f"Listando hasta {max_results} vídeos{lbl_canal}...")
        sound_manager.start_waiting_sound(interval=1.2)

        def _worker():
            try:
                clean_title = self.current_channel_title or ""
                for tag in (' [Canal]', '[Canal] ', ' [Lista]', '[Lista] '):
                    clean_title = clean_title.replace(tag, '')
                clean_title = clean_title.strip()
                self.current_channel_title = clean_title

                resultados = self.downloader.buscar_canal_videos(channel_url, max_results=max_results, start_index=1, channel_title=self.current_channel_title)
                detected = getattr(self.downloader, 'last_container_title', '')
                if not self.current_channel_title and detected:
                    clean_detected = re.sub(r'\s*-\s*(?:Videos|Uploads|Vídeos|Pistas|Playlists|Listas)$', '', detected, flags=re.IGNORECASE).strip()
                    self.current_channel_title = clean_detected or detected
                ch_nombre = self.current_channel_title or channel_url
                if self.current_channel_title:
                    for r in resultados:
                        if r.get('channel') in ('Desconocido', '', None):
                            r['channel'] = self.current_channel_title
                total_res = getattr(self.downloader, 'last_total_results', None)
                has_more = getattr(self.downloader, 'last_has_more_results', None)
                wx.CallAfter(self._on_search_completed, resultados, f"Vídeos del canal {ch_nombre}", False, total_res, has_more)
            except Exception as e:
                wx.CallAfter(self._on_search_error, str(e))

        threading.Thread(target=_worker, daemon=True).start()

    def ejecutar_busqueda_canal_playlists(self, channel_url, channel_title=""):
        if self.is_searching:
            return
        if hasattr(self, 'resultados') and self.resultados:
            self._pending_nav_state = self._capturar_estado_navegacion()
        max_results = int(self.config.get('max_results', 25))
        self._cancelar_carga_catalogo()
        self.resultados_completos = []
        self._catalog_complete = False
        self._search_sort_by = None
        self._search_original_cache = None
        self.is_searching = True
        self.last_search_query = channel_url
        self.last_search_kind = 'canal_playlists'
        self.last_target_url = channel_url
        self.current_channel_title = channel_title or ""
        self.current_playlist_title = ""
        self.next_start_index = 1
        self.last_total_results = None
        self.last_has_more_results = None

        self.btn_buscar.Enable(False)
        self.btn_siguientes.Enable(False)
        if hasattr(self, 'item_siguientes'):
            self.item_siguientes.Enable(False)
        accessibility.silence()
        accessibility.speak("Buscando.", interrupt=True)
        if hasattr(self, 'status_bar') and self.status_bar:
            self.status_bar.SetStatusText("Buscando...", 0)
        lbl_canal = f" del canal {self.current_channel_title}" if self.current_channel_title else ""
        self.lbl_progreso_detalle.SetLabel(f"Listando listas de reproducción{lbl_canal}...")
        sound_manager.start_waiting_sound(interval=1.2)

        def _worker():
            try:
                resultados = self.downloader.buscar_canal_playlists(channel_url, max_results=max_results, start_index=1)
                detected = getattr(self.downloader, 'last_container_title', '')
                if not self.current_channel_title and detected:
                    self.current_channel_title = detected
                ch_nombre = self.current_channel_title or channel_url
                total_res = getattr(self.downloader, 'last_total_results', None)
                has_more = getattr(self.downloader, 'last_has_more_results', None)
                wx.CallAfter(self._on_search_completed, resultados, f"Listas de reproducción del canal {ch_nombre}", False, total_res, has_more)
            except Exception as e:
                wx.CallAfter(self._on_search_error, str(e))

        threading.Thread(target=_worker, daemon=True).start()

    def ejecutar_busqueda_playlist_videos(self, playlist_url, playlist_title=""):
        u_clean = (playlist_url or '').strip()
        if (
            'music.youtube.com/browse/MPREb_' in u_clean
            or 'music.youtube.com/browse/OLAK5uy_' in u_clean
            or u_clean.startswith('MPREb_')
        ):
            self.ejecutar_busqueda_album_canciones(u_clean, album_title=playlist_title)
            return
        if self.is_searching:
            return
        if hasattr(self, 'resultados') and self.resultados:
            self._pending_nav_state = self._capturar_estado_navegacion()
        max_results = int(self.config.get('max_results', 25))
        self._cancelar_carga_catalogo()
        self.resultados_completos = []
        self._catalog_complete = False
        self._search_sort_by = None
        self._search_original_cache = None
        self.is_searching = True
        self.last_search_query = playlist_url
        self.last_search_kind = 'playlist_videos'
        self.last_target_url = playlist_url
        self.current_playlist_title = playlist_title or ""
        self.next_start_index = 1
        self.last_total_results = None
        self.last_has_more_results = None

        self.btn_buscar.Enable(False)
        self.btn_siguientes.Enable(False)
        if hasattr(self, 'item_siguientes'):
            self.item_siguientes.Enable(False)
        accessibility.silence()
        accessibility.speak("Buscando.", interrupt=True)
        if hasattr(self, 'status_bar') and self.status_bar:
            self.status_bar.SetStatusText("Buscando...", 0)
        lbl_pl = f" de {self.current_playlist_title}" if self.current_playlist_title else ""
        self.lbl_progreso_detalle.SetLabel(f"Cargando vídeos de la lista de reproducción{lbl_pl}...")
        sound_manager.start_waiting_sound(interval=1.2)

        def _worker():
            try:
                resultados = self.downloader.buscar_playlist_videos(playlist_url, max_results=max_results, start_index=1)
                detected = getattr(self.downloader, 'last_container_title', '')
                if not self.current_playlist_title and detected:
                    self.current_playlist_title = detected
                pl_nombre = self.current_playlist_title or "la lista"
                total_res = getattr(self.downloader, 'last_total_results', None)
                has_more = getattr(self.downloader, 'last_has_more_results', None)
                wx.CallAfter(self._on_search_completed, resultados, f"Vídeos de la lista {pl_nombre}", False, total_res, has_more)
            except Exception as e:
                wx.CallAfter(self._on_search_error, str(e))

        threading.Thread(target=_worker, daemon=True).start()

    def ejecutar_busqueda_album_canciones(self, album_id_or_name, album_title="", artist_name=""):
        if self.is_searching:
            return
        if hasattr(self, 'resultados') and self.resultados:
            self._pending_nav_state = self._capturar_estado_navegacion()
        max_results = int(self.config.get('max_results', 50))
        if max_results < 50:
            max_results = 50
        self._cancelar_carga_catalogo()
        self.resultados_completos = []
        self._catalog_complete = True
        self._search_sort_by = None
        self._search_original_cache = None
        self.is_searching = True
        self.last_search_query = album_title or album_id_or_name
        self.last_search_kind = 'album_canciones'
        self.last_target_url = album_id_or_name
        self.current_playlist_title = album_title or "Álbum"
        self.next_start_index = 1
        self.last_total_results = None
        self.last_has_more_results = None
        self.last_search_type = 'music'

        if hasattr(self, 'choice_tipo_busqueda'):
            self.choice_tipo_busqueda.SetSelection(3)
            if hasattr(self, 'on_tipo_busqueda_changed'):
                self.on_tipo_busqueda_changed()

        if hasattr(self, 'txt_busqueda'):
            disp_txt = f"{artist_name} - {album_title}" if (artist_name and album_title and album_title != '--') else (album_title or album_id_or_name)
            self.txt_busqueda.SetValue(disp_txt)

        self.btn_buscar.Enable(False)
        self.btn_siguientes.Enable(False)
        if hasattr(self, 'item_siguientes'):
            self.item_siguientes.Enable(False)
        accessibility.silence()
        accessibility.speak("Buscando.", interrupt=True)
        if hasattr(self, 'status_bar') and self.status_bar:
            self.status_bar.SetStatusText("Buscando...", 0)
        lbl_album = f" de '{album_title}'" if album_title else ""
        self.lbl_progreso_detalle.SetLabel(f"Cargando canciones del álbum{lbl_album}...")
        sound_manager.start_waiting_sound(interval=1.2)

        def _worker():
            try:
                resultados = self.downloader.buscar_album_canciones(
                    album_id_or_name,
                    album_title=album_title,
                    artist_name=artist_name,
                    max_results=max_results
                )
                detected = getattr(self.downloader, 'last_container_title', '')
                if not self.current_playlist_title and detected:
                    self.current_playlist_title = detected
                album_nombre = self.current_playlist_title or album_title or "el álbum"
                total_res = getattr(self.downloader, 'last_total_results', None)
                has_more = getattr(self.downloader, 'last_has_more_results', None)
                wx.CallAfter(self._on_search_completed, resultados, f"Canciones de {album_nombre}", False, total_res, has_more)
            except Exception as e:
                wx.CallAfter(self._on_search_error, str(e))

        threading.Thread(target=_worker, daemon=True).start()

    def ejecutar_busqueda_artista_albumes(self, artist_name, artist_id=""):
        if self.is_searching:
            return
        if hasattr(self, 'resultados') and self.resultados:
            self._pending_nav_state = self._capturar_estado_navegacion()
        max_results = int(self.config.get('max_results', 100))
        if max_results < 100:
            max_results = 100
        self._cancelar_carga_catalogo()
        self.resultados_completos = []
        self._catalog_complete = True
        self._search_sort_by = None
        self._search_original_cache = None
        self.is_searching = True
        artista_limpio = re.sub(r'\s*-\s*(Topic|Tema)$', '', str(artist_name or '')).strip()
        self.last_search_query = artista_limpio or artist_id
        self.last_search_kind = 'artista_albumes'
        self.last_target_url = artist_id or artista_limpio
        self.current_playlist_title = artista_limpio or "Artista"
        self.next_start_index = 1
        self.last_total_results = None
        self.last_has_more_results = None
        self.last_search_type = 'music'

        if hasattr(self, 'choice_tipo_busqueda'):
            self.choice_tipo_busqueda.SetSelection(3)
            if hasattr(self, 'on_tipo_busqueda_changed'):
                self.on_tipo_busqueda_changed()

        if hasattr(self, 'txt_busqueda'):
            disp_txt = f"{artista_limpio} (Álbumes)" if artista_limpio else artist_id
            self.txt_busqueda.SetValue(disp_txt)

        self.btn_buscar.Enable(False)
        self.btn_siguientes.Enable(False)
        if hasattr(self, 'item_siguientes'):
            self.item_siguientes.Enable(False)
        accessibility.silence()
        accessibility.speak("Buscando.", interrupt=True)
        if hasattr(self, 'status_bar') and self.status_bar:
            self.status_bar.SetStatusText("Buscando...", 0)
        lbl_art = f" de '{artista_limpio}'" if artista_limpio else ""
        self.lbl_progreso_detalle.SetLabel(f"Cargando álbumes{lbl_art}...")
        sound_manager.start_waiting_sound(interval=1.2)

        def _worker():
            try:
                resultados = self.downloader.buscar_albumes_artista(
                    artista_limpio,
                    artist_id=artist_id,
                    max_results=max_results
                )
                detected = getattr(self.downloader, 'last_container_title', '')
                if detected:
                    self.current_playlist_title = detected
                art_nombre = self.current_playlist_title or artista_limpio or "el artista"
                total_res = getattr(self.downloader, 'last_total_results', None)
                has_more = getattr(self.downloader, 'last_has_more_results', None)
                wx.CallAfter(self._on_search_completed, resultados, f"Álbumes de {art_nombre}", False, total_res, has_more)
            except Exception as e:
                wx.CallAfter(self._on_search_error, str(e))

        threading.Thread(target=_worker, daemon=True).start()

    def on_btn_siguientes(self, event=None):
        if not self.verificar_libreria_ytdlp():
            return
        if self.is_searching:
            return
        if hasattr(self, 'btn_siguientes') and not self.btn_siguientes.IsEnabled():
            accessibility.speak("No hay más resultados disponibles.")
            return
        if not self.last_search_query and not self.last_target_url:
            return

        max_results = int(self.config.get('max_results', 25))
        # Si ya tenemos más resultados precargados en memoria (catálogo completo del canal/lista),
        # paginar instantáneamente respetando la ordenación activa sin peticiones de red redundantes.
        cat_full = getattr(self, 'resultados_completos', []) or []
        if len(cat_full) > len(self.resultados):
            prev_count = len(self.resultados)
            nuevos = list(cat_full[prev_count : prev_count + max_results])
            if nuevos:
                atajo_sig = self._atajo_siguientes_texto()
                col1_obj = self.lista_resultados.GetColumn(1) if self.lista_resultados.GetColumnCount() > 1 else None
                col1_header = col1_obj.GetText() if col1_obj else ""
                es_musica = (
                    col1_header == "Artista"
                    or getattr(self, 'last_search_type', '') == 'music'
                    or (hasattr(self, 'choice_tipo_busqueda') and self.choice_tipo_busqueda.IsEnabled() and self.choice_tipo_busqueda.GetSelection() == 3)
                )
                for r in nuevos:
                    r['index'] = len(self.resultados) + 1
                    self.resultados.append(r)

                total_count = len(self.resultados)
                self.next_start_index = 1 + total_count
                total_disp = getattr(self, 'last_total_results', None)
                if total_disp is not None:
                    total_disp = max(int(total_disp), len(cat_full), total_count)
                elif getattr(self, '_catalog_complete', False):
                    total_disp = len(cat_full)

                puede_paginar = (
                    total_count < len(cat_full)
                    or (not getattr(self, '_catalog_complete', True))
                    or (total_disp is not None and total_count < total_disp)
                )
                self.btn_siguientes.Enable(puede_paginar)
                if hasattr(self, 'item_siguientes'):
                    self.item_siguientes.Enable(puede_paginar)

                self._insertar_filas_append(nuevos, prev_count, es_musica=es_musica)

                if total_disp is not None:
                    total_str = self._formatear_cantidad(total_disp)
                    status_msg = f"Cargados {len(nuevos)} resultados más. Encontrados {total_str} resultados, mostrando del 1 al {total_count}."
                    self.lbl_results_info.SetLabel(f"&Lista de resultados (encontrados {total_str}, mostrando del 1 al {total_count}):")
                    if puede_paginar:
                        self.lbl_progreso_detalle.SetLabel(f"Encontrados {total_str} resultados, mostrando del 1 al {total_count}. Usa Espacio para marcar vídeos o {atajo_sig} para siguientes.")
                    else:
                        self.lbl_progreso_detalle.SetLabel(f"Fin de los resultados. Encontrados {total_str} resultados, mostrando del 1 al {total_count}.")
                else:
                    status_msg = f"Cargados {len(nuevos)} resultados más. Mostrando del 1 al {total_count}."
                    self.lbl_results_info.SetLabel(f"&Lista de resultados (mostrando del 1 al {total_count}):")
                    self.lbl_progreso_detalle.SetLabel(f"Mostrando del 1 al {total_count} resultados.")

                self.set_status(status_msg, field=0, announce=True)
                self._actualizar_contador_seleccion()
                self._actualizar_controles_orden()
                return

        start_index = self.next_start_index
        kind = self.last_search_kind
        query = self.last_search_query
        engine = self.last_search_engine
        search_type = self.last_search_type
        target_url = self.last_target_url
        sort_by_active = getattr(self, '_search_sort_by', None)
        excl_ids = {r.get('id') for r in self.resultados if r.get('id')}
        excl_urls = {r.get('url') for r in self.resultados if r.get('url')}

        self.is_searching = True
        self.btn_buscar.Enable(False)
        self.btn_siguientes.Enable(False)
        if hasattr(self, 'item_siguientes'):
            self.item_siguientes.Enable(False)

        msg_status = "Buscando."
        accessibility.silence()
        accessibility.speak(msg_status, interrupt=True)
        if hasattr(self, 'status_bar') and self.status_bar:
            self.status_bar.SetStatusText("Buscando...", 0)
        sound_manager.start_waiting_sound(interval=1.2)
        self.lbl_progreso_detalle.SetLabel(f"Cargando resultados {start_index} a {start_index + max_results - 1}...")

        def _worker():
            try:
                if kind == 'canal_videos':
                    resultados = self.downloader.buscar_canal_videos(target_url, max_results=max_results, start_index=start_index, channel_title=self.current_channel_title)
                    ch_nombre = self.current_channel_title or target_url
                    query_desc = f"Vídeos del canal {ch_nombre}"
                    if self.current_channel_title:
                        for r in resultados:
                            if r.get('channel') in ('Desconocido', '', None):
                                r['channel'] = self.current_channel_title
                elif kind == 'canal_playlists':
                    resultados = self.downloader.buscar_canal_playlists(target_url, max_results=max_results, start_index=start_index)
                    ch_nombre = self.current_channel_title or target_url
                    query_desc = f"Listas de reproducción del canal {ch_nombre}"
                elif kind == 'playlist_videos':
                    resultados = self.downloader.buscar_playlist_videos(target_url, max_results=max_results, start_index=start_index)
                    pl_nombre = self.current_playlist_title or "la lista"
                    query_desc = f"Vídeos de la lista {pl_nombre}"
                else:
                    resultados = self.downloader.buscar(
                        query,
                        max_results=max_results,
                        engine=engine,
                        search_type=search_type,
                        start_index=start_index,
                        sort_by=sort_by_active,
                        exclude_ids=excl_ids,
                        exclude_urls=excl_urls,
                    )
                    query_desc = query

                total_res = getattr(self.downloader, 'last_total_results', None)
                has_more = getattr(self.downloader, 'last_has_more_results', None)
                raw_scanned = getattr(self.downloader, 'last_fetched_raw_count', None)
                wx.CallAfter(self._on_search_completed, resultados, query_desc, True, total_res, has_more, raw_scanned)
            except Exception as e:
                wx.CallAfter(self._on_search_error, str(e))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_search_completed(self, resultados, query_desc, append=False, total_resultados=None, has_more_results=None, raw_scanned=None):
        sound_manager.stop_waiting_sound()
        self.is_searching = False
        self.btn_buscar.Enable(True)
        self.txt_busqueda.Enable(True)
        atajo_sig = self._atajo_siguientes_texto()
        max_results = int(self.config.get('max_results', 25))

        if append:
            if not resultados:
                self.btn_siguientes.Enable(False)
                if hasattr(self, 'item_siguientes'):
                    self.item_siguientes.Enable(False)
                msg = f"No hay más resultados para '{query_desc}'."
                self.set_status(msg, field=0, announce=True)
                self.lbl_progreso_detalle.SetLabel(f"Fin de los resultados. Mostrando del 1 al {len(self.resultados)}.")
                return

            existing_ids = {r.get('id') for r in self.resultados if r.get('id')}
            existing_urls = {r.get('url') for r in self.resultados if r.get('url')}
            nuevos = [
                r for r in resultados
                if (r.get('id') not in existing_ids and r.get('url') not in existing_urls)
            ]

            if not nuevos:
                self.btn_siguientes.Enable(False)
                if hasattr(self, 'item_siguientes'):
                    self.item_siguientes.Enable(False)
                msg = "No se encontraron resultados adicionales nuevos."
                self.set_status(msg, field=0, announce=True)
                self.lbl_progreso_detalle.SetLabel(f"Fin de resultados. Mostrando del 1 al {len(self.resultados)}.")
                return

            prev_count = len(self.resultados)
            es_musica = False
            col1_obj = self.lista_resultados.GetColumn(1) if self.lista_resultados.GetColumnCount() > 1 else None
            col1_header = col1_obj.GetText() if col1_obj else ""
            if col1_header == "Artista":
                es_musica = True
            elif hasattr(self, 'choice_tipo_busqueda') and self.choice_tipo_busqueda.IsEnabled() and self.choice_tipo_busqueda.GetSelection() == 3:
                es_musica = True
            elif getattr(self, 'last_search_type', '') == 'music':
                es_musica = True

            self._asegurar_orig_order()
            if not hasattr(self, 'resultados_completos') or len(self.resultados_completos) < len(self.resultados):
                self.resultados_completos = list(self.resultados)
            cat_ids = {r.get('id') for r in self.resultados_completos if r.get('id')}
            cat_urls = {r.get('url') for r in self.resultados_completos if r.get('url')}
            max_orig = max((r.get('_orig_order', 0) for r in self.resultados_completos), default=-1)
            for r in nuevos:
                max_orig += 1
                r['_orig_order'] = max_orig
                r['index'] = len(self.resultados) + 1
                self.resultados.append(r)
                if (not r.get('id') or r.get('id') not in cat_ids) and (not r.get('url') or r.get('url') not in cat_urls):
                    self.resultados_completos.append(r)
                    if r.get('id'):
                        cat_ids.add(r.get('id'))
                    if r.get('url'):
                        cat_urls.add(r.get('url'))

            step_inc = max(len(resultados), int(raw_scanned)) if raw_scanned else len(resultados)
            self.next_start_index += step_inc
            total_count = len(self.resultados)

            if total_resultados is not None:
                self.last_total_results = max(int(total_resultados), total_count)
            elif getattr(self, 'last_total_results', None) is not None:
                self.last_total_results = max(int(self.last_total_results), total_count)
            if has_more_results is not None:
                self.last_has_more_results = bool(has_more_results)

            if getattr(self, 'last_total_results', None) is not None:
                puede_paginar = (total_count < self.last_total_results)
            elif has_more_results is not None:
                puede_paginar = bool(has_more_results)
            else:
                puede_paginar = (len(resultados) >= max_results)

            self.btn_siguientes.Enable(puede_paginar)
            if hasattr(self, 'item_siguientes'):
                self.item_siguientes.Enable(puede_paginar)

            self._insertar_filas_append(nuevos, prev_count, es_musica=es_musica)

            if getattr(self, 'last_total_results', None) is not None:
                total_str = self._formatear_cantidad(self.last_total_results)
                status_msg = f"Cargados {len(nuevos)} resultados más. Encontrados {total_str} resultados, mostrando del 1 al {total_count}."
                self.lbl_results_info.SetLabel(f"&Lista de resultados (encontrados {total_str}, mostrando del 1 al {total_count}):")
                if puede_paginar:
                    self.lbl_progreso_detalle.SetLabel(f"Encontrados {total_str} resultados, mostrando del 1 al {total_count}. Usa Espacio para marcar vídeos o {atajo_sig} para siguientes.")
                else:
                    self.lbl_progreso_detalle.SetLabel(f"Fin de los resultados. Encontrados {total_str} resultados, mostrando del 1 al {total_count}.")
            else:
                status_msg = f"Cargados {len(nuevos)} resultados más. Mostrando del 1 al {total_count}."
                if puede_paginar:
                    self.lbl_results_info.SetLabel(f"&Lista de resultados (mostrando del 1 al {total_count}, hay más disponibles):")
                    self.lbl_progreso_detalle.SetLabel(f"Mostrando del 1 al {total_count} resultados. Usa Espacio para marcar vídeos o {atajo_sig} para siguientes.")
                else:
                    self.lbl_results_info.SetLabel(f"&Lista de resultados (mostrando del 1 al {total_count}):")
                    self.lbl_progreso_detalle.SetLabel(f"Fin de los resultados. Mostrando del 1 al {total_count}.")

            self.set_status(status_msg, field=0, announce=True)
            self._actualizar_contador_seleccion()
            self._actualizar_controles_orden()
            self.set_modo_boton_buscar('limpiar')
            return

        if getattr(self, '_pending_nav_state', None) is not None:
            if hasattr(self, 'navigation_stack'):
                self.navigation_stack.append(self._pending_nav_state)
            self._pending_nav_state = None

        self._cancelar_carga_catalogo()
        self.is_showing_favorites = False
        self.is_showing_fav_lists = False
        self.sort_criterion = 'original'
        self.sort_descending = False
        self._search_sort_by = None
        self._search_original_cache = None
        self.resultados = resultados
        for orig_i, r_it in enumerate(self.resultados):
            r_it['_orig_order'] = orig_i
        self.resultados_completos = list(self.resultados)
        self.lista_resultados.DeleteAllItems()

        es_musica = False
        if hasattr(self, 'choice_tipo_busqueda') and self.choice_tipo_busqueda.IsEnabled() and self.choice_tipo_busqueda.GetSelection() == 3:
            es_musica = True
        elif getattr(self, 'last_search_type', '') == 'music':
            es_musica = True
        elif resultados and any(r.get('is_music') for r in resultados):
            es_musica = True

        self.actualizar_columnas_tabla(modo_musica=es_musica)
        self.col_activa_resultados = 0

        if not resultados:
            self.last_total_results = 0
            self.last_has_more_results = False
            self.btn_siguientes.Enable(False)
            if hasattr(self, 'item_siguientes'):
                self.item_siguientes.Enable(False)
            msg = f"No se encontraron elementos para '{query_desc}'."
            self.set_status(msg, field=0, announce=True)
            self.lbl_results_info.SetLabel("&Lista de resultados (0 encontrados):")
            self.lbl_progreso_detalle.SetLabel("No se obtuvieron resultados.")
            wx.MessageBox(msg, "Sin resultados", wx.OK | wx.ICON_INFORMATION, self)
            self.txt_busqueda.SetFocus()
            self.set_modo_boton_buscar('buscar')
            return

        for idx, r in enumerate(resultados):
            titulo_text, img_idx = self._get_item_display_title_and_image(r, is_fav_view=False)
            item_row = self.lista_resultados.InsertItem(self.lista_resultados.GetItemCount(), titulo_text, img_idx)
            col1, col2, col3 = self._obtener_textos_columnas_item(r, modo_musica=es_musica)
            self.lista_resultados.SetItem(item_row, 1, col1)
            self.lista_resultados.SetItem(item_row, 2, col2)
            self.lista_resultados.SetItem(item_row, 3, col3)

        num = len(resultados)
        self.next_start_index = 1 + num
        hay_canales = any(r.get('is_channel') for r in resultados)
        hay_playlists = any(r.get('is_playlist') for r in resultados)

        tipo_query = identificar_tipo_url(self.last_search_query) if self.last_search_query else 'texto'
        es_contenedor_paginable = getattr(self, 'last_search_kind', '') in ('canal_videos', 'canal_playlists', 'playlist_videos')
        es_video_directo = (not es_contenedor_paginable) and (tipo_query == 'video')
        es_album = (getattr(self, 'last_search_kind', '') == 'album_canciones')
        es_lista_albumes = (getattr(self, 'last_search_kind', '') == 'artista_albumes')

        if total_resultados is not None:
            self.last_total_results = max(int(total_resultados), num)
        else:
            self.last_total_results = None
        self.last_has_more_results = has_more_results

        if es_video_directo or es_album or es_lista_albumes:
            puede_paginar = False
        elif self.last_total_results is not None:
            puede_paginar = (num < self.last_total_results)
        elif has_more_results is not None:
            puede_paginar = bool(has_more_results)
        else:
            puede_paginar = (num >= max_results)

        self.btn_siguientes.Enable(puede_paginar)
        if hasattr(self, 'item_siguientes'):
            self.item_siguientes.Enable(puede_paginar)

        total_disp = self.last_total_results
        total_str = self._formatear_cantidad(total_disp) if total_disp is not None else None

        if hay_canales:
            if num == 1:
                status_msg = f"Canal obtenido: {resultados[0].get('title', '')}. Pulsa Enter para ver sus vídeos."
                detalle_msg = "Canal obtenido. Pulsa Enter o Doble Clic para ver sus vídeos o pulsa Descargar para descargar todos."
                lbl_info = "&Lista de resultados (1 canal encontrado):"
            elif total_str is not None:
                extra_sig = f" o {atajo_sig} para ver más" if puede_paginar else ""
                status_msg = f"Encontrados {total_str} canales, mostrando del 1 al {num}. Pulsa Enter en uno para ver sus vídeos{extra_sig}."
                detalle_msg = f"Encontrados {total_str} canales, mostrando del 1 al {num}. Pulsa Enter o Doble Clic en un canal para ver sus vídeos."
                lbl_info = f"&Lista de resultados (encontrados {total_str}, mostrando del 1 al {num}):"
            elif puede_paginar:
                status_msg = f"Mostrando canales del 1 al {num} (hay más disponibles). Pulsa Enter en uno para ver sus vídeos o {atajo_sig} para ver más."
                detalle_msg = f"Mostrando canales del 1 al {num}. Pulsa Enter o Doble Clic en un canal para ver sus vídeos."
                lbl_info = f"&Lista de resultados (mostrando del 1 al {num}, hay más disponibles):"
            else:
                status_msg = f"Encontrados {num} canales, mostrando del 1 al {num}. Pulsa Enter en uno para ver sus vídeos."
                detalle_msg = "Pulsa Enter o Doble Clic en un canal para ver sus vídeos."
                lbl_info = f"&Lista de resultados (encontrados {num}, mostrando del 1 al {num}):"
        elif es_lista_albumes:
            if num == 1:
                status_msg = f"Álbum encontrado: {resultados[0].get('title', '')}. Pulsa Enter para ver sus canciones."
                detalle_msg = "Encontrado 1 álbum. Pulsa Enter o Doble Clic para ver sus canciones o Descargar para bajarlo completo."
                lbl_info = "&Lista de resultados (1 álbum encontrado):"
            else:
                status_msg = f"Encontrados {num} álbumes, mostrando del 1 al {num}. Pulsa Enter en uno para ver sus canciones."
                detalle_msg = f"Mostrando {num} álbumes. Pulsa Enter o Doble Clic en un álbum para ver sus canciones o Descargar para bajarlo completo."
                lbl_info = f"&Lista de resultados ({num} álbumes encontrados):"
        elif hay_playlists:
            if num == 1:
                status_msg = f"Lista obtenida: {resultados[0].get('title', '')}. Pulsa Enter para ver sus vídeos."
                detalle_msg = "Lista obtenida. Pulsa Enter o Doble Clic para ver sus vídeos o pulsa Descargar para descargar todos."
                lbl_info = "&Lista de resultados (1 lista encontrada):"
            elif total_str is not None:
                extra_sig = f" o {atajo_sig} para ver más" if puede_paginar else ""
                status_msg = f"Encontradas {total_str} listas de reproducción, mostrando del 1 al {num}. Pulsa Enter en una para ver sus vídeos{extra_sig}."
                detalle_msg = f"Encontradas {total_str} listas, mostrando del 1 al {num}. Pulsa Enter o Doble Clic en una lista para ver sus vídeos."
                lbl_info = f"&Lista de resultados (encontradas {total_str}, mostrando del 1 al {num}):"
            elif puede_paginar:
                status_msg = f"Mostrando listas de reproducción del 1 al {num} (hay más disponibles). Pulsa Enter en una para ver sus vídeos o {atajo_sig} para ver más."
                detalle_msg = f"Mostrando listas del 1 al {num}. Pulsa Enter o Doble Clic en una lista para ver sus vídeos."
                lbl_info = f"&Lista de resultados (mostrando del 1 al {num}, hay más disponibles):"
            else:
                status_msg = f"Encontradas {num} listas de reproducción, mostrando del 1 al {num}. Pulsa Enter en una para ver sus vídeos."
                detalle_msg = "Pulsa Enter o Doble Clic en una lista para ver sus vídeos."
                lbl_info = f"&Lista de resultados (encontradas {num}, mostrando del 1 al {num}):"
        elif es_album:
            status_msg = f"Álbum cargado: {num} canciones encontradas. Usa Espacio para marcar canciones."
            detalle_msg = f"Mostrando las {num} canciones del álbum. Usa Espacio para marcar o Enter para reproducir."
            lbl_info = f"&Lista de resultados ({num} canciones encontradas):"
        else:
            if total_str is not None:
                if puede_paginar:
                    status_msg = f"Encontrados {total_str} resultados, mostrando del 1 al {num}. Usa Espacio para marcar vídeos o {atajo_sig} para los siguientes."
                    detalle_msg = f"Encontrados {total_str} resultados, mostrando del 1 al {num}. Marca vídeos con Espacio o pulsa Siguientes resultados ({atajo_sig})."
                elif num == 1:
                    status_msg = "Encontrado 1 resultado. Usa Espacio para marcar o Enter para reproducir."
                    detalle_msg = "Mostrando 1 resultado. Pulsa Enter para reproducir o Descargar."
                else:
                    status_msg = f"Encontrados {total_str} resultados, mostrando del 1 al {num}. Usa Espacio para marcar vídeos o Enter para reproducir."
                    detalle_msg = f"Encontrados {total_str} resultados, mostrando del 1 al {num}. Marca vídeos con Espacio y pulsa Descargar."
                lbl_info = (
                    "&Lista de resultados (1 encontrado):"
                    if num == 1 and not puede_paginar
                    else f"&Lista de resultados (encontrados {total_str}, mostrando del 1 al {num}):"
                )
            elif puede_paginar:
                status_msg = f"Mostrando resultados del 1 al {num} (hay más disponibles). Usa Espacio para marcar vídeos o {atajo_sig} para los siguientes."
                detalle_msg = f"Mostrando del 1 al {num} (hay más resultados disponibles). Marca vídeos con Espacio o pulsa Siguientes resultados ({atajo_sig})."
                lbl_info = f"&Lista de resultados (mostrando del 1 al {num}, hay más disponibles):"
            elif num == 1:
                status_msg = "Encontrado 1 resultado. Usa Espacio para marcar o Enter para reproducir."
                detalle_msg = "Mostrando 1 resultado. Pulsa Enter para reproducir o Descargar."
                lbl_info = "&Lista de resultados (1 encontrado):"
            else:
                status_msg = f"Encontrados {num} resultados, mostrando del 1 al {num}. Usa Espacio para marcar vídeos o Enter para reproducir."
                detalle_msg = f"Encontrados {num} resultados, mostrando del 1 al {num}. Marca vídeos con Espacio y pulsa Descargar."
                lbl_info = f"&Lista de resultados (encontrados {num}, mostrando del 1 al {num}):"

        self.lbl_results_info.SetLabel(lbl_info)
        self.lbl_progreso_detalle.SetLabel(detalle_msg)
        self._actualizar_contador_seleccion()
        self._actualizar_controles_orden()

        self.lista_resultados.Select(0)
        self.lista_resultados.Focus(0)
        self.lista_resultados.Refresh()
        self.lista_resultados.SetFocus()
        self.set_modo_boton_buscar('limpiar')
        self.set_status(status_msg, field=0, announce=True)

        # En canales y listas de reproducción con más resultados que la primera página,
        # precargar en segundo plano el catálogo completo para ordenar sobre TODOS los elementos reales.
        es_catalogo_contenedor = (
            getattr(self, 'last_search_kind', '') in ('canal_videos', 'canal_playlists', 'playlist_videos')
            and bool((getattr(self, 'last_target_url', '') or '').strip())
        )
        if es_catalogo_contenedor and puede_paginar and not getattr(self, '_is_shutting_down', False):
            self._catalog_complete = False
            self._iniciar_carga_catalogo_completo()
        else:
            self._catalog_complete = not puede_paginar

        # Precargar predictivamente el primer resultado para que si el usuario pulsa Enter sea instantáneo
        if resultados:
            primer_v = resultados[0]
            if not primer_v.get('is_playlist') and not primer_v.get('is_channel'):
                target_u = primer_v.get('url') or primer_v.get('id', '')
                if target_u:
                    solo_audio = not self.config.get('reproducir_con_video', True)
                    from streaming import precargar_stream_en_segundo_plano
                    precargar_stream_en_segundo_plano(target_u, solo_audio=solo_audio)

    def _on_search_error(self, error_str):
        sound_manager.stop_waiting_sound()
        self._pending_nav_state = None
        self.is_searching = False
        self.btn_buscar.Enable(True)
        self.txt_busqueda.Enable(True)
        if self.resultados:
            max_results = int(self.config.get('max_results', 25))
            last_total = getattr(self, 'last_total_results', None)
            if getattr(self, 'is_showing_favorites', False):
                puede_paginar = False
            elif last_total is not None:
                puede_paginar = len(self.resultados) < last_total
            else:
                puede_paginar = len(self.resultados) >= max_results
            self.btn_siguientes.Enable(puede_paginar)
            if hasattr(self, 'item_siguientes'):
                self.item_siguientes.Enable(puede_paginar)
            self.set_modo_boton_buscar('limpiar')
        else:
            self.set_modo_boton_buscar('buscar')
        self.set_status("Error en la búsqueda.", field=0, announce=True)
        self.lbl_progreso_detalle.SetLabel("Error al realizar la búsqueda.")
        if "DRM" in str(error_str):
            msg_err = (
                "El contenido o enlace introducido cuenta con protección DRM oficial del proveedor "
                "(bloqueo de copia digital) y no puede ser procesado ni descargado por restricciones técnicas del sitio."
            )
        else:
            msg_err = f"Ocurrió un error al buscar:\n\n{error_str}"
        wx.MessageBox(msg_err, "Error de búsqueda", wx.OK | wx.ICON_ERROR, self)
        if not self.resultados:
            self.txt_busqueda.SetFocus()
        else:
            self.lista_resultados.SetFocus()

    # ---------------- GESTIÓN DE FAVORITOS ----------------
