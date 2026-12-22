# -*- mode: python ; coding: utf-8 -*-
import json
import os
import platform
import shutil
import sys
from PyInstaller.utils.hooks import collect_all

datas = []
binaries = []
hiddenimports = ['mpv']

# accessible_output2 para lectores de pantalla (NVDA, JAWS, VoiceOver)
try:
    tmp_ret = collect_all('accessible_output2')
    datas += tmp_ret[0]
    binaries += tmp_ret[1]
    hiddenimports += tmp_ret[2]
except Exception:
    pass

# Certificados CA de certifi para llamadas HTTPS (Innertube, actualizaciones) en macOS empaquetado
try:
    from PyInstaller.utils.hooks import collect_data_files
    datas += collect_data_files('certifi')
    hiddenimports.append('certifi')
except Exception:
    pass

# Catálogos de traducción de wxWidgets (soporte de idioma español)
import wx
wx_locale_dir = os.path.join(os.path.dirname(wx.__file__), 'locale')
if os.path.exists(wx_locale_dir):
    datas.append((wx_locale_dir, os.path.join('wx', 'locale')))

if sys.platform == 'darwin':
    arch = (platform.machine() or '').lower()
    brew_prefixes = ['/opt/homebrew', '/usr/local'] if arch in ('arm64', 'aarch64') else ['/usr/local', '/opt/homebrew']

    # Empaquetar libmpv para macOS (PyInstaller/macholib resuelve sus dylibs dependientes)
    mpv_lib_found = None
    for pref in brew_prefixes + ['/opt/local']:
        for cand in (
            os.path.join(pref, 'lib', 'libmpv.2.dylib'),
            os.path.join(pref, 'lib', 'libmpv.dylib'),
            os.path.join(pref, 'opt', 'mpv', 'lib', 'libmpv.2.dylib'),
            os.path.join(pref, 'opt', 'mpv', 'lib', 'libmpv.dylib'),
        ):
            if os.path.isfile(cand):
                mpv_lib_found = os.path.realpath(cand)
                break
        if mpv_lib_found:
            break
    if mpv_lib_found:
        binaries.append((mpv_lib_found, '.'))
    # Si se prepararon dylibs auxiliares en resources/mpv/ (ej. build Intel x86_64 desde IINA), empaquetarlas en Frameworks
    mac_mpv_dir = os.path.join(os.getcwd(), 'resources', 'mpv')
    if os.path.isdir(mac_mpv_dir):
        for fname in os.listdir(mac_mpv_dir):
            if fname.endswith('.dylib'):
                binaries.append((os.path.realpath(os.path.join(mac_mpv_dir, fname)), '.'))

    # Empaquetar ffmpeg directamente en Frameworks ('.') junto a sus dylibs;
    # yt-dlp_macos se incluye en resources/bin/yt-dlp_macos.zip como recurso inmutable
    # para no corromper su archivo PKG embebido de PyInstaller al firmar el bundle.
    ffmpeg_bin = None
    for cand in ([os.path.join(os.getcwd(), 'bin', 'ffmpeg')] + [os.path.join(p, 'bin', 'ffmpeg') for p in brew_prefixes] + [shutil.which('ffmpeg')]):
        if cand and os.path.isfile(cand):
            ffmpeg_bin = os.path.realpath(cand)
            break
    if ffmpeg_bin:
        binaries.append((ffmpeg_bin, '.'))

    # Recursos, documentación y metadatos dentro del bundle .app
    if os.path.isdir('docs'):
        datas.append(('docs', 'docs'))
    if os.path.isdir('resources'):
        for root, dirs, files in os.walk('resources'):
            dirs[:] = [d for d in dirs if d.lower() != 'vlc']
            for f in files:
                if f.lower().endswith(('.dll', '.exe', '.dylib')):
                    continue
                src_f = os.path.join(root, f)
                datas.append((src_f, root))
    for meta in ('version.json', 'CHANGELOG.md', 'ultimos_cambios.txt'):
        if os.path.isfile(meta):
            datas.append((meta, '.'))

a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'yt_dlp',
        'static_ffmpeg',
        'pip',
        'setuptools',
        'distutils',
        'tkinter',
        'test',
        'unittest',
    ],
    noarchive=False,
    optimize=0,
)

if sys.platform.startswith('win'):
    # Excluir librerías de runtime C++ de la carpeta temporal _MEI...
    # Esto obliga a Windows y a los hooks de JAWS (AceHook.dll) a usar las DLLs del sistema (System32),
    # evitando bloqueos y errores de 'Failed to remove temporary directory' al salir.
    a.binaries = [x for x in a.binaries if not x[0].upper().startswith(('MSVCP140', 'VCRUNTIME140'))]

pyz = PYZ(a.pure)

if sys.platform == 'darwin':
    app_version = '1.6.12'
    try:
        with open('version.json', 'r', encoding='utf-8') as vf:
            app_version = json.load(vf).get('version', app_version)
    except Exception:
        pass

    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name='YouTubeDownloader',
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        name='YouTubeDownloader',
    )
    app = BUNDLE(
        coll,
        name='YouTubeDownloader.app',
        icon=None,
        bundle_identifier='com.joseonce.youtubedownloader',
        version=app_version,
        info_plist={
            'NSHighResolutionCapable': True,
            'CFBundleDisplayName': 'Descargador de YouTube',
            'CFBundleShortVersionString': app_version,
            'CFBundleVersion': app_version,
        },
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name='YouTubeDownloader',
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=True,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
    )
