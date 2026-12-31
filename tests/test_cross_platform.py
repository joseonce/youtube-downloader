"""
Pruebas multiplataforma (Windows vs macOS arm64 / x86_64) para rutas, binarios, audio, accesibilidad y actualizador.
"""
import os
import sys
import tempfile
from unittest.mock import patch, MagicMock

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)


def test_config_paths_windows_vs_macos_architectures():
    import config_manager

    with tempfile.TemporaryDirectory() as tmp:
        # 1. Windows portable: config y bin dentro de la carpeta del ejecutable
        fake_win_exe = os.path.join(tmp, 'win_dist', 'YouTubeDownloader.exe')
        os.makedirs(os.path.dirname(fake_win_exe), exist_ok=True)
        with patch.object(config_manager, 'IS_WINDOWS', True), \
             patch.object(config_manager, 'IS_MACOS', False), \
             patch.object(sys, 'platform', 'win32'), \
             patch.object(sys, 'frozen', True, create=True), \
             patch.object(sys, 'executable', fake_win_exe):
            assert config_manager.get_exe_name('yt-dlp') == 'yt-dlp.exe'
            assert config_manager.get_exe_name('ffmpeg') == 'ffmpeg.exe'
            assert config_manager.get_user_data_root() == os.path.dirname(fake_win_exe)
            assert config_manager.get_config_dir() == os.path.join(os.path.dirname(fake_win_exe), 'config')

        # 2. macOS empaquetado (.app) en arm64 (Apple Silicon): datos escribibles en Application Support y Homebrew /opt/homebrew/bin
        fake_mac_exe = os.path.join(tmp, 'Applications', 'YouTubeDownloader.app', 'Contents', 'MacOS', 'YouTubeDownloader')
        fake_mac_res = os.path.join(tmp, 'Applications', 'YouTubeDownloader.app', 'Contents', 'Resources')
        os.makedirs(os.path.dirname(fake_mac_exe), exist_ok=True)
        os.makedirs(os.path.join(fake_mac_res, 'docs'), exist_ok=True)
        fake_home = os.path.join(tmp, 'home_arm')
        os.makedirs(fake_home, exist_ok=True)

        with patch.object(config_manager, 'IS_WINDOWS', False), \
             patch.object(config_manager, 'IS_MACOS', True), \
             patch.object(sys, 'platform', 'darwin'), \
             patch.object(sys, 'frozen', True, create=True), \
             patch.object(sys, 'executable', fake_mac_exe), \
             patch('config_manager.platform.machine', return_value='arm64'), \
             patch('config_manager.os.path.expanduser', return_value=fake_home):
            assert config_manager.get_arch() == 'arm64'
            assert config_manager.get_exe_name('yt-dlp') == 'yt-dlp'
            expected_sup = os.path.join(fake_home, 'Library', 'Application Support', 'YouTubeDownloader')
            assert config_manager.get_user_data_root() == expected_sup
            assert config_manager.get_config_dir() == os.path.join(expected_sup, 'config')
            assert config_manager.get_docs_dir() == os.path.join(fake_mac_res, 'docs')
            tool_dirs = config_manager._iter_extra_tool_dirs()
            assert tool_dirs.index('/opt/homebrew/bin') < tool_dirs.index('/usr/local/bin')

        # 3. macOS Intel (x86_64): prioriza /usr/local/bin sobre /opt/homebrew/bin
        with patch.object(config_manager, 'IS_WINDOWS', False), \
             patch.object(config_manager, 'IS_MACOS', True), \
             patch.object(sys, 'platform', 'darwin'), \
             patch('config_manager.platform.machine', return_value='x86_64'):
            assert config_manager.get_arch() == 'x86_64'
            tool_dirs = config_manager._iter_extra_tool_dirs()
            assert tool_dirs.index('/usr/local/bin') < tool_dirs.index('/opt/homebrew/bin')


