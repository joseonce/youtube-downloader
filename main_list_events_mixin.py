"""

Mixin de gestión de eventos de lista, teclado y selecciones para MainFrame.

"""



import os
import re
import sys
import wx



import accessibility

import sound_manager

from config_manager import cargar_configuracion

from favorites_manager import es_favorito

from media_utils import formatear_duracion, formatear_visitas, formatear_tamano

from misc_dialogs import DescriptionDialog, _navegar_columna

from streaming import precargar_stream_en_segundo_plano







class MainListEventsMixin:

    def on_item_focused(self, event):

        idx = event.GetIndex()

        if 0 <= idx < len(self.resultados):

            self.last_selected_row = idx

        event.Skip()



    def on_item_selected(self, event):

        idx = event.GetIndex()

        if 0 <= idx < len(self.resultados):

            self.last_selected_row = idx

        self.col_activa_resultados = 0

        if 0 <= idx < len(self.resultados):

            r = self.resultados[idx]

            is_sel = r.get('selected', False)

            estado_tag = "Marcado - " if is_sel else ""

            is_fav = getattr(self, 'is_showing_favorites', False) and not getattr(self, 'is_showing_fav_lists', False)

            if is_fav:

                _, tag, _ = self._get_item_type_and_image(r)

                tipo_str = f" {tag}"

            else:

                tipo_str = ""

            self.status_bar.SetStatusText(f"{estado_tag}{r.get('title', 'Elemento')}{tipo_str} ({r.get('duration', '--:--')})", 0)



            # Precarga predictiva en segundo plano para arranque instantáneo de audio

            if not r.get('is_playlist') and not r.get('is_channel'):

                target_u = r.get('url') or r.get('id', '')

                if target_u:

                    solo_audio = not self.config.get('reproducir_con_video', True)

                    from streaming import precargar_stream_en_segundo_plano

                    if hasattr(self, '_prefetch_sel_timer') and self._prefetch_sel_timer and self._prefetch_sel_timer.IsRunning():

                        self._prefetch_sel_timer.Stop()

                    self._prefetch_sel_timer = wx.CallLater(350, precargar_stream_en_segundo_plano, target_u, solo_audio)



    def _get_current_index(self):

        idx = self.lista_resultados.GetFirstSelected()

        if idx == -1:

            idx = self.lista_resultados.GetFocusedItem()

        if idx == -1 and hasattr(self, 'last_selected_row') and self.last_selected_row != -1:

            idx = self.last_selected_row

        if idx == -1 and hasattr(self, 'lista_resultados') and self.lista_resultados.GetItemCount() > 0:

            idx = 0

        if 0 <= idx < len(self.resultados):

            return idx

        return -1



    def _get_selected_video(self):

        idx = self._get_current_index()

        if idx == -1:

            return None

        return self.resultados[idx]



    def _actualizar_item_fila(self, idx):

        if 0 <= idx < len(self.resultados) and 0 <= idx < self.lista_resultados.GetItemCount():

            r = self.resultados[idx]

            is_fav = getattr(self, 'is_showing_favorites', False) and not getattr(self, 'is_showing_fav_lists', False)

            titulo_text, img_idx = self._get_item_display_title_and_image(r, is_fav_view=is_fav)

            self.lista_resultados.SetItem(idx, 0, titulo_text)

            self.lista_resultados.SetItemImage(idx, img_idx)

            col1_header = self.lista_resultados.GetColumn(1).GetText() if self.lista_resultados.GetColumnCount() > 1 else ""
            es_musica = (col1_header == "Artista")
            es_mixto = (col1_header == "Canal / Artista")
            if hasattr(self, '_obtener_textos_columnas_item'):
                col1, col2, col3 = self._obtener_textos_columnas_item(r, modo_musica=es_musica, modo_favoritos_mixto=es_mixto)
            else:
                if es_musica:
                    col1 = r.get('artist') or r.get('channel', 'Desconocido')
                    col2 = r.get('album') or '--'
                    col3 = r.get('duration', '--:--')
                elif es_mixto:
                    col1 = r.get('artist') or r.get('channel', 'Desconocido')
                    col2 = r.get('duration', '--:--')
                    col3 = r.get('album') or str(r.get('views', '--'))
                else:
                    col1 = r.get('channel', 'Desconocido')
                    col2 = r.get('duration', '--:--')
                    col3 = str(r.get('views', '--'))

            self.lista_resultados.SetItem(idx, 1, col1)

            self.lista_resultados.SetItem(idx, 2, col2)

            self.lista_resultados.SetItem(idx, 3, col3)



    def navegar_columna_resultados(self, delta):

        _navegar_columna(self.lista_resultados, 'col_activa_resultados', self, delta, self.status_bar)



    def _es_atajo_siguientes(self, event):
        """
        Detecta los atajos de 'Siguientes resultados' de forma fiable en Windows y macOS:
        - Alt+S / Option+S (incluyendo los caracteres compuestos ß/Í y keycode físico kVK_ANSI_S=1 en macOS)
        - Ctrl+Shift+N / Cmd+Shift+N
        - F3
        """
        keycode = event.GetKeyCode()
        modifiers = event.GetModifiers()
        unicode_key = event.GetUnicodeKey() if hasattr(event, 'GetUnicodeKey') else 0
        raw_keycode = event.GetRawKeyCode() if hasattr(event, 'GetRawKeyCode') else -1

        if keycode == wx.WXK_F3 and modifiers in (wx.MOD_NONE, 0):
            return True

        cmd_shift = getattr(wx, 'MOD_CMD', wx.MOD_CONTROL) | wx.MOD_SHIFT
        ctrl_shift = wx.MOD_CONTROL | wx.MOD_SHIFT
        if keycode in (ord('N'), ord('n')) and modifiers in (ctrl_shift, cmd_shift):
            return True

        if modifiers == wx.MOD_ALT:
            if keycode in (ord('S'), ord('s')):
                return True
            if unicode_key in (ord('S'), ord('s'), ord('ß'), ord('Í'), ord('í')):
                return True
            if sys.platform == 'darwin' and raw_keycode == 1:
                return True

        return False

    def on_char_hook(self, event):

        focus = self.FindFocus()

        keycode = event.GetKeyCode()

        modifiers = event.GetModifiers()



        # Si el reproductor multimedia está abierto, redirigir atajos de control y vídeo

        if hasattr(self, 'active_preview_dialog') and self.active_preview_dialog:

            dlg = self.active_preview_dialog

            if not getattr(dlg, '_is_closing', False) and dlg.IsShown():

                if keycode == wx.WXK_F11:

                    dlg.toggle_video_display(None)

                    self._enfocar_reproductor_activo()

                    return

                elif keycode == wx.WXK_F6:

                    dlg.cambiar_velocidad(-0.1)

                    self._enfocar_reproductor_activo()

                    return

                elif keycode == wx.WXK_F7:

                    dlg.cambiar_velocidad(0.1)

                    self._enfocar_reproductor_activo()

                    return

                elif keycode == wx.WXK_F8 and focus not in (getattr(self, 'lista_resultados', None), getattr(self, 'txt_busqueda', None)):

                    dlg.anunciar_porcentaje()

                    self._enfocar_reproductor_activo()

                    return

                elif keycode == wx.WXK_F9:

                    dlg.anunciar_tiempo_transcurrido()

                    self._enfocar_reproductor_activo()

                    return

                elif keycode == wx.WXK_F10:

                    dlg.anunciar_tiempo_restante()

                    self._enfocar_reproductor_activo()

                    return

                elif keycode == getattr(wx, 'WXK_MEDIA_PLAY_PAUSE', -999):

                    dlg.toggle_play_pause(None)

                    return

                elif keycode == getattr(wx, 'WXK_MEDIA_STOP', -999):

                    dlg.stop(None)

                    return

                elif keycode == getattr(wx, 'WXK_MEDIA_NEXT_TRACK', -999):

                    dlg.play_next()

                    return

                elif keycode == getattr(wx, 'WXK_MEDIA_PREV_TRACK', -999):

                    dlg.play_prev()

                    return



        if keycode == wx.WXK_ESCAPE and modifiers in (wx.MOD_NONE, 0):

            self.retroceder_nivel_o_limpiar()

            return



        if keycode == wx.WXK_F8 and modifiers in (wx.MOD_NONE, 0):

            self.anunciar_porcentaje_descarga()

            return



        if self._es_atajo_siguientes(event):

            self.on_btn_siguientes(None)

            return

        cmd_shift = getattr(wx, 'MOD_CMD', wx.MOD_CONTROL) | wx.MOD_SHIFT
        ctrl_shift = wx.MOD_CONTROL | wx.MOD_SHIFT
        if modifiers in (ctrl_shift, cmd_shift):
            if keycode in (ord('1'), ord('!')):
                self.ordenar_resultados('original')
                return
            elif keycode in (ord('2'), ord('"'), ord('@')):
                self.ordenar_resultados('views')
                return
            elif keycode in (ord('3'), ord('#'), ord('·')):
                self.ordenar_resultados('date')
                return



        if focus == self.lista_resultados:

            if keycode in (wx.WXK_DELETE, wx.WXK_NUMPAD_DELETE):

                self.eliminar_favorito_seleccion()

                return

            elif keycode == wx.WXK_LEFT:

                if modifiers == wx.MOD_ALT:

                    self.retroceder_nivel_o_limpiar()

                    return

                self.navegar_columna_resultados(-1)

                return

            elif keycode == wx.WXK_RIGHT:

                self.navegar_columna_resultados(1)

                return

            elif keycode == wx.WXK_SPACE:

                self.toggle_seleccion_actual()

                return

            elif keycode in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):

                video = self._get_selected_video()

                if video and video.get('is_fav_list'):

                    self.mostrar_favoritos_de_lista(video.get('list_name'), push_state=True)

                elif video and video.get('is_channel'):

                    self.ejecutar_busqueda_canal_videos(video['url'], video.get('title') or video.get('channel', ''))

                elif video and video.get('is_playlist'):

                    if video.get('is_album') or video.get('tipo_item') == 'album':

                        self.ejecutar_busqueda_album_canciones(video.get('album_id') or video['url'], album_title=video.get('title', ''), artist_name=video.get('artist', ''))

                    else:

                        self.ejecutar_busqueda_playlist_videos(video['url'], video.get('title', ''))

                else:

                    self.on_previsualizar_video(None)

                return

            elif keycode == ord('A') and modifiers == wx.MOD_CONTROL:

                self.seleccionar_todos()

                return

            elif keycode in (ord('P'), ord('p')) and modifiers == wx.MOD_CONTROL:

                self.on_previsualizar_video(None)

                return

            elif keycode in (ord('L'), ord('l')) and modifiers == wx.MOD_CONTROL:

                self.reproducir_toda_la_lista(None)

                return

            elif keycode in (ord('M'), ord('m')) and modifiers == wx.MOD_CONTROL:

                self.on_cambiar_favorito_lista(None)

                return

            elif keycode in (ord('J'), ord('j')) and modifiers == wx.MOD_CONTROL:

                self.mostrar_dialogo_cola(None)

                return



        event.Skip()



    def on_lista_col_click(self, event):
        """Permite ordenar al pulsar sobre la cabecera de columna 'Visitas'."""
        col = event.GetColumn()
        col_obj = self.lista_resultados.GetColumn(col) if (hasattr(self, 'lista_resultados') and col >= 0 and col < self.lista_resultados.GetColumnCount()) else None
        col_txt = (col_obj.GetText() if col_obj else '').strip().lower()
        if 'visita' in col_txt:
            self.ordenar_resultados('views')
        event.Skip()

    def on_lista_key_down(self, event):

        keycode = event.GetKeyCode()

        modifiers = event.GetModifiers()



        if self._es_atajo_siguientes(event):

            self.on_btn_siguientes(None)

            return

        cmd_shift = getattr(wx, 'MOD_CMD', wx.MOD_CONTROL) | wx.MOD_SHIFT
        ctrl_shift = wx.MOD_CONTROL | wx.MOD_SHIFT
        if modifiers in (ctrl_shift, cmd_shift):
            if keycode in (ord('1'), ord('!')):
                self.ordenar_resultados('original')
                return
            elif keycode in (ord('2'), ord('"'), ord('@')):
                self.ordenar_resultados('views')
                return
            elif keycode in (ord('3'), ord('#'), ord('·')):
                self.ordenar_resultados('date')
                return

        elif keycode in (wx.WXK_DELETE, wx.WXK_NUMPAD_DELETE):

            self.eliminar_favorito_seleccion()

            return

        elif keycode == wx.WXK_LEFT:

            if modifiers == wx.MOD_ALT:

                self.retroceder_nivel_o_limpiar()

                return

            self.navegar_columna_resultados(-1)

            return

        elif keycode == wx.WXK_RIGHT:

            self.navegar_columna_resultados(1)

            return

        elif keycode == wx.WXK_SPACE:

            self.toggle_seleccion_actual()

            return

        elif keycode in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):

            video = self._get_selected_video()

            if video and video.get('is_fav_list'):

                self.mostrar_favoritos_de_lista(video.get('list_name'), push_state=True)

            elif video and video.get('is_channel'):

                self.ejecutar_busqueda_canal_videos(video['url'], video.get('title') or video.get('channel', ''))

            elif video and video.get('is_playlist'):

                if video.get('is_album') or video.get('tipo_item') == 'album':

                    self.ejecutar_busqueda_album_canciones(video.get('album_id') or video['url'], album_title=video.get('title', ''), artist_name=video.get('artist', ''))

                else:

                    self.ejecutar_busqueda_playlist_videos(video['url'], video.get('title', ''))

            else:

                self.on_previsualizar_video(None)

            return

        elif keycode == ord('A') and modifiers == wx.MOD_CONTROL:

            self.seleccionar_todos()

            return

        elif keycode in (ord('P'), ord('p')) and modifiers == wx.MOD_CONTROL:

            self.on_previsualizar_video(None)

            return

        elif keycode in (ord('L'), ord('l')) and modifiers == wx.MOD_CONTROL:

            self.reproducir_toda_la_lista(None)

            return

        elif keycode in (ord('M'), ord('m')) and modifiers == wx.MOD_CONTROL:

            self.on_cambiar_favorito_lista(None)

            return



        # Navegación rápida por primera letra (A-Z, 0-9) ignorando marcas y etiquetas

        if not (modifiers & (wx.MOD_CONTROL | wx.MOD_ALT)):

            char = None

            if ord('A') <= keycode <= ord('Z') or ord('a') <= keycode <= ord('z') or ord('0') <= keycode <= ord('9'):

                char = chr(keycode).lower()

            elif 32 < keycode < 127:

                try:

                    char = chr(keycode).lower()

                except Exception:

                    char = None



            if char and hasattr(self, 'resultados') and self.resultados:

                total = len(self.resultados)

                start = self._get_current_index()

                if start < 0 or start >= total:

                    start = 0



                import unicodedata

                char_norm = unicodedata.normalize('NFD', char)

                char_clean = ''.join(c for c in char_norm if unicodedata.category(c) != 'Mn').lower()



                encontrado = None

                for offset in range(1, total + 1):

                    cand_idx = (start + offset) % total

                    tit = self.resultados[cand_idx].get('title', '')

                    for p in ('Marcado - ', '[Vídeo] ', '[Canal] ', '[Lista] '):

                        if tit.startswith(p):

                            tit = tit[len(p):]

                    tit = tit.strip()

                    tit_norm = unicodedata.normalize('NFD', tit)

                    tit_clean = ''.join(c for c in tit_norm if unicodedata.category(c) != 'Mn').lower()

                    if tit_clean.startswith(char_clean):

                        encontrado = cand_idx

                        break



                if encontrado is not None:

                    self.lista_resultados.Select(encontrado)

                    self.lista_resultados.Focus(encontrado)

                    self.lista_resultados.EnsureVisible(encontrado)

                    return



        event.Skip()



    def on_left_dclick(self, event):

        video = self._get_selected_video()

        if not video:

            return

        if video.get('is_fav_list'):

            self.mostrar_favoritos_de_lista(video.get('list_name'), push_state=True)

        elif video.get('is_channel'):

            self.ejecutar_busqueda_canal_videos(video['url'], video.get('title') or video.get('channel', ''))

        elif video.get('is_playlist'):

            if video.get('is_album') or video.get('tipo_item') == 'album':

                self.ejecutar_busqueda_album_canciones(video.get('album_id') or video['url'], album_title=video.get('title', ''), artist_name=video.get('artist', ''))

            else:

                self.ejecutar_busqueda_playlist_videos(video['url'], video.get('title', ''))

        else:

            self.on_previsualizar_video(None)



    def toggle_seleccion_actual(self):

        if not hasattr(self, 'resultados') or len(self.resultados) <= 1:

            if hasattr(self, 'resultados') and len(self.resultados) == 1:

                accessibility.speak("Solo hay 1 elemento en la lista; no es necesario marcarlo.")

                self.set_status("Solo hay 1 elemento en la lista; no es necesario marcarlo.", field=0, announce=False)

            return

        idx = self._get_current_index()

        if idx == -1:

            return

        r = self.resultados[idx]

        r['selected'] = not r.get('selected', False)

        self._actualizar_item_fila(idx)

        estado_str = "Marcado" if r['selected'] else "Desmarcado"

        is_fav = getattr(self, 'is_showing_favorites', False) and not getattr(self, 'is_showing_fav_lists', False)

        if is_fav:

            _, tag, _ = self._get_item_type_and_image(r)

            accessibility.speak(f"{estado_str}: {r['title']} {tag}")

        else:

            accessibility.speak(f"{estado_str}: {r['title']}")

        self._actualizar_contador_seleccion()



    def seleccionar_todos(self):

        if not hasattr(self, 'resultados') or len(self.resultados) <= 1:

            return

        for idx, r in enumerate(self.resultados):

            r['selected'] = True

            self._actualizar_item_fila(idx)

        total = len(self.resultados)

        self._actualizar_contador_seleccion()

        accessibility.speak(f"Seleccionados todos los {total} elementos.")

        self.set_status(f"Todos los elementos seleccionados ({total}).", field=0, announce=False)



    def deseleccionar_todos(self):

        if not hasattr(self, 'resultados') or len(self.resultados) <= 1:

            return

        for idx, r in enumerate(self.resultados):

            r['selected'] = False

            self._actualizar_item_fila(idx)

        self._actualizar_contador_seleccion()

        accessibility.speak("Deseleccionados todos los elementos.")

        self.set_status("Todos los elementos deseleccionados.", field=0, announce=False)



    def invertir_seleccion(self):

        if not hasattr(self, 'resultados') or len(self.resultados) <= 1:

            return

        for idx, r in enumerate(self.resultados):

            r['selected'] = not r.get('selected', False)

            self._actualizar_item_fila(idx)

        num_sel = sum(1 for r in self.resultados if r.get('selected'))

        self._actualizar_contador_seleccion()

        accessibility.speak(f"Selección invertida. {num_sel} elementos marcados.")

        self.set_status(f"Selección invertida ({num_sel} marcados).", field=0, announce=False)



    def _actualizar_contador_seleccion(self):

        num_sel = sum(1 for r in self.resultados if r.get('selected')) if hasattr(self, 'resultados') and self.resultados else 0

        if num_sel > 0:

            self.btn_descargar.SetLabel(f"&Descargar Seleccionados ({num_sel})")

            self.btn_previsualizar.SetLabel(f"&Reproducir ({num_sel})")

            self.status_bar.SetStatusText(f"{num_sel} elementos marcados", 0)

        else:

            self.btn_descargar.SetLabel("&Descargar Seleccionado")

            self.btn_previsualizar.SetLabel("&Reproducir selección")

        self.actualizar_estados_interfaz()



    def _agregar_opcion_youtube_music_favorito(self, menu, video, is_fav):
        """Añade al menú contextual la comprobación de versión en YouTube Music para favoritos de YouTube."""
        if not is_fav or not video:
            return
        url_low = str(video.get('url', '')).lower()
        is_ytm_native = bool(video.get('is_music') or video.get('tipo_item') == 'music' or 'music.youtube.com' in url_low)
        es_yt_url = ('youtube.com' in url_low or 'youtu.be' in url_low or (not url_low.startswith('http') and bool(video.get('id'))))
        if not is_ytm_native and es_yt_url:
            item_check_ytm = menu.Append(wx.ID_ANY, "Comprobar y &cambiar a versión de YouTube Music")
            self.Bind(wx.EVT_MENU, lambda e, v=video: self.comprobar_y_cambiar_a_youtube_music(v), item_check_ytm)

    def on_context_menu(self, event):

        video = self._get_selected_video()

        if not video and not self.resultados:

            return



        menu = wx.Menu()



        num_items = len(self.resultados) if hasattr(self, 'resultados') and self.resultados else 0

        hay_multiples = (num_items > 1)

        num_cola = len(self.cola_reproduccion) if hasattr(self, 'cola_reproduccion') and self.cola_reproduccion else 0

        num_sel = sum(1 for r in self.resultados if r.get('selected'))

        is_fav_view = getattr(self, 'is_showing_favorites', False)

        vid_id_or_url = video.get('url') or video.get('id', '') if video else ''



        if num_sel > 1:

            marcados = [r for r in self.resultados if r.get('selected')]

            alguno_fav = is_fav_view or any(es_favorito(r.get('url') or r.get('id', '')) for r in marcados)

            todos_fav = is_fav_view or all(es_favorito(r.get('url') or r.get('id', '')) for r in marcados)

            if todos_fav:

                fav_label = f"&Eliminar de Favoritos ({num_sel} seleccionados)\tSupr"

                is_fav = True

            elif not alguno_fav:

                fav_label = f"&Añadir a Favoritos ({num_sel} seleccionados)\tCtrl+B"

                is_fav = False

            else:

                fav_label = f"&Añadir o quitar selección de Favoritos ({num_sel} seleccionados)\tCtrl+B"

                is_fav = False

        else:

            is_fav = is_fav_view or es_favorito(vid_id_or_url)

            fav_label = "&Eliminar de Favoritos\tSupr" if is_fav else "&Añadir a Favoritos\tCtrl+B"



        if video and video.get('is_fav_list'):

            item_open_fav = menu.Append(wx.ID_ANY, "&Ver elementos de esta lista de favoritos")

            item_add_q_fav = menu.Append(wx.ID_ANY, "A&ñadir todos los favoritos de esta lista a la cola de reproducción\tCtrl+Q")

            item_dl_fav = menu.Append(wx.ID_ANY, "&Descargar todos los vídeos de esta lista de favoritos\tCtrl+D")

            menu.AppendSeparator()

            item_del_fav_list = menu.Append(wx.ID_ANY, "&Eliminar lista de favoritos vacía\tSupr")

            self.Bind(wx.EVT_MENU, lambda e, v=video: self.mostrar_favoritos_de_lista(v.get('list_name'), push_state=True), item_open_fav)

            self.Bind(wx.EVT_MENU, lambda e, v=video: self.agregar_a_cola_reproduccion(e), item_add_q_fav)

            self.Bind(wx.EVT_MENU, self.on_btn_descargar, item_dl_fav)

            self.Bind(wx.EVT_MENU, self.eliminar_lista_favoritos_seleccion, item_del_fav_list)

            if num_cola > 0:

                item_play_q = menu.Append(wx.ID_ANY, "Reproducir &cola de reproducción\tCtrl+Shift+Q")

                item_ver_q = menu.Append(wx.ID_ANY, "Ver &cola de reproducción...\tCtrl+J")

                self.Bind(wx.EVT_MENU, self.reproducir_cola, item_play_q)

                self.Bind(wx.EVT_MENU, self.mostrar_dialogo_cola, item_ver_q)

            menu.AppendSeparator()

        elif video and video.get('is_channel'):

            item_dl = menu.Append(wx.ID_ANY, "&Descargar todos los vídeos de este canal\tCtrl+D")

            item_vids = menu.Append(wx.ID_ANY, "&Ver vídeos de este canal")

            item_pls = menu.Append(wx.ID_ANY, "&Ver listas de reproducción de este canal")

            item_add_q = menu.Append(wx.ID_ANY, "A&ñadir vídeos de este canal a la cola de reproducción\tCtrl+Q")

            self.Bind(wx.EVT_MENU, self.agregar_a_cola_reproduccion, item_add_q)

            if num_cola > 0:

                item_play_q = menu.Append(wx.ID_ANY, "Reproducir &cola de reproducción\tCtrl+Shift+Q")

                item_ver_q = menu.Append(wx.ID_ANY, "Ver &cola de reproducción...\tCtrl+J")

                self.Bind(wx.EVT_MENU, self.reproducir_cola, item_play_q)

                self.Bind(wx.EVT_MENU, self.mostrar_dialogo_cola, item_ver_q)

            item_desc = menu.Append(wx.ID_ANY, "&Descripción del canal")

            item_copy = menu.Append(wx.ID_ANY, "&Copiar enlace del canal\tCtrl+C")

            item_fav = menu.Append(wx.ID_ANY, fav_label)

            self.Bind(wx.EVT_MENU, self.on_btn_descargar, item_dl)

            self.Bind(wx.EVT_MENU, lambda e, v=video: self.ejecutar_busqueda_canal_videos(v['url'], v.get('title') or v.get('channel', '')), item_vids)

            self.Bind(wx.EVT_MENU, lambda e, v=video: self.ejecutar_busqueda_canal_playlists(v['url'], v.get('title') or v.get('channel', '')), item_pls)

            self.Bind(wx.EVT_MENU, lambda e, v=video: self.mostrar_descripcion(v), item_desc)

            self.Bind(wx.EVT_MENU, self.on_copiar_enlace, item_copy)

            if is_fav:

                self.Bind(wx.EVT_MENU, self.eliminar_favorito_seleccion, item_fav)

            else:

                self.Bind(wx.EVT_MENU, self.toggle_favorito_seleccion, item_fav)

            self._agregar_submenu_cambiar_lista(menu, video)

            menu.AppendSeparator()

        elif video and video.get('is_playlist'):

            is_music_album = bool(
                video.get('is_album') or
                video.get('tipo_item') == 'album' or
                'music.youtube.com/browse/MPREb_' in str(video.get('url', ''))
            )

            if is_music_album:
                item_dl = menu.Append(wx.ID_ANY, "&Descargar todas las canciones de este álbum\tCtrl+D")
                item_open_alb = menu.Append(wx.ID_ANY, "&Ver canciones de este álbum")
                item_add_q = menu.Append(wx.ID_ANY, "A&ñadir canciones de este álbum a la cola de reproducción\tCtrl+Q")
                self.Bind(wx.EVT_MENU, self.agregar_a_cola_reproduccion, item_add_q)
                if num_cola > 0:
                    item_play_q = menu.Append(wx.ID_ANY, "Reproducir &cola de reproducción\tCtrl+Shift+Q")
                    item_ver_q = menu.Append(wx.ID_ANY, "Ver &cola de reproducción...\tCtrl+J")
                    self.Bind(wx.EVT_MENU, self.reproducir_cola, item_play_q)
                    self.Bind(wx.EVT_MENU, self.mostrar_dialogo_cola, item_ver_q)
                item_desc = menu.Append(wx.ID_ANY, "&Información del álbum...")
                item_copy = menu.Append(wx.ID_ANY, "&Copiar enlace del álbum\tCtrl+C")
                item_mismo_artista = menu.Append(wx.ID_ANY, "&Canciones del mismo artista")
                item_albumes_artista = menu.Append(wx.ID_ANY, "Ál&bumes del mismo artista")
                item_fav = menu.Append(wx.ID_ANY, fav_label)
                self.Bind(wx.EVT_MENU, self.on_btn_descargar, item_dl)
                self.Bind(wx.EVT_MENU, lambda e, v=video: self.ejecutar_busqueda_album_canciones(v.get('album_id') or v.get('url', ''), album_title=v.get('title', ''), artist_name=v.get('artist', '')), item_open_alb)
                self.Bind(wx.EVT_MENU, lambda e, v=video: self.mostrar_descripcion(v), item_desc)
                self.Bind(wx.EVT_MENU, self.on_copiar_enlace, item_copy)
                self.Bind(wx.EVT_MENU, lambda e, v=video: self.mostrar_canciones_mismo_artista(v), item_mismo_artista)
                self.Bind(wx.EVT_MENU, lambda e, v=video: self.mostrar_albumes_mismo_artista(v), item_albumes_artista)
                if is_fav:
                    self.Bind(wx.EVT_MENU, self.eliminar_favorito_seleccion, item_fav)
                else:
                    self.Bind(wx.EVT_MENU, self.toggle_favorito_seleccion, item_fav)
                self._agregar_submenu_cambiar_lista(menu, video)
                menu.AppendSeparator()
            else:
                item_dl = menu.Append(wx.ID_ANY, "&Descargar todos los vídeos de esta lista\tCtrl+D")

                item_open_pl = menu.Append(wx.ID_ANY, "&Ver vídeos de esta lista de reproducción")

                item_add_q = menu.Append(wx.ID_ANY, "A&ñadir vídeos de esta lista a la cola de reproducción\tCtrl+Q")

                self.Bind(wx.EVT_MENU, self.agregar_a_cola_reproduccion, item_add_q)

                if num_cola > 0:

                    item_play_q = menu.Append(wx.ID_ANY, "Reproducir &cola de reproducción\tCtrl+Shift+Q")

                    item_ver_q = menu.Append(wx.ID_ANY, "Ver &cola de reproducción...\tCtrl+J")

                    self.Bind(wx.EVT_MENU, self.reproducir_cola, item_play_q)

                    self.Bind(wx.EVT_MENU, self.mostrar_dialogo_cola, item_ver_q)

                item_desc = menu.Append(wx.ID_ANY, "&Descripción de la lista")

                item_copy = menu.Append(wx.ID_ANY, "&Copiar enlace de la lista\tCtrl+C")

                item_canal_pls = menu.Append(wx.ID_ANY, "&Mostrar listas de reproducción del canal al que pertenece")

                item_canal_vids = menu.Append(wx.ID_ANY, "&Mostrar vídeos del canal al que pertenece")

                item_canal_copy = menu.Append(wx.ID_ANY, "Copiar &URL del canal al que pertenece")

                item_fav = menu.Append(wx.ID_ANY, fav_label)

                self.Bind(wx.EVT_MENU, self.on_btn_descargar, item_dl)

                self.Bind(wx.EVT_MENU, lambda e, v=video: self.ejecutar_busqueda_playlist_videos(v['url'], v.get('title', '')), item_open_pl)



                self.Bind(wx.EVT_MENU, lambda e, v=video: self.mostrar_descripcion(v), item_desc)

                self.Bind(wx.EVT_MENU, self.on_copiar_enlace, item_copy)

                self.Bind(wx.EVT_MENU, lambda e: self.mostrar_listas_del_canal_seleccionado(video), item_canal_pls)

                self.Bind(wx.EVT_MENU, lambda e: self.mostrar_videos_del_canal_seleccionado(video), item_canal_vids)

                self.Bind(wx.EVT_MENU, lambda e: self.copiar_url_del_canal_seleccionado(video), item_canal_copy)

                if is_fav:

                    self.Bind(wx.EVT_MENU, self.eliminar_favorito_seleccion, item_fav)

                else:

                    self.Bind(wx.EVT_MENU, self.toggle_favorito_seleccion, item_fav)

                self._agregar_submenu_cambiar_lista(menu, video)

                menu.AppendSeparator()

        elif video:
            is_music_item = (
                video.get('is_music') or
                video.get('tipo_item') == 'music' or
                'music.youtube.com' in str(video.get('url', '')) or
                str(video.get('channel', '')).strip().endswith(' - Topic') or
                str(video.get('channel', '')).strip().endswith(' - Tema') or
                (hasattr(self, 'choice_tipo_busqueda') and self.choice_tipo_busqueda.IsEnabled() and self.choice_tipo_busqueda.GetSelection() == 3 and not is_fav_view)
            )

            if is_music_item:
                item_prev = menu.Append(wx.ID_ANY, "&Reproducir canción (Continuo)...\tCtrl+P")
                item_play_all = menu.Append(wx.ID_ANY, "&Reproducir toda la lista continua\tCtrl+L")
                item_play_all.Enable(hay_multiples)
                lbl_q = f"A&ñadir las {num_sel} canciones seleccionadas a la cola de reproducción\tCtrl+Q" if num_sel > 1 else "A&ñadir canción a la cola de reproducción\tCtrl+Q"
                item_add_q = menu.Append(wx.ID_ANY, lbl_q)
                self.Bind(wx.EVT_MENU, self.agregar_a_cola_reproduccion, item_add_q)
                if num_cola > 0:
                    item_play_q = menu.Append(wx.ID_ANY, "Reproducir &cola de reproducción\tCtrl+Shift+Q")
                    item_ver_q = menu.Append(wx.ID_ANY, "Ver &cola de reproducción...\tCtrl+J")
                    self.Bind(wx.EVT_MENU, self.reproducir_cola, item_play_q)
                    self.Bind(wx.EVT_MENU, self.mostrar_dialogo_cola, item_ver_q)

                dl_label = f"&Descargar las {num_sel} canciones seleccionadas\tCtrl+D" if num_sel > 1 else "&Descargar esta canción\tCtrl+D"
                item_dl = menu.Append(wx.ID_ANY, dl_label)
                item_dl_all = menu.Append(wx.ID_ANY, "Descargar &todas las canciones de esta lista\tCtrl+Shift+D")
                item_dl_all.Enable(hay_multiples)
                lbl_trans = f"Descargar &transcripción a texto (.txt) de las {num_sel} canciones..." if num_sel > 1 else "Descargar &transcripción a texto (.txt)..."
                item_trans = menu.Append(wx.ID_ANY, lbl_trans)
                item_desc = menu.Append(wx.ID_ANY, "&Información de la canción...")

                item_fav = menu.Append(wx.ID_ANY, fav_label)
                item_copy = menu.Append(wx.ID_ANY, "&Copiar enlace al portapapeles\tCtrl+C")
                item_mismo_artista = menu.Append(wx.ID_ANY, "&Canciones del mismo artista")
                item_albumes_artista = menu.Append(wx.ID_ANY, "Ál&bumes del mismo artista")
                item_mismo_album = menu.Append(wx.ID_ANY, "Canciones del mismo &álbum")
                item_copy_artista = menu.Append(wx.ID_ANY, "Copiar &enlace del artista")

                self.Bind(wx.EVT_MENU, self.on_previsualizar_video, item_prev)
                self.Bind(wx.EVT_MENU, self.reproducir_toda_la_lista, item_play_all)
                self.Bind(wx.EVT_MENU, self.on_btn_descargar, item_dl)
                self.Bind(wx.EVT_MENU, self.descargar_todos_los_videos_lista_actual, item_dl_all)
                self.Bind(wx.EVT_MENU, self.on_descargar_transcripcion, item_trans)
                self.Bind(wx.EVT_MENU, lambda e, v=video: self.mostrar_descripcion(v), item_desc)
                if is_fav:
                    self.Bind(wx.EVT_MENU, self.eliminar_favorito_seleccion, item_fav)
                else:
                    self.Bind(wx.EVT_MENU, self.toggle_favorito_seleccion, item_fav)
                self._agregar_submenu_cambiar_lista(menu, video)
                self.Bind(wx.EVT_MENU, self.on_copiar_enlace, item_copy)
                self.Bind(wx.EVT_MENU, lambda e, v=video: self.mostrar_canciones_mismo_artista(v), item_mismo_artista)
                self.Bind(wx.EVT_MENU, lambda e, v=video: self.mostrar_albumes_mismo_artista(v), item_albumes_artista)
                self.Bind(wx.EVT_MENU, lambda e, v=video: self.mostrar_canciones_mismo_album(v), item_mismo_album)
                self.Bind(wx.EVT_MENU, lambda e, v=video: self.copiar_url_del_canal_seleccionado(v), item_copy_artista)
                self._agregar_opcion_youtube_music_favorito(menu, video, is_fav)
                menu.AppendSeparator()
            else:
                item_prev = menu.Append(wx.ID_ANY, "&Ver / Reproducir vídeo (Continuo)...\tCtrl+P")
                item_play_all = menu.Append(wx.ID_ANY, "&Reproducir toda la lista continua\tCtrl+L")
                item_play_all.Enable(hay_multiples)
                lbl_q = f"A&ñadir los {num_sel} vídeos seleccionados a la cola de reproducción\tCtrl+Q" if num_sel > 1 else "A&ñadir a la cola de reproducción\tCtrl+Q"
                item_add_q = menu.Append(wx.ID_ANY, lbl_q)
                self.Bind(wx.EVT_MENU, self.agregar_a_cola_reproduccion, item_add_q)
                if num_cola > 0:
                    item_play_q = menu.Append(wx.ID_ANY, "Reproducir &cola de reproducción\tCtrl+Shift+Q")
                    item_ver_q = menu.Append(wx.ID_ANY, "Ver &cola de reproducción...\tCtrl+J")
                    self.Bind(wx.EVT_MENU, self.reproducir_cola, item_play_q)
                    self.Bind(wx.EVT_MENU, self.mostrar_dialogo_cola, item_ver_q)

                dl_label = f"&Descargar los {num_sel} vídeos seleccionados\tCtrl+D" if num_sel > 1 else "&Descargar este vídeo\tCtrl+D"
                item_dl = menu.Append(wx.ID_ANY, dl_label)
                item_dl_all = menu.Append(wx.ID_ANY, "Descargar &todos los vídeos de esta lista\tCtrl+Shift+D")
                item_dl_all.Enable(hay_multiples)
                lbl_trans = f"Descargar &transcripción a texto (.txt) de los {num_sel} vídeos..." if num_sel > 1 else "Descargar &transcripción a texto (.txt)..."
                item_trans = menu.Append(wx.ID_ANY, lbl_trans)
                item_desc = menu.Append(wx.ID_ANY, "&Descripción del vídeo")

                item_fav = menu.Append(wx.ID_ANY, fav_label)
                item_copy = menu.Append(wx.ID_ANY, "&Copiar enlace al portapapeles\tCtrl+C")
                item_canal_pls = menu.Append(wx.ID_ANY, "&Mostrar listas de reproducción del canal al que pertenece")
                item_canal_vids = menu.Append(wx.ID_ANY, "&Mostrar vídeos del canal al que pertenece")
                item_canal_copy = menu.Append(wx.ID_ANY, "Copiar &URL del canal al que pertenece")

                self.Bind(wx.EVT_MENU, self.on_previsualizar_video, item_prev)
                self.Bind(wx.EVT_MENU, self.reproducir_toda_la_lista, item_play_all)
                self.Bind(wx.EVT_MENU, self.on_btn_descargar, item_dl)
                self.Bind(wx.EVT_MENU, self.descargar_todos_los_videos_lista_actual, item_dl_all)
                self.Bind(wx.EVT_MENU, self.on_descargar_transcripcion, item_trans)
                self.Bind(wx.EVT_MENU, lambda e, v=video: self.mostrar_descripcion(v), item_desc)
                if is_fav:
                    self.Bind(wx.EVT_MENU, self.eliminar_favorito_seleccion, item_fav)
                else:
                    self.Bind(wx.EVT_MENU, self.toggle_favorito_seleccion, item_fav)
                self._agregar_submenu_cambiar_lista(menu, video)
                self._agregar_opcion_youtube_music_favorito(menu, video, is_fav)
                self.Bind(wx.EVT_MENU, self.on_copiar_enlace, item_copy)
                self.Bind(wx.EVT_MENU, lambda e: self.mostrar_listas_del_canal_seleccionado(video), item_canal_pls)
                self.Bind(wx.EVT_MENU, lambda e: self.mostrar_videos_del_canal_seleccionado(video), item_canal_vids)
                self.Bind(wx.EVT_MENU, lambda e: self.copiar_url_del_canal_seleccionado(video), item_canal_copy)
                menu.AppendSeparator()
        item_toggle = menu.Append(wx.ID_ANY, "&Marcar / Desmarcar elemento (Espacio)")

        item_toggle.Enable(hay_multiples)

        item_sel_all = menu.Append(wx.ID_ANY, "&Seleccionar todos\tCtrl+A")

        item_sel_all.Enable(hay_multiples)

        item_desel_all = menu.Append(wx.ID_ANY, "&Deseleccionar todos")

        item_desel_all.Enable(hay_multiples)

        item_inv_sel = menu.Append(wx.ID_ANY, "&Invertir selección")

        item_inv_sel.Enable(hay_multiples)



        self.Bind(wx.EVT_MENU, lambda e: self.toggle_seleccion_actual(), item_toggle)

        self.Bind(wx.EVT_MENU, lambda e: self.seleccionar_todos(), item_sel_all)

        self.Bind(wx.EVT_MENU, lambda e: self.deseleccionar_todos(), item_desel_all)

        self.Bind(wx.EVT_MENU, lambda e: self.invertir_seleccion(), item_inv_sel)

        if hay_multiples:
            menu.AppendSeparator()
            menu_ord = wx.Menu()
            cur_crit = getattr(self, 'sort_criterion', 'original')
            cur_desc = getattr(self, 'sort_descending', False)

            lbl_orig = "Orden &original" + (" (Invertido)" if cur_crit == 'original' and cur_desc else (" (Actual)" if cur_crit == 'original' else ""))
            lbl_vis = "Por &visitas" + ((" (Mayor a menor)" if cur_desc else " (Menor a mayor)") if cur_crit == 'views' else "")
            lbl_fec = "Por &fecha" + ((" (Más recientes)" if cur_desc else " (Más antiguos)") if cur_crit == 'date' else "")

            it_ord_orig = menu_ord.Append(wx.ID_ANY, f"{lbl_orig}\tCtrl+Shift+1")
            it_ord_vis = menu_ord.Append(wx.ID_ANY, f"{lbl_vis}\tCtrl+Shift+2")
            it_ord_fec = menu_ord.Append(wx.ID_ANY, f"{lbl_fec}\tCtrl+Shift+3")
            menu.AppendSubMenu(menu_ord, "O&rdenar resultados")
            self.Bind(wx.EVT_MENU, lambda e: self.ordenar_resultados('original'), it_ord_orig)
            self.Bind(wx.EVT_MENU, lambda e: self.ordenar_resultados('views'), it_ord_vis)
            self.Bind(wx.EVT_MENU, lambda e: self.ordenar_resultados('date'), it_ord_fec)



        if hasattr(self, 'btn_siguientes') and self.btn_siguientes.IsEnabled():

            menu.AppendSeparator()

            atajo_ctx = "Ctrl+Shift+N" if sys.platform == 'darwin' else "Alt+S"
            item_sig = menu.Append(wx.ID_ANY, f"Cargar &siguientes resultados\t{atajo_ctx}")

            self.Bind(wx.EVT_MENU, self.on_btn_siguientes, item_sig)



        self.PopupMenu(menu)

        menu.Destroy()



    def mostrar_descripcion(self, video=None):

        if video is None:

            video = self._get_selected_video()

        if not video:

            wx.MessageBox("Selecciona primero un elemento de la lista.", "Aviso", wx.OK | wx.ICON_INFORMATION, self)

            return



        dlg = DescriptionDialog(self, video, self.downloader)

        dlg.ShowModal()

        dlg.Destroy()



    def on_copiar_enlace(self, event):

        video = self._get_selected_video()

        if not video:

            wx.MessageBox("Selecciona primero un elemento de la lista.", "Aviso", wx.OK | wx.ICON_INFORMATION, self)

            return



        if wx.TheClipboard.Open():

            wx.TheClipboard.SetData(wx.TextDataObject(video['url']))

            wx.TheClipboard.Close()

            self.set_status("Enlace copiado al portapapeles.", field=0, announce=True)



    def on_abrir_carpeta(self, event=None, target_path=None):

        default_dir = self.get_carpeta_raiz_descarga() if hasattr(self, 'get_carpeta_raiz_descarga') else self.destino_dir
        path = target_path or getattr(self, 'destino_descarga_actual', None) or default_dir

        if not os.path.exists(path):

            path = self.destino_dir

        if not os.path.exists(path):

            try:

                os.makedirs(path, exist_ok=True)

            except Exception as e:

                wx.MessageBox(f"No se pudo crear la carpeta:\n{e}", "Error", wx.OK | wx.ICON_ERROR, self)

                return

        try:

            from media_utils import abrir_archivo_o_carpeta
            abrir_archivo_o_carpeta(path)

        except Exception as e:

            wx.MessageBox(f"No se pudo abrir la carpeta:\n{e}", "Error", wx.OK | wx.ICON_ERROR, self)




    def mostrar_canciones_mismo_artista(self, video=None):
        if video is None:
            video = self._get_selected_video()
        if not video:
            return
        artista = video.get('artist') or video.get('channel', '')
        artista_limpio = re.sub(r'\s*-\s*(Topic|Tema)$', '', str(artista)).strip()
        if not artista_limpio:
            artista_limpio = video.get('title', '')
        if hasattr(self, 'choice_tipo_busqueda'):
            self.choice_tipo_busqueda.SetSelection(3)
            if hasattr(self, 'on_tipo_busqueda_changed'):
                self.on_tipo_busqueda_changed()
        if hasattr(self, 'resultados') and self.resultados:
            self._pending_nav_state = self._capturar_estado_navegacion()
        self.is_searching = False
        self.set_modo_boton_buscar('buscar')
        self.txt_busqueda.SetValue(artista_limpio)
        self.ejecutar_busqueda()

    def mostrar_albumes_mismo_artista(self, video=None):
        if video is None:
            video = self._get_selected_video()
        if not video:
            return
        artista = video.get('artist') or video.get('channel', '')
        artista_limpio = re.sub(r'\s*-\s*(Topic|Tema)$', '', str(artista)).strip()
        if not artista_limpio:
            artista_limpio = video.get('title', '')
        artist_id = video.get('artist_id', '')

        if hasattr(self, 'choice_tipo_busqueda'):
            self.choice_tipo_busqueda.SetSelection(3)
            if hasattr(self, 'on_tipo_busqueda_changed'):
                self.on_tipo_busqueda_changed()
        if hasattr(self, 'resultados') and self.resultados:
            self._pending_nav_state = self._capturar_estado_navegacion()
        self.is_searching = False
        self.set_modo_boton_buscar('buscar')

        if hasattr(self, 'ejecutar_busqueda_artista_albumes'):
            self.ejecutar_busqueda_artista_albumes(artista_limpio, artist_id=artist_id)
            return

        self.txt_busqueda.SetValue(f"{artista_limpio} álbumes".strip())
        self.ejecutar_busqueda()

    def mostrar_canciones_mismo_album(self, video=None):
        if video is None:
            video = self._get_selected_video()
        if not video:
            return
        artista = video.get('artist') or video.get('channel', '')
        artista_limpio = re.sub(r'\s*-\s*(Topic|Tema)$', '', str(artista)).strip()
        album = str(video.get('album', '')).strip()
        album_limpio = re.sub(r'\s*\(\d{4}\)$', '', album).strip()
        album_id = video.get('album_id', '')

        if hasattr(self, 'choice_tipo_busqueda'):
            self.choice_tipo_busqueda.SetSelection(3)
            if hasattr(self, 'on_tipo_busqueda_changed'):
                self.on_tipo_busqueda_changed()
        if hasattr(self, 'resultados') and self.resultados:
            self._pending_nav_state = self._capturar_estado_navegacion()
        self.is_searching = False
        self.set_modo_boton_buscar('buscar')

        if hasattr(self, 'ejecutar_busqueda_album_canciones'):
            self.ejecutar_busqueda_album_canciones(
                album_id or album_limpio,
                album_title=album_limpio if album_limpio != '--' else '',
                artist_name=artista_limpio
            )
            return

        if album_limpio and album_limpio != '--':
            query = f"{artista_limpio} {album_limpio}".strip()
        else:
            query = f"{artista_limpio} album".strip() if artista_limpio else f"{video.get('title', '')} album"
        self.txt_busqueda.SetValue(query)
        self.ejecutar_busqueda()
