"""
Módulo de gestión de configuración, rutas del sistema y parámetros de sesión/cookies.
"""

import json
import os
import platform
import shutil
import ssl
import subprocess
import sys
import urllib.request
import webbrowser

IS_MACOS = (sys.platform == 'darwin')
IS_WINDOWS = sys.platform.startswith('win')


DEFAULT_CONFIG = {
    'destino_dir': '',
    'destino_music_dir': '',
    'formato_idx': 0,
    'formato_key': 'video_best',
    'engine_idx': 0,
    'search_type_idx': 0,
    'max_results': 25,
    'volumen': 80,
    'repetir_reproductor': False,
    'aleatorio_reproductor': False,
    'reproducir_con_video': True,
    'velocidad_reproduccion': 1.0,
    'normalizar_volumen_reproductor': False,
    'reproductor_ventana_independiente': True,
    'cerrar_reproductor_al_finalizar': False,
    'audio_output_device': '',      # Identificador GUID de dispositivo libvlc ('', o {0.0.0...})
    'audio_output_device_name': '', # Nombre descriptivo del dispositivo de salida
    'abrir_carpeta_al_terminar': False,
    'preguntar_abrir_carpeta': True,
    'confirmar_eliminar_favorito': True,
    'sonido_espera_descarga': True,  # Sonido de espera periódico durante la descarga
    'modo_locuciones': 'auto',       # 'auto' (solo con lector activo), 'siempre', 'desactivado'
    'metodo_extraccion_ytdlp': 'rapido', # 'rapido', 'extendido', 'default'
    'ultimo_check_ytdlp': 0,        # Timestamp del último chequeo silencioso
    'caratula_modo': 'incrustada',   # 'incrustada', 'incrustada_y_jpg', 'solo_jpg', 'ninguna'
}

ENGINES_MAP = {
    0: ('ytsearch', 'YouTube'),
    1: ('scsearch', 'SoundCloud'),
    2: ('bcsearch', 'Bandcamp'),
    3: ('bilisearch', 'Bilibili'),
}

FORMATOS_TODOS = [
    ('video_best', "Vídeo (Mejor calidad MP4)"),
    ('video_original', "Vídeo (Formato original)"),
    ('audio_original', "Audio (Formato original)"),
    ('audio_mp3_192', "Audio MP3 (192 kbps - Estándar)"),
    ('audio_mp3_320', "Audio MP3 (320 kbps - Alta fidelidad)"),
    ('audio_m4a', "Audio M4A (Original AAC)"),
    ('audio_flac', "Audio FLAC (Sin pérdida)"),
    ('audio_wav', "Audio WAV (PCM sin comprimir)"),
]

FORMATOS_SOLO_AUDIO = [
    ('audio_original', "Audio (Formato original)"),
    ('audio_mp3_192', "Audio MP3 (192 kbps - Estándar)"),
    ('audio_mp3_320', "Audio MP3 (320 kbps - Alta fidelidad)"),
    ('audio_m4a', "Audio M4A (Original AAC)"),
    ('audio_flac', "Audio FLAC (Sin pérdida)"),
    ('audio_wav', "Audio WAV (PCM sin comprimir)"),
]

FORMATOS_MAP = {i: f[0] for i, f in enumerate(FORMATOS_TODOS)}

MODOS_CARATULA = [
    ('incrustada', "Incrustada en el archivo de audio"),
    ('incrustada_y_jpg', "Incrustada y archivo .jpg"),
    ('solo_jpg', "Solo archivo .jpg"),
    ('ninguna', "Sin carátula"),
]

METODOS_EXTRACCION = {
    'rapido': {
        'id': 'rapido',
        'nombre': 'Rápido / Estándar (Recomendado)',
        'extractor_args': 'youtube:player_client=default,-android_vr',
        'clients_list': ['default', '-android_vr'],
    },
    'extendido': {
        'id': 'extendido',
        'nombre': 'Compatibilidad extendida (VisionOS, TV - directos finalizados)',
        'extractor_args': 'youtube:player_client=android,web,ios,visionos,tv',
        'clients_list': ['android', 'web', 'ios', 'visionos', 'tv'],
    },
    'default': {
        'id': 'default',
        'nombre': 'Predeterminado de yt-dlp (sin restricciones)',
        'extractor_args': None,
        'clients_list': None,
    }
}