def test_updater_platform_urls_and_streaming_nightly():
    import updater
    import streaming

    data = {
        "version": "9.9.9",
        "url": "https://example.com/YouTubeDownloader.zip",
        "mac_arm64_url": "https://example.com/YouTubeDownloader-macOS-arm64.zip",
        "mac_x86_64_url": "https://example.com/YouTubeDownloader-macOS-x86_64.zip",
    }

    with patch.object(sys, 'platform', 'darwin'), patch('updater.platform.machine', return_value='arm64'):
        assert updater.get_platform_update_url(data) == data['mac_arm64_url']
    with patch.object(sys, 'platform', 'darwin'), patch('updater.platform.machine', return_value='x86_64'):
        assert updater.get_platform_update_url(data) == data['mac_x86_64_url']
    with patch.object(sys, 'platform', 'win32'):
        assert updater.get_platform_update_url(data) == data['url']

    # Sin URL específica para macOS, check_for_app_update no debe ofrecer ZIP de Windows en Mac
    win_only_json = '{"version": "9.9.9", "url": "https://example.com/YouTubeDownloader.zip"}'
    fake_resp = MagicMock()
    fake_resp.status = 200
    fake_resp.read.return_value = win_only_json.encode('utf-8')
    fake_resp.__enter__ = lambda s: s
    fake_resp.__exit__ = lambda s, *a: None
    with patch.object(sys, 'platform', 'darwin'), \
         patch('updater.platform.machine', return_value='arm64'), \
         patch('updater.urllib.request.urlopen', return_value=fake_resp):
        assert updater.check_for_app_update() is None

    # Nightly URL en streaming debe usar yt-dlp_macos en Darwin y yt-dlp.exe en Windows
    nightly_resp = MagicMock()
    nightly_resp.status = 200
    nightly_resp.read.return_value = b'{"tag_name": "2026.12.18", "published_at": "2026-12-18"}'
    nightly_resp.__enter__ = lambda s: s
    nightly_resp.__exit__ = lambda s, *a: None
    with patch.object(sys, 'platform', 'darwin'), \
         patch('streaming.urllib.request.urlopen', return_value=nightly_resp):
        info_mac = streaming.check_nightly_version()
        assert info_mac['download_url'].endswith('/yt-dlp_macos')
    with patch.object(sys, 'platform', 'win32'), \
         patch('streaming.urllib.request.urlopen', return_value=nightly_resp):
        info_win = streaming.check_nightly_version()
        assert info_win['download_url'].endswith('/yt-dlp.exe')


def test_cross_platform_open_and_sound_fallback():
    import media_utils
    import sound_manager

    with patch.object(sys, 'platform', 'darwin'), \
         patch('media_utils.subprocess.Popen') as mock_popen:
        media_utils.abrir_archivo_o_carpeta('/tmp/musica')
        mock_popen.assert_called_once()
        assert mock_popen.call_args[0][0] == ['open', '/tmp/musica']

    with patch.object(sys, 'platform', 'darwin'), \
         patch.object(sound_manager, 'winsound', None), \
         patch('sound_manager._get_mpv_for_sound', return_value=None), \
         patch('sound_manager.subprocess.Popen') as mock_afplay:
        sound_manager._play_mpv_sound_file('/tmp/espera.wav', '')
        mock_afplay.assert_called_once()
        assert mock_afplay.call_args[0][0] == ['afplay', '/tmp/espera.wav']


