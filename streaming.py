"""
Módulo para resolución y obtención de URLs de streaming multimedia en segundo plano y actualización de componentes.
"""

import json
import os
import subprocess
import sys
import threading
import time
import urllib.request

from config_manager import (
    get_base_dir,
    get_bin_dir,
    get_external_ytdlp_exe,
    get_ffmpeg_dir,
    get_clean_subprocess_env,
)

_yt_dlp = None
_ytdlp_ready = False


def _ensure_ytdlp():
    """Importa yt_dlp si está disponible y configura ffmpeg."""
    global _yt_dlp, _ytdlp_ready
    if _ytdlp_ready:
        return _yt_dlp
    try:
        import yt_dlp as _mod
        _yt_dlp = _mod
    except ImportError:
        _yt_dlp = None
    try:
        import static_ffmpeg
        static_ffmpeg.add_paths()
    except Exception:
        pass
    _ytdlp_ready = True
    return _yt_dlp


def get_current_version():
    """Obtiene la versión actual de yt-dlp instalada o descargada."""
    custom_exe = get_external_ytdlp_exe()
    if custom_exe:
        try:
            res = subprocess.run(
                [custom_exe, '--version'],
                capture_output=True,
                text=True,
                timeout=5,
                env=get_clean_subprocess_env(),
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
            )
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip()
        except Exception:
            pass
    yt_dlp = _ensure_ytdlp()
    if yt_dlp:
        return getattr(yt_dlp.version, '__version__', 'Desconocida')
    return "No instalada"


def check_nightly_version():
    """
    Consulta la API de GitHub para obtener la última versión Nightly disponible.
    Retorna (tag_name, download_url, release_date).
    """
    from config_manager import urlopen_with_ssl
    api_url = "https://api.github.com/repos/yt-dlp/yt-dlp-nightly-builds/releases/latest"
    req = urllib.request.Request(
        api_url,
        headers={'User-Agent': 'YouTubeDownloader-wx-App'}
    )
    with urlopen_with_ssl(req, timeout=10, urlopen_fn=urllib.request.urlopen) as response:
        if response.status == 200:
            data = json.loads(response.read().decode('utf-8'))
            tag_name = data.get('tag_name', '')
            published_at = data.get('published_at', '')
            download_name = "yt-dlp_macos" if sys.platform == "darwin" else ("yt-dlp.exe" if sys.platform.startswith("win") else "yt-dlp")
            download_url = f"https://github.com/yt-dlp/yt-dlp-nightly-builds/releases/latest/download/{download_name}"
            return {
                'version': tag_name,
                'published_at': published_at,
                'download_url': download_url,
            }
    raise Exception("No se pudo obtener información de la versión Nightly desde GitHub.")


_YTDLP_DOWNLOAD_LOCK = threading.Lock()


def get_ytdlp_download_target():
    """Determina la ruta escribible donde instalar/actualizar yt-dlp."""
    from config_manager import get_bin_dir, get_app_data_dir, get_exe_name, IS_MACOS
    exe_name = get_exe_name('yt-dlp')
    current_exe = get_external_ytdlp_exe()
    if current_exe and os.path.isfile(current_exe):
        dest_dir = os.path.dirname(current_exe)
        # En macOS no sobrescribir Homebrew /usr/local/bin o /opt/homebrew/bin ni bundles .app firmados
        norm_dir = dest_dir.replace('\\', '/')
        is_homebrew = IS_MACOS and (dest_dir.startswith('/opt/homebrew') or dest_dir.startswith('/usr/local/Cellar'))
        in_app_bundle = IS_MACOS and ('.app/Contents/' in norm_dir or norm_dir.endswith('.app/Contents'))
        if not is_homebrew and not in_app_bundle and os.access(dest_dir, os.W_OK):
            return current_exe

    bin_dir = get_bin_dir()
    if os.path.exists(bin_dir) and os.access(bin_dir, os.W_OK):
        return os.path.join(bin_dir, exe_name)

    return os.path.join(get_app_data_dir(), exe_name)