METODOS_EXTRACCION_LIST = ['rapido', 'extendido', 'default']


def get_ytdlp_extractor_args(override=None):
    """Retorna el argumento --extractor-args según la configuración o un override explícito."""
    if override and override in METODOS_EXTRACCION:
        return METODOS_EXTRACCION[override]['extractor_args']
    cfg = cargar_configuracion()
    metodo = cfg.get('metodo_extraccion_ytdlp', 'rapido')
    return METODOS_EXTRACCION.get(metodo, METODOS_EXTRACCION['rapido'])['extractor_args']


def get_ytdlp_clients_list(override=None):
    """Retorna la lista de clientes para la librería yt_dlp según la configuración o un override explícito."""
    if override and override in METODOS_EXTRACCION:
        return METODOS_EXTRACCION[override]['clients_list']
    cfg = cargar_configuracion()
    metodo = cfg.get('metodo_extraccion_ytdlp', 'rapido')
    return METODOS_EXTRACCION.get(metodo, METODOS_EXTRACCION['rapido'])['clients_list']



def get_arch():
    """Retorna la arquitectura normalizada del sistema ('arm64', 'x86_64', etc.)."""
    m = (platform.machine() or '').lower()
    if m in ('arm64', 'aarch64'):
        return 'arm64'
    if m in ('x86_64', 'amd64'):
        return 'x86_64'
    return m or 'unknown'


def get_exe_name(base_name: str) -> str:
    """Añade extensión .exe únicamente en Windows."""
    if IS_WINDOWS and not base_name.lower().endswith('.exe'):
        return f"{base_name}.exe"
    return base_name


def init_wx_spanish_locale(app):
    """Inicializa el locale español en wxWidgets buscando catálogos de traducción en Windows y macOS."""
    import wx
    if not app or getattr(app, '_locale_initialized', False):
        return getattr(app, 'locale', None)
    try:
        possible_dirs = []
        if getattr(sys, 'frozen', False):
            for root in _get_bundle_resources_dirs():
                possible_dirs.append(os.path.join(root, 'wx', 'locale'))
                possible_dirs.append(os.path.join(root, 'locale'))
        else:
            try:
                possible_dirs.append(os.path.join(os.path.dirname(wx.__file__), 'locale'))
            except Exception:
                pass
        for d in possible_dirs:
            if d and os.path.exists(d):
                wx.Locale.AddCatalogLookupPathPrefix(d)
        app.locale = wx.Locale(wx.LANGUAGE_SPANISH)
        if not app.locale.IsOk():
            app.locale = wx.Locale(wx.LANGUAGE_SPANISH_MODERN)
        if not app.locale.IsOk():
            app.locale = wx.Locale(wx.LANGUAGE_DEFAULT)
        app.locale.AddCatalog('wxstd')
    except Exception:
        app.locale = None
    app._locale_initialized = True
    return app.locale


def get_base_dir():
    """Retorna el directorio base de la aplicación (carpeta del ejecutable o script principal)."""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _get_bundle_parent_dir():
    """En paquetes .app de macOS retorna la carpeta que contiene el .app; en otros casos get_base_dir()."""
    base = get_base_dir()
    if IS_MACOS and getattr(sys, 'frozen', False):
        norm = os.path.normpath(base)
        parts = norm.split(os.sep)
        # .../YouTubeDownloader.app/Contents/MacOS -> padre del .app
        if len(parts) >= 3 and parts[-1] == 'MacOS' and parts[-2] == 'Contents' and parts[-3].endswith('.app'):
            return os.path.dirname(os.path.join(os.sep, *parts[:-2]) if norm.startswith(os.sep) else os.path.join(*parts[:-2]))
    return base