def test_macos_bundled_ytdlp_extraction_and_update_target():
    import zipfile
    import config_manager
    import streaming

    with tempfile.TemporaryDirectory() as tmp:
        fake_mac_exe = os.path.join(tmp, 'Applications', 'YouTubeDownloader.app', 'Contents', 'MacOS', 'YouTubeDownloader')
        fake_res_bin = os.path.join(tmp, 'Applications', 'YouTubeDownloader.app', 'Contents', 'Resources', 'resources', 'bin')
        fake_fw_bin = os.path.join(tmp, 'Applications', 'YouTubeDownloader.app', 'Contents', 'Frameworks', 'bin')
        os.makedirs(os.path.dirname(fake_mac_exe), exist_ok=True)
        os.makedirs(fake_res_bin, exist_ok=True)
        os.makedirs(fake_fw_bin, exist_ok=True)

        zip_bundle = os.path.join(fake_res_bin, 'yt-dlp_macos.zip')
        with zipfile.ZipFile(zip_bundle, 'w') as zf:
            zf.writestr('yt-dlp', b'#!/bin/sh\necho 2026.12.19\n')

        fake_home = os.path.join(tmp, 'home')
        os.makedirs(fake_home, exist_ok=True)

        with patch.object(config_manager, 'IS_WINDOWS', False), \
             patch.object(config_manager, 'IS_MACOS', True), \
             patch.object(streaming, 'IS_MACOS', True, create=True), \
             patch.object(sys, 'platform', 'darwin'), \
             patch.object(sys, 'frozen', True, create=True), \
             patch.object(sys, 'executable', fake_mac_exe), \
             patch('config_manager.os.path.expanduser', return_value=fake_home):
            extracted = config_manager.get_external_ytdlp_exe()
            expected_user_bin = os.path.join(fake_home, 'Library', 'Application Support', 'YouTubeDownloader', 'bin', 'yt-dlp')
            assert extracted == expected_user_bin
            assert os.path.isfile(extracted)
            with open(extracted, 'rb') as f:
                assert b'2026.12.19' in f.read()

            # Aunque hubiera un binario dentro del bundle .app, get_ytdlp_download_target no debe sobrescribir .app/Contents/
            stale_bundle_exe = os.path.join(fake_fw_bin, 'yt-dlp')
            with open(stale_bundle_exe, 'wb') as f:
                f.write(b'old')
            with patch('streaming.get_external_ytdlp_exe', return_value=stale_bundle_exe):
                target = streaming.get_ytdlp_download_target()
                assert '.app/Contents/' not in target.replace('\\', '/')
                assert target == expected_user_bin


def test_clean_subprocess_env_strips_pyinstaller_and_dyld():
    import config_manager

    fake_env = {
        'PATH': '/usr/bin:/bin',
        '_PYI_APPLICATION_HOME_DIR': '/tmp/foo',
        '_PYI_ARCHIVE_FILE': '/tmp/bar',
        '_MEIPASS2': '/tmp/_MEI123',
        'PYTHONHOME': '/Applications/YouTubeDownloader.app/Contents/Frameworks',
        'PYTHONPATH': '/Applications/YouTubeDownloader.app/Contents/Frameworks',
        'DYLD_LIBRARY_PATH': '/Applications/YouTubeDownloader.app/Contents/Frameworks:/opt/custom/lib',
        'DYLD_FALLBACK_LIBRARY_PATH': '/Applications/YouTubeDownloader.app/Contents/Frameworks',
    }
    with patch.object(config_manager, 'IS_MACOS', True), \
         patch.object(sys, 'platform', 'darwin'), \
         patch.object(sys, 'frozen', True, create=True), \
         patch.object(sys, 'executable', '/Applications/YouTubeDownloader.app/Contents/MacOS/YouTubeDownloader'), \
         patch.dict(os.environ, fake_env, clear=True):
        clean = config_manager.get_clean_subprocess_env()
        assert '_PYI_APPLICATION_HOME_DIR' not in clean
        assert '_PYI_ARCHIVE_FILE' not in clean
        assert '_MEIPASS2' not in clean
        assert 'PYTHONHOME' not in clean
        assert 'PYTHONPATH' not in clean
        assert clean.get('DYLD_LIBRARY_PATH') == '/opt/custom/lib'
        assert 'DYLD_FALLBACK_LIBRARY_PATH' not in clean
        assert clean['PATH'] == '/usr/bin:/bin'