def download_file_with_progress(url, dest_path, progress_callback=None):
    """Descarga un archivo con notificación de progreso por callback y reemplazo atómico seguro."""
    with _YTDLP_DOWNLOAD_LOCK:
        dest_dir = os.path.dirname(os.path.abspath(dest_path))
        if dest_dir:
            os.makedirs(dest_dir, exist_ok=True)
        req = urllib.request.Request(url, headers={'User-Agent': 'YouTubeDownloader-wx-App'})
        temp_path = f"{dest_path}.{os.getpid()}.tmp"
        from config_manager import urlopen_with_ssl
        try:
            with urlopen_with_ssl(req, timeout=30, urlopen_fn=urllib.request.urlopen) as response:
                total_size = int(response.headers.get('content-length', 0))
                downloaded = 0
                block_size = 65536

                with open(temp_path, 'wb') as f:
                    while True:
                        chunk = response.read(block_size)
                        if not chunk:
                            break
                        f.write(chunk)
                        downloaded += len(chunk)
                        if progress_callback and total_size > 0:
                            percent = int((downloaded / total_size) * 100)
                            progress_callback(percent, downloaded, total_size)

            for intento in range(5):
                try:
                    os.replace(temp_path, dest_path)
                    if os.name != 'nt':
                        try:
                            os.chmod(dest_path, 0o755)
                        except Exception:
                            pass
                    break
                except PermissionError:
                    if intento == 4:
                        raise
                    time.sleep(0.5)
        except Exception:
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except Exception:
                    pass
            raise


_STREAM_CACHE = {}  # { (url_o_id, solo_audio): (stream_url, timestamp) }
_EXTRA_AUDIO_CACHE = {}  # { video_stream_url: (audio_stream_url, timestamp) }
_STREAM_CACHE_LOCK = threading.Lock()
_INFLIGHT_STREAMS = {}  # { (url_o_id, solo_audio, preferir_hls, ext_arg): threading.Event }
_CACHE_TTL = 4 * 3600  # 4 horas (URLs de CDN de YouTube son válidas ~6h)


def obtener_audio_acompanante(stream_url):
    """Retorna la URL de audio separada asociada a stream_url (si el vídeo no tenía pista combinada)."""
    if not stream_url:
        return None
    with _STREAM_CACHE_LOCK:
        item = _EXTRA_AUDIO_CACHE.get(stream_url)
        if not item:
            return None
        audio_url, ts = item
        if time.time() - ts < _CACHE_TTL:
            return audio_url
        _EXTRA_AUDIO_CACHE.pop(stream_url, None)
    return None


def invalidar_cache_streaming(url_o_id):
    """Elimina entradas cacheadas de streaming y audio acompañante para url_o_id."""
    if not url_o_id:
        return
    alt_url = url_o_id if str(url_o_id).startswith('http') else f"https://www.youtube.com/watch?v={url_o_id}"
    with _STREAM_CACHE_LOCK:
        for k in list(_STREAM_CACHE.keys()):
            if k[0] in (url_o_id, alt_url):
                entry = _STREAM_CACHE.pop(k, None)
                if entry and entry[0]:
                    _EXTRA_AUDIO_CACHE.pop(entry[0], None)