def _get_bundle_resources_dirs():
    """Retorna rutas candidatas de solo lectura dentro del paquete compilado (PyInstaller / .app)."""
    dirs = []
    meipass = getattr(sys, '_MEIPASS', None)
    if meipass:
        dirs.append(meipass)
    base = get_base_dir()
    if IS_MACOS and getattr(sys, 'frozen', False):
        contents_dir = os.path.abspath(os.path.join(base, '..'))
        dirs.extend([
            os.path.join(contents_dir, 'Resources'),
            os.path.join(contents_dir, 'Frameworks'),
            _get_bundle_parent_dir(),
        ])
    dirs.append(base)
    seen = []
    for d in dirs:
        if d and d not in seen:
            seen.append(d)
    return seen


def get_user_data_root():
    """
    Retorna la raíz donde escribir datos persistentes (configuración, favoritos, logs, binarios actualizados).
    - Windows y ejecución desde código fuente: carpeta base de la app (portable).
    - macOS empaquetado (.app): ~/Library/Application Support/YouTubeDownloader (o modo portable si ya existe config escribible junto al .app).
    """
    if IS_MACOS and getattr(sys, 'frozen', False):
        portable_parent = _get_bundle_parent_dir()
        portable_cfg = os.path.join(portable_parent, 'config')
        if os.path.isdir(portable_cfg) and os.access(portable_cfg, os.W_OK):
            return portable_parent
        app_sup = os.path.join(os.path.expanduser('~'), 'Library', 'Application Support', 'YouTubeDownloader')
        try:
            os.makedirs(app_sup, exist_ok=True)
        except Exception:
            pass
        return app_sup
    return get_base_dir()


def get_config_dir():
    """Retorna la ruta al directorio de configuración y favoritos."""
    path = os.path.join(get_user_data_root(), 'config')
    os.makedirs(path, exist_ok=True)
    return path


def get_config_file_path():
    """Retorna la ruta al archivo config.json dentro de la carpeta config."""
    return os.path.join(get_config_dir(), 'config.json')


def get_bin_dir():
    """Retorna la ruta al directorio bin para yt-dlp y ejecutables auxiliares."""
    path = os.path.join(get_user_data_root(), 'bin')
    try:
        os.makedirs(path, exist_ok=True)
    except Exception:
        pass
    return path


def get_docs_dir():
    """Retorna la ruta al directorio docs donde residen manuales y documentación."""
    for root in _get_bundle_resources_dirs():
        cand = os.path.join(root, 'docs')
        if os.path.isdir(cand):
            return cand
    path = os.path.join(get_user_data_root(), 'docs')
    try:
        os.makedirs(path, exist_ok=True)
    except Exception:
        pass
    return path


def get_resources_dir():
    """Retorna la ruta al directorio resources donde residen librerías y recursos externos."""
    for root in _get_bundle_resources_dirs():
        cand = os.path.join(root, 'resources')
        if os.path.isdir(cand):
            return cand
    path = os.path.join(get_user_data_root(), 'resources')
    try:
        os.makedirs(path, exist_ok=True)
    except Exception:
        pass
    return path


def get_app_data_dir():
    """Retorna una carpeta escribible bin/ para guardar binarios actualizados."""
    bin_dir = get_bin_dir()
    if os.path.isdir(bin_dir) and os.access(bin_dir, os.W_OK):
        return bin_dir
    if IS_MACOS:
        app_dir = os.path.join(os.path.expanduser('~'), 'Library', 'Application Support', 'YouTubeDownloader', 'bin')
    else:
        base = os.getenv('LOCALAPPDATA') or os.path.expanduser('~')
        app_dir = os.path.join(base, 'YouTubeDownloader', 'bin')
    os.makedirs(app_dir, exist_ok=True)
    return app_dir


def _iter_extra_tool_dirs():
    """Directorios adicionales donde buscar herramientas auxiliares según SO y arquitectura."""
    dirs = [get_bin_dir(), get_app_data_dir()]
    for root in _get_bundle_resources_dirs():
        dirs.append(os.path.join(root, 'bin'))
        dirs.append(root)
    if IS_MACOS:
        if get_arch() == 'arm64':
            dirs.extend(['/opt/homebrew/bin', '/usr/local/bin', '/opt/local/bin'])
        else:
            dirs.extend(['/usr/local/bin', '/opt/homebrew/bin', '/opt/local/bin'])
    else:
        base_appdata = os.getenv('LOCALAPPDATA') or os.path.expanduser('~')
        dirs.extend([
            os.path.join(base_appdata, 'YouTubeDownloader', 'bin'),
            os.path.join(base_appdata, 'YouTubeDownloader'),
        ])
    seen = []
    for d in dirs:
        if d and d not in seen:
            seen.append(d)
    return seen


