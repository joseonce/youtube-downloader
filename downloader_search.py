"""

Módulo de búsqueda, extracción de metadatos y navegación en YouTube.

Proporciona YouTubeSearchMixin para desacoplar las consultas del motor de descarga.

"""



from datetime import datetime, timezone

import difflib

import json

import logging

import os

import re

import ssl

import subprocess

import threading

import time

import unicodedata

import urllib.parse

import urllib.request



logger = logging.getLogger(__name__)


def _get_ssl_context():
    """Retorna un contexto SSL compatible con entornos empaquetados (especialmente macOS .app)."""
    from config_manager import get_ssl_context
    return get_ssl_context()


def _urlopen(req, timeout=10):
    """Abre una petición HTTP(S) usando certificados CA empaquetados si están disponibles."""
    from config_manager import urlopen_with_ssl
    return urlopen_with_ssl(req, timeout=timeout, urlopen_fn=urllib.request.urlopen)


def _parse_views_number(views_val):
    """Convierte un valor o cadena de visitas/reproducciones (ej. '1,2 M', '450K', '12.345') a entero o None."""
    if views_val is None or views_val == '':
        return None
    if isinstance(views_val, (int, float)):
        v = int(views_val)
        return v if v >= 0 else None
    s = str(views_val).strip()
    if not s or s == '--':
        return None
    m = re.search(r'(\d[\d.,\s]*)\s*([kKmMbBgG]|mil|mill(?:ones|ón)?)?', s, re.IGNORECASE)
    if not m:
        return None
    num_raw = m.group(1).replace('\xa0', '').replace(' ', '')
    suf = (m.group(2) or '').lower()
    mult = 1
    if suf in ('k', 'mil'):
        mult = 1_000
    elif suf in ('m', 'mill', 'millon', 'millón', 'millones'):
        mult = 1_000_000
    elif suf in ('b', 'g'):
        mult = 1_000_000_000
    try:
        if mult > 1:
            num_norm = num_raw.replace(',', '.')
            if num_norm.count('.') > 1:
                parts = num_norm.split('.')
                num_norm = ''.join(parts[:-1]) + '.' + parts[-1]
            return int(float(num_norm) * mult)
        digits = re.sub(r'[^\d]', '', num_raw)
        return int(digits) if digits else None
    except Exception:
        return None



from config_manager import (

    get_external_ytdlp_exe,

    get_clean_subprocess_env,

    cargar_configuracion,

    get_ytdlp_extractor_args,

    get_ytdlp_clients_list,

)

from media_utils import (

    formatear_duracion,

    formatear_visitas,

    limpiar_extension_titulo,

    identificar_tipo_url,

)

from streaming import _ensure_ytdlp