def _seleccionar_streams_desde_info(info, solo_audio=False, preferir_hls=False):
    """
    Extrae (primary_url, extra_audio_url) desde el diccionario JSON de yt-dlp.
    Si solo_audio=False y no hay formato combinado vídeo+audio, devuelve por separado
    (video_url, audio_url) para reproducir vídeo con sonido completo en MPV.
    """
    if not isinstance(info, dict):
        return None, None
    formats = info.get('formats') or []

    if solo_audio:
        if preferir_hls:
            hls_audio = [
                f['url'] for f in formats
                if f.get('url') and str(f.get('protocol', '')) == 'm3u8_native' and (f.get('acodec') != 'none' or f.get('format_id') in ('233', '234'))
            ]
            if hls_audio:
                return hls_audio[-1], None
        audio_formats = [f['url'] for f in formats if f.get('url') and f.get('acodec') != 'none' and f.get('vcodec') == 'none']
        if audio_formats:
            return audio_formats[-1], None
        combined_audio = [f['url'] for f in formats if f.get('url') and f.get('acodec') != 'none']
        if combined_audio:
            return combined_audio[-1], None
        if info.get('url'):
            return info['url'], None
        return None, None

    if not preferir_hls:
        combined = [
            f for f in formats
            if f.get('url') and f.get('vcodec') != 'none' and f.get('acodec') != 'none'
        ]
        if combined:
            combined.sort(key=lambda f: (f.get('height') or 0, f.get('tbr') or 0))
            return combined[-1]['url'], None

    # Sin formato pre-mezclado (o forzando HLS): emparejar vídeo + audio por separado
    video_only = [
        f for f in formats
        if f.get('url') and f.get('vcodec') != 'none' and f.get('acodec') == 'none'
    ]
    audio_only = [
        f for f in formats
        if f.get('url') and f.get('acodec') != 'none' and f.get('vcodec') == 'none'
    ]
    if preferir_hls:
        hls_videos = [f for f in video_only if str(f.get('protocol', '')) == 'm3u8_native']
        hls_audios = [f for f in formats if f.get('url') and str(f.get('protocol', '')) == 'm3u8_native' and f.get('vcodec') == 'none' and f.get('format_id') in ('233', '234')]
        if not hls_audios:
            hls_audios = [f for f in audio_only if str(f.get('protocol', '')) == 'm3u8_native']
        if hls_videos and hls_audios:
            hls_videos.sort(key=lambda f: (1 if (f.get('height') or 0) <= 720 else 0, f.get('height') or 0, f.get('tbr') or 0))
            return hls_videos[-1]['url'], hls_audios[-1]['url']

    if video_only and audio_only:
        video_only.sort(key=lambda f: (
            1 if str(f.get('protocol', '')).startswith('http') else 0,
            1 if (f.get('height') or 0) <= 1080 else 0,
            2 if str(f.get('vcodec', '')).startswith('avc') else (0 if str(f.get('vcodec', '')).startswith('av01') else 1),
            f.get('height') or 0,
            f.get('tbr') or 0,
        ))
        audio_only.sort(key=lambda f: (
            1 if str(f.get('protocol', '')).startswith('http') else 0,
            f.get('abr') or f.get('tbr') or 0,
        ))
        return video_only[-1]['url'], audio_only[-1]['url']

    if audio_only:
        return audio_only[-1]['url'], None

    hls_video = [
        f['url'] for f in formats
        if 'manifest.googlevideo.com/api/manifest/hls_playlist' in f.get('url', '') and f.get('vcodec') != 'none'
    ]
    if hls_video:
        return hls_video[-1], None
    if info.get('url'):
        return info['url'], None
    return None, None


def precargar_stream_en_segundo_plano(url_o_id, solo_audio=True):
    """
    Inicia la resolución predictiva de la URL de streaming en segundo plano
    y la deposita en caché para que el reproductor inicie el audio de forma instantánea.
    """
    if not url_o_id:
        return None
    key = (url_o_id, bool(solo_audio))
    with _STREAM_CACHE_LOCK:
        if key in _STREAM_CACHE:
            _, ts = _STREAM_CACHE[key]
            if time.time() - ts < _CACHE_TTL:
                return None
    def _worker():
        try:
            obtener_url_streaming(url_o_id, solo_audio=solo_audio)
        except Exception:
            pass
    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    return t