def test_downloader_total_results_extraction():
    import json
    from downloader import YouTubeDownloader

    dl = YouTubeDownloader()
    assert dl._extraer_total_desde_info({'playlist_count': 158}) == 158
    assert dl._extraer_total_desde_info({'playlist_count': None, 'video_count': 42}) == 42
    assert dl._extraer_total_desde_info({}) is None

    fake_search_resp = MagicMock()
    fake_search_resp.__enter__.return_value = fake_search_resp
    fake_search_resp.read.return_value = json.dumps({'estimatedResults': '10912707'}).encode('utf-8')
    with patch('downloader_search._urlopen', return_value=fake_search_resp):
        assert dl._obtener_total_busqueda_youtube('python tutorial', 'video') == 10912707

    fake_ch_resp = MagicMock()
    fake_ch_resp.__enter__.return_value = fake_ch_resp
    fake_ch_resp.read.return_value = json.dumps({
        'header': {
            'playlistHeaderRenderer': {
                'numVideosText': {'runs': [{'text': '5.945'}, {'text': ' vídeos'}]}
            }
        }
    }).encode('utf-8')
    with patch('downloader_search._urlopen', return_value=fake_ch_resp):
        assert dl._obtener_total_videos_canal('UCAuUUnT6oDeKwE6v1NGQxug') == 5945

    dl.last_total_results = None
    dl._actualizar_total_flat_url({'playlist_count': 158}, [{}] * 25, 'https://www.youtube.com/playlist?list=PL123', 25, 1, False)
    assert dl.last_total_results == 158

    # En búsquedas abiertas (sin playlist_count exacto), no debe asignar estimaciones infladas
    fake_search_cli = MagicMock()
    fake_search_cli.returncode = 0
    fake_search_cli.stdout = json.dumps({
        '_type': 'playlist',
        'title': 'ismael serrano',
        'playlist_count': None,
        'entries': [{'id': f'vid{i:02d}', 'title': f'T{i}', 'uploader': 'Ch', 'duration': 120} for i in range(25)],
    })
    fake_search_cli.stderr = ''
    with patch('downloader_search.get_external_ytdlp_exe', return_value='/usr/bin/yt-dlp'), \
         patch('downloader_search.subprocess.run', return_value=fake_search_cli):
        res_open = dl.buscar('ismael serrano', max_results=25)
        assert len(res_open) == 25
        assert dl.last_total_results is None
        assert dl.last_has_more_results is True


def test_parse_views_number_and_timestamp_processing():
    from downloader import YouTubeDownloader
    from downloader_search import _parse_views_number

    assert _parse_views_number(1500) == 1500
    assert _parse_views_number("1,2 M de reproducciones") == 1_200_000
    assert _parse_views_number("450K visitas") == 450_000
    assert _parse_views_number("12.345 visualizaciones") == 12_345
    assert _parse_views_number("--") is None

    dl = YouTubeDownloader()
    res = dl._procesar_entries([
        {'id': 'vid1', 'title': 'T1', 'uploader': 'Ch', 'duration': 60, 'view_count': 5000, 'timestamp': 1700000000},
        {'id': 'vid2', 'title': 'T2', 'uploader': 'Ch', 'duration': 90, 'view_count': 9000, 'upload_date': '20240501'},
    ])
    assert res[0]['timestamp'] == 1700000000
    assert res[0]['upload_date'] == '20231114'
    assert res[0]['orig_index'] == 1
    assert res[1]['upload_date'] == '20240501'
    assert isinstance(res[1]['timestamp'], int) and res[1]['timestamp'] > 1700000000
    assert res[1]['orig_index'] == 2


def test_macos_updater_uses_ssl_context_and_reports_errors():
    import json
    import ssl
    import config_manager
    import updater

    ctx = config_manager.get_ssl_context()
    assert isinstance(ctx, ssl.SSLContext)

    captured = {}

    def fake_urlopen(req, timeout=8, context=None):
        captured['context'] = context
        resp = MagicMock()
        resp.status = 200
        resp.read.return_value = json.dumps({
            'version': '9.9.9',
            'mac_arm64_url': 'https://example.com/mac-arm64.zip',
            'mac_x86_64_url': 'https://example.com/mac-x86_64.zip',
        }).encode('utf-8')
        resp.__enter__.return_value = resp
        return resp

    with patch.object(sys, 'platform', 'darwin'), \
         patch('updater.platform.machine', return_value='arm64'), \
         patch('updater.urllib.request.urlopen', side_effect=fake_urlopen):
        res = updater.check_for_app_update()
        assert res is not None and res['version'] == '9.9.9'
        assert isinstance(captured.get('context'), ssl.SSLContext)

    # En comprobación manual (raise_on_error=True), un fallo SSL/red debe propagarse y no decir 'al día'
    with patch.object(sys, 'platform', 'darwin'), \
         patch('updater.urllib.request.urlopen', side_effect=ssl.SSLCertVerificationError("cert failed")):
        assert updater.check_for_app_update(raise_on_error=False) is None
        raised = False
        try:
            updater.check_for_app_update(raise_on_error=True)
        except ssl.SSLCertVerificationError:
            raised = True
        assert raised is True