def _ensure_bundled_ytdlp_extracted():
    """En macOS extrae yt-dlp_macos desde resources/bin/yt-dlp_macos.zip a carpeta escribible del usuario."""
    if not IS_MACOS:
        return None
    target_name = get_exe_name('yt-dlp')
    writable_dirs = []
    for d in (get_bin_dir(), get_app_data_dir()):
        if d and d not in writable_dirs:
            writable_dirs.append(d)
    for wd in writable_dirs:
        cand = os.path.join(wd, target_name)
        if os.path.isfile(cand):
            return cand

    zip_path = None
    for root in _get_bundle_resources_dirs():
        for rel in (os.path.join('resources', 'bin', 'yt-dlp_macos.zip'), os.path.join('bin', 'yt-dlp_macos.zip')):
            cand_zip = os.path.join(root, rel)
            if os.path.isfile(cand_zip):
                zip_path = cand_zip
                break
        if zip_path:
            break
    if not zip_path:
        return None

    dest_dir = get_app_data_dir()
    dest_exe = os.path.join(dest_dir, target_name)
    tmp_exe = f"{dest_exe}.{os.getpid()}.tmp"
    try:
        import zipfile
        os.makedirs(dest_dir, exist_ok=True)
        with zipfile.ZipFile(zip_path, 'r') as zf:
            members = [m for m in zf.infolist() if not m.is_dir()]
            if not members:
                return None
            target_member = next(
                (m for m in members if os.path.basename(m.filename) in ('yt-dlp', 'yt-dlp_macos')),
                max(members, key=lambda m: m.file_size),
            )
            with zf.open(target_member, 'r') as src, open(tmp_exe, 'wb') as dst:
                shutil.copyfileobj(src, dst)
        os.chmod(tmp_exe, 0o755)
        os.replace(tmp_exe, dest_exe)
        return dest_exe
    except Exception:
        try:
            if os.path.exists(tmp_exe):
                os.remove(tmp_exe)
        except Exception:
            pass
        return None


def get_ca_bundle_path():
    """
    Resuelve un archivo de certificados CA válido para HTTPS en entornos congelados
    (especialmente macOS .app donde la ruta compilada de OpenSSL no existe en el equipo destino).
    """
    env_ca = (os.environ.get('SSL_CERT_FILE') or '').strip()
    if env_ca and os.path.isfile(env_ca):
        return env_ca
    try:
        import certifi
        cpath = certifi.where()
        if cpath and os.path.isfile(cpath):
            return cpath
    except Exception:
        pass
    for cand in ('/etc/ssl/cert.pem', '/etc/ssl/certs/ca-certificates.crt'):
        if os.path.isfile(cand):
            return cand
    return None


def configure_ssl_certs():
    """Configura SSL_CERT_FILE / REQUESTS_CA_BUNDLE al arranque para evitar fallos SSL en macOS .app."""
    ca_path = get_ca_bundle_path()
    if ca_path:
        os.environ.setdefault('SSL_CERT_FILE', ca_path)
        os.environ.setdefault('REQUESTS_CA_BUNDLE', ca_path)
    return ca_path


def get_ssl_context():
    """Retorna un SSLContext configurado con el almacén CA empaquetado o del sistema."""
    ca_path = get_ca_bundle_path()
    if ca_path:
        try:
            return ssl.create_default_context(cafile=ca_path)
        except Exception:
            pass
    return ssl.create_default_context()