def obtener_url_streaming(url_o_id, solo_audio=False, metodo_override=None, forzar_refresco=False, preferir_hls=False):
    """
    Obtiene la URL directa de streaming (audio-only ultrarrápido o MP4/WebM con vídeo y audio combinados)
    usando yt-dlp para reproducir directamente sin descargar el archivo completo.
    Si solo_audio=True, obtiene preferentemente el flujo de audio más ligero para un
    buffering casi instantáneo y transiciones inmediatas entre canciones.
    """
    original_input = url_o_id
    if not url_o_id.startswith('http'):
        url_o_id = f"https://www.youtube.com/watch?v={url_o_id}"

    if forzar_refresco:
        invalidar_cache_streaming(original_input)
        invalidar_cache_streaming(url_o_id)
    else:
        with _STREAM_CACHE_LOCK:
            for k in [(url_o_id, bool(solo_audio)), (original_input, bool(solo_audio))]:
                if k in _STREAM_CACHE:
                    cached_url, ts = _STREAM_CACHE[k]
                    if time.time() - ts < _CACHE_TTL:
                        return cached_url
                    else:
                        _STREAM_CACHE.pop(k, None)

    def _cache_and_return(res_url, extra_audio_url=None):
        if res_url:
            now_ts = time.time()
            with _STREAM_CACHE_LOCK:
                _STREAM_CACHE[(url_o_id, bool(solo_audio))] = (res_url, now_ts)
                _STREAM_CACHE[(original_input, bool(solo_audio))] = (res_url, now_ts)
                if extra_audio_url:
                    _EXTRA_AUDIO_CACHE[res_url] = (extra_audio_url, now_ts)
                else:
                    _EXTRA_AUDIO_CACHE.pop(res_url, None)
        return res_url

    from config_manager import get_ytdlp_extractor_args, get_ytdlp_clients_list
    from ui_mpv import log_playback
    ext_arg = get_ytdlp_extractor_args(override=metodo_override)

    # Deduplicar peticiones simultáneas idénticas (ej. reproductor + prefetch) para no duplicar yt-dlp.exe
    inflight_key = (url_o_id, bool(solo_audio), bool(preferir_hls), ext_arg)
    is_owner = False
    wait_event = None
    if not forzar_refresco:
        with _STREAM_CACHE_LOCK:
            for k in [(url_o_id, bool(solo_audio)), (original_input, bool(solo_audio))]:
                if k in _STREAM_CACHE:
                    cached_url, ts = _STREAM_CACHE[k]
                    if time.time() - ts < _CACHE_TTL:
                        return cached_url
            existing_ev = _INFLIGHT_STREAMS.get(inflight_key)
            if existing_ev is not None:
                wait_event = existing_ev
            else:
                wait_event = threading.Event()
                _INFLIGHT_STREAMS[inflight_key] = wait_event
                is_owner = True

    if not forzar_refresco and not is_owner and wait_event is not None:
        wait_event.wait(timeout=35)
        with _STREAM_CACHE_LOCK:
            for k in [(url_o_id, bool(solo_audio)), (original_input, bool(solo_audio))]:
                if k in _STREAM_CACHE:
                    cached_url, ts = _STREAM_CACHE[k]
                    if time.time() - ts < _CACHE_TTL:
                        return cached_url
        with _STREAM_CACHE_LOCK:
            if inflight_key not in _INFLIGHT_STREAMS:
                wait_event = threading.Event()
                _INFLIGHT_STREAMS[inflight_key] = wait_event
                is_owner = True

    def _finish_inflight():
        if is_owner and wait_event is not None:
            with _STREAM_CACHE_LOCK:
                if _INFLIGHT_STREAMS.get(inflight_key) is wait_event:
                    _INFLIGHT_STREAMS.pop(inflight_key, None)
            wait_event.set()

    try:
        custom_exe = get_external_ytdlp_exe()

        log_playback(f"[Streaming] Solicitando URL para '{original_input}' (solo_audio={solo_audio}, metodo={ext_arg})")

        if solo_audio:
            if preferir_hls:
                fmt = 'ba[protocol=m3u8_native]/234/233/ba/ba*/bestaudio/best[acodec!=none]/best'
            else:
                fmt = 'ba/ba*/bestaudio/best[acodec!=none]/18/best'
        else:
            if preferir_hls:
                fmt = 'bestvideo[height<=720][protocol=m3u8_native]+bestaudio[protocol=m3u8_native]/best[protocol=m3u8_native]/bestvideo[height<=720]+bestaudio/bestvideo+bestaudio/best[acodec!=none]'
            else:
                fmt = (
                    'best[acodec!=none][vcodec!=none]/'
                    'bestvideo[height<=720][vcodec^=avc1][protocol^=http]+bestaudio[protocol^=http]/'
                    'bestvideo[height<=720][vcodec!^=av01][protocol^=http]+bestaudio[protocol^=http]/'
                    'bestvideo[height<=720][protocol^=http]+bestaudio[protocol^=http]/'
                    'bestvideo[height<=720][vcodec^=avc1]+bestaudio/'
                    'bestvideo[height<=720][vcodec!^=av01]+bestaudio/'
                    'bestvideo[height<=720]+bestaudio/bestvideo+bestaudio/best[acodec!=none]'
                )

        if custom_exe:
            intentos_cmd = []
            ext_candidates = []
            if ext_arg:
                ext_candidates.append(ext_arg)
            for fallback_arg in [None, 'youtube:player_client=default,-android_vr']:
                if fallback_arg not in ext_candidates:
                    ext_candidates.append(fallback_arg)

            for arg in ext_candidates:
                cmd = [
                    custom_exe,
                    '-g',
                    '--no-playlist',
                    '-f', fmt,
                    '--no-warnings',
                    '--quiet',
                ]
                if arg:
                    cmd.extend(['--extractor-args', arg])
                cmd.append(url_o_id)
                intentos_cmd.append(cmd)

            for cmd in intentos_cmd:
                try:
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
                        urls = [u.strip() for u in res.stdout.strip().splitlines() if u.strip()]
                        if urls:
                            extra_aud = urls[1] if (not solo_audio and len(urls) >= 2) else None
                            log_playback(f"[Streaming] URL directa obtenida exitosamente via -g (streams={len(urls)}): {urls[0][:120]}...")
                            return _cache_and_return(urls[0], extra_aud)
                    else:
                        cmd_preview = " ".join([os.path.basename(cmd[0])] + cmd[1:])
                        err_info = res.stderr.strip()[:200] if res.stderr else "sin salida"
                        log_playback(f"[Streaming] Intento -g (rc={res.returncode}): {cmd_preview} -> {err_info}", level="DEBUG")
                except Exception as e_cmd:
                    log_playback(f"[Streaming] Excepción en intento -g: {e_cmd}", level="WARNING")

            intentos_json = []
            for arg in ext_candidates:
                cmd_json = [
                    custom_exe,
                    '--dump-single-json',
                    '--no-download',
                    '--no-warnings',
                    '--quiet',
                ]
                if arg:
                    cmd_json.extend(['--extractor-args', arg])
                cmd_json.append(url_o_id)
                intentos_json.append(cmd_json)

            for cmd_json in intentos_json:
                try:
                    res_json = subprocess.run(
                        cmd_json,
                        capture_output=True,
                        text=True,
                        encoding='utf-8',
                        errors='replace',
                        timeout=35,
                        env=get_clean_subprocess_env(),
                        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
                    )
                    if res_json.returncode == 0 and res_json.stdout.strip():
                        info = json.loads(res_json.stdout)
                        pri_url, ext_aud = _seleccionar_streams_desde_info(info, solo_audio=solo_audio, preferir_hls=preferir_hls)
                        if pri_url:
                            log_playback(f"[Streaming] URL obtenida via JSON (dual={bool(ext_aud)}): {pri_url[:120]}...")
                            return _cache_and_return(pri_url, ext_aud)
                except Exception as e_json:
                    log_playback(f"[Streaming] Excepción en intento dump-single-json: {e_json}", level="DEBUG")

        yt_dlp = _ensure_ytdlp()
        if yt_dlp:
            clients = get_ytdlp_clients_list(override=metodo_override)
            client_candidates = []
            if clients:
                client_candidates.append(clients)
            for fb in [None, ['android', 'ios', 'web']]:
                if fb not in client_candidates:
                    client_candidates.append(fb)

            for cl in client_candidates:
                ydl_opts = {
                    'quiet': True,
                    'no_warnings': True,
                }
                if cl:
                    ydl_opts['extractor_args'] = {'youtube': {'player_client': cl}}
                if solo_audio:
                    ydl_opts['format'] = fmt

                try:
                    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                        info = ydl.extract_info(url_o_id, download=False)
                        pri_url, ext_aud = _seleccionar_streams_desde_info(info, solo_audio=solo_audio, preferir_hls=preferir_hls)
                        if pri_url:
                            return _cache_and_return(pri_url, ext_aud)
                except Exception:
                    pass

        if url_o_id and str(url_o_id).startswith('http'):
            log_playback(f"[Streaming] Fallback final resiliente: pasando URL original '{url_o_id}' directamente a MPV", level="WARNING")
            return _cache_and_return(url_o_id)

        raise RuntimeError("No se pudo obtener el flujo directo multimedia para reproducir. El vídeo podría tener restricciones de YouTube o requerir actualización de componentes.")
    finally:
        _finish_inflight()