class YouTubeSearchMixin:

    """

    Mixin que contiene la lógica de búsqueda, consulta y extracción de metadatos.

    """

    def _extraer_total_desde_info(self, info):
        """Extrae el total de elementos reportado por yt-dlp (playlist_count, etc.) si está disponible."""
        if not isinstance(info, dict):
            return None
        for key in ('playlist_count', 'n_entries', 'video_count'):
            val = info.get(key)
            if val is not None:
                try:
                    num = int(val)
                    if num > 0:
                        return num
                except Exception:
                    pass
        return None

    def _obtener_total_busqueda_youtube(self, query: str, search_type: str = 'video'):
        """Consulta el total aproximado de resultados (estimatedResults) en YouTube Innertube."""
        if not query:
            return None
        try:
            body = {
                "context": {
                    "client": {
                        "clientName": "WEB",
                        "clientVersion": "2.20241201.00.00",
                        "hl": "es",
                        "gl": "ES"
                    }
                },
                "query": query,
            }
            if search_type == 'channel':
                body["params"] = "EgIQAg=="
            elif search_type == 'playlist':
                body["params"] = "EgIQAw=="

            req = urllib.request.Request(
                "https://www.youtube.com/youtubei/v1/search",
                data=json.dumps(body).encode('utf-8'),
                headers={
                    "Content-Type": "application/json",
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
                }
            )
            with _urlopen(req, timeout=4) as resp:
                data = json.loads(resp.read().decode('utf-8', errors='replace'))
            est = data.get('estimatedResults')
            if est is not None:
                num = int(str(est).replace('.', '').replace(',', '').strip())
                if num > 0:
                    return num
        except Exception:
            pass
        return None

    def _obtener_total_videos_canal(self, channel_id: str = '', channel_url: str = ''):
        """Obtiene el número total de vídeos subidos de un canal mediante su playlist de subidas (UU...)."""
        cid = (channel_id or '').strip()
        if not cid.startswith('UC') and channel_url:
            m = re.search(r'/channel/(UC[\w-]+)', str(channel_url))
            if m:
                cid = m.group(1)
        if not cid.startswith('UC') or len(cid) < 10:
            return None
        try:
            body = {
                "context": {
                    "client": {
                        "clientName": "WEB",
                        "clientVersion": "2.20241201.00.00",
                        "hl": "es",
                        "gl": "ES"
                    }
                },
                "browseId": f"VLUU{cid[2:]}",
            }
            req = urllib.request.Request(
                "https://www.youtube.com/youtubei/v1/browse",
                data=json.dumps(body).encode('utf-8'),
                headers={
                    "Content-Type": "application/json",
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
                }
            )
            with _urlopen(req, timeout=4) as resp:
                data = json.loads(resp.read().decode('utf-8', errors='replace'))
            phr = data.get('header', {}).get('playlistHeaderRenderer', {})
            nvt = phr.get('numVideosText') or {}
            txt = nvt.get('simpleText') or ''.join(r.get('text', '') for r in (nvt.get('runs') or []))
            m_num = re.search(r'(\d[\d.,\s]*)', txt or '')
            if m_num:
                digits = re.sub(r'[^\d]', '', m_num.group(1))
                if digits:
                    num = int(digits)
                    if num > 0:
                        return num
        except Exception:
            pass
        return None

    def _procesar_entries(self, entries, max_results=50, is_playlist_list=False, is_channel_list=False, query='', start_index=1, parent_channel_url='', parent_channel_name=''):

        """

        Convierte una lista de entradas de yt-dlp a nuestro formato estándar,

        respetando fielmente la ordenación y criterios naturales por defecto de yt-dlp.

        """

        if not entries:

            return []



        resultados = []

        is_music_search = (isinstance(query, str) and 'music.youtube.com' in query)

        for idx, entry in enumerate(entries[:max_results], start_index):

            if not entry:

                continue

            if not entry.get('title') and not entry.get('id'):

                continue

            item_id = entry.get('id', '')

            raw_title = entry.get('title') or entry.get('track') or 'Pista musical'

            titulo = limpiar_extension_titulo(raw_title)

            canal = entry.get('uploader') or entry.get('channel') or entry.get('artist') or entry.get('creator') or ''

            if (not canal or canal == 'Desconocido') and parent_channel_name:

                canal = parent_channel_name

            if not canal:

                canal = 'YouTube Music' if (is_music_search or 'music.youtube.com' in str(entry.get('url', ''))) else 'Desconocido'

            

            entry_url = str(entry.get('url', ''))

            entry_id = str(entry.get('id', ''))

            web_url = str(entry.get('webpage_url') or entry.get('original_url') or entry_url)

            entry_type = entry.get('_type', '')



            es_video = (entry_type == 'video') or ('watch?v=' in web_url) or ('/shorts/' in web_url) or ('watch?v=' in entry_url)



            es_canal = (not es_video) and (is_channel_list or (

                entry_type == 'channel' or

                ('/channel/' in entry_url and 'watch' not in entry_url) or

                ('/@' in entry_url and 'watch' not in entry_url) or

                ('/c/' in entry_url and 'watch' not in entry_url) or

                ('/user/' in entry_url and 'watch' not in entry_url)

            ))

            

            es_playlist = (not es_video) and (not es_canal) and (

                is_playlist_list or

                entry_type == 'playlist' or

                entry.get('playlist_count') is not None or

                'playlist?list=' in entry_url or

                '/playlist' in entry_url or

                (entry_id.startswith('PL') and 'watch' not in entry_url)

            )



            if es_canal:

                raw_t = entry.get('title') or entry.get('channel') or entry.get('uploader') or 'Canal'

                titulo = re.sub(r'\s*-\s*(?:Videos|Uploads|Vídeos|Pistas|Playlists|Listas|Live|En directo)$', '', str(raw_t), flags=re.IGNORECASE).strip() or str(raw_t)

                canal = entry.get('channel') or entry.get('uploader') or entry.get('uploader_id') or 'Canal'

                subs = entry.get('channel_follower_count') or entry.get('subscriber_count')

                if subs is not None:

                    try:

                        subs_num = int(subs)

                        if subs_num >= 1_000_000:

                            subs_str = f"{subs_num / 1_000_000:.1f}M suscriptores".replace('.0M', 'M')

                        elif subs_num >= 1_000:

                            subs_str = f"{subs_num / 1_000:.1f}K suscriptores".replace('.0K', 'K')

                        else:

                            subs_str = f"{subs_num} suscriptores"

                    except Exception:

                        subs_str = f"{subs} suscriptores"

                else:

                    subs_str = "--"



                # Comprobar si yt-dlp proporciona el número de vídeos del canal

                vid_count = (

                    entry.get('video_count') or 

                    entry.get('item_count')

                )

                if vid_count:

                    try:

                        vid_count_num = int(vid_count)

                        vids_label = f"{vid_count_num} vídeos"

                    except Exception:

                        vids_label = f"{vid_count} vídeos"

                    duracion_str = vids_label

                    if subs_str != "--":

                        views_str = f"{subs_str} • {vids_label}"

                    else:

                        views_str = vids_label

                else:

                    duracion_str = "Canal"

                    views_str = subs_str



                duracion_sec = 0

                url = entry.get('channel_url') or entry.get('uploader_url') or (f"https://www.youtube.com/channel/{item_id}" if item_id and not item_id.startswith('http') else entry_url)

                tipo_item = 'channel'

                vc = subs

                channel_url = url

            elif es_playlist:

                item_count = entry.get('playlist_count') or entry.get('item_count')

                duracion_str = f"{item_count} vídeos" if item_count else "Lista de reproducción"

                views_str = f"{item_count} vídeos" if item_count else "--"

                duracion_sec = 0

                url = entry.get('webpage_url') or (f"https://www.youtube.com/playlist?list={item_id}" if item_id and not item_id.startswith('http') else entry_url)

                tipo_item = 'playlist'

                vc = None

                channel_url = (

                    entry.get('uploader_url') or

                    entry.get('channel_url') or

                    (f"https://www.youtube.com/channel/{entry.get('channel_id')}" if entry.get('channel_id') else '') or

                    (f"https://www.youtube.com/{entry.get('uploader_id')}" if entry.get('uploader_id') and str(entry.get('uploader_id')).startswith('@') else '') or

                    parent_channel_url or ''

                )

            else:

                duracion_sec = entry.get('duration')

                duracion_str = formatear_duracion(duracion_sec)

                url = entry.get('webpage_url') or entry.get('original_url') or (f"https://www.youtube.com/watch?v={item_id}" if item_id and not item_id.startswith('http') else entry_url)

                tipo_item = 'video'

                vc = entry.get('view_count')

                if vc is None:

                    vc = entry.get('views')

                views_str = formatear_visitas(vc)

                channel_url = (

                    entry.get('uploader_url') or

                    entry.get('channel_url') or

                    (f"https://www.youtube.com/channel/{entry.get('channel_id')}" if entry.get('channel_id') else '') or

                    (f"https://www.youtube.com/{entry.get('uploader_id')}" if entry.get('uploader_id') and str(entry.get('uploader_id')).startswith('@') else '') or

                    parent_channel_url or ''

                )



            is_music_item = (
                is_music_search or
                'music.youtube.com' in url or
                (canal and (canal.strip().endswith(' - Topic') or canal.strip().endswith(' - Tema'))) or
                bool(entry.get('track')) or
                bool(entry.get('album'))
            )

            art_val = entry.get('artist') or entry.get('creator') or entry.get('uploader') or canal
            if art_val:
                art_val = re.sub(r'\s*-\s*(Topic|Tema)$', '', str(art_val)).strip()

            ts_val = entry.get('timestamp') or entry.get('release_timestamp')
            try:
                ts_val = int(ts_val) if ts_val is not None else None
            except Exception:
                ts_val = None
            upload_date_val = str(entry.get('upload_date') or entry.get('release_date') or '').strip()
            if not upload_date_val and ts_val:
                try:
                    upload_date_val = datetime.fromtimestamp(ts_val, timezone.utc).strftime('%Y%m%d')
                except Exception:
                    upload_date_val = ''
            if not ts_val and upload_date_val and len(upload_date_val) >= 8 and upload_date_val[:8].isdigit():
                try:
                    ts_val = int(datetime(int(upload_date_val[:4]), int(upload_date_val[4:6]), int(upload_date_val[6:8]), tzinfo=timezone.utc).timestamp())
                except Exception:
                    ts_val = None

            year_val = entry.get('release_year') or entry.get('year') or (upload_date_val[:4] if len(upload_date_val) >= 4 else '')

            resultados.append({
                'index': idx,
                'orig_index': idx,
                'id': item_id or str(idx),
                'title': titulo,
                'channel': canal,
                'channel_url': channel_url,
                'duration_seconds': duracion_sec,
                'duration': duracion_str,
                'views': views_str,
                'view_count': vc,
                'timestamp': ts_val,
                'upload_date': upload_date_val,
                'url': url,
                'description': entry.get('description') or '',
                'is_playlist': (tipo_item == 'playlist'),
                'is_channel': (tipo_item == 'channel'),
                'is_music': is_music_item,
                'tipo_item': ('music' if is_music_item else tipo_item),
                'artist': art_val or '',
                'album': entry.get('album') or '',
                'year': str(year_val) if year_val else '',
                'track': entry.get('track') or '',
                'selected': False,
            })

        return resultados



    def extraer_info_contenedor(self, target_url: str, tipo_contenedor: str) -> list:

        """

        Extrae la información y metadatos de un contenedor (canal o lista de reproducción)

        como un único elemento de resultado, sin extraer su contenido interno de vídeos.

        tipo_contenedor puede ser 'channel' o 'playlist'.

        """

        self._cancel_requested = False

        target_url = target_url.strip()

        if not target_url:

            return []



        if target_url.startswith('@'):

            target_url = f"https://www.youtube.com/{target_url}"



        is_channel = (tipo_contenedor == 'channel')

        is_playlist = (tipo_contenedor == 'playlist')



        clean_url = target_url

        if is_channel:

            clean_url = re.sub(r'/(?:videos|playlists|featured|shorts|community|podcasts)$', '', target_url.rstrip('/'))

        elif is_playlist and 'list=' in clean_url:

            m = re.search(r'[?&]list=([a-zA-Z0-9_-]+)', clean_url)

            if m:

                clean_url = f"https://www.youtube.com/playlist?list={m.group(1)}"



        custom_exe = get_external_ytdlp_exe()

        last_error = ""



        if custom_exe:

                try:

                    ext_arg = get_ytdlp_extractor_args()

                    ext_args_cmd = ["--extractor-args", ext_arg] if ext_arg else []

                    cmd = [

                        custom_exe,

                        clean_url,

                        "--dump-single-json",

                        "--flat-playlist",

                        "--no-download",

                        "--no-warnings",

                        "--ignore-no-formats-error",

                        "--playlist-items", "0"

                    ] + ext_args_cmd

                    res = subprocess.run(

                        cmd,

                        capture_output=True,

                        text=True,

                        encoding='utf-8',

                        errors='replace',

                        timeout=35,

                        env=get_clean_subprocess_env(),

                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0

                    )



                    if res.returncode == 0 and res.stdout.strip():

                        info = json.loads(res.stdout)

                        self.last_container_title = info.get('title') or ''

                        if is_channel and not info.get('channel_url') and not info.get('uploader_url'):

                            info['channel_url'] = clean_url

                        if is_playlist and not info.get('webpage_url'):

                            info['webpage_url'] = clean_url

                        entries = [info]

                        return self._procesar_entries(entries, max_results=1, is_channel_list=is_channel, is_playlist_list=is_playlist, query=target_url)

                    if res.stderr and res.stderr.strip():

                        last_error = res.stderr.strip()

                except Exception as e:

                    last_error = str(e)



        ydl_opts = {

            'quiet': True,

            'no_warnings': True,

            'extract_flat': 'in_playlist',

            'skip_download': True,

            'ignore_no_formats_error': True,

            'playlist_items': '0',

        }

        if get_ytdlp_clients_list():

            ydl_opts['extractor_args'] = {'youtube': {'player_client': get_ytdlp_clients_list()}}



        yt_dlp = _ensure_ytdlp()

        if yt_dlp:

            try:

                with yt_dlp.YoutubeDL(ydl_opts) as ydl:

                    info = ydl.extract_info(clean_url, download=False)

                    self.last_container_title = info.get('title') or ''

                    if is_channel and not info.get('channel_url') and not info.get('uploader_url'):

                        info['channel_url'] = clean_url

                    if is_playlist and not info.get('webpage_url'):

                        info['webpage_url'] = clean_url

                    entries = [info]

                    return self._procesar_entries(entries, max_results=1, is_channel_list=is_channel, is_playlist_list=is_playlist, query=target_url)

            except Exception as e:

                last_error = str(e)



        if not custom_exe and not yt_dlp:

            raise RuntimeError("No se encuentra la librería necesaria (yt-dlp) para la ejecución del programa.")



        if last_error:

            raise RuntimeError(last_error)

        return []



    def buscar(self, query: str, max_results: int = 25, engine: str = 'ytsearch', search_type: str = 'video', start_index: int = 1, sort_by: str = None, exclude_ids=None, exclude_urls=None):

        """

        Realiza una búsqueda de vídeos, canales o listas de reproducción en la plataforma seleccionada o analiza una URL directa.

        Soporta motores de búsqueda (ytsearch, scsearch, bcsearch, bilisearch, gvsearch) o URLs directas.

        search_type puede ser 'video', 'channel' o 'playlist'.

        start_index permite paginar los resultados a partir de una posición inicial (1-indexed).

        """

        self._cancel_requested = False

        if start_index <= 1:
            self.last_total_results = None
            self.last_has_more_results = None

        query = query.strip()

        if not query:

            return []



        tipo_url = identificar_tipo_url(query)

        if tipo_url == 'canal':

            res_c = self.extraer_info_contenedor(query, tipo_contenedor='channel')
            self.last_total_results = len(res_c)
            self.last_has_more_results = False
            return res_c

        elif tipo_url == 'playlist':

            res_p = self.extraer_info_contenedor(query, tipo_contenedor='playlist')
            self.last_total_results = len(res_p)
            self.last_has_more_results = False
            return res_p



        if search_type == 'music' and not (query.startswith('http://') or query.startswith('https://')):
            res_music = self._buscar_youtube_music_innertube(query, max_results=max_results, start_index=start_index)
            if res_music:
                return res_music

        is_channel_search = False

        is_playlist_search = False



        end_index = max(start_index, start_index + max_results - 1)
        is_direct_url = query.startswith('http://') or query.startswith('https://')
        excl_ids = set(exclude_ids) if exclude_ids else set()
        excl_urls = set(exclude_urls) if exclude_urls else set()
        # Al paginar búsquedas en YouTube, pedir margen adicional para compensar duplicados por cambio de ranking
        fetch_extra = min(15, max_results) if (start_index > 1 and (excl_ids or excl_urls) and not is_direct_url and engine == 'ytsearch') else 0
        fetch_end = end_index + fetch_extra
        fetch_limit = max_results + fetch_extra
        self.last_fetched_raw_count = None

        def _finalizar_busqueda(resultados_proc, info_dict=None):
            if excl_ids or excl_urls:
                filtrados = []
                consumidos = 0
                for item in resultados_proc:
                    consumidos += 1
                    iid = item.get('id')
                    iurl = item.get('url')
                    if (iid and iid in excl_ids) or (iurl and iurl in excl_urls):
                        continue
                    filtrados.append(item)
                    if len(filtrados) >= max_results:
                        break
                self.last_fetched_raw_count = consumidos
                resultados_proc = filtrados
            else:
                self.last_fetched_raw_count = len(resultados_proc)

            if start_index <= 1:
                if is_direct_url:
                    self.last_total_results = len(resultados_proc)
                    self.last_has_more_results = False
                else:
                    info_total = self._extraer_total_desde_info(info_dict)
                    if info_total is not None:
                        self.last_total_results = max(info_total, len(resultados_proc))
                    elif len(resultados_proc) < max_results:
                        self.last_total_results = len(resultados_proc)
                        self.last_has_more_results = False
                    else:
                        # En búsquedas abiertas YouTube solo devuelve estimaciones infladas (estimatedResults);
                        # no mostrar cifra irreal y mantener el total exacto únicamente en canales y listas.
                        self.last_total_results = None
                        self.last_has_more_results = True
            return resultados_proc

        # Determinar el término de consulta final

        if query.startswith('http://') or query.startswith('https://'):

            search_query = query

        else:

            if engine == 'ytsearch':

                if search_type == 'channel':

                    search_query = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(query)}&sp=EgIQAg%253D%253D"

                    is_channel_search = True

                elif search_type == 'playlist':

                    search_query = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(query)}&sp=EgIQAw%253D%253D"

                    is_playlist_search = True

                elif search_type == 'music':

                    search_query = f"https://music.youtube.com/search?q={urllib.parse.quote_plus(query)}#songs"

                elif sort_by == 'views':

                    # Ordenación global en YouTube por número de visualizaciones (vídeos)
                    search_query = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(query)}&sp=CAMSAhAB"

                else:

                    # Búsqueda estándar de vídeos por defecto en yt-dlp

                    search_query = f"ytsearch{fetch_end}:{query}"

            else:

                search_prefix = engine if engine.endswith('search') else f"{engine}search"

                search_query = f"{search_prefix}{fetch_end}:{query}"



        # Si existe un yt-dlp.exe externo actualizado, se usa dinámicamente

        custom_exe = get_external_ytdlp_exe()

        last_error = ""

        if custom_exe:

                try:

                    ext_arg = get_ytdlp_extractor_args()

                    ext_args_cmd = ["--extractor-args", "youtubetab:approximate_date"]
                    if ext_arg:
                        ext_args_cmd += ["--extractor-args", ext_arg]

                    cmd = [

                        custom_exe,

                        search_query,

                        "--dump-single-json",

                        "--flat-playlist",

                        "--no-download",

                        "--no-warnings",

                        "--ignore-no-formats-error",

                        "--playlist-items", f"{start_index}-{fetch_end}"

                    ] + ext_args_cmd

                    res = subprocess.run(

                        cmd,

                        capture_output=True,

                        text=True,

                        encoding='utf-8',

                        errors='replace',

                        timeout=90 if fetch_limit > 100 else 35,

                        env=get_clean_subprocess_env(),

                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0

                    )



                    if res.returncode == 0 and res.stdout.strip():

                        info = json.loads(res.stdout)

                        entries = info.get('entries')

                        if entries is None:

                            entries = [info] if info.get('title') else []

                        parent_ch = info.get('uploader_url') or info.get('channel_url') or ''

                        resultados_proc = self._procesar_entries(

                            entries,

                            max_results=fetch_limit,

                            is_playlist_list=is_playlist_search,

                            is_channel_list=is_channel_search,

                            query=query,

                            start_index=start_index,

                            parent_channel_url=parent_ch

                        )

                        return _finalizar_busqueda(resultados_proc, info)

                    if res.stderr and res.stderr.strip():

                        last_error = res.stderr.strip()

                except Exception as e:

                    last_error = str(e)



        # Uso de la librería en proceso (si estuviera disponible en modo desarrollo)

        ydl_opts = {

            'quiet': True,

            'no_warnings': True,

            'extract_flat': 'in_playlist',

            'skip_download': True,

            'ignore_no_formats_error': True,

            'playlist_items': f'{start_index}-{fetch_end}',

            'extractor_args': {
                'youtube': {'player_client': ['android', 'ios', 'web']},
                'youtubetab': {'approximate_date': ['']},
            }

        }



        yt_dlp = _ensure_ytdlp()

        if yt_dlp:

            try:

                with yt_dlp.YoutubeDL(ydl_opts) as ydl:

                    info = ydl.extract_info(search_query, download=False)

                entries = info.get('entries')

                if entries is None:

                    entries = [info] if info.get('title') else []



                parent_ch = info.get('uploader_url') or info.get('channel_url') or ''

                resultados_proc = self._procesar_entries(

                    entries,

                    max_results=fetch_limit,

                    is_playlist_list=is_playlist_search,

                    is_channel_list=is_channel_search,

                    query=query,

                    start_index=start_index,

                    parent_channel_url=parent_ch

                )

                return _finalizar_busqueda(resultados_proc, info)

            except Exception as e:

                last_error = str(e)



        if not custom_exe and not yt_dlp:

            raise RuntimeError("No se encuentra la librería necesaria (yt-dlp) para la ejecución del programa.")



        if last_error:

            raise RuntimeError(last_error)

        return []



    def _extraer_channel_id(self, url_or_text: str) -> str:

        """Extrae o resuelve el ID canónico de canal (UC...) a partir de una URL o texto."""

        if not url_or_text:

            return ""

        s = url_or_text.strip()

        m = re.search(r'channel/(UC[a-zA-Z0-9_-]{22})', s)

        if m:

            return m.group(1)

        if s.startswith('UC') and len(s) == 24:

            return s

        if s.startswith('@'):

            s = f"https://www.youtube.com/{s}"

        elif not s.startswith(('http://', 'https://')):

            s = f"https://www.youtube.com/{s}"



        try:

            req = urllib.request.Request(s, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})

            with _urlopen(req, timeout=6) as resp:

                html = resp.read().decode('utf-8', errors='ignore')

                m2 = re.search(r'["\']channelId["\']\s*:\s*["\'](UC[a-zA-Z0-9_-]{22})["\']', html)

                if m2:

                    return m2.group(1)

                m3 = re.search(r'channel_id=(UC[a-zA-Z0-9_-]{22})', html)

                if m3:

                    return m3.group(1)

                m4 = re.search(r'<meta\s+itemprop=["\']channelId["\']\s+content=["\'](UC[a-zA-Z0-9_-]{22})["\']', html)

                if m4:

                    return m4.group(1)

        except Exception:

            pass

        return ""



    def _buscar_youtube_music_innertube(self, query: str, max_results: int = 25, start_index: int = 1):
        """
        Búsqueda especializada en YouTube Music usando la API Innertube WEB_REMIX.
        Obtiene de forma directa y nativa: título, artista, álbum, duración y visitas.
        Soporta continuaciones para entregar exactamente max_results y paginación continua.
        """
        try:
            needed = start_index + max_results - 1
            context = {
                "client": {
                    "clientName": "WEB_REMIX",
                    "clientVersion": "1.20231201.00.00",
                    "hl": "es",
                    "gl": "ES"
                }
            }

            def _extract_vid(raw_it):
                r_it = raw_it.get('musicResponsiveListItemRenderer', {})
                return (
                    r_it.get('playlistItemData', {}).get('videoId') or
                    r_it.get('overlay', {}).get('musicItemThumbnailOverlayRenderer', {}).get('content', {}).get('musicPlayButtonRenderer', {}).get('playNavigationEndpoint', {}).get('watchEndpoint', {}).get('videoId')
                )

            cache = getattr(self, '_music_search_cache', {}) or {}
            if cache.get('query') == query and start_index > 1:
                items_raw = cache.get('items_raw', [])
                continuation_token = cache.get('continuation_token')
                seen_ids = {_extract_vid(it) for it in items_raw if _extract_vid(it)}
            else:
                api_url = "https://music.youtube.com/youtubei/v1/search"
                body = {
                    "context": context,
                    "query": query,
                    "params": "EgWKAQIIAWoQEAMQBBAJEAoQBRAREBAQFQ%3D%3D"
                }
                req = urllib.request.Request(
                    api_url,
                    data=json.dumps(body).encode('utf-8'),
                    headers={
                        "Content-Type": "application/json",
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
                    }
                )
                with _urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read().decode('utf-8'))

                sections = data.get('contents', {}).get('tabbedSearchResultsRenderer', {}).get('tabs', [{}])[0].get('tabRenderer', {}).get('content', {}).get('sectionListRenderer', {}).get('contents', [])
                items_raw = []
                seen_ids = set()
                continuation_token = None
                for s in sections:
                    shelf = s.get('musicShelfRenderer', {})
                    if shelf:
                        for it in shelf.get('contents', []):
                            vid = _extract_vid(it)
                            if vid and vid not in seen_ids:
                                seen_ids.add(vid)
                                items_raw.append(it)
                            elif not vid:
                                items_raw.append(it)
                        conts = shelf.get('continuations', [])
                        if conts:
                            continuation_token = conts[0].get('nextContinuationData', {}).get('continuation')

            while len(items_raw) < needed and continuation_token:
                try:
                    req_c = urllib.request.Request(
                        f"https://music.youtube.com/youtubei/v1/search?continuation={continuation_token}",
                        data=json.dumps({"context": context}).encode('utf-8'),
                        headers={
                            "Content-Type": "application/json",
                            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
                        }
                    )
                    with _urlopen(req_c, timeout=10) as resp_c:
                        data_c = json.loads(resp_c.read().decode('utf-8'))
                    c_shelf = data_c.get('continuationContents', {}).get('musicShelfContinuation', {})
                    new_items = c_shelf.get('contents', [])
                    if not new_items:
                        break
                    for it in new_items:
                        vid = _extract_vid(it)
                        if vid and vid not in seen_ids:
                            seen_ids.add(vid)
                            items_raw.append(it)
                        elif not vid:
                            items_raw.append(it)
                    conts = c_shelf.get('continuations', [])
                    continuation_token = conts[0].get('nextContinuationData', {}).get('continuation') if conts else None
                except Exception as e_c:
                    logger.warning(f"Error al obtener continuación de YouTube Music: {e_c}")
                    break

            self._music_search_cache = {
                'query': query,
                'items_raw': items_raw,
                'continuation_token': continuation_token
            }
            self.last_has_more_results = bool(continuation_token) or (len(items_raw) > needed)
            if not continuation_token:
                self.last_total_results = len(items_raw)

            if not items_raw:
                return []

            resultados = []
            sliced = items_raw[start_index - 1 : needed]

            for idx, raw_item in enumerate(sliced, start=start_index):
                item = raw_item.get('musicResponsiveListItemRenderer', {})
                if not item:
                    continue

                video_id = (
                    item.get('playlistItemData', {}).get('videoId') or
                    item.get('overlay', {}).get('musicItemThumbnailOverlayRenderer', {}).get('content', {}).get('musicPlayButtonRenderer', {}).get('playNavigationEndpoint', {}).get('watchEndpoint', {}).get('videoId')
                )
                if not video_id:
                    continue

                flex_cols = item.get('flexColumns', [])
                titulo = ""
                if len(flex_cols) > 0:
                    runs0 = flex_cols[0].get('musicResponsiveListItemFlexColumnRenderer', {}).get('text', {}).get('runs', [])
                    if runs0:
                        titulo = runs0[0].get('text', '')

                artista = ""
                album = ""
                album_id = ""
                artist_id = ""
                duracion_str = "--:--"
                views_str = "--"

                if len(flex_cols) > 1:
                    runs1 = flex_cols[1].get('musicResponsiveListItemFlexColumnRenderer', {}).get('text', {}).get('runs', [])
                    for r_item in runs1:
                        b_endpoint = r_item.get('navigationEndpoint', {}).get('browseEndpoint', {})
                        page_type = (b_endpoint.get('browseEndpointContextSupportedConfigs', {})
                                     .get('browseEndpointContextMusicConfig', {})
                                     .get('pageType'))
                        bid = b_endpoint.get('browseId', '')
                        if page_type == 'MUSIC_PAGE_TYPE_ALBUM' or bid.startswith('MPREb_') or bid.startswith('OLAK5uy_'):
                            album_id = bid
                        elif page_type == 'MUSIC_PAGE_TYPE_ARTIST' or bid.startswith('UC'):
                            artist_id = bid

                    partes = [r.get('text', '').strip() for r in runs1 if r.get('text', '').strip() and r.get('text', '').strip() != '•']
                    if len(partes) >= 1:
                        artista = partes[0]
                    if len(partes) >= 2:
                        if re.match(r'^\d+:\d+', partes[-1]):
                            duracion_str = partes[-1]
                            if len(partes) >= 3:
                                album = partes[1]
                        else:
                            album = partes[1]
                    if len(partes) >= 3 and not album:
                        album = partes[1]

                year_str = ""
                for p in partes:
                    if re.match(r'^(19\d\d|20\d\d)$', p):
                        year_str = p
                        break

                if len(flex_cols) > 2:
                    runs2 = flex_cols[2].get('musicResponsiveListItemFlexColumnRenderer', {}).get('text', {}).get('runs', [])
                    if runs2:
                        views_str = runs2[0].get('text', '--')

                dur_secs = 0
                if ':' in duracion_str:
                    try:
                        p_dur = [int(x) for x in duracion_str.split(':')]
                        if len(p_dur) == 2:
                            dur_secs = p_dur[0] * 60 + p_dur[1]
                        elif len(p_dur) == 3:
                            dur_secs = p_dur[0] * 3600 + p_dur[1] * 60 + p_dur[2]
                    except Exception:
                        pass

                vc_ym = _parse_views_number(views_str)
                ts_ym = None
                if year_str and year_str.isdigit():
                    try:
                        ts_ym = int(datetime(int(year_str), 1, 1, tzinfo=timezone.utc).timestamp())
                    except Exception:
                        ts_ym = None

                resultados.append({
                    'index': idx,
                    'orig_index': idx,
                    'id': video_id,
                    'title': titulo,
                    'channel': artista or 'YouTube Music',
                    'channel_url': f"https://music.youtube.com/watch?v={video_id}",
                    'duration_seconds': dur_secs,
                    'duration': duracion_str,
                    'views': views_str,
                    'view_count': vc_ym if vc_ym is not None else 0,
                    'timestamp': ts_ym,
                    'upload_date': f"{year_str}0101" if (year_str and year_str.isdigit()) else '',
                    'url': f"https://music.youtube.com/watch?v={video_id}",
                    'description': f"Artista: {artista}\nÁlbum: {album}",
                    'is_playlist': False,
                    'is_channel': False,
                    'is_music': True,
                    'tipo_item': 'music',
                    'artist': artista,
                    'album': album,
                    'album_id': album_id,
                    'artist_id': artist_id,
                    'year': year_str,
                    'track': titulo,
                    'selected': False,
                })

            return resultados
        except Exception:
            return []

    def buscar_album_canciones(self, album_id_or_name: str, album_title: str = "", artist_name: str = "", max_results: int = 50) -> list:
        """
        Obtiene la lista completa de canciones de un álbum en YouTube Music usando Innertube.
        Soporta browseId (MPREb_..., OLAK5uy_...), URLs de álbum/playlist, o búsqueda por nombre de álbum y artista.
        """
        browse_id = ""
        target = (album_id_or_name or "").strip()

        # 1. Si target ya es browseId o contiene OLAK / MPREb
        if target.startswith("MPREb_") or target.startswith("OLAK5uy_"):
            browse_id = target
        elif "list=" in target:
            m = re.search(r'list=([a-zA-Z0-9_-]+)', target)
            if m:
                browse_id = m.group(1)
        elif "music.youtube.com/browse/" in target:
            browse_id = target.split("music.youtube.com/browse/")[-1].split("?")[0]

        # 2. Si no tenemos browse_id, buscar el álbum por texto (artista + álbum)
        if not browse_id:
            query_lookup = f"{artist_name} {album_title or target}".strip()
            if query_lookup:
                try:
                    api_url = "https://music.youtube.com/youtubei/v1/search"
                    body = {
                        "context": {
                            "client": {
                                "clientName": "WEB_REMIX",
                                "clientVersion": "1.20231201.00.00",
                                "hl": "es",
                                "gl": "ES"
                            }
                        },
                        "query": query_lookup,
                        "params": "EgWKAQIBAWoQEAMQBBAJEAoQBRAREBAQFQ%3D%3D"
                    }
                    req = urllib.request.Request(
                        api_url,
                        data=json.dumps(body).encode('utf-8'),
                        headers={
                            "Content-Type": "application/json",
                            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
                        }
                    )
                    with _urlopen(req, timeout=10) as resp:
                        data = json.loads(resp.read().decode('utf-8'))

                    contents = data.get('contents', {}).get('tabbedSearchResultsRenderer', {}).get('tabs', [{}])[0].get('tabRenderer', {}).get('content', {}).get('sectionListRenderer', {}).get('contents', [])
                    for sec in contents:
                        for item in sec.get('itemSectionRenderer', {}).get('contents', []):
                            nav = item.get('musicResponsiveListItemRenderer', {}).get('navigationEndpoint', {})
                            bid = nav.get('browseEndpoint', {}).get('browseId')
                            ptype = (nav.get('browseEndpoint', {})
                                     .get('browseEndpointContextSupportedConfigs', {})
                                     .get('browseEndpointContextMusicConfig', {})
                                     .get('pageType'))
                            if bid and (bid.startswith('MPREb_') or bid.startswith('OLAK5uy_') or ptype == 'MUSIC_PAGE_TYPE_ALBUM'):
                                browse_id = bid
                                break
                        if browse_id:
                            break
                        for item in sec.get('musicShelfRenderer', {}).get('contents', []):
                            nav = item.get('musicResponsiveListItemRenderer', {}).get('navigationEndpoint', {})
                            bid = nav.get('browseEndpoint', {}).get('browseId')
                            if bid and (bid.startswith('MPREb_') or bid.startswith('OLAK5uy_')):
                                browse_id = bid
                                break
                        if browse_id:
                            break
                except Exception as e:
                    logger.warning(f"Error en búsqueda previa de browseId de álbum: {e}")

        # Si aún no tenemos browse_id, fallback a búsqueda de canciones estándar con query
        if not browse_id:
            query_fallback = f"{artist_name} {album_title or target}".strip()
            return self._buscar_youtube_music_innertube(query_fallback, max_results=max_results, start_index=1)

        # 3. Navegar el álbum usando /youtubei/v1/browse
        try:
            api_url = "https://music.youtube.com/youtubei/v1/browse"
            body = {
                "context": {
                    "client": {
                        "clientName": "WEB_REMIX",
                        "clientVersion": "1.20231201.00.00",
                        "hl": "es",
                        "gl": "ES"
                    }
                },
                "browseId": browse_id
            }
            req = urllib.request.Request(
                api_url,
                data=json.dumps(body).encode('utf-8'),
                headers={
                    "Content-Type": "application/json",
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
                }
            )
            with _urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode('utf-8'))

            nombre_album = album_title or ""
            artista_album = artist_name or ""
            artist_id_album = ""
            year_album = ""

            two_col = data.get('contents', {}).get('twoColumnBrowseResultsRenderer', {})
            tabs = two_col.get('tabs', [])
            if not tabs:
                tabs = data.get('contents', {}).get('singleColumnBrowseResultsRenderer', {}).get('tabs', [])
            if tabs:
                s_contents = tabs[0].get('tabRenderer', {}).get('content', {}).get('sectionListRenderer', {}).get('contents', [])
                for sc in s_contents:
                    hdr = sc.get('musicResponsiveHeaderRenderer')
                    if hdr:
                        if not nombre_album:
                            nombre_album = hdr.get('title', {}).get('runs', [{}])[0].get('text', '')
                        st_runs = hdr.get('straplineTextOne', {}).get('runs', [])
                        if st_runs:
                            if not artista_album:
                                artista_album = st_runs[0].get('text', '')
                            for sr_art in st_runs:
                                b_ep = sr_art.get('navigationEndpoint', {}).get('browseEndpoint', {})
                                bid_art = b_ep.get('browseId', '')
                                ptype_art = (b_ep.get('browseEndpointContextSupportedConfigs', {})
                                             .get('browseEndpointContextMusicConfig', {})
                                             .get('pageType'))
                                if bid_art and (ptype_art == 'MUSIC_PAGE_TYPE_ARTIST' or bid_art.startswith('UC')):
                                    artist_id_album = bid_art
                                    break
                        sub_runs = hdr.get('subtitle', {}).get('runs', [])
                        for sr in sub_runs:
                            stxt = sr.get('text', '').strip()
                            if re.match(r'^(19\d\d|20\d\d)$', stxt):
                                year_album = stxt
                                break
                        break

            mf = data.get('microformat', {}).get('microformatDataRenderer', {})
            if not nombre_album:
                nombre_album = mf.get('title', '')
            if not artista_album:
                desc = mf.get('description', '')
                if '•' in desc:
                    artista_album = desc.split('•')[-1].strip()

            self.last_container_title = nombre_album

            sections = two_col.get('secondaryContents', {}).get('sectionListRenderer', {}).get('contents', [])
            items_raw = []
            for s in sections:
                shelf = s.get('musicShelfRenderer')
                if shelf:
                    items_raw.extend(shelf.get('contents', []))

            if not items_raw and tabs:
                for s in tabs[0].get('tabRenderer', {}).get('content', {}).get('sectionListRenderer', {}).get('contents', []):
                    shelf = s.get('musicShelfRenderer')
                    if shelf:
                        items_raw.extend(shelf.get('contents', []))

            resultados = []
            for idx, raw_item in enumerate(items_raw[:max_results], start=1):
                item = raw_item.get('musicResponsiveListItemRenderer')
                if not item:
                    continue

                video_id = (
                    item.get('playlistItemData', {}).get('videoId') or
                    item.get('overlay', {}).get('musicItemThumbnailOverlayRenderer', {}).get('content', {}).get('musicPlayButtonRenderer', {}).get('playNavigationEndpoint', {}).get('watchEndpoint', {}).get('videoId')
                )
                if not video_id:
                    continue

                flex_cols = item.get('flexColumns', [])
                titulo = ""
                if len(flex_cols) > 0:
                    runs0 = flex_cols[0].get('musicResponsiveListItemFlexColumnRenderer', {}).get('text', {}).get('runs', [])
                    if runs0:
                        titulo = runs0[0].get('text', '')

                artista_track = artista_album
                if len(flex_cols) > 1:
                    runs1 = flex_cols[1].get('musicResponsiveListItemFlexColumnRenderer', {}).get('text', {}).get('runs', [])
                    p_track = [r.get('text', '').strip() for r in runs1 if r.get('text', '').strip() and r.get('text', '').strip() != '•']
                    if p_track and p_track[0]:
                        artista_track = p_track[0]

                duracion_str = "--:--"
                fixed = item.get('fixedColumns', [])
                if fixed:
                    runs_f = fixed[0].get('musicResponsiveListItemFixedColumnRenderer', {}).get('text', {}).get('runs', [])
                    if runs_f:
                        duracion_str = runs_f[0].get('text', '--:--')

                dur_secs = 0
                if ':' in duracion_str:
                    try:
                        p_dur = [int(x) for x in duracion_str.split(':')]
                        if len(p_dur) == 2:
                            dur_secs = p_dur[0] * 60 + p_dur[1]
                        elif len(p_dur) == 3:
                            dur_secs = p_dur[0] * 3600 + p_dur[1] * 60 + p_dur[2]
                    except Exception:
                        pass

                views_str = "--"
                if len(flex_cols) > 2:
                    runs2 = flex_cols[2].get('musicResponsiveListItemFlexColumnRenderer', {}).get('text', {}).get('runs', [])
                    if runs2:
                        views_str = runs2[0].get('text', '--')

                track_num = item.get('index', {}).get('runs', [{}])[0].get('text', str(idx))

                vc_alb = _parse_views_number(views_str)
                ts_alb = None
                if year_album and str(year_album).isdigit():
                    try:
                        ts_alb = int(datetime(int(year_album), 1, 1, tzinfo=timezone.utc).timestamp())
                    except Exception:
                        ts_alb = None

                resultados.append({
                    'index': idx,
                    'orig_index': idx,
                    'track_number': track_num,
                    'id': video_id,
                    'title': titulo,
                    'channel': artista_track or artista_album or 'YouTube Music',
                    'channel_url': f"https://music.youtube.com/watch?v={video_id}",
                    'duration_seconds': dur_secs,
                    'duration': duracion_str,
                    'views': views_str,
                    'view_count': vc_alb if vc_alb is not None else 0,
                    'timestamp': ts_alb,
                    'upload_date': f"{year_album}0101" if (year_album and str(year_album).isdigit()) else '',
                    'url': f"https://music.youtube.com/watch?v={video_id}",
                    'description': f"Artista: {artista_track}\nÁlbum: {nombre_album}",
                    'is_playlist': False,
                    'is_channel': False,
                    'is_music': True,
                    'tipo_item': 'music',
                    'artist': artista_track,
                    'artist_id': artist_id_album,
                    'album': nombre_album,
                    'album_id': browse_id,
                    'year': year_album,
                    'track': titulo,
                    'selected': False,
                })

            self.last_total_results = len(resultados)
            self.last_has_more_results = False
            return resultados
        except Exception as e:
            logger.warning(f"Error al obtener canciones del álbum {browse_id}: {e}")
            query_fallback = f"{artist_name} {album_title or target}".strip()
            return self._buscar_youtube_music_innertube(query_fallback, max_results=max_results, start_index=1)

    def buscar_albumes_artista(self, artist_name: str, artist_id: str = "", max_results: int = 100) -> list:
        """
        Obtiene los álbumes de un artista en YouTube Music usando Innertube WEB_REMIX.
        1. Si dispone de artist_id (UC...) o lo resuelve buscando el artista, consulta su página
           oficial (/youtubei/v1/browse) y expande 'Álbumes' (y 'Singles y EPs' si no hubiera álbumes).
        2. Si no obtiene resultados desde el perfil del artista, recurre a búsqueda filtrada de álbumes.
        """
        self._cancel_requested = False
        self.last_total_results = None
        self.last_has_more_results = False

        artista_limpio = re.sub(r'\s*-\s*(Topic|Tema)$', '', str(artist_name or '')).strip()
        target_artist_id = (artist_id or '').strip()
        if not target_artist_id.startswith('UC'):
            target_artist_id = ''

        context = {
            "client": {
                "clientName": "WEB_REMIX",
                "clientVersion": "1.20231201.00.00",
                "hl": "es",
                "gl": "ES"
            }
        }
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
        }

        def _post_ym(endpoint, body_dict):
            req = urllib.request.Request(
                f"https://music.youtube.com/youtubei/v1/{endpoint}",
                data=json.dumps(body_dict).encode('utf-8'),
                headers=headers
            )
            with _urlopen(req, timeout=12) as resp:
                return json.loads(resp.read().decode('utf-8'))

        # 1. Resolver browseId (UC...) del artista si no lo teníamos
        if not target_artist_id and artista_limpio:
            try:
                data_art = _post_ym("search", {
                    "context": context,
                    "query": artista_limpio,
                    "params": "EgWKAQIgAWoQEAMQBBAJEAoQBRAREBAQFQ%3D%3D"
                })
                secs = (data_art.get('contents', {})
                        .get('tabbedSearchResultsRenderer', {})
                        .get('tabs', [{}])[0]
                        .get('tabRenderer', {})
                        .get('content', {})
                        .get('sectionListRenderer', {})
                        .get('contents', []))
                first_uc = ''
                artist_low = artista_limpio.lower()
                for sec in secs:
                    for it in sec.get('musicShelfRenderer', {}).get('contents', []):
                        r_it = it.get('musicResponsiveListItemRenderer', {})
                        bid = r_it.get('navigationEndpoint', {}).get('browseEndpoint', {}).get('browseId', '')
                        if not bid.startswith('UC'):
                            continue
                        if not first_uc:
                            first_uc = bid
                        fcols = r_it.get('flexColumns', [])
                        tit_a = ''
                        if fcols:
                            runs0 = fcols[0].get('musicResponsiveListItemFlexColumnRenderer', {}).get('text', {}).get('runs', [])
                            tit_a = ''.join(x.get('text', '') for x in runs0).strip()
                        if tit_a.lower() == artist_low:
                            target_artist_id = bid
                            break
                    if target_artist_id:
                        break
                if not target_artist_id and first_uc:
                    target_artist_id = first_uc
            except Exception as e:
                logger.warning(f"Error resolviendo browseId del artista '{artista_limpio}': {e}")

        resultados = []
        seen_ids = set()
        nombre_artista_canon = artista_limpio

        def _append_album(album_title, browse_id, artist_lbl, subtitle_text):
            if not browse_id or browse_id in seen_ids:
                return
            if not (browse_id.startswith('MPREb_') or browse_id.startswith('OLAK5uy_')):
                return
            seen_ids.add(browse_id)

            year_str = ""
            m_yr = re.search(r'\b(19\d\d|20\d\d)\b', str(subtitle_text or ''))
            if m_yr:
                year_str = m_yr.group(1)

            ts_alb = None
            if year_str and year_str.isdigit():
                try:
                    ts_alb = int(datetime(int(year_str), 1, 1, tzinfo=timezone.utc).timestamp())
                except Exception:
                    ts_alb = None

            idx = len(resultados) + 1
            art_final = artist_lbl or nombre_artista_canon or 'YouTube Music'
            sub_clean = str(subtitle_text or '').strip()
            tipo_lbl = 'Álbum'
            if 'ep' in sub_clean.lower() and 'álbum' not in sub_clean.lower() and 'album' not in sub_clean.lower():
                tipo_lbl = 'EP'
            elif 'sencillo' in sub_clean.lower() or 'single' in sub_clean.lower():
                tipo_lbl = 'Single'

            resultados.append({
                'index': idx,
                'orig_index': idx,
                'id': browse_id,
                'title': album_title or 'Álbum sin título',
                'channel': art_final,
                'channel_url': f"https://music.youtube.com/channel/{target_artist_id}" if target_artist_id else f"https://music.youtube.com/browse/{browse_id}",
                'duration_seconds': 0,
                'duration': tipo_lbl,
                'views': year_str or '--',
                'view_count': 0,
                'timestamp': ts_alb,
                'upload_date': f"{year_str}0101" if (year_str and year_str.isdigit()) else '',
                'url': f"https://music.youtube.com/browse/{browse_id}",
                'description': f"Artista: {art_final}\n{tipo_lbl}: {album_title}" + (f"\nAño: {year_str}" if year_str else ""),
                'is_playlist': True,
                'is_channel': False,
                'is_music': True,
                'is_album': True,
                'tipo_item': 'album',
                'artist': art_final,
                'artist_id': target_artist_id,
                'album': '',
                'album_id': browse_id,
                'year': year_str,
                'track': '',
                'selected': False,
            })

        def _extract_two_row(tr_item, fallback_artist):
            tr = tr_item.get('musicTwoRowItemRenderer', {})
            if not tr:
                return
            tit = ''.join(x.get('text', '') for x in tr.get('title', {}).get('runs', [])).strip()
            sub = ''.join(x.get('text', '') for x in tr.get('subtitle', {}).get('runs', [])).strip()
            bid = tr.get('navigationEndpoint', {}).get('browseEndpoint', {}).get('browseId', '')
            _append_album(tit, bid, fallback_artist, sub)

        # 2. Consultar página del artista y extraer su estantería de Álbumes (completa vía moreContentButton si existe)
        if target_artist_id:
            try:
                b_art = _post_ym("browse", {"context": context, "browseId": target_artist_id})
                hdr_art = b_art.get('header', {}).get('musicImmersiveHeaderRenderer', {}) or b_art.get('header', {}).get('musicVisualHeaderRenderer', {})
                if hdr_art:
                    tit_hdr = ''.join(x.get('text', '') for x in hdr_art.get('title', {}).get('runs', [])).strip()
                    if tit_hdr:
                        nombre_artista_canon = tit_hdr

                tabs = b_art.get('contents', {}).get('singleColumnBrowseResultsRenderer', {}).get('tabs', [])
                if not tabs:
                    tabs = b_art.get('contents', {}).get('twoColumnBrowseResultsRenderer', {}).get('tabs', [])
                sec_list = []
                if tabs:
                    sec_list = tabs[0].get('tabRenderer', {}).get('content', {}).get('sectionListRenderer', {}).get('contents', [])

                album_shelves = []
                single_shelves = []
                for sec in sec_list:
                    car = sec.get('musicCarouselShelfRenderer', {})
                    if not car:
                        continue
                    chdr = car.get('header', {}).get('musicCarouselShelfBasicHeaderRenderer', {})
                    stitle = ''.join(x.get('text', '') for x in chdr.get('title', {}).get('runs', [])).strip().lower()
                    if 'álbum' in stitle or 'album' in stitle:
                        album_shelves.append(car)
                    elif 'single' in stitle or 'sencill' in stitle or 'ep' in stitle:
                        single_shelves.append(car)

                target_shelves = album_shelves if album_shelves else single_shelves
                for car in target_shelves:
                    chdr = car.get('header', {}).get('musicCarouselShelfBasicHeaderRenderer', {})
                    more_ep = (chdr.get('moreContentButton', {})
                               .get('buttonRenderer', {})
                               .get('navigationEndpoint', {})
                               .get('browseEndpoint', {}))
                    more_bid = more_ep.get('browseId', '')
                    more_params = more_ep.get('params', '')
                    got_more = False
                    if more_bid:
                        try:
                            body_more = {"context": context, "browseId": more_bid}
                            if more_params:
                                body_more["params"] = more_params
                            b_more = _post_ym("browse", body_more)
                            mtabs = b_more.get('contents', {}).get('singleColumnBrowseResultsRenderer', {}).get('tabs', [])
                            if not mtabs:
                                mtabs = b_more.get('contents', {}).get('twoColumnBrowseResultsRenderer', {}).get('tabs', [])
                            if mtabs:
                                msec = mtabs[0].get('tabRenderer', {}).get('content', {}).get('sectionListRenderer', {}).get('contents', [])
                                for ms in msec:
                                    grid = ms.get('gridRenderer', {})
                                    if grid:
                                        for gi in grid.get('items', []):
                                            if len(resultados) >= max_results:
                                                break
                                            _extract_two_row(gi, nombre_artista_canon)
                                            got_more = True
                                    mshelf = ms.get('musicShelfRenderer', {})
                                    if mshelf:
                                        for si in mshelf.get('contents', []):
                                            if len(resultados) >= max_results:
                                                break
                                            r_it = si.get('musicResponsiveListItemRenderer', {})
                                            bid = r_it.get('navigationEndpoint', {}).get('browseEndpoint', {}).get('browseId', '')
                                            fcols = r_it.get('flexColumns', [])
                                            tit = ''.join(x.get('text', '') for x in fcols[0].get('musicResponsiveListItemFlexColumnRenderer', {}).get('text', {}).get('runs', [])).strip() if fcols else ''
                                            sub = ''.join(x.get('text', '') for x in fcols[1].get('musicResponsiveListItemFlexColumnRenderer', {}).get('text', {}).get('runs', [])).strip() if len(fcols) > 1 else ''
                                            _append_album(tit, bid, nombre_artista_canon, sub)
                                            got_more = True
                        except Exception as e_m:
                            logger.warning(f"Error expandiendo álbumes del artista {more_bid}: {e_m}")

                    if not got_more:
                        for c_it in car.get('contents', []):
                            if len(resultados) >= max_results:
                                break
                            _extract_two_row(c_it, nombre_artista_canon)
            except Exception as e:
                logger.warning(f"Error consultando álbumes del artista {target_artist_id}: {e}")

        # 3. Respaldo: búsqueda filtrada de álbumes en YouTube Music si el perfil no devolvió álbumes
        if not resultados and artista_limpio:
            try:
                data_fb = _post_ym("search", {
                    "context": context,
                    "query": artista_limpio,
                    "params": "EgWKAQIYAWoQEAMQBBAJEAoQBRAREBAQFQ%3D%3D"
                })
                secs_fb = (data_fb.get('contents', {})
                           .get('tabbedSearchResultsRenderer', {})
                           .get('tabs', [{}])[0]
                           .get('tabRenderer', {})
                           .get('content', {})
                           .get('sectionListRenderer', {})
                           .get('contents', []))
                for sec in secs_fb:
                    for it in sec.get('musicShelfRenderer', {}).get('contents', []):
                        if len(resultados) >= max_results:
                            break
                        r_it = it.get('musicResponsiveListItemRenderer', {})
                        bid = r_it.get('navigationEndpoint', {}).get('browseEndpoint', {}).get('browseId', '')
                        fcols = r_it.get('flexColumns', [])
                        tit = ''.join(x.get('text', '') for x in fcols[0].get('musicResponsiveListItemFlexColumnRenderer', {}).get('text', {}).get('runs', [])).strip() if fcols else ''
                        sub = ''.join(x.get('text', '') for x in fcols[1].get('musicResponsiveListItemFlexColumnRenderer', {}).get('text', {}).get('runs', [])).strip() if len(fcols) > 1 else ''
                        _append_album(tit, bid, nombre_artista_canon, sub)
            except Exception as e_fb:
                logger.warning(f"Error en búsqueda respaldo de álbumes de '{artista_limpio}': {e_fb}")

        self.last_container_title = nombre_artista_canon or artista_limpio
        self.last_total_results = len(resultados)
        self.last_has_more_results = False
        return resultados

    def _extraer_videos_canal_musica(self, channel_url_or_base: str, max_results: int = 25, start_index: int = 1, channel_title: str = ''):

        """Fallback para canales de música / 'Topic' sin pestaña /videos usando Innertube de YouTube Music."""

        try:

            channel_id = self._extraer_channel_id(channel_url_or_base)

            if not channel_id:

                return []



            api_url = "https://www.youtube.com/youtubei/v1/browse?prettyPrint=false"

            body = {

                "context": {

                    "client": {

                        "clientName": "WEB_REMIX",

                        "clientVersion": "1.20231201.00.00",

                        "hl": "es",

                        "gl": "ES"

                    }

                },

                "browseId": channel_id

            }

            headers = {

                "Content-Type": "application/json",

                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"

            }

            req = urllib.request.Request(api_url, data=json.dumps(body).encode('utf-8'), headers=headers)

            with _urlopen(req, timeout=8) as resp:

                text = resp.read().decode('utf-8')

                data = json.loads(text)



            artist_name = ""

            try:

                runs = data.get('header', {}).get('musicImmersiveHeaderRenderer', {}).get('title', {}).get('runs', [])

                if not runs:

                    runs = data.get('header', {}).get('musicVisualHeaderRenderer', {}).get('title', {}).get('runs', [])

                if runs:

                    artist_name = runs[0].get('text', '')

            except Exception:

                pass



            playlists = []

            # 1. Buscar bottomEndpoint en la estantería de canciones principales (Top songs)

            try:

                sections = data.get('contents', {}).get('singleColumnBrowseResultsRenderer', {}).get('tabs', [])[0].get('tabRenderer', {}).get('content', {}).get('sectionListRenderer', {}).get('contents', [])

                for sec in sections:

                    shelf = sec.get('musicShelfRenderer')

                    if shelf:

                        b_id = shelf.get('bottomEndpoint', {}).get('browseEndpoint', {}).get('browseId', '')

                        if b_id:

                            pl = b_id[2:] if b_id.startswith('VL') else b_id

                            if pl.startswith('OLAK5uy_') and pl not in playlists:

                                playlists.append(pl)

            except Exception:

                pass



            # 2. Buscar cualquier otra playlist de tipo OLAK5uy_ (álbumes, sencillos, etc.)

            for m in re.finditer(r'"browseId"\s*:\s*"(?:VL)?(OLAK5uy_[^"]+)"', text):

                pl = m.group(1)

                if pl not in playlists:

                    playlists.append(pl)



            for pl_id in playlists:

                pl_url = f"https://www.youtube.com/playlist?list={pl_id}"

                try:

                    res = self._extraer_flat_url(pl_url, max_results=max_results, is_playlist_list=False, start_index=start_index, parent_channel_name=artist_name or channel_title)

                    if res:

                        if artist_name and not getattr(self, 'last_container_title', None):

                            self.last_container_title = f"{artist_name} - Topic"

                        return res

                except Exception:

                    continue

        except Exception:

            pass



        return []



    def buscar_canal_videos(self, channel_url: str, max_results: int = 25, start_index: int = 1, channel_title: str = ''):

        """Extrae la lista de vídeos subidos por un canal."""

        self._cancel_requested = False

        if start_index <= 1:
            self.last_total_results = None
            self.last_has_more_results = None

        channel_url = channel_url.strip()

        if channel_url.startswith('@'):

            channel_url = f"https://www.youtube.com/{channel_url}"

        

        base = channel_url.rstrip('/')

        base = re.sub(r'/(?:videos|playlists|featured|shorts|community|podcasts)$', '', base)

        url_final = f"{base}/videos"



        # 1. Intentamos obtener la pestaña '/videos' (lo habitual para creadores de contenido estándar)

        try:

            res = self._extraer_flat_url(url_final, max_results=max_results, is_playlist_list=False, query=channel_url, start_index=start_index, parent_channel_name=channel_title)

            if res:

                return res

        except Exception as e:

            # Si el canal no tiene pestaña '/videos' (canales temáticos de música tipo 'Topic', directos o perfiles sin subidas directas),

            # reintentamos con la URL base del canal donde yt-dlp redirige a las pistas/subidas si existen.

            try:

                res_base = self._extraer_flat_url(base, max_results=max_results, is_playlist_list=False, query=channel_url, start_index=start_index, parent_channel_name=channel_title)

                if res_base:

                    return res_base

            except Exception:

                pass



            # Si yt-dlp tampoco encuentra subidas directas (frecuente en canales 'Topic' de YouTube Music),

            # recurrimos a YouTube Music Innertube para obtener las canciones o álbumes del artista.

            res_music = self._extraer_videos_canal_musica(base, max_results=max_results, start_index=start_index, channel_title=channel_title)

            if res_music:

                return res_music



            err_msg = str(e).lower()

            if "does not have a videos tab" in err_msg or "this channel does not have a" in err_msg:

                return []

            raise e



        # Si url_final no arrojó excepción pero devolvió lista vacía en la primera página,

        # probamos con la URL base del canal y luego con YouTube Music

        if start_index == 1:

            try:

                res_base = self._extraer_flat_url(base, max_results=max_results, is_playlist_list=False, query=channel_url, start_index=start_index, parent_channel_name=channel_title)

                if res_base:

                    return res_base

            except Exception:

                pass



            res_music = self._extraer_videos_canal_musica(base, max_results=max_results, start_index=start_index, channel_title=channel_title)

            if res_music:

                return res_music



        return []



    def buscar_canal_playlists(self, channel_url: str, max_results: int = 25, start_index: int = 1):

        """Extrae las listas de reproducción públicas de un canal."""

        self._cancel_requested = False

        if start_index <= 1:
            self.last_total_results = None
            self.last_has_more_results = None

        channel_url = channel_url.strip()

        if channel_url.startswith('@'):

            channel_url = f"https://www.youtube.com/{channel_url}"

        

        base = channel_url.rstrip('/')

        base = re.sub(r'/(?:videos|playlists|featured|shorts|community|podcasts)$', '', base)

        url_final = f"{base}/playlists"



        try:

            return self._extraer_flat_url(url_final, max_results=max_results, is_playlist_list=True, query=channel_url, start_index=start_index)

        except Exception as e:

            err_msg = str(e).lower()

            if "does not have a playlists tab" in err_msg or "no tiene" in err_msg:

                return []

            raise



    def buscar_playlist_videos(self, playlist_url: str, max_results: int = 100, start_index: int = 1):

        """Extrae los vídeos de una lista de reproducción (o canciones de un álbum de YouTube Music)."""

        self._cancel_requested = False

        if start_index <= 1:
            self.last_total_results = None
            self.last_has_more_results = None

        u_clean = (playlist_url or '').strip()
        if (
            'music.youtube.com/browse/MPREb_' in u_clean
            or 'music.youtube.com/browse/OLAK5uy_' in u_clean
            or u_clean.startswith('MPREb_')
        ):
            return self.buscar_album_canciones(u_clean, max_results=max_results)

        return self._extraer_flat_url(u_clean, max_results=max_results, is_playlist_list=False, query=playlist_url, start_index=start_index)



    def _actualizar_total_flat_url(self, info, resultados_proc, target_url: str, max_results: int, start_index: int, is_playlist_list: bool):
        """Actualiza self.last_total_results a partir de la respuesta de yt-dlp o consulta auxiliar del canal."""
        info_total = self._extraer_total_desde_info(info)
        if info_total is not None:
            self.last_total_results = max(info_total, start_index - 1 + len(resultados_proc))
            return

        if start_index <= 1:
            if len(resultados_proc) < max_results:
                self.last_total_results = len(resultados_proc)
                self.last_has_more_results = False
                return
            if not is_playlist_list and isinstance(info, dict):
                ch_id = info.get('channel_id') or (info.get('id') if str(info.get('id', '')).startswith('UC') else '')
                is_channel_target = (
                    bool(ch_id) or
                    '/channel/' in target_url or
                    '/@' in target_url or
                    '/c/' in target_url or
                    '/user/' in target_url
                )
                if is_channel_target:
                    ch_total = self._obtener_total_videos_canal(ch_id, target_url)
                    if ch_total is not None:
                        self.last_total_results = max(ch_total, len(resultados_proc))

    def _extraer_flat_url(self, target_url: str, max_results: int = 50, is_playlist_list: bool = False, query: str = '', start_index: int = 1, parent_channel_name: str = ''):

        """Método unificado para extraer entradas usando CLI externa o librería interna con paginación."""

        end_index = max(start_index, start_index + max_results - 1)

        custom_exe = get_external_ytdlp_exe()

        last_error = ""

        if custom_exe:

                try:

                    ext_arg = get_ytdlp_extractor_args()

                    ext_args_cmd = ["--extractor-args", "youtubetab:approximate_date"]
                    if ext_arg:
                        ext_args_cmd += ["--extractor-args", ext_arg]

                    cmd = [

                        custom_exe,

                        target_url,

                        "--dump-single-json",

                        "--flat-playlist",

                        "--no-download",

                        "--no-warnings",

                        "--ignore-no-formats-error",

                        "--playlist-items", f"{start_index}-{end_index}"

                    ] + ext_args_cmd

                    res = subprocess.run(

                        cmd,

                        capture_output=True,

                        text=True,

                        encoding='utf-8',

                        errors='replace',

                        timeout=90 if max_results > 100 else 45,

                        env=get_clean_subprocess_env(),

                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0

                    )



                    if res.returncode == 0 and res.stdout.strip():

                        info = json.loads(res.stdout)

                        self.last_container_title = info.get('title') or ''

                        entries = list(info.get('entries') or [])

                        is_container = (

                            info.get('_type') in ('playlist', 'channel') or

                            '/channel/' in target_url or

                            '/playlist' in target_url or

                            '/@' in target_url or

                            '/c/' in target_url or

                            '/user/' in target_url

                        )

                        if not entries and info.get('title') and not is_playlist_list and not is_container:

                            entries = [info]

                        raw_parent_ch = info.get('channel') or info.get('uploader') or parent_channel_name or ''

                        if not raw_parent_ch and info.get('title') and not is_playlist_list:

                            clean_t = re.sub(r'\s*-\s*(?:Videos|Uploads|Vídeos|Pistas|Playlists|Listas)$', '', info.get('title', ''), flags=re.IGNORECASE).strip()

                            if clean_t:

                                raw_parent_ch = clean_t

                        self.last_container_title = raw_parent_ch or info.get('title') or ''

                        parent_ch = info.get('uploader_url') or info.get('channel_url') or ''

                        resultados_proc = self._procesar_entries(entries, max_results=max_results, is_playlist_list=is_playlist_list, query=query, start_index=start_index, parent_channel_url=parent_ch, parent_channel_name=raw_parent_ch)
                        self._actualizar_total_flat_url(info, resultados_proc, target_url, max_results, start_index, is_playlist_list)
                        return resultados_proc

                    if res.stderr and res.stderr.strip():

                        last_error = res.stderr.strip()

                except Exception as e:

                    last_error = str(e)



        ydl_opts = {

            'quiet': True,

            'no_warnings': True,

            'extract_flat': True,

            'skip_download': True,

            'ignore_no_formats_error': True,

            'playlist_items': f'{start_index}-{end_index}',

            'extractor_args': {'youtubetab': {'approximate_date': ['']}},

        }

        if get_ytdlp_clients_list():

            ydl_opts['extractor_args']['youtube'] = {'player_client': get_ytdlp_clients_list()}



        yt_dlp = _ensure_ytdlp()

        if yt_dlp:

            try:

                with yt_dlp.YoutubeDL(ydl_opts) as ydl:

                    info = ydl.extract_info(target_url, download=False)

                    self.last_container_title = info.get('title') or ''

                    entries = list(info.get('entries') or [])

                    is_container = (

                        info.get('_type') in ('playlist', 'channel') or

                        '/channel/' in target_url or

                        '/playlist' in target_url or

                        '/@' in target_url or

                        '/c/' in target_url or

                        '/user/' in target_url

                    )

                    if not entries and info.get('title') and not is_playlist_list and not is_container:

                        entries = [info]

                    raw_parent_ch = info.get('channel') or info.get('uploader') or parent_channel_name or ''

                    if not raw_parent_ch and info.get('title') and not is_playlist_list:

                        clean_t = re.sub(r'\s*-\s*(?:Videos|Uploads|Vídeos|Pistas|Playlists|Listas)$', '', info.get('title', ''), flags=re.IGNORECASE).strip()

                        if clean_t:

                            raw_parent_ch = clean_t

                    self.last_container_title = raw_parent_ch or info.get('title') or ''

                    parent_ch = info.get('uploader_url') or info.get('channel_url') or ''

                    resultados_proc = self._procesar_entries(entries, max_results=max_results, is_playlist_list=is_playlist_list, query=query, start_index=start_index, parent_channel_url=parent_ch, parent_channel_name=raw_parent_ch)
                    self._actualizar_total_flat_url(info, resultados_proc, target_url, max_results, start_index, is_playlist_list)
                    return resultados_proc

            except Exception as e:

                last_error = str(e)



        if not custom_exe and not yt_dlp:

            raise RuntimeError("No se encuentra la librería necesaria (yt-dlp) para la ejecución del programa.")



        if last_error:

            raise RuntimeError(last_error)

        return []



    def _extraer_info_json(self, target_url: str):
        """
        Extrae el diccionario JSON de metadatos de un vídeo, playlist o canal
        usando --ignore-no-formats-error para no fallar ante restricciones de formatos.
        """
        if not target_url:
            return None

        ext_cfg = get_ytdlp_extractor_args()
        ext_candidates = [None]
        if ext_cfg:
            ext_candidates.append(ext_cfg)

        custom_exe = get_external_ytdlp_exe()
        if custom_exe:
            for ext_arg in ext_candidates:
                try:
                    cmd = [
                        custom_exe,
                        target_url,
                        "--dump-single-json",
                        "--flat-playlist",
                        "--no-download",
                        "--quiet",
                        "--no-warnings",
                        "--ignore-no-formats-error",
                        "--playlist-items", "1",
                    ]
                    if ext_arg:
                        cmd.extend(["--extractor-args", ext_arg])
                    res = subprocess.run(
                        cmd,
                        capture_output=True,
                        text=True,
                        encoding='utf-8',
                        errors='replace',
                        timeout=30,
                        env=get_clean_subprocess_env(),
                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
                    )
                    if res.returncode == 0 and res.stdout.strip():
                        info = json.loads(res.stdout)
                        if isinstance(info, dict):
                            return info
                except Exception:
                    pass

        yt_dlp = _ensure_ytdlp()
        if yt_dlp:
            cl_cfg = get_ytdlp_clients_list()
            cl_candidates = [None]
            if cl_cfg:
                cl_candidates.append(cl_cfg)
            for cl in cl_candidates:
                ydl_opts = {
                    'quiet': True,
                    'no_warnings': True,
                    'extract_flat': True,
                    'skip_download': True,
                    'ignore_no_formats_error': True,
                    'playlist_items': '1',
                }
                if cl:
                    ydl_opts['extractor_args'] = {'youtube': {'player_client': cl}}
                try:
                    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                        info = ydl.extract_info(target_url, download=False)
                        if isinstance(info, dict):
                            return info
                except Exception:
                    pass

        return None

    def obtener_canal_url(self, target_url: str) -> str:
        """
        Obtiene la URL del canal al que pertenece un vídeo o playlist usando CLI externa o librería interna.
        """
        info = self._extraer_info_json(target_url)
        if not info:
            return ""
        return (
            info.get('uploader_url') or
            info.get('channel_url') or
            (f"https://www.youtube.com/channel/{info.get('channel_id')}" if info.get('channel_id') else '') or
            (f"https://www.youtube.com/{info.get('uploader_id')}" if info.get('uploader_id') and str(info.get('uploader_id')).startswith('@') else '') or
            ""
        )

    def obtener_descripcion(self, target_url: str) -> str:
        """
        Obtiene la descripción completa de un vídeo, lista de reproducción o canal usando CLI externa o librería interna.
        """
        info = self._extraer_info_json(target_url)
        if not info:
            return ""
        desc = info.get('description')
        return desc if desc is not None else ""

    @staticmethod
    def _norm_music_text(text: str) -> str:
        """Normaliza texto eliminando tildes, puntuación y mayúsculas para comparar canciones."""
        if not text:
            return ""
        nfd = unicodedata.normalize('NFD', str(text))
        clean = ''.join(c for c in nfd if unicodedata.category(c) != 'Mn')
        clean = re.sub(r'[^\w\s]', ' ', clean.lower())
        return re.sub(r'\s+', ' ', clean).strip()

    @staticmethod
    def _clean_yt_title_and_artist(raw_title: str, raw_channel: str, raw_artist: str = ""):
        """Limpia etiquetas de vídeo de YouTube y extrae (artista_esperado, titulo_limpio, titulo_core, canal_limpio)."""
        t = str(raw_title or '').strip()
        t = re.sub(r'【[^】]*】', ' ', t)
        t = re.sub(r'\[[^\]]*\]', ' ', t)

        def _filtrar_parentesis(m):
            inner = m.group(1)
            if re.search(r'\b(?:live|en\s+vivo|en\s+directo|unplugged|acoustic|ac[uú]stico|remix|cover|karaoke|instrumental)\b', inner, re.IGNORECASE):
                return m.group(0)
            if re.search(r'\b(?:official|oficial|v[ií]deo|videoclip|clip|audio|lyrics?|letra|visualizer|remaster(?:ed|izado)?|full\s*hd|hd|4k|hq|explicit|clean|sub(?:titul\w*)?|m/?v|en\s+espa[nñ]ol)\b', inner, re.IGNORECASE):
                return ' '
            return m.group(0)

        t = re.sub(r'\(([^)]+)\)', _filtrar_parentesis, t)
        t = re.sub(r'\s*\|\s*[^|]+$', '', t)
        t = re.sub(r'\s{2,}', ' ', t).strip(' -–—|')

        parsed_artist = ""
        parsed_title = t
        m_sep = re.match(r'^(.{2,60}?)\s+[-\u2013\u2014]\s+(.{2,})$', t)
        if m_sep:
            parsed_artist = m_sep.group(1).strip()
            parsed_title = m_sep.group(2).strip()

        core_title = re.sub(
            r'\(\s*(?:feat\.?|ft\.?|featuring|with|con)\s+[^)]+\)',
            ' ',
            parsed_title,
            flags=re.IGNORECASE
        )
        core_title = re.sub(
            r'\s+(?:feat\.?|ft\.?|featuring)\s+.+$',
            '',
            core_title,
            flags=re.IGNORECASE
        )
        core_title = re.sub(r'\s{2,}', ' ', core_title).strip(' -–—')

        ch = str(raw_artist or raw_channel or '').strip()
        ch = re.sub(r'\s*-\s*(?:Topic|Tema)$', '', ch, flags=re.IGNORECASE)
        ch_clean = re.sub(
            r'(?:\b(?:official|oficial|music|m[uú]sica|channel|canal|records|entertainment)\b|VEVO$)',
            ' ',
            ch,
            flags=re.IGNORECASE
        )
        ch_clean = re.sub(r'\s{2,}', ' ', ch_clean).strip()

        return parsed_artist, parsed_title, (core_title or parsed_title), ch_clean

    def buscar_coincidencia_youtube_music(self, item: dict, max_candidates: int = 8):
        """
        Comprueba si una canción guardada desde YouTube existe en YouTube Music.
        Retorna el diccionario del mejor resultado coincidente (is_music=True) o None si no hay
        coincidencia fiable.
        """
        if not isinstance(item, dict):
            return None

        raw_title = str(item.get('title', '') or '').strip()
        if not raw_title:
            return None

        raw_channel = str(item.get('channel', '') or '').strip()
        raw_artist = str(item.get('artist', '') or '').strip()
        orig_dur = int(item.get('duration_seconds', 0) or 0)

        parsed_artist, parsed_title, core_title, ch_clean = self._clean_yt_title_and_artist(
            raw_title, raw_channel, raw_artist
        )

        queries = []
        if parsed_artist:
            queries.append(f"{parsed_artist} {core_title}".strip())
        elif ch_clean and ch_clean.lower() not in ('desconocido', 'youtube'):
            queries.append(f"{ch_clean} {core_title}".strip())
            if core_title and core_title.lower() != ch_clean.lower():
                queries.append(core_title)
        else:
            queries.append(core_title)

        norm_raw_title = self._norm_music_text(raw_title)
        norm_core_expected = self._norm_music_text(core_title)
        norm_full_expected = self._norm_music_text(parsed_title)
        if not norm_core_expected:
            return None

        stopwords = {'de', 'la', 'el', 'los', 'las', 'the', 'a', 'an', 'of', 'in', 'y', 'and', 'en', 'con', 'ft', 'feat', 'with'}
        tok_expected = {w for w in norm_core_expected.split() if w not in stopwords} or set(norm_core_expected.split())

        norm_parsed_artist = self._norm_music_text(parsed_artist)
        norm_ch_clean = self._norm_music_text(ch_clean)
        if norm_ch_clean in ('desconocido', 'youtube'):
            norm_ch_clean = ""

        special_tags = ('live', 'en vivo', 'en directo', 'unplugged', 'acoustic', 'acustico', 'remix', 'karaoke', 'instrumental', 'cover')
        orig_specials = {tag for tag in special_tags if tag in norm_raw_title}

        def _artist_similarity(cand_artist_norm: str, expected_norm: str) -> float:
            if not cand_artist_norm or not expected_norm:
                return 0.0
            ca_nospace = cand_artist_norm.replace(' ', '')
            ex_nospace = expected_norm.replace(' ', '')
            if cand_artist_norm == expected_norm or ca_nospace == ex_nospace:
                return 1.0
            if len(ca_nospace) >= 3 and len(ex_nospace) >= 3 and (ca_nospace in ex_nospace or ex_nospace in ca_nospace):
                return 0.9
            tok_c = {w for w in cand_artist_norm.split() if len(w) >= 2}
            tok_e = {w for w in expected_norm.split() if len(w) >= 2}
            if tok_c and tok_e:
                inter = tok_c & tok_e
                if inter:
                    return max(len(inter) / len(tok_c), len(inter) / len(tok_e))
            return difflib.SequenceMatcher(None, cand_artist_norm, expected_norm).ratio()

        mejor_cand = None
        mejor_score = -1.0
        vistos_ids = set()

        for query in queries:
            if not query:
                continue
            try:
                candidatos = self.buscar(query, max_results=max_candidates, engine='ytsearch', search_type='music')
            except Exception:
                candidatos = []

            for pos, cand in enumerate(candidatos or []):
                if not isinstance(cand, dict):
                    continue
                if not (cand.get('is_music') or cand.get('tipo_item') == 'music' or 'music.youtube.com' in str(cand.get('url', ''))):
                    continue
                cid = str(cand.get('id', '') or cand.get('url', ''))
                if cid in vistos_ids:
                    continue
                vistos_ids.add(cid)

                cand_title_raw = str(cand.get('title', '') or '').strip()
                if not cand_title_raw:
                    continue

                _, cand_parsed, cand_core, _ = self._clean_yt_title_and_artist(cand_title_raw, '')
                norm_cand_core = self._norm_music_text(cand_core or cand_parsed or cand_title_raw)
                norm_cand_full = self._norm_music_text(cand_title_raw)
                if not norm_cand_core:
                    continue

                tok_cand = {w for w in norm_cand_core.split() if w not in stopwords} or set(norm_cand_core.split())
                inter_t = tok_expected & tok_cand
                if tok_expected and tok_cand and inter_t:
                    prec_t = len(inter_t) / len(tok_cand)
                    rec_t = len(inter_t) / len(tok_expected)
                    f1_t = (2 * prec_t * rec_t) / (prec_t + rec_t)
                else:
                    f1_t = 0.0

                seq_t = max(
                    difflib.SequenceMatcher(None, norm_core_expected, norm_cand_core).ratio(),
                    difflib.SequenceMatcher(None, norm_full_expected, norm_cand_full).ratio(),
                )
                title_score = max(f1_t, seq_t) if (f1_t >= 0.65 or seq_t >= 0.78) else min(f1_t, seq_t)
                if title_score < 0.72:
                    continue

                cand_artist = str(cand.get('artist') or cand.get('channel') or '').strip()
                norm_cand_artist = self._norm_music_text(cand_artist)
                sim_parsed_a = _artist_similarity(norm_cand_artist, norm_parsed_artist) if norm_parsed_artist else 0.0
                sim_ch_a = _artist_similarity(norm_cand_artist, norm_ch_clean) if norm_ch_clean else 0.0
                artist_sim = max(sim_parsed_a, sim_ch_a)

                if norm_parsed_artist and artist_sim < 0.55:
                    continue

                cand_dur = int(cand.get('duration_seconds', 0) or 0)
                if not norm_parsed_artist and artist_sim < 0.55:
                    dur_ok = (orig_dur > 0 and cand_dur > 0 and abs(orig_dur - cand_dur) <= 15)
                    if not (title_score >= 0.90 and dur_ok and len(tok_expected) >= 2):
                        continue

                dur_bonus = 0.0
                if orig_dur > 0 and cand_dur > 0:
                    ratio_d = cand_dur / orig_dur
                    diff_d = abs(orig_dur - cand_dur)
                    if ratio_d < 0.35 or ratio_d > 2.5:
                        continue
                    if diff_d <= 5:
                        dur_bonus = 0.25
                    elif diff_d <= 15:
                        dur_bonus = 0.18
                    elif diff_d <= 35:
                        dur_bonus = 0.10
                    elif diff_d > 75:
                        dur_bonus = -0.25

                cand_album_norm = self._norm_music_text(cand.get('album', ''))
                cand_meta_norm = f"{norm_cand_full} {cand_album_norm}"
                version_adj = 0.0
                for tag in special_tags:
                    in_cand = tag in cand_meta_norm
                    in_orig = tag in orig_specials
                    if in_cand and not in_orig:
                        version_adj -= 0.40
                    elif in_cand and in_orig:
                        version_adj += 0.15

                album_bonus = 0.05 if cand.get('album') else 0.0
                pos_bonus = max(0.0, (max_candidates - pos) * 0.01)

                score = (title_score * 0.65) + (artist_sim * 0.45) + dur_bonus + version_adj + album_bonus + pos_bonus
                if score > mejor_score:
                    mejor_score = score
                    mejor_cand = cand

            if mejor_cand is not None and mejor_score >= 0.85:
                break

        if mejor_cand is not None and mejor_score >= 0.75:
            return mejor_cand
        return None