def urlopen_with_ssl(req, timeout=10, urlopen_fn=None):
    """Abre una petición urllib usando get_ssl_context() con compatibilidad para mocks en pruebas."""
    fn = urlopen_fn or urllib.request.urlopen
    ctx = get_ssl_context()
    try:
        return fn(req, timeout=timeout, context=ctx)
    except TypeError:
        return fn(req, timeout=timeout)


def get_clean_subprocess_env():
    """Retorna copia de os.environ libre de variables PyInstaller/Python y DYLD de la app congelada."""
    env = os.environ.copy()
    for key in list(env.keys()):
        if key.startswith('_PYI_') or key in (
            '_MEIPASS2', 'PYTHONHOME', 'PYTHONPATH',
            'PYTHONEXECUTABLE', 'PYTHONNOUSERSITE', 'PYTHONSTARTUP', '__PYVENV_LAUNCHER__',
        ):
            env.pop(key, None)

    if IS_MACOS:
        mac_sep = ':'
        bundle_roots = [os.path.normpath(r).replace('\\', '/') for r in _get_bundle_resources_dirs() if r]
        meipass = getattr(sys, '_MEIPASS', None)
        if meipass:
            bundle_roots.append(os.path.normpath(meipass).replace('\\', '/'))
        for var in ('DYLD_LIBRARY_PATH', 'DYLD_FALLBACK_LIBRARY_PATH', 'DYLD_FRAMEWORK_PATH', 'LD_LIBRARY_PATH'):
            val = env.get(var)
            if not val:
                continue
            kept = []
            for entry in val.split(mac_sep):
                if not entry:
                    continue
                norm_e = entry.replace('\\', '/').rstrip('/')
                is_bundle_dir = (
                    '.app/Contents/' in norm_e or
                    norm_e.endswith('.app/Contents') or
                    'resources/mpv' in norm_e or
                    any(norm_e == r.rstrip('/') or norm_e.startswith(r.rstrip('/') + '/') for r in bundle_roots)
                )
                if not is_bundle_dir:
                    kept.append(entry)
            if kept:
                env[var] = mac_sep.join(kept)
            else:
                env.pop(var, None)
        if env.get('DYLD_INSERT_LIBRARIES'):
            env.pop('DYLD_INSERT_LIBRARIES', None)
    return env


def get_external_ytdlp_exe():
    """Retorna la ruta al binario yt-dlp buscando en bin/, paquete, datos de usuario y PATH."""
    if IS_MACOS:
        extracted = _ensure_bundled_ytdlp_extracted()
        if extracted and os.path.isfile(extracted):
            return extracted

    candidates_names = [get_exe_name('yt-dlp')]
    if IS_MACOS:
        candidates_names.append('yt-dlp_macos')

    for folder in _iter_extra_tool_dirs():
        for name in candidates_names:
            cand = os.path.join(folder, name)
            if os.path.isfile(cand):
                if not IS_WINDOWS and not os.access(cand, os.X_OK):
                    try:
                        os.chmod(cand, 0o755)
                    except Exception:
                        pass
                return cand

    sys_exe = shutil.which('yt-dlp') or (shutil.which('yt-dlp.exe') if IS_WINDOWS else None)
    if sys_exe and os.path.isfile(sys_exe):
        return sys_exe

    return None


def get_ffmpeg_dir():
    """Retorna el directorio donde se encuentra ffmpeg (bin/, paquete, Homebrew/PATH o static_ffmpeg)."""
    ffmpeg_name = get_exe_name('ffmpeg')
    for folder in _iter_extra_tool_dirs():
        cand = os.path.join(folder, ffmpeg_name)
        if os.path.isfile(cand):
            if not IS_WINDOWS and not os.access(cand, os.X_OK):
                try:
                    os.chmod(cand, 0o755)
                except Exception:
                    pass
            return folder

    sys_ffmpeg = shutil.which('ffmpeg')
    if sys_ffmpeg:
        return os.path.dirname(sys_ffmpeg)

    try:
        import static_ffmpeg
        static_ffmpeg.add_paths()
        st_ffmpeg = shutil.which('ffmpeg')
        if st_ffmpeg:
            return os.path.dirname(st_ffmpeg)
    except Exception:
        pass

    return None