def test_identificar_y_extraer_playlist_urls_con_parametros():
    import json
    from media_utils import identificar_tipo_url
    from downloader import YouTubeDownloader

    u_mobile = "https://m.youtube.com/playlist?list=PLFE86D6B071FA122A"
    u_desktop = "https://www.youtube.com/playlist?app=desktop&list=PLFE86D6B071FA122A&cbrd=1"
    assert identificar_tipo_url(u_mobile) == 'playlist'
    assert identificar_tipo_url(u_desktop) == 'playlist'

    dl = YouTubeDownloader()
    fake_res = MagicMock()
    fake_res.returncode = 0
    fake_res.stdout = json.dumps({
        '_type': 'playlist',
        'id': 'PLFE86D6B071FA122A',
        'title': 'Lista de prueba',
        'uploader': 'Canal Test',
        'playlist_count': 42,
        'webpage_url': 'https://www.youtube.com/playlist?list=PLFE86D6B071FA122A',
    })
    fake_res.stderr = ''
    with patch('downloader_search.get_external_ytdlp_exe', return_value='/usr/bin/yt-dlp'), \
         patch('downloader_search.subprocess.run', return_value=fake_res) as mock_run:
        res1 = dl.buscar(u_mobile)
        res2 = dl.buscar(u_desktop)
        assert len(res1) == 1 and res1[0]['is_playlist'] is True
        assert len(res2) == 1 and res2[0]['is_playlist'] is True
        # Verificar que ambas URLs se normalizaron a la URL canónica de playlist
        called_urls = [c.args[0][1] for c in mock_run.call_args_list]
        assert called_urls == [
            'https://www.youtube.com/playlist?list=PLFE86D6B071FA122A',
            'https://www.youtube.com/playlist?list=PLFE86D6B071FA122A',
        ]


def test_macos_accessibility_never_launches_voiceover():
    import accessibility

    prev_init = accessibility._initialized
    prev_spk = accessibility._speaker
    prev_modo = accessibility._modo_locuciones
    try:
        accessibility._initialized = False
        accessibility._speaker = None
        accessibility.set_modo_locuciones('auto')

        pgrep_off = MagicMock(returncode=1)
        pgrep_on = MagicMock(returncode=0)

        with patch.object(sys, 'platform', 'darwin'), \
             patch('accessibility.subprocess.run', return_value=pgrep_off) as mock_run, \
             patch('accessibility.subprocess.Popen') as mock_popen:
            # init_accessibility en macOS NO debe inicializar accessible_output2/appscript
            assert accessibility.init_accessibility() is None
            assert accessibility._speaker is None
            # Con VoiceOver apagado, is_screen_reader_active() es False y speak() no lanza ni VoiceOver ni say
            assert accessibility.is_screen_reader_active() is False
            accessibility.speak("Hola prueba", require_focus=False)
            assert not mock_popen.called
            assert any('pgrep' in str(c.args[0][0]) for c in mock_run.call_args_list)

        with patch.object(sys, 'platform', 'darwin'), \
             patch('accessibility.subprocess.run', return_value=pgrep_on), \
             patch('accessibility.subprocess.Popen') as mock_popen:
            # Con VoiceOver encendido, sí detecta lector activo y locuta vía say
            assert accessibility.is_screen_reader_active() is True
            accessibility.speak("Hola VoiceOver", require_focus=False)
            assert mock_popen.called
    finally:
        accessibility._initialized = prev_init
        accessibility._speaker = prev_spk
        accessibility._modo_locuciones = prev_modo