def abrir_manual_usuario():
    """Abre el manual de usuario en formato web (manual.html) en el navegador predeterminado."""
    docs_dir = get_docs_dir()
    html_path = os.path.join(docs_dir, 'manual.html')
    md_path = os.path.join(docs_dir, 'manual.md')

    if os.path.isfile(html_path):
        webbrowser.open(f"file:///{os.path.abspath(html_path).replace(os.sep, '/')}")
        return True
    elif os.path.isfile(md_path):
        webbrowser.open(f"file:///{os.path.abspath(md_path).replace(os.sep, '/')}")
        return True
    return False


def abrir_atajos_teclado():
    """Abre la guía rápida de atajos de teclado en el navegador predeterminado."""
    docs_dir = get_docs_dir()
    html_path = os.path.join(docs_dir, 'atajos.html')
    md_path = os.path.join(docs_dir, 'atajos.md')

    if os.path.isfile(html_path):
        webbrowser.open(f"file:///{os.path.abspath(html_path).replace(os.sep, '/')}")
        return True
    elif os.path.isfile(md_path):
        webbrowser.open(f"file:///{os.path.abspath(md_path).replace(os.sep, '/')}")
        return True
    return False


def cargar_configuracion():
    """Carga la configuración persistente desde config/config.json."""
    cfg_path = get_config_file_path()
    legacy_cfg_path = os.path.join(get_base_dir(), 'config.json')
    config = dict(DEFAULT_CONFIG)

    user_home = os.path.expanduser("~")
    downloads_dir = os.path.join(user_home, "Downloads")
    if not os.path.exists(downloads_dir):
        downloads_dir = user_home
    config['destino_dir'] = downloads_dir

    if os.path.isfile(cfg_path):
        try:
            with open(cfg_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                if isinstance(data, dict):
                    config.update(data)
        except Exception:
            pass
    elif os.path.isfile(legacy_cfg_path):
        try:
            with open(legacy_cfg_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                if isinstance(data, dict):
                    config.update(data)
            guardar_configuracion(config)
        except Exception:
            pass

    if not config.get('destino_dir') or not str(config['destino_dir']).strip():
        config['destino_dir'] = downloads_dir
    config['destino_music_dir'] = str(config.get('destino_music_dir') or '').strip()

    # Sincronización y migración retrocompatible de formato_key y formato_idx
    if 'formato_key' not in config:
        old_map = {
            0: 'video_best',
            1: 'audio_mp3_192',
            2: 'audio_mp3_320',
            3: 'audio_m4a',
            4: 'audio_flac',
            5: 'audio_wav',
        }
        old_idx = config.get('formato_idx', 0)
        config['formato_key'] = old_map.get(old_idx, 'video_best')

    # Garantizar que formato_idx corresponda con formato_key en FORMATOS_TODOS
    cur_k = config.get('formato_key', 'video_best')
    for idx, (k, _) in enumerate(FORMATOS_TODOS):
        if k == cur_k:
            config['formato_idx'] = idx
            break

    return config


def guardar_configuracion(config_dict):
    """Guarda la configuración persistente en config/config.json."""
    cfg_path = get_config_file_path()
    try:
        # Mantener sincronizados formato_idx y formato_key
        if 'formato_idx' in config_dict and 0 <= config_dict['formato_idx'] < len(FORMATOS_TODOS):
            idx = config_dict['formato_idx']
            config_dict['formato_key'] = FORMATOS_TODOS[idx][0]
        elif 'formato_key' in config_dict:
            cur_k = config_dict['formato_key']
            for idx, (k, _) in enumerate(FORMATOS_TODOS):
                if k == cur_k:
                    config_dict['formato_idx'] = idx
                    break

        with open(cfg_path, 'w', encoding='utf-8') as f:
            json.dump(config_dict, f, indent=2, ensure_ascii=False)
        return True
    except Exception:
        return False


def get_cookie_args(cfg=None):
    """Retorna los argumentos de línea de comandos para cookies en yt-dlp.exe."""
    return []


def get_cookie_ydl_opts(cfg=None):
    """Retorna opciones de cookies para la API python de yt-dlp."""
    return {}