def test_buscar_albumes_artista_youtube_music_y_delegacion_playlist():
    import json
    from downloader import YouTubeDownloader

    dl = YouTubeDownloader()

    artist_page = {
        'header': {
            'musicImmersiveHeaderRenderer': {
                'title': {'runs': [{'text': 'Ismael Serrano'}]}
            }
        },
        'contents': {
            'singleColumnBrowseResultsRenderer': {
                'tabs': [{
                    'tabRenderer': {
                        'content': {
                            'sectionListRenderer': {
                                'contents': [{
                                    'musicCarouselShelfRenderer': {
                                        'header': {
                                            'musicCarouselShelfBasicHeaderRenderer': {
                                                'title': {'runs': [{'text': 'Álbumes'}]},
                                                'moreContentButton': {
                                                    'buttonRenderer': {
                                                        'navigationEndpoint': {
                                                            'browseEndpoint': {
                                                                'browseId': 'MPADUCnHmjmWw3Ry79pgIsBiKtfA',
                                                                'params': 'ggMIegYIARoCAQI%3D',
                                                            }
                                                        }
                                                    }
                                                }
                                            }
                                        },
                                        'contents': []
                                    }
                                }]
                            }
                        }
                    }
                }]
            }
        }
    }

    albums_grid = {
        'contents': {
            'singleColumnBrowseResultsRenderer': {
                'tabs': [{
                    'tabRenderer': {
                        'content': {
                            'sectionListRenderer': {
                                'contents': [{
                                    'gridRenderer': {
                                        'items': [
                                            {
                                                'musicTwoRowItemRenderer': {
                                                    'title': {'runs': [{'text': 'Ismael Serrano. Sinfónico'}]},
                                                    'subtitle': {'runs': [{'text': 'Álbum'}, {'text': ' • '}, {'text': '2024'}]},
                                                    'navigationEndpoint': {'browseEndpoint': {'browseId': 'MPREb_zoCGxWcfuQK'}}
                                                }
                                            },
                                            {
                                                'musicTwoRowItemRenderer': {
                                                    'title': {'runs': [{'text': 'La Canción de Nuestra Vida'}]},
                                                    'subtitle': {'runs': [{'text': 'Álbum'}, {'text': ' • '}, {'text': '2023'}]},
                                                    'navigationEndpoint': {'browseEndpoint': {'browseId': 'MPREb_LnUvGvlP7X5'}}
                                                }
                                            },
                                        ]
                                    }
                                }]
                            }
                        }
                    }
                }]
            }
        }
    }

    def fake_urlopen(req, timeout=12):
        body = json.loads(req.data.decode('utf-8'))
        bid = body.get('browseId', '')
        resp = MagicMock()
        resp.__enter__.return_value = resp
        if bid == 'UCnHmjmWw3Ry79pgIsBiKtfA':
            resp.read.return_value = json.dumps(artist_page).encode('utf-8')
        elif bid == 'MPADUCnHmjmWw3Ry79pgIsBiKtfA':
            resp.read.return_value = json.dumps(albums_grid).encode('utf-8')
        else:
            resp.read.return_value = b'{}'
        return resp

    with patch('downloader_search._urlopen', side_effect=fake_urlopen):
        albums = dl.buscar_albumes_artista('Ismael Serrano - Topic', artist_id='UCnHmjmWw3Ry79pgIsBiKtfA')
        assert len(albums) == 2
        assert albums[0]['title'] == 'Ismael Serrano. Sinfónico'
        assert albums[0]['album_id'] == 'MPREb_zoCGxWcfuQK'
        assert albums[0]['url'] == 'https://music.youtube.com/browse/MPREb_zoCGxWcfuQK'
        assert albums[0]['is_album'] is True and albums[0]['is_playlist'] is True and albums[0]['is_music'] is True
        assert albums[0]['year'] == '2024' and albums[0]['timestamp'] is not None
        assert dl.last_total_results == 2
        assert dl.last_has_more_results is False

    # Verificar que buscar_playlist_videos delega URLs de álbum de YouTube Music a buscar_album_canciones
    with patch.object(dl, 'buscar_album_canciones', return_value=[{'id': 't1', 'title': 'Track 1'}]) as mock_alb:
        tracks = dl.buscar_playlist_videos('https://music.youtube.com/browse/MPREb_zoCGxWcfuQK', max_results=50)
        assert mock_alb.called
        assert tracks == [{'id': 't1', 'title': 'Track 1'}]


def test_local_stream_proxy_range_and_background_prefetch():
    import time
    import urllib.request
    import stream_proxy

    # URLs no-googlevideo o HLS no se envuelven en el proxy
    assert stream_proxy.should_proxy_url("https://rr1---sn-test.googlevideo.com/videoplayback?clen=4096") is True
    assert stream_proxy.should_proxy_url("https://manifest.googlevideo.com/api/manifest/hls_playlist/x.m3u8") is False
    assert stream_proxy.should_proxy_url("https://www.youtube.com/watch?v=abc") is False
    u_same, tok_none = stream_proxy.register_proxied_stream("https://manifest.googlevideo.com/api/manifest/hls_playlist/x.m3u8")
    assert tok_none is None and u_same.endswith(".m3u8")

    # Simular un archivo remoto de 100 KiB servido por bloques Range de 16 KiB
    payload = bytes((i % 251) for i in range(100 * 1024))
    range_calls = []

    class FakeResp:
        def __init__(self, start, end):
            self.status = 206
            self._data = payload[start:end + 1]
            self._pos = 0
            self.headers = {
                "Content-Type": "audio/webm",
                "Content-Range": f"bytes {start}-{end}/{len(payload)}",
                "Content-Length": str(len(self._data)),
            }

        def read(self, n=-1):
            if n is None or n < 0:
                chunk = self._data[self._pos:]
                self._pos = len(self._data)
                return chunk
            chunk = self._data[self._pos:self._pos + n]
            self._pos += len(chunk)
            return chunk

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(req, timeout=15, urlopen_fn=None):
        rh = req.get_header("Range") or ""
        m = __import__("re").match(r"bytes=(\d+)-(\d+)", rh)
        s, e = int(m.group(1)), int(m.group(2))
        range_calls.append((s, e))
        return FakeResp(s, e)

    remote_url = f"https://rr1---sn-test.googlevideo.com/videoplayback?clen={len(payload)}"
    with patch("stream_proxy.CHUNK_SIZE", 16 * 1024), \
         patch("stream_proxy.PREFETCH_AHEAD_CHUNKS", 4), \
         patch("stream_proxy.urlopen_with_ssl", side_effect=fake_urlopen):
        local_url, tok = stream_proxy.register_proxied_stream(remote_url, start_prefetch=True)
        assert tok is not None and local_url.startswith("http://127.0.0.1:")
        try:
            # Esperar brevemente a que los hilos de fondo precarguen bloques
            deadline = time.time() + 3.0
            while time.time() < deadline:
                st = stream_proxy.get_proxied_stream_stats(tok)
                if st and st["cached_chunks"] >= 3:
                    break
                time.sleep(0.05)

            st = stream_proxy.get_proxied_stream_stats(tok)
            assert st["total_size"] == len(payload)
            assert st["cached_chunks"] >= 3, f"Debe precargar bloques en segundo plano: {st}"

            # Leer un rango parcial (HTTP 206) que cruza límite de bloque
            req = urllib.request.Request(local_url, headers={"Range": "bytes=10000-40000"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                assert resp.status == 206
                got = resp.read()
                assert got == payload[10000:40001]

            # Leer un rango al final (simular lectura de Cues/moov)
            req_tail = urllib.request.Request(local_url, headers={"Range": f"bytes={len(payload) - 1024}-{len(payload) - 1}"})
            with urllib.request.urlopen(req_tail, timeout=5) as resp_t:
                assert resp_t.status == 206
                assert resp_t.read() == payload[-1024:]
        finally:
            stream_proxy.unregister_proxied_stream(tok)
            assert stream_proxy.get_proxied_stream_stats(tok) is None
