"""
Tests modulares del sistema.
"""
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

def test_gui_init_and_selection():
    print("\n[3/6] Probando inicialización de la interfaz wxPython (Descargador de YouTube), selector de búsqueda y manual...")
    import wx
    import accessibility
    from unittest.mock import patch
    from ui import MainFrame
    
    from downloader import DEFAULT_CONFIG, guardar_configuracion
    guardar_configuracion(dict(DEFAULT_CONFIG))
    
    app = wx.App(False)
    accessibility.init_accessibility()
    frame = MainFrame()
    assert frame is not None, "Error al crear MainFrame"
    assert frame.GetTitle() == "Descargador de YouTube", f"Título incorrecto: {frame.GetTitle()}"

    # Verificar que el control choice_tipo_busqueda existe y tiene las 4 opciones
    assert hasattr(frame, 'choice_tipo_busqueda'), "MainFrame debe contener choice_tipo_busqueda"
    assert frame.choice_tipo_busqueda.GetCount() == 4
    assert frame.choice_tipo_busqueda.GetString(0) == "Vídeos"
    assert frame.choice_tipo_busqueda.GetString(1) == "Canales"
    assert frame.choice_tipo_busqueda.GetString(2) == "Listas de reproducción"
    assert frame.choice_tipo_busqueda.GetString(3) == "YouTube Music"
    assert frame.choice_tipo_busqueda.IsEnabled() is True  # YouTube activo por defecto

    # Verificar que existe el botón de Siguientes resultados y comienza deshabilitado
    assert hasattr(frame, 'btn_siguientes'), "MainFrame debe contener btn_siguientes"
    assert frame.btn_siguientes.IsEnabled() is False

    # Verificar que el botón de búsqueda comienza como 'Buscar'
    assert hasattr(frame, 'btn_buscar'), "MainFrame debe contener btn_buscar"
    assert frame.btn_buscar.GetLabel() == "&Buscar"
    assert getattr(frame, 'modo_boton_buscar', 'buscar') == 'buscar'

    # Probar cambio puntual de tipo de búsqueda en la barra (no altera config.json persistente) y anuncio sin la palabra 'tipo'
    initial_saved_type = frame.config.get('search_type_idx', 0)
    anuncios_tipo = []
    with patch('ui.accessibility.speak', side_effect=lambda msg: anuncios_tipo.append(msg)):
        frame.choice_tipo_busqueda.SetSelection(1)
        frame.on_tipo_busqueda_changed()
        assert frame.choice_tipo_busqueda.GetSelection() == 1
        assert anuncios_tipo[-1] == "Canales"
        frame.choice_tipo_busqueda.SetSelection(0)
        frame.on_tipo_busqueda_changed()
        assert anuncios_tipo[-1] == "Vídeos"
        frame.choice_tipo_busqueda.SetSelection(2)
        frame.on_tipo_busqueda_changed()
        assert anuncios_tipo[-1] == "Listas"
        # Probar selección de YouTube Music
        frame.choice_tipo_busqueda.SetSelection(3)
        frame.on_tipo_busqueda_changed()
        assert anuncios_tipo[-1] == "YouTube Music"
        # Comprobar que en YouTube Music desaparece MP4 y quedan los formatos de audio
        assert frame.choice_formato.GetCount() == 6
        for idx_fmt in range(frame.choice_formato.GetCount()):
            assert "MP4" not in frame.choice_formato.GetString(idx_fmt)
        assert frame.get_formato_descarga_actual() == "audio_mp3_320"
        assert frame.get_carpeta_raiz_descarga().endswith("musica")
        # Volver a Vídeos y comprobar restauración de MP4 y carpeta normal
        frame.choice_tipo_busqueda.SetSelection(0)
        frame.on_tipo_busqueda_changed()
        assert frame.choice_formato.GetCount() == 8
        assert any("MP4" in frame.choice_formato.GetString(i) for i in range(8))
        assert not frame.get_carpeta_raiz_descarga().endswith("musica")
    # La configuración persistente no debe modificarse por cambios puntuales en la barra
    assert frame.config.get('search_type_idx', 0) == initial_saved_type

    # Probar cambio de plataforma (SoundCloud desactiva el filtro específico de YouTube)
    frame._set_engine_index(1)
    assert frame.choice_tipo_busqueda.IsEnabled() is False
    # Restaurar YouTube
    frame._set_engine_index(0)
    assert frame.choice_tipo_busqueda.IsEnabled() is True

    # Simular datos de prueba en la lista incluyendo canal, playlist y vídeo
    test_data = [
        {'index': 1, 'id': 'v1', 'title': 'Video 1', 'channel': 'Canal 1', 'duration': '03:15', 'duration_seconds': 195, 'views': '1.2M visitas', 'url': 'http://yt.com/1', 'is_playlist': False, 'is_channel': False, 'selected': False},
        {'index': 2, 'id': 'c1', 'title': 'Canal Pro', 'channel': '@canalpro', 'duration': 'Canal', 'duration_seconds': 0, 'views': '500K suscriptores', 'url': 'http://yt.com/c1', 'is_playlist': False, 'is_channel': True, 'selected': False},
        {'index': 3, 'id': 'p1', 'title': 'Playlist 1', 'channel': 'Canal 1', 'duration': '10 vídeos', 'duration_seconds': 0, 'views': '10 vídeos', 'url': 'http://yt.com/p1', 'is_playlist': True, 'is_channel': False, 'selected': False}
    ]
    frame._on_search_completed(test_data, "Test")
    # Si hay menos de max_results (por defecto 25), btn_siguientes debe estar deshabilitado
    assert frame.btn_siguientes.IsEnabled() is False
    # Con max_results igual a la cantidad de resultados (3), debe habilitarse
    frame.config['max_results'] = 3
    frame._on_search_completed(test_data, "Test")
    assert frame.btn_siguientes.IsEnabled() is True
    # Restaurar max_results
    frame.config['max_results'] = 25
    # El botón pasa a llamarse 'Limpiar resultados'
    assert frame.btn_buscar.GetLabel() == "&Limpiar resultados"
    assert frame.modo_boton_buscar == 'limpiar'

    # Probar carga paginada continua (siguientes resultados añadidos al final)
    test_data_batch2 = [
        {'index': 4, 'id': 'v4', 'title': 'Video 4', 'channel': 'Canal 2', 'duration': '05:00', 'duration_seconds': 300, 'views': '100K visitas', 'url': 'http://yt.com/4', 'is_playlist': False, 'is_channel': False, 'selected': False},
        {'index': 5, 'id': 'v5', 'title': 'Video 5', 'channel': 'Canal 2', 'duration': '04:20', 'duration_seconds': 260, 'views': '200K visitas', 'url': 'http://yt.com/5', 'is_playlist': False, 'is_channel': False, 'selected': False}
    ]
    frame._on_search_completed(test_data_batch2, "Test", append=True)
    assert len(frame.resultados) == 5
    assert frame.lista_resultados.GetItemCount() == 5
    assert frame.next_start_index == 6
    assert frame.lista_resultados.GetItemText(3, 0) == "Video 4"
    assert frame.lista_resultados.GetItemText(4, 0) == "Video 5"
    assert frame.lista_resultados.GetFirstSelected() == 3  # Debe enfocar el primer elemento nuevo cargado

    # Verificar títulos, canal, duración, visitas y formato de lista
    item_title_0 = frame.lista_resultados.GetItemText(0, 0)
    assert item_title_0 == "Video 1"
    assert frame.lista_resultados.GetItemText(0, 1) == "Canal 1"
    assert frame.lista_resultados.GetItemText(0, 2) == "03:15"
    assert frame.lista_resultados.GetItemText(0, 3) == "1.2M visitas"
    assert "☑️" not in item_title_0 and "⬜" not in item_title_0 and "⭐" not in item_title_0

    # Probar Selección Todos
    frame.seleccionar_todos()
    assert all(r['selected'] for r in frame.resultados)
    assert frame.lista_resultados.GetItemText(0, 0).startswith("Marcado - ")

    # Probar Deselección Todos
    frame.deseleccionar_todos()
    assert not any(r['selected'] for r in frame.resultados)
    assert not frame.lista_resultados.GetItemText(0, 0).startswith("Marcado - ")

    # Probar Selección individual con Espacio simulado
    frame.lista_resultados.Select(0)
    frame.toggle_seleccion_actual()
    assert frame.resultados[0]['selected'] is True
    assert frame.resultados[1]['selected'] is False
    assert frame.lista_resultados.GetItemText(0, 0) == "Marcado - Video 1"

    # Probar navegación accesible por columnas con Flechas Izquierda / Derecha
    assert frame.col_activa_resultados == 0
    # Avanzar a columna 1 (Canal)
    frame.navegar_columna_resultados(1)
    assert frame.col_activa_resultados == 1
    assert "Canal: Canal 1" in frame.status_bar.GetStatusText(0)

    # Avanzar a columna 2 (Duración)
    frame.navegar_columna_resultados(1)
    assert frame.col_activa_resultados == 2
    assert "Duración: 03:15" in frame.status_bar.GetStatusText(0)

    # Avanzar a columna 3 (Visitas)
    frame.navegar_columna_resultados(1)
    assert frame.col_activa_resultados == 3
    assert "Visitas: 1.2M visitas" in frame.status_bar.GetStatusText(0)

    # Intentar avanzar más allá de la última columna
    frame.navegar_columna_resultados(1)
    assert frame.col_activa_resultados == 3

    # Retroceder hasta columna 0 (Título)
    frame.navegar_columna_resultados(-1)
    assert frame.col_activa_resultados == 2
    frame.navegar_columna_resultados(-1)
    assert frame.col_activa_resultados == 1
    frame.navegar_columna_resultados(-1)
    assert frame.col_activa_resultados == 0
    assert "Título:" in frame.status_bar.GetStatusText(0)

    # Probar copia de URL del canal de elemento seleccionado
    frame.lista_resultados.Select(0)
    frame.copiar_url_del_canal_seleccionado({'title': 'Video 1', 'channel_url': 'https://www.youtube.com/@canal1'})
    assert "portapapeles" in frame.status_bar.GetStatusText(0).lower()

    # Probar que on_previsualizar_video (Ctrl+P) solo reproduce el vídeo enfocado si no hay marcas,
    # o únicamente los vídeos marcados con Espacio, mientras reproducir_toda_la_lista (Ctrl+L) reproduce todos.
    videos_multi = [
        {'index': 1, 'id': 'vid_a', 'title': 'Video A', 'channel': 'Canal A', 'duration': '01:00', 'duration_seconds': 60, 'views': '100', 'url': 'http://yt.com/a', 'is_playlist': False, 'is_channel': False, 'selected': False},
        {'index': 2, 'id': 'vid_b', 'title': 'Video B', 'channel': 'Canal B', 'duration': '02:00', 'duration_seconds': 120, 'views': '200', 'url': 'http://yt.com/b', 'is_playlist': False, 'is_channel': False, 'selected': False},
        {'index': 3, 'id': 'vid_c', 'title': 'Video C', 'channel': 'Canal C', 'duration': '03:00', 'duration_seconds': 180, 'views': '300', 'url': 'http://yt.com/c', 'is_playlist': False, 'is_channel': False, 'selected': False},
    ]
    frame._on_search_completed(videos_multi, "Test Multi")
    assert frame.lista_resultados.GetItemCount() == 3

    captured_preview = []
    class MockPreviewDialog:
        def __init__(self, parent, videos, initial_index=0):
            captured_preview.append({'videos': videos, 'initial_index': initial_index})
            self.wants_download = False
            self.download_target_video = None
            self._is_closing = False
        def ShowModal(self):
            return wx.ID_OK
        def Show(self):
            pass
        def Raise(self):
            pass
        def IsShown(self):
            return True
        def Destroy(self):
            pass

    import ui
    orig_dlg = ui.VideoPreviewDialog
    ui.VideoPreviewDialog = MockPreviewDialog
    try:
        # Caso A: Sin marcar con espacio. El usuario selecciona el Video B (índice 1) con cursor/ratón
        frame.deseleccionar_todos()
        frame.lista_resultados.Select(1)
        frame.on_previsualizar_video(None)
        assert len(captured_preview) == 1
        assert len(captured_preview[0]['videos']) == 1, "Ctrl+P sin marcas debe reproducir ÚNICAMENTE el vídeo seleccionado"
        assert captured_preview[0]['videos'][0]['id'] == 'vid_b'

        # Caso B: El usuario marca Video A y Video C con la barra espaciadora
        captured_preview.clear()
        frame.lista_resultados.Select(0)
        frame.toggle_seleccion_actual()
        frame.lista_resultados.Select(2)
        frame.toggle_seleccion_actual()
        frame.on_previsualizar_video(None)
        assert len(captured_preview) == 1
        assert len(captured_preview[0]['videos']) == 2, "Ctrl+P con marcas debe reproducir los vídeos marcados"
        assert [v['id'] for v in captured_preview[0]['videos']] == ['vid_a', 'vid_c']

        # Caso C: Reproducir toda la lista con Ctrl+L
        captured_preview.clear()
        frame.reproducir_toda_la_lista(None)
        assert len(captured_preview) == 1
        assert len(captured_preview[0]['videos']) == 3, "Ctrl+L debe reproducir todos los vídeos de la lista"
        assert [v['id'] for v in captured_preview[0]['videos']] == ['vid_a', 'vid_b', 'vid_c']
    finally:
        ui.VideoPreviewDialog = orig_dlg

    # Probar que al tomar foco el campo de búsqueda, se selecciona todo el texto
    frame.txt_busqueda.SetValue("Texto anterior a reemplazar")
    frame.txt_busqueda.SetFocus()
    app.Yield()
    frame._seleccionar_todo_busqueda()
    sel_from, sel_to = frame.txt_busqueda.GetSelection()
    assert sel_from == 0 and sel_to == len("Texto anterior a reemplazar"), "Todo el texto del campo de búsqueda debe quedar seleccionado al tomar foco"

    # Probar visualización accesible de favoritos (vídeos, canales, playlists) con iconos y etiquetas
    from downloader import agregar_favorito, eliminar_favorito, detectar_tipo_elemento
    
    assert detectar_tipo_elemento({'is_channel': True}) == 'channel'
    assert detectar_tipo_elemento({'url': 'https://www.youtube.com/@Python'}) == 'channel'
    assert detectar_tipo_elemento({'is_playlist': True}) == 'playlist'
    assert detectar_tipo_elemento({'url': 'https://www.youtube.com/playlist?list=PL123'}) == 'playlist'
    assert detectar_tipo_elemento({'url': 'https://www.youtube.com/watch?v=abc'}) == 'video'

    fav_items_test = [
        {'id': 'f_v1', 'title': 'Video Favorito', 'url': 'http://yt.com/watch?v=1', 'is_channel': False, 'is_playlist': False, 'channel': 'Canal X', 'duration': '04:00', 'views': '10K'},
        {'id': 'f_c1', 'title': 'Canal Favorito', 'url': 'http://yt.com/@creador', 'is_channel': True, 'is_playlist': False, 'channel': 'Canal Y', 'duration': 'Canal', 'views': '100K suscriptores'},
        {'id': 'f_p1', 'title': 'Playlist Favorita', 'url': 'http://yt.com/playlist?list=PL1', 'is_channel': False, 'is_playlist': True, 'channel': 'Canal Z', 'duration': '15 vídeos', 'views': '15 vídeos'}
    ]
    orig_obtener_favs = ui.obtener_favoritos
    orig_obtener_nombres = ui.obtener_nombres_listas_favoritos
    ui.obtener_favoritos = lambda nombre_lista=None: fav_items_test
    ui.obtener_nombres_listas_favoritos = lambda: ['Principal']
    try:
        frame.mostrar_favoritos()
        assert frame.is_showing_favorites is True
        assert frame.lista_resultados.GetItemCount() == 3
        # Verificar etiquetas accesibles al final (permiten navegación por primera letra y mejor lectura)
        assert frame.lista_resultados.GetItemText(0, 0) == "Video Favorito [Vídeo]"
        assert frame.lista_resultados.GetItemText(1, 0) == "Canal Favorito [Canal]"
        assert frame.lista_resultados.GetItemText(2, 0) == "Playlist Favorita [Lista]"
        # Verificar imágenes/iconos asociados
        assert frame.lista_resultados.GetItem(0, 0).GetImage() == frame.IMG_IDX_VIDEO
        assert frame.lista_resultados.GetItem(1, 0).GetImage() == frame.IMG_IDX_CHANNEL
        assert frame.lista_resultados.GetItem(2, 0).GetImage() == frame.IMG_IDX_PLAYLIST
        # Verificar marcado con Espacio manteniendo la etiqueta
        frame.lista_resultados.Select(1)
        frame.toggle_seleccion_actual()
        assert frame.lista_resultados.GetItemText(1, 0) == "Marcado - Canal Favorito [Canal]"

        # Probar navegación por primera letra ignorando marcas y etiquetas
        class DummyKeyEvt:
            def __init__(self, kc):
                self.kc = kc
            def GetKeyCode(self):
                return self.kc
            def GetModifiers(self):
                return 0
            def Skip(self):
                pass

        frame.on_lista_key_down(DummyKeyEvt(ord('P')))
        assert frame.lista_resultados.GetFirstSelected() == 2
        frame.on_lista_key_down(DummyKeyEvt(ord('V')))
        assert frame.lista_resultados.GetFirstSelected() == 0
        frame.on_lista_key_down(DummyKeyEvt(ord('C')))
        assert frame.lista_resultados.GetFirstSelected() == 1
        # Verificar que al mostrar favoritos el botón también cambia a "Limpiar resultados"
        assert frame.btn_buscar.GetLabel() == "&Limpiar resultados"
        assert frame.modo_boton_buscar == 'limpiar'

        # Probar función de Limpiar resultados:
        # Borra lista de resultados, elimina campo de búsqueda, focaliza dicho campo y se llama de nuevo Buscar
        frame.txt_busqueda.SetValue("Texto anterior de busqueda")
        frame.on_btn_buscar()  # Ejecuta la acción del botón (Limpiar resultados)
        assert frame.lista_resultados.GetItemCount() == 0
        assert len(frame.resultados) == 0
        assert frame.txt_busqueda.GetValue() == ""
        assert frame.btn_buscar.GetLabel() == "&Buscar"
        assert frame.modo_boton_buscar == 'buscar'

        # Probar que la tecla Escape también ejecuta la función de limpiar resultados
        frame._on_search_completed([{'index': 1, 'id': 'v1', 'title': 'Test Esc', 'channel': 'C', 'duration': '01:00', 'views': '10', 'url': 'http://yt.com/1'}], "Esc Test")
        frame.txt_busqueda.SetValue("Búsqueda para borrar con escape")
        assert frame.lista_resultados.GetItemCount() == 1
        assert frame.modo_boton_buscar == 'limpiar'

        class MockKeyEvent:
            def GetKeyCode(self): return wx.WXK_ESCAPE
            def GetModifiers(self): return 0
        frame.on_char_hook(MockKeyEvent())
        assert frame.lista_resultados.GetItemCount() == 0
        assert len(frame.resultados) == 0
        assert frame.txt_busqueda.GetValue() == ""
        assert frame.modo_boton_buscar == 'buscar'

        # Si no hay nada que limpiar, pulsar escape no debe modificar el estado ni emitir avisos
        frame.on_char_hook(MockKeyEvent())
        assert frame.lista_resultados.GetItemCount() == 0
        assert len(frame.resultados) == 0
        assert frame.txt_busqueda.GetValue() == ""
        assert frame.modo_boton_buscar == 'buscar'

        # Probar UpdateDialog cuando ya está actualizado
        dlg_up = ui.UpdateDialog(frame)
        dlg_up._on_check_success({'version': dlg_up.version_actual, 'download_url': 'http://fake'})
        assert not dlg_up.btn_update.IsShown(), "El botón de actualizar no debe mostrarse si ya está actualizado"
        assert not dlg_up.btn_check.IsShown(), "El botón de buscar actualizaciones no debe mostrarse si ya está actualizado"
        assert dlg_up.btn_close.GetLabel() == "&Aceptar"
        dlg_up.Destroy()
    finally:
        ui.obtener_favoritos = orig_obtener_favs
        ui.obtener_nombres_listas_favoritos = orig_obtener_nombres

    print("  -> Título 'Descargador de YouTube', selector de búsqueda, tabla de resultados, selección individual/múltiple (Ctrl+P), lista continua (Ctrl+L), foco de búsqueda y favoritos accesibles verificados.")
    frame.Destroy()
    app.Destroy()


def test_config_persistence_and_paths():
    print("\n[5/6] Probando persistencia en config/config.json, carpetas bin/, docs/, resources/ y valores por defecto...")
    from downloader import (
        get_base_dir,
        get_config_dir,
        get_config_file_path,
        get_bin_dir,
        get_docs_dir,
        get_resources_dir,
        cargar_configuracion,
        guardar_configuracion,
        DEFAULT_CONFIG
    )
    
    base_dir = get_base_dir()
    cfg_dir = get_config_dir()
    cfg_file = get_config_file_path()
    bin_dir = get_bin_dir()
    docs_dir = get_docs_dir()
    res_dir = get_resources_dir()

    assert os.path.isabs(base_dir), "La ruta base debe ser absoluta"
    assert os.path.isdir(cfg_dir), "La carpeta config/ debe existir"
    assert os.path.isdir(bin_dir), "La carpeta bin/ debe existir"
    assert os.path.isdir(docs_dir), "La carpeta docs/ debe existir"
    assert os.path.isdir(res_dir), "La carpeta resources/ debe existir"
    assert cfg_file.endswith("config.json"), "El archivo de configuración debe ser config.json"
    assert os.path.dirname(cfg_file) == cfg_dir, "config.json debe residir en config/"

    # Verificar valores predeterminados solicitados:
    # 1. Repetición desactivada por defecto (False)
    # 2. Tipo de búsqueda por defecto: 0 ("Vídeos")
    # 3. Cantidad de resultados por defecto: 50
    # 4. Reproducir con vídeo por defecto (True)
    assert DEFAULT_CONFIG['repetir_reproductor'] is False, "La repetición debe estar desactivada por defecto"
    assert DEFAULT_CONFIG['search_type_idx'] == 0, "El tipo de búsqueda por defecto debe ser 0 (Vídeos)"
    assert DEFAULT_CONFIG['max_results'] == 25, "La cantidad de resultados por defecto debe ser 25"
    assert DEFAULT_CONFIG['reproducir_con_video'] is True, "La reproducción con vídeo debe estar activada por defecto"
    assert DEFAULT_CONFIG['abrir_carpeta_al_terminar'] is False, "Abrir carpeta automáticamente debe estar desactivado por defecto"
    assert DEFAULT_CONFIG['preguntar_abrir_carpeta'] is True, "Preguntar si abrir carpeta debe estar activado por defecto"
    assert DEFAULT_CONFIG['confirmar_eliminar_favorito'] is True, "Confirmar eliminación de favoritos debe estar activado por defecto"
    assert DEFAULT_CONFIG['caratula_modo'] == 'incrustada', "El modo de carátula por defecto debe ser 'incrustada'"

    # Verificar existencia de archivos de documentación y atajos
    manual_md = os.path.join(docs_dir, 'manual.md')
    manual_html = os.path.join(docs_dir, 'manual.html')
    atajos_md = os.path.join(docs_dir, 'atajos.md')
    atajos_html = os.path.join(docs_dir, 'atajos.html')
    assert os.path.isfile(manual_md), "manual.md debe existir en docs/"
    assert os.path.isfile(manual_html), "manual.html debe existir en docs/"
    assert os.path.isfile(atajos_md), "atajos.md debe existir en docs/"
    assert os.path.isfile(atajos_html), "atajos.html debe existir en docs/"

    # Probar guardar y cargar
    cfg_test = cargar_configuracion()
    cfg_test['max_results'] = 42
    cfg_test['formato_idx'] = 2
    cfg_test['search_type_idx'] = 1
    cfg_test['repetir_reproductor'] = False
    cfg_test['confirmar_eliminar_favorito'] = False
    guardar_configuracion(cfg_test)

    cfg_test['caratula_modo'] = 'solo_jpg'
    guardar_configuracion(cfg_test)

    cfg_loaded = cargar_configuracion()
    assert cfg_loaded.get('max_results') == 42
    assert cfg_loaded.get('formato_idx') == 2
    assert cfg_loaded.get('search_type_idx') == 1
    assert cfg_loaded.get('repetir_reproductor') is False
    assert cfg_loaded.get('confirmar_eliminar_favorito') is False
    assert cfg_loaded.get('caratula_modo') == 'solo_jpg'

    # Verificar presencia y opciones de radio_caratula en OptionsDialog
    import wx
    from options_dialog import OptionsDialog
    app = wx.GetApp() or wx.App(False)
    dlg_opt = OptionsDialog(None)
    assert hasattr(dlg_opt, 'radio_caratula'), "OptionsDialog debe contener radio_caratula"
    assert dlg_opt.radio_caratula.GetCount() == 4
    assert dlg_opt.radio_caratula.GetSelection() == 2  # 'solo_jpg'
    dlg_opt.Destroy()

    # Restaurar configuración inicial limpia por defecto
    cfg_restored = dict(DEFAULT_CONFIG)
    guardar_configuracion(cfg_restored)
    print(f"  -> Estructura modular validada (config/, bin/, docs/, resources/) y config.json restaurado con valores predeterminados en: {cfg_file}")


def test_waiting_sound_system():
    print("\n[12/12] Probando sistema de sonido de espera periódico durante la descarga...")
    import sound_manager
    import downloader
    from ui import OptionsDialog

    # 1. Comprobar existencia y síntesis del archivo de sonido WAV
    sound_path = sound_manager.ensure_sound_files()
    assert os.path.isfile(sound_path), "El archivo espera.wav debe existir"
    assert os.path.getsize(sound_path) > 1000, "El archivo espera.wav debe contener datos de audio"
    comp_path = sound_manager.get_sound_file_path('completado.wav')
    assert os.path.isfile(comp_path), "El archivo completado.wav debe existir"
    assert os.path.getsize(comp_path) > 1000, "El archivo completado.wav debe contener datos de audio"

    # 2. Comprobar inicio y detención del bucle de sonido y sonido de fin de descarga
    sound_manager.start_waiting_sound(interval=0.5)
    assert sound_manager.is_waiting_sound_running(), "El bucle de sonido de espera debe estar activo"
    sound_manager.play_completion_sound()
    assert not sound_manager.is_waiting_sound_running(), "play_completion_sound debe detener el sonido de espera"

    # 3. Comprobar configuración por defecto
    cfg = downloader.DEFAULT_CONFIG
    assert 'sonido_espera_descarga' in cfg, "sonido_espera_descarga debe estar en DEFAULT_CONFIG"
    assert cfg['sonido_espera_descarga'] is True, "sonido_espera_descarga debe ser True por defecto"

    print("  -> Sistema de sonido de espera validado correctamente.")


def test_menu_contextual_descripcion():
    print("\n[Extra] Probando opciones de descripción contextual (vídeo, lista, canal) y diálogo con copiar/aceptar...")
    import inspect
    import wx
    import ui
    from downloader import YouTubeDownloader

    # 1. Comprobar que YouTubeDownloader dispone del método obtener_descripcion
    assert hasattr(YouTubeDownloader, 'obtener_descripcion'), "YouTubeDownloader debe tener el método obtener_descripcion"

    # 2. Comprobar mediante inspección estática que on_context_menu ofrece la descripción según contexto
    src = inspect.getsource(ui.MainFrame.on_context_menu)
    assert "&Descripción del canal" in src, "Debe existir opción de descripción para canales"
    assert "&Descripción de la lista" in src, "Debe existir opción de descripción para listas de reproducción"
    assert "&Descripción del vídeo" in src, "Debe existir opción de descripción para vídeos"
    assert "self.mostrar_descripcion" in src, "Debe invocar a mostrar_descripcion con el elemento seleccionado"

    # 3. Comprobar el diálogo accesible DescriptionDialog y sus botones
    app = wx.App.Get() or wx.App(False)
    frame = wx.Frame(None)

    # Caso vídeo
    item_vid = {'title': 'Vídeo de prueba', 'tipo_item': 'video', 'full_description': 'Descripción completa del vídeo'}
    dlg_vid = ui.DescriptionDialog(frame, item_vid)
    assert "Descripción del vídeo" in dlg_vid.GetTitle(), "El título debe indicar descripción del vídeo"
    assert dlg_vid.txt_desc.GetValue() == 'Descripción completa del vídeo'
    assert dlg_vid.btn_copiar.GetLabel() == "&Copiar al portapapeles"
    assert dlg_vid.btn_aceptar.GetLabel() == "&Aceptar"
    assert dlg_vid.btn_aceptar.GetId() == wx.ID_OK
    dlg_vid.on_copiar(None)
    assert dlg_vid.lbl_status.GetLabel() == "Descripción copiada al portapapeles."
    dlg_vid.Destroy()

    # Caso lista de reproducción
    item_pl = {'title': 'Lista de prueba', 'is_playlist': True, 'tipo_item': 'playlist', 'full_description': 'Detalles de la lista'}
    dlg_pl = ui.DescriptionDialog(frame, item_pl)
    assert "Descripción de la lista" in dlg_pl.GetTitle(), "El título debe indicar descripción de la lista"
    dlg_pl.Destroy()

    # Caso canal
    item_ch = {'title': 'Canal de prueba', 'is_channel': True, 'tipo_item': 'channel', 'full_description': 'Acerca del canal'}
    dlg_ch = ui.DescriptionDialog(frame, item_ch)
    assert "Descripción del canal" in dlg_ch.GetTitle(), "El título debe indicar descripción del canal"
    dlg_ch.Destroy()

    frame.Destroy()
    print("  -> Opciones de menú contextual y diálogo de descripción con copiar/aceptar validados con éxito.")


def test_navegacion_jerarquica_escape():
    print("\n[Extra] Probando navegación jerárquica nivel a nivel con la tecla Escape (vídeos -> lista -> canal -> favoritos)...")
    import wx
    import ui
    import favorites_manager

    orig_nombres = favorites_manager.obtener_nombres_listas_favoritos
    favorites_manager.obtener_nombres_listas_favoritos = lambda: ['Principal']

    app = wx.App.Get() or wx.App(False)
    frame = ui.MainFrame()

    # Nivel 1: Lista de Favoritos con un canal
    frame.is_showing_favorites = True
    frame.current_fav_name = "Principal"
    frame.current_fav_tag = ""
    canal_fav = {'title': 'Canal de Favoritos', 'tipo_item': 'channel', 'is_channel': True, 'url': 'https://youtube.com/@Canal', 'selected': False}
    frame.resultados = [canal_fav]
    frame.lista_resultados.DeleteAllItems()
    frame.lista_resultados.InsertItem(0, canal_fav['title'])
    frame.lista_resultados.Select(0)
    frame.navigation_stack.clear()

    # Nivel 2: Acceso a listas de reproducción del canal
    frame._pending_nav_state = frame._capturar_estado_navegacion()
    playlists = [
        {'title': 'Playlist 1', 'tipo_item': 'playlist', 'is_playlist': True, 'url': 'https://youtube.com/playlist?list=1', 'selected': False},
        {'title': 'Playlist 2', 'tipo_item': 'playlist', 'is_playlist': True, 'url': 'https://youtube.com/playlist?list=2', 'selected': False}
    ]
    frame._on_search_completed(playlists, "Listas de reproducción del canal", False)
    assert len(frame.navigation_stack) == 1, "Debe haberse guardado el nivel de Favoritos en la pila"
    assert frame.is_showing_favorites is False
    assert len(frame.resultados) == 2
    # Seleccionamos la segunda playlist (índice 1)
    frame.lista_resultados.Select(1)
    frame.lista_resultados.Focus(1)

    # Nivel 3: Acceso a los vídeos de la Playlist 2
    frame._pending_nav_state = frame._capturar_estado_navegacion()
    videos = [
        {'title': 'Vídeo A', 'tipo_item': 'video', 'url': 'https://youtube.com/watch?v=A', 'selected': False},
        {'title': 'Vídeo B', 'tipo_item': 'video', 'url': 'https://youtube.com/watch?v=B', 'selected': False}
    ]
    frame._on_search_completed(videos, "Vídeos de la lista", False)
    assert len(frame.navigation_stack) == 2, "Deben existir 2 niveles previos en la pila (Favoritos y Listas)"
    assert len(frame.resultados) == 2
    assert frame.resultados[0]['title'] == 'Vídeo A'

    # 1ª Pulsación de Escape: debe regresar a las listas de reproducción del canal (Nivel 2)
    frame.retroceder_nivel_o_limpiar()
    assert len(frame.navigation_stack) == 1, "Debe quedar 1 nivel en la pila tras retroceder"
    assert len(frame.resultados) == 2
    assert frame.resultados[0]['title'] == 'Playlist 1'
    assert frame.resultados[1]['title'] == 'Playlist 2'
    assert frame.lista_resultados.GetFirstSelected() == 1, "Debe recordar la Playlist 2 que estaba seleccionada"

    # 2ª Pulsación de Escape: debe regresar a Favoritos (Nivel 1)
    frame.retroceder_nivel_o_limpiar()
    assert len(frame.navigation_stack) == 0, "La pila debe quedar vacía al volver a Favoritos"
    assert frame.is_showing_favorites is True, "Debe volver a la vista de Favoritos"
    assert len(frame.resultados) == 1
    assert frame.resultados[0]['title'] == 'Canal de Favoritos'
    assert frame.lista_resultados.GetFirstSelected() == 0, "Debe recordar el canal de favoritos seleccionado"

    # 3ª Pulsación de Escape: sin niveles previos, debe limpiar resultados y enfocar búsqueda
    frame.retroceder_nivel_o_limpiar()
    assert len(frame.resultados) == 0, "Debe vaciar los resultados al pulsar Escape en el nivel raíz"
    assert frame.lista_resultados.GetItemCount() == 0
    assert frame.is_showing_favorites is False

    favorites_manager.obtener_nombres_listas_favoritos = orig_nombres
    frame.Destroy()
    print("  -> Navegación jerárquica y retroceso escalonado con Escape validados satisfactoriamente.")


def test_barra_progreso_no_alcanzable_por_tabulador():
    print("\n[Extra] Probando que la barra de progreso del reproductor esté excluida del tabulador...")
    import wx
    import ui
    app = wx.App.Get() or wx.App(False)
    vids = [{'title': 'Prueba Tab', 'channel': 'Canal', 'url': 'https://youtube.com/watch?v=1'}]
    dlg = ui.VideoPreviewDialog(None, vids)
    dlg.Show()
    app.Yield()

    # Verificar que AcceptsFocus y AcceptsFocusFromKeyboard retornen False en slider_pos
    assert not dlg.slider_pos.AcceptsFocus(), "slider_pos no debe aceptar foco normal"
    assert not dlg.slider_pos.AcceptsFocusFromKeyboard(), "slider_pos no debe aceptar foco de teclado"

    tab_stops = []
    f = dlg.FindFocus()
    for _ in range(12):
        if f == dlg.slider_pos:
            tab_stops.append('SLIDER_POS')
        else:
            tab_stops.append(f.GetLabel() if hasattr(f, 'GetLabel') else str(type(f)))
        f.Navigate(wx.NavigationKeyEvent.IsForward)
        app.Yield()
        f = dlg.FindFocus()

    assert 'SLIDER_POS' not in tab_stops, f"La barra de progreso no debe ser alcanzada por el tabulador. Tab stops: {tab_stops}"
    dlg.Destroy()
    print("  -> Barra de progreso excluida de la navegación por tabulador validada con éxito.")


def test_f8_porcentaje_y_sonido_descripcion():
    print("\n[Extra] Probando atajo F8 para anunciar porcentaje de descarga y sonido de espera en descripción...")
    import wx
    import ui
    import sound_manager
    import accessibility

    app = wx.App.Get() or wx.App(False)
    frame = ui.MainFrame()

    # 1. Probar F8 en MainFrame cuando NO hay descargas
    spoken = []
    orig_speak = accessibility.speak
    accessibility.speak = lambda msg: spoken.append(msg)
    try:
        frame.anunciar_porcentaje_descarga()
        assert len(spoken) > 0 and "No hay ninguna descarga en curso" in spoken[-1]

        # 2. Probar F8 en MainFrame cuando SÍ hay una descarga activa
        frame.btn_cancelar.Enable(True)
        frame.current_download_status = 'downloading'
        frame.current_download_percent = 57
        frame.total_cola = 1
        frame.indice_cola = 0
        frame.anunciar_porcentaje_descarga()
        assert "57 por ciento" in spoken[-1]

        # Descarga por lotes [2/5]
        frame.total_cola = 5
        frame.indice_cola = 1
        frame.current_download_percent = 83
        frame.anunciar_porcentaje_descarga()
        assert "[2/5] 83 por ciento" in spoken[-1]

        # Estado procesando
        frame.current_download_status = 'processing'
        frame.anunciar_porcentaje_descarga()
        assert "Procesando archivo final" in spoken[-1]
    finally:
        accessibility.speak = orig_speak
        frame.btn_cancelar.Enable(False)

    # 3. Probar atajo F8 en PlayerDialog
    class MockVlcPlayer:
        def __init__(self, cur_time=35000, length=100000):
            self._time = cur_time
            self._length = length
        def get_time(self):
            return self._time
        def get_length(self):
            return self._length

    player_dlg = ui.VideoPreviewDialog(frame, {'title': 'Vídeo Test', 'duration_seconds': 100})
    player_dlg.vlc_player = MockVlcPlayer(cur_time=45000, length=100000)
    spoken_p = []
    accessibility.speak = lambda msg: spoken_p.append(msg)
    try:
        player_dlg.anunciar_porcentaje()
        assert len(spoken_p) > 0 and "45 por ciento" in spoken_p[-1]
    finally:
        accessibility.speak = orig_speak
        player_dlg.on_cleanup()
        player_dlg.Destroy()

    # 4. Probar sonido de espera en DescriptionDialog durante obtención de descripción
    sound_manager.stop_waiting_sound()
    item_sin_cache = {'title': 'Vídeo para descripción', 'tipo_item': 'video', 'id': 'dummy123'}
    dlg_desc = ui.DescriptionDialog(frame, item_sin_cache)
    assert hasattr(dlg_desc, 'on_close'), "Debe tener método on_close"
    dlg_desc.on_close()
    assert not sound_manager.is_waiting_sound_running(), "Al cerrar el diálogo de descripción el sonido de espera debe detenerse"

    frame.Destroy()
    print("  -> Atajo F8 para porcentaje (descarga y reproductor) y sonido de espera en descripción validados con éxito.")


def test_coherencia_estados_interfaz_y_un_solo_item():
    print("Probando coherencia de interfaz, atenuación de menús y restricciones con 1 solo ítem o cola vacía...")
    import wx
    import ui
    app = wx.GetApp() or wx.App()
    frame = ui.MainFrame()
    try:
        # 1. Comprobar que existen los 8 menús sin duplicidades en Edición ni Favoritos
        menubar = frame.GetMenuBar()
        titulos_menus = [menubar.GetMenuLabel(i).replace("&", "") for i in range(menubar.GetMenuCount())]
        assert "Reproducción" in titulos_menus, "El menú Reproducción debe existir en la barra de menú"
        assert "Archivo" in titulos_menus and "Edición" in titulos_menus and "Favoritos" in titulos_menus

        # 2. Estado inicial con lista vacía y cola vacía
        assert not frame.resultados
        assert not frame.cola_reproduccion
        frame.actualizar_estados_interfaz()

        # Botones atenuados
        assert frame.btn_descargar.IsEnabled() is False, "Descargar debe estar atenuado sin ítems"
        assert frame.btn_previsualizar.IsEnabled() is False, "Reproducir selección debe estar atenuado sin ítems"
        assert frame.btn_reproducir_todo.IsEnabled() is False, "Reproducir toda la lista debe estar atenuado sin ítems"
        assert frame.btn_add_cola.IsEnabled() is False, "Añadir a la cola debe estar atenuado sin ítems"
        assert frame.btn_ver_cola.IsShown() is False, "Ver cola debe estar oculto con cola vacía"
        assert frame.btn_reproducir_cola.IsShown() is False, "Reproducir cola debe estar oculto con cola vacía"

        # Menús atenuados y cola ausente del menú cuando está vacía
        assert frame.item_descargar.IsEnabled() is False
        assert frame.item_descargar_todo.IsEnabled() is False
        assert frame.item_play_all.IsEnabled() is False
        assert frame.item_previsualizar.IsEnabled() is False
        assert frame.item_add_queue.IsEnabled() is False
        assert frame.menu_reproduccion.FindItemById(1082) is None, "Ver cola no debe aparecer en el menú con cola vacía"
        assert frame.menu_reproduccion.FindItemById(1081) is None, "Reproducir cola no debe aparecer en el menú con cola vacía"
        assert frame.menu_reproduccion.FindItemById(1083) is None, "Vaciar cola no debe aparecer en el menú con cola vacía"
        assert frame.item_sel_all.IsEnabled() is False
        assert frame.item_desel_all.IsEnabled() is False
        assert frame.item_inv_sel.IsEnabled() is False
        assert frame.item_sel_toggle.IsEnabled() is False

        # 3. Con exactamente 1 solo ítem
        un_video = [{
            'index': 1, 'id': 'vid_unico', 'title': 'Vídeo Único', 'channel': 'Canal Único',
            'duration': '02:00', 'duration_seconds': 120, 'views': '50',
            'url': 'http://yt.com/unico', 'is_playlist': False, 'is_channel': False, 'selected': False
        }]
        frame._on_search_completed(un_video, "Test 1 ítem")
        assert len(frame.resultados) == 1

        # Acciones para 1 ítem habilitadas
        assert frame.btn_descargar.IsEnabled() is True
        assert frame.btn_previsualizar.IsEnabled() is True
        assert frame.btn_add_cola.IsEnabled() is True
        assert frame.item_descargar.IsEnabled() is True
        assert frame.item_previsualizar.IsEnabled() is True
        assert frame.item_add_queue.IsEnabled() is True

        # Acciones que no tienen sentido con 1 solo ítem DEBEN estar atenuadas
        assert frame.btn_reproducir_todo.IsEnabled() is False, "Reproducir toda la lista debe estar atenuado con 1 solo ítem"
        assert frame.item_play_all.IsEnabled() is False, "Menú Reproducir toda la lista debe estar atenuado con 1 solo ítem"
        assert frame.item_descargar_todo.IsEnabled() is False, "Descargar todos debe estar atenuado con 1 solo ítem"
        assert frame.item_sel_toggle.IsEnabled() is False, "Marcar/desmarcar debe estar atenuado con 1 solo ítem"
        assert frame.item_sel_all.IsEnabled() is False, "Seleccionar todos debe estar atenuado con 1 solo ítem"
        assert frame.item_desel_all.IsEnabled() is False, "Deseleccionar todos debe estar atenuado con 1 solo ítem"
        assert frame.item_inv_sel.IsEnabled() is False, "Invertir selección debe estar atenuado con 1 solo ítem"

        # Comprobar que marcar/desmarcar con 1 solo ítem no hace marcas
        frame.toggle_seleccion_actual()
        assert frame.resultados[0]['selected'] is False, "No debe marcar elemento si la lista tiene 1 solo ítem"

        # 4. Con múltiples ítems (>1)
        dos_videos = [
            {'index': 1, 'id': 'v1', 'title': 'V1', 'channel': 'C1', 'duration': '01:00', 'duration_seconds': 60, 'views': '10', 'url': 'http://yt.com/1', 'is_playlist': False, 'is_channel': False, 'selected': False},
            {'index': 2, 'id': 'v2', 'title': 'V2', 'channel': 'C2', 'duration': '02:00', 'duration_seconds': 120, 'views': '20', 'url': 'http://yt.com/2', 'is_playlist': False, 'is_channel': False, 'selected': False}
        ]
        frame._on_search_completed(dos_videos, "Test 2 ítems")
        assert len(frame.resultados) == 2
        assert frame.btn_reproducir_todo.IsEnabled() is True
        assert frame.item_play_all.IsEnabled() is True
        assert frame.item_descargar_todo.IsEnabled() is True
        assert frame.item_sel_toggle.IsEnabled() is True
        assert frame.item_sel_all.IsEnabled() is True
        assert frame.item_desel_all.IsEnabled() is True
        assert frame.item_inv_sel.IsEnabled() is True

        # 5. Comprobar ciclo de vida de la cola de reproducción
        assert frame.btn_ver_cola.IsShown() is False
        assert frame.btn_reproducir_cola.IsShown() is False
        assert frame.menu_reproduccion.FindItemById(1082) is None
        frame.agregar_a_cola_reproduccion(items=[{'id': 'q1', 'title': 'Tema Cola 1', 'url': 'http://yt.com/q1'}])
        assert len(frame.cola_reproduccion) == 1
        assert frame.btn_ver_cola.IsShown() is True
        assert frame.btn_reproducir_cola.IsShown() is True
        assert frame.menu_reproduccion.FindItemById(1082) is not None
        assert frame.menu_reproduccion.FindItemById(1081) is not None
        assert frame.menu_reproduccion.FindItemById(1083) is not None

        frame.vaciar_cola_reproduccion()
        assert len(frame.cola_reproduccion) == 0
        assert frame.btn_ver_cola.IsShown() is False
        assert frame.btn_reproducir_cola.IsShown() is False
        assert frame.menu_reproduccion.FindItemById(1082) is None
        assert frame.menu_reproduccion.FindItemById(1081) is None
        assert frame.menu_reproduccion.FindItemById(1083) is None

    finally:
        frame.Destroy()

    print("  -> Coherencia y visibilidad condicional de cola validadas correctamente.")


def test_modo_locuciones_y_deteccion_lector_pantalla():
    print("\n[Extra] Probando modo de locuciones y detección inteligente de lector de pantalla...")
    import downloader
    import accessibility
    import ui
    import wx
    from unittest.mock import MagicMock, patch

    # 1. Comprobar DEFAULT_CONFIG
    assert 'modo_locuciones' in downloader.DEFAULT_CONFIG, "modo_locuciones debe estar en DEFAULT_CONFIG"
    assert downloader.DEFAULT_CONFIG['modo_locuciones'] == 'auto'

    # 2. Modo 'auto': si no hay lector activo, NO emite locución
    accessibility.set_modo_locuciones('auto')
    with patch('accessibility.is_app_active', return_value=True), \
         patch('accessibility.is_screen_reader_active', return_value=False), \
         patch('accessibility._speaker') as mock_speaker:
        accessibility.speak("Mensaje para videntes que debe silenciarse")
        mock_speaker.speak.assert_not_called()

    # 3. Modo 'auto': si SÍ hay lector activo, SÍ emite locución
    accessibility.set_modo_locuciones('auto')
    with patch('accessibility.is_app_active', return_value=True), \
         patch('accessibility.is_screen_reader_active', return_value=True), \
         patch('accessibility._speaker') as mock_speaker:
        accessibility.speak("Mensaje para lector activo")
        mock_speaker.speak.assert_called_with("Mensaje para lector activo", interrupt=True)

    # 4. Modo 'desactivado': nunca emite locución, incluso con lector activo
    accessibility.set_modo_locuciones('desactivado')
    with patch('accessibility.is_app_active', return_value=True), \
         patch('accessibility.is_screen_reader_active', return_value=True), \
         patch('accessibility._speaker') as mock_speaker:
        accessibility.speak("Mensaje con locuciones desactivadas")
        mock_speaker.speak.assert_not_called()

    # 5. Modo 'siempre': emite locución incluso si no hay lector activo
    accessibility.set_modo_locuciones('siempre')
    with patch('accessibility.is_app_active', return_value=True), \
         patch('accessibility.is_screen_reader_active', return_value=False), \
         patch('accessibility._speaker') as mock_speaker:
        accessibility.speak("Mensaje forzado siempre")
        mock_speaker.speak.assert_called_with("Mensaje forzado siempre", interrupt=True)

    # Restaurar modo 'auto'
    accessibility.set_modo_locuciones('auto')

    # 6. Comprobar presencia de choice_tts en OptionsDialog
    app = wx.GetApp() or wx.App()
    parent = wx.Frame(None)
    dlg = ui.OptionsDialog(parent)
    assert hasattr(dlg, 'choice_tts'), "OptionsDialog debe contener el control choice_tts"
    assert dlg.choice_tts.GetCount() == 3, "choice_tts debe tener 3 opciones (auto, siempre, desactivado)"
    dlg.Destroy()
    parent.Destroy()

    print("  -> Modo de locuciones y detección de lector de pantalla validados exitosamente.")


def test_pegar_enlace_canal_o_lista():
    print("\n[Prueba] Verificando búsqueda y pegado de enlace de canal y lista como contenedores...")
    import wx
    import ui
    from downloader import YouTubeDownloader, agregar_favorito, obtener_favoritos, eliminar_favorito, eliminar_lista_favoritos, detectar_tipo_elemento
    from unittest.mock import patch

    dl = YouTubeDownloader()

    # 1. Simulación de canal
    mock_ch_entry = {
        'id': '@CanalEjemplo',
        'title': 'Canal de Prueba',
        'channel': 'Canal de Prueba',
        'channel_follower_count': 120000,
        '_type': 'playlist',
        'channel_url': 'https://www.youtube.com/@CanalEjemplo',
        'entries': []
    }
    with patch.object(dl, 'extraer_info_contenedor', return_value=dl._procesar_entries([mock_ch_entry], is_channel_list=True)):
        res_ch = dl.buscar("https://www.youtube.com/@CanalEjemplo")
        assert len(res_ch) == 1, "Debe retornar exactamente 1 elemento para el canal"
        assert res_ch[0]['is_channel'] is True
        assert res_ch[0]['is_playlist'] is False
        assert res_ch[0]['title'] == 'Canal de Prueba'
        assert detectar_tipo_elemento(res_ch[0]) == 'channel'

        # Probar agregar canal a favoritos
        agregar_favorito(res_ch[0], "TestCanales")
        favs = obtener_favoritos("TestCanales")
        assert len(favs) == 1
        assert favs[0]['is_channel'] is True
        assert favs[0]['title'] == 'Canal de Prueba'
        eliminar_lista_favoritos("TestCanales")

    # 2. Simulación de playlist
    mock_pl_entry = {
        'id': 'PL1234567890',
        'title': 'Lista de Reproducción de Prueba',
        'uploader': 'Creador',
        'playlist_count': 42,
        '_type': 'playlist',
        'webpage_url': 'https://www.youtube.com/playlist?list=PL1234567890',
        'entries': []
    }
    with patch.object(dl, 'extraer_info_contenedor', return_value=dl._procesar_entries([mock_pl_entry], is_playlist_list=True)):
        res_pl = dl.buscar("https://www.youtube.com/playlist?list=PL1234567890")
        assert len(res_pl) == 1, "Debe retornar exactamente 1 elemento para la lista"
        assert res_pl[0]['is_channel'] is False
        assert res_pl[0]['is_playlist'] is True
        assert res_pl[0]['title'] == 'Lista de Reproducción de Prueba'
        assert detectar_tipo_elemento(res_pl[0]) == 'playlist'

        # Probar agregar playlist a favoritos
        agregar_favorito(res_pl[0], "TestPlaylists")
        favs_pl = obtener_favoritos("TestPlaylists")
        assert len(favs_pl) == 1
        assert favs_pl[0]['is_playlist'] is True
        assert favs_pl[0]['title'] == 'Lista de Reproducción de Prueba'
        eliminar_lista_favoritos("TestPlaylists")

    # 3. Comprobación en interfaz gráfica
    app = wx.GetApp() or wx.App()
    frame = ui.MainFrame()
    frame.last_search_query = "https://www.youtube.com/@CanalEjemplo"
    frame._on_search_completed(res_ch, "https://www.youtube.com/@CanalEjemplo", False)

    assert frame.lista_resultados.GetItemCount() == 1
    assert frame.lista_resultados.GetItemText(0, 0) == "Canal de Prueba"
    assert frame.btn_siguientes.IsEnabled() is False
    assert "Canal obtenido" in frame.lbl_progreso_detalle.GetLabel()

    # 4. Verificar que ejecutar_busqueda / on_btn_buscar con URL de canal (@Cegatos) devuelve el contenedor único (no lista directa de vídeos)
    mock_cegatos = {
        'id': 'UCH0Xed5jwPmcN3WyM-RvJNw',
        'title': 'Cegatos - Videos',
        'channel': 'Cegatos',
        'channel_follower_count': 292,
        '_type': 'playlist',
        'channel_url': 'https://www.youtube.com/channel/UCH0Xed5jwPmcN3WyM-RvJNw',
        'entries': []
    }
    cont_cegatos = dl._procesar_entries([mock_cegatos], is_channel_list=True)
    assert cont_cegatos[0]['title'] == 'Cegatos'
    frame.modo_boton_buscar = 'buscar'
    frame.txt_busqueda.SetValue("https://www.youtube.com/@Cegatos")
    called = {}
    def _sync_thread(*args, **kwargs):
        target = kwargs.get('target') or args[0]
        class _T:
            def start(self): target()
        return _T()

    with patch.object(frame, 'verificar_libreria_ytdlp', return_value=True), \
         patch.object(frame.downloader, 'buscar', return_value=cont_cegatos) as mock_buscar, \
         patch.object(frame, 'ejecutar_busqueda_canal_videos') as mock_list_vids, \
         patch('main_search_mixin.sound_manager'), \
         patch('main_search_mixin.accessibility'), \
         patch('main_search_mixin.threading.Thread', side_effect=_sync_thread), \
         patch('main_search_mixin.wx.CallAfter', side_effect=lambda fn, *a: fn(*a)):
        frame.on_btn_buscar()
        mock_buscar.assert_called_once()
        mock_list_vids.assert_not_called()

    assert frame.lista_resultados.GetItemCount() == 1
    assert frame.lista_resultados.GetItemText(0, 0) == "Cegatos"
    assert frame.resultados[0]['is_channel'] is True

    frame.Destroy()

    print("  -> Búsqueda y guardado en favoritos de canal/lista como contenedor validados correctamente.")


def test_playlist_enter_y_menu_contextual():
    print("\n[Extra] Probando activación (Enter) y menú contextual sobre listas de reproducción...")
    import wx
    import ui

    app = wx.App.Get() or wx.App(False)
    frame = ui.MainFrame()

    playlist_item = {
        'index': 1,
        'id': 'PLtest123',
        'title': 'Lista Especial',
        'channel': 'Canal Test',
        'channel_url': 'https://www.youtube.com/@CanalTest',
        'duration': '10 vídeos',
        'views': '10 vídeos',
        'url': 'https://www.youtube.com/playlist?list=PLtest123',
        'is_playlist': True,
        'is_channel': False,
        'selected': False
    }

    frame.resultados = [playlist_item]
    frame.lista_resultados.DeleteAllItems()
    frame.lista_resultados.InsertItem(0, playlist_item['title'])
    frame.lista_resultados.Select(0)
    frame.lista_resultados.Focus(0)

    # 1. Probar Enter vía on_char_hook y on_lista_key_down
    llamadas_busqueda = []
    frame.ejecutar_busqueda_playlist_videos = lambda url, title='': llamadas_busqueda.append((url, title))

    class MockKeyEvent:
        def __init__(self, kc):
            self._kc = kc
        def GetKeyCode(self):
            return self._kc
        def GetModifiers(self):
            return 0
        def Skip(self):
            pass

    frame.lista_resultados.SetFocus()
    frame.FindFocus = lambda: frame.lista_resultados

    frame.on_char_hook(MockKeyEvent(wx.WXK_RETURN))
    assert len(llamadas_busqueda) == 1, "Enter en on_char_hook debe llamar a ejecutar_busqueda_playlist_videos"
    assert llamadas_busqueda[0] == (playlist_item['url'], playlist_item['title'])

    frame.on_lista_key_down(MockKeyEvent(wx.WXK_RETURN))
    assert len(llamadas_busqueda) == 2, "Enter en on_lista_key_down debe llamar a ejecutar_busqueda_playlist_videos"

    # 2. Probar menú contextual en playlist
    menu_items = []
    def mock_popup(menu, *args, **kwargs):
        menu_items.extend([item.GetItemLabelText() for item in menu.GetMenuItems()])
    frame.PopupMenu = mock_popup

    evt_ctx = wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU)
    frame.on_context_menu(evt_ctx)
    assert len(menu_items) > 0, "El menú contextual debe mostrarse sin lanzar excepciones"
    assert any("Ver vídeos de esta lista" in it for it in menu_items), f"El menú contextual debe incluir opción para ver vídeos: {menu_items}"
    assert any("Descargar todos los vídeos de esta lista" in it for it in menu_items), "Debe incluir opción de descarga"

    frame.Destroy()
    print("  -> Activación por Enter y menú contextual de playlist validados satisfactoriamente.")


def test_menu_contextual_youtube_music_adaptativo():
    print("\n[Extra] Probando menú contextual adaptativo para YouTube Music vs Vídeos estándar...")
    import wx
    import ui
    app = wx.GetApp() or wx.App(False)
    frame = ui.MainFrame()

    # Caso 1: Item YouTube Music
    music_item = {
        'id': 'PPh67KQ7Uz8',
        'title': 'El hombre del norte',
        'channel': 'Juan Pardo - Topic',
        'url': 'https://music.youtube.com/watch?v=PPh67KQ7Uz8',
        'duration': '03:40',
        'is_music': True,
        'tipo_item': 'music',
        'artist': 'Juan Pardo',
        'album': 'Qué Tienes en la Cama?'
    }
    frame.resultados = [music_item]
    frame.lista_resultados.InsertItem(0, music_item['title'])
    frame.lista_resultados.Select(0)

    menu_labels = []
    def mock_popup(menu, *args, **kwargs):
        menu_labels.extend([item.GetItemLabelText() for item in menu.GetMenuItems()])
    frame.PopupMenu = mock_popup

    evt = wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU)
    frame.on_context_menu(evt)

    assert any('Canciones del mismo artista' in l for l in menu_labels), f"Falta Canciones del mismo artista: {menu_labels}"
    assert any('Álbumes del mismo artista' in l for l in menu_labels), f"Falta Álbumes del mismo artista: {menu_labels}"
    assert any('Canciones del mismo álbum' in l for l in menu_labels), f"Falta Canciones del mismo álbum: {menu_labels}"
    assert any('Copiar enlace del artista' in l for l in menu_labels), f"Falta Copiar enlace del artista: {menu_labels}"
    assert not any('vídeos del canal' in l for l in menu_labels), f"No debe tener vídeos del canal: {menu_labels}"

    # Probar que las funciones de búsqueda de artista, álbumes del artista y álbum ejecutan correctamente sin excepción
    frame.mostrar_canciones_mismo_artista(music_item)
    assert frame.txt_busqueda.GetValue() == "Juan Pardo"
    assert frame.choice_tipo_busqueda.GetSelection() == 3

    from unittest.mock import patch
    with patch.object(frame, 'ejecutar_busqueda_artista_albumes') as mock_alb_art:
        frame.mostrar_albumes_mismo_artista(music_item)
        assert mock_alb_art.called
        assert mock_alb_art.call_args.args[0] == "Juan Pardo"

    frame.mostrar_canciones_mismo_album(music_item)
    assert "Juan Pardo" in frame.txt_busqueda.GetValue() and "Qué Tienes en la Cama" in frame.txt_busqueda.GetValue()
    assert frame.choice_tipo_busqueda.GetSelection() == 3

    # Caso 1b: Item Álbum de YouTube Music (menú contextual específico de álbum)
    menu_labels.clear()
    album_item = {
        'id': 'MPREb_zoCGxWcfuQK',
        'title': 'Ismael Serrano. Sinfónico',
        'channel': 'Ismael Serrano',
        'url': 'https://music.youtube.com/browse/MPREb_zoCGxWcfuQK',
        'duration': 'Álbum',
        'is_playlist': True,
        'is_music': True,
        'is_album': True,
        'tipo_item': 'album',
        'artist': 'Ismael Serrano',
        'artist_id': 'UCnHmjmWw3Ry79pgIsBiKtfA',
        'album_id': 'MPREb_zoCGxWcfuQK',
        'year': '2024',
    }
    frame.resultados = [album_item]
    frame.lista_resultados.DeleteAllItems()
    frame.lista_resultados.InsertItem(0, album_item['title'])
    frame.lista_resultados.Select(0)
    frame.on_context_menu(evt)
    assert any('Ver canciones de este álbum' in l for l in menu_labels), f"Falta Ver canciones de este álbum: {menu_labels}"
    assert any('Álbumes del mismo artista' in l for l in menu_labels), f"Falta Álbumes del mismo artista en menú de álbum: {menu_labels}"

    # Caso 2: Item Vídeo convencional
    frame.choice_tipo_busqueda.SetSelection(0)
    frame.on_tipo_busqueda_changed()
    menu_labels.clear()
    video_item = {
        'id': 'vid1',
        'title': 'Tutorial Python',
        'channel': 'Canal Programacion',
        'url': 'https://youtube.com/watch?v=vid1',
        'duration': '10:00',
        'is_music': False,
        'tipo_item': 'video'
    }
    frame.resultados = [video_item]
    frame.lista_resultados.DeleteAllItems()
    frame.lista_resultados.InsertItem(0, video_item['title'])
    frame.lista_resultados.Select(0)
    frame.on_context_menu(evt)

    assert any('Mostrar vídeos del canal' in l for l in menu_labels), f"Debe tener vídeos del canal: {menu_labels}"
    assert not any('Canciones del mismo artista' in l for l in menu_labels), f"No debe tener canciones de artista: {menu_labels}"
    assert not any('Álbumes del mismo artista' in l for l in menu_labels), f"No debe tener álbumes de artista: {menu_labels}"
    frame.Destroy()
    print("  -> Menú contextual adaptativo validado satisfactoriamente.")


def test_columnas_adaptativas_youtube_music():
    print("\n[Prueba] Verificando columnas adaptativas en YouTube Music vs vídeos estándar...")
    import wx
    import ui

    app = wx.GetApp() or wx.App()
    frame = ui.MainFrame()

    # 1. Verificar columnas iniciales estándar
    assert frame.lista_resultados.GetColumn(0).GetText() == "Título"
    assert frame.lista_resultados.GetColumn(1).GetText() == "Canal"
    assert frame.lista_resultados.GetColumn(2).GetText() == "Duración"
    assert frame.lista_resultados.GetColumn(3).GetText() == "Visitas"
    assert frame.lista_resultados.GetColumn(1).GetWidth() == 220

    # 2. Resultados de YouTube Music
    items_musica = [
        {
            'id': 'm1',
            'title': 'Caballo de batalla',
            'channel': 'Juan Pardo',
            'artist': 'Juan Pardo',
            'album': 'Caballo de Batalla',
            'year': '2012',
            'duration': '4:10',
            'views': '1,4 M',
            'url': 'https://music.youtube.com/watch?v=m1',
            'is_music': True,
            'tipo_item': 'music'
        }
    ]
    frame.last_search_query = "Juan Pardo"
    frame._on_search_completed(items_musica, "Juan Pardo", append=False)

    # Columnas deben ser Título, Artista, Álbum, Duración
    assert frame.lista_resultados.GetColumn(0).GetText() == "Título"
    assert frame.lista_resultados.GetColumn(1).GetText() == "Artista"
    assert frame.lista_resultados.GetColumn(2).GetText() == "Álbum"
    assert frame.lista_resultados.GetColumn(3).GetText() == "Duración"

    # Valores de la fila
    assert frame.lista_resultados.GetItemText(0, 0) == "Caballo de batalla"
    assert frame.lista_resultados.GetItem(0, 1).GetText() == "Juan Pardo"
    assert frame.lista_resultados.GetItem(0, 2).GetText() == "Caballo de Batalla (2012)"
    assert frame.lista_resultados.GetItem(0, 3).GetText() == "4:10"

    # Marcar ítem con _actualizar_item_fila y verificar que se conservan las columnas de música
    frame.resultados[0]['selected'] = True
    frame._actualizar_item_fila(0)
    assert "Caballo de batalla" in frame.lista_resultados.GetItemText(0, 0)
    assert frame.lista_resultados.GetItem(0, 1).GetText() == "Juan Pardo"
    assert frame.lista_resultados.GetItem(0, 2).GetText() == "Caballo de Batalla (2012)"
    assert frame.lista_resultados.GetItem(0, 3).GetText() == "4:10"

    # 3. Limpiar resultados debe restaurar las columnas estándar
    frame.limpiar_resultados()
    assert frame.lista_resultados.GetColumn(0).GetText() == "Título"
    assert frame.lista_resultados.GetColumn(1).GetText() == "Canal"
    assert frame.lista_resultados.GetColumn(2).GetText() == "Duración"
    assert frame.lista_resultados.GetColumn(3).GetText() == "Visitas"

    # 4. Resultados de vídeo estándar
    items_video = [
        {
            'id': 'v1',
            'title': 'Vídeo Normal',
            'channel': 'Canal Normal',
            'duration': '12:34',
            'views': '50.000',
            'url': 'https://youtube.com/watch?v=v1',
            'is_music': False,
            'tipo_item': 'video'
        }
    ]
    frame.last_search_query = "video normal"
    frame._on_search_completed(items_video, "video normal", append=False)

    assert frame.lista_resultados.GetColumn(0).GetText() == "Título"
    assert frame.lista_resultados.GetColumn(1).GetText() == "Canal"
    assert frame.lista_resultados.GetColumn(2).GetText() == "Duración"
    assert frame.lista_resultados.GetColumn(3).GetText() == "Visitas"
    assert frame.lista_resultados.GetItem(0, 1).GetText() == "Canal Normal"
    assert frame.lista_resultados.GetItem(0, 2).GetText() == "12:34"
    assert frame.lista_resultados.GetItem(0, 3).GetText() == "50.000"

    frame.Destroy()
    print("  -> Columnas adaptativas de la tabla validadas satisfactoriamente.")


def test_favoritos_mixtos_columnas_y_menu_contextual():
    print("\n[Prueba] Verificando lista de favoritos mixtos (música + vídeo): columnas adaptativas y menú contextual...")
    import wx
    import ui
    from downloader import agregar_favorito, eliminar_lista_favoritos, obtener_favoritos
    from unittest.mock import patch

    app = wx.GetApp() or wx.App()
    frame = ui.MainFrame()

    # Preparamos una lista de favoritos temporal 'TestMixto'
    eliminar_lista_favoritos('TestMixto')
    item_musica = {
        'id': 'mus_fav_1',
        'title': 'Caballo de batalla',
        'channel': 'Juan Pardo',
        'artist': 'Juan Pardo',
        'album': 'Caballo de Batalla',
        'year': '2012',
        'duration': '4:10',
        'views': '1,4 M',
        'url': 'https://music.youtube.com/watch?v=mus_fav_1',
        'is_music': True,
        'tipo_item': 'music'
    }
    item_video = {
        'id': 'vid_fav_1',
        'title': 'Tutorial Python 2026',
        'channel': 'Canal Programación',
        'duration': '15:30',
        'views': '250.000',
        'url': 'https://youtube.com/watch?v=vid_fav_1',
        'is_music': False,
        'tipo_item': 'video'
    }

    agregar_favorito(item_musica, 'TestMixto')
    agregar_favorito(item_video, 'TestMixto')

    # Cargar en la interfaz la lista de favoritos mixtos
    frame.mostrar_favoritos_de_lista('TestMixto', push_state=False)

    # 1. Comprobar encabezados mixtos
    assert frame.lista_resultados.GetItemCount() == 2
    assert frame.lista_resultados.GetColumn(0).GetText() == "Título"
    assert frame.lista_resultados.GetColumn(1).GetText() == "Canal / Artista"
    assert frame.lista_resultados.GetColumn(2).GetText() == "Duración"
    assert frame.lista_resultados.GetColumn(3).GetText() == "Detalle / Álbum"

    # 2. Comprobar filas
    # Fila 0: Música
    txt_tit_0 = frame.lista_resultados.GetItemText(0, 0)
    assert "[Canción]" in txt_tit_0 and "Caballo de batalla" in txt_tit_0
    assert frame.lista_resultados.GetItem(0, 1).GetText() == "Juan Pardo"
    assert frame.lista_resultados.GetItem(0, 2).GetText() == "4:10"
    assert "Caballo de Batalla (2012)" in frame.lista_resultados.GetItem(0, 3).GetText()

    # Fila 1: Vídeo
    txt_tit_1 = frame.lista_resultados.GetItemText(1, 0)
    assert "[Vídeo]" in txt_tit_1 and "Tutorial Python 2026" in txt_tit_1
    assert frame.lista_resultados.GetItem(1, 1).GetText() == "Canal Programación"
    assert frame.lista_resultados.GetItem(1, 2).GetText() == "15:30"
    assert "250.000" in frame.lista_resultados.GetItem(1, 3).GetText()

    # 3. Comprobar menú contextual independiente según la fila enfocada
    menu_labels = []
    def capture_menu(menu):
        for it in menu.GetMenuItems():
            menu_labels.append(it.GetItemLabelText())

    # Probar fila 0 (Música)
    frame.lista_resultados.Select(0)
    evt = wx.ContextMenuEvent(wx.wxEVT_CONTEXT_MENU)
    with patch.object(frame, 'PopupMenu', side_effect=capture_menu):
        frame.on_context_menu(evt)

    assert any('Canciones del mismo artista' in l for l in menu_labels), f"Música debe tener 'Canciones del mismo artista': {menu_labels}"
    assert any('Canciones del mismo álbum' in l for l in menu_labels), f"Música debe tener 'Canciones del mismo álbum': {menu_labels}"
    assert any('Copiar enlace del artista' in l for l in menu_labels), f"Música debe tener 'Copiar enlace del artista': {menu_labels}"
    assert not any('Mostrar vídeos del canal al que pertenece' in l for l in menu_labels), "Música no debe tener 'Mostrar vídeos del canal'"

    # Probar fila 1 (Vídeo)
    menu_labels.clear()
    frame.lista_resultados.Select(1)
    with patch.object(frame, 'PopupMenu', side_effect=capture_menu):
        frame.on_context_menu(evt)

    assert any('Mostrar vídeos del canal' in l for l in menu_labels), f"Vídeo debe tener 'Mostrar vídeos del canal': {menu_labels}"
    assert not any('Canciones del mismo artista' in l for l in menu_labels), "Vídeo no debe tener canciones de artista"

    # Limpieza
    eliminar_lista_favoritos('TestMixto')
    frame.Destroy()
    print("  -> Favoritos mixtos: columnas unificadas y menú contextual individual validados con éxito.")


def test_recalculo_columnas_al_eliminar_favoritos():
    print("\n[Prueba] Verificando recálculo automático de columnas al eliminar un elemento de favoritos...")
    import wx
    import ui
    from downloader import agregar_favorito, eliminar_lista_favoritos, obtener_favoritos
    from unittest.mock import patch

    app = wx.GetApp() or wx.App()
    frame = ui.MainFrame()

    eliminar_lista_favoritos('TestRecalculo')
    item_musica = {
        'id': 'mus_rec_1',
        'title': 'Canción Única',
        'channel': 'Artista Solitario',
        'artist': 'Artista Solitario',
        'album': 'Álbum Uno',
        'year': '2024',
        'duration': '3:30',
        'views': '500.000',
        'url': 'https://music.youtube.com/watch?v=mus_rec_1',
        'is_music': True,
        'tipo_item': 'music'
    }
    item_video1 = {
        'id': 'vid_rec_1',
        'title': 'Vídeo Uno',
        'channel': 'Canal A',
        'duration': '10:00',
        'views': '100.000',
        'url': 'https://youtube.com/watch?v=vid_rec_1',
        'is_music': False,
        'tipo_item': 'video'
    }
    item_video2 = {
        'id': 'vid_rec_2',
        'title': 'Vídeo Dos',
        'channel': 'Canal B',
        'duration': '20:00',
        'views': '200.000',
        'url': 'https://youtube.com/watch?v=vid_rec_2',
        'is_music': False,
        'tipo_item': 'video'
    }

    agregar_favorito(item_musica, 'TestRecalculo')
    agregar_favorito(item_video1, 'TestRecalculo')
    agregar_favorito(item_video2, 'TestRecalculo')

    # Cargar lista: debe empezar en modo mixto (Canal / Artista)
    frame.mostrar_favoritos_de_lista('TestRecalculo', push_state=False)
    assert frame.lista_resultados.GetItemCount() == 3
    assert frame.lista_resultados.GetColumn(1).GetText() == "Canal / Artista"
    assert frame.lista_resultados.GetColumn(3).GetText() == "Detalle / Álbum"

    # 1. Eliminamos la única canción (ítem 0) con Supr sin diálogo de confirmación (mock)
    frame.lista_resultados.Select(0)
    with patch('ui.pedir_confirmacion_eliminar_favorito', return_value=True), patch('ui_mpv.pedir_confirmacion_eliminar_favorito', return_value=True):
        frame.eliminar_favorito_seleccion()

    # Ahora solo quedan 2 vídeos: ¡las cabeceras deben haber cambiado automáticamente a modo vídeo!
    assert frame.lista_resultados.GetItemCount() == 2
    assert frame.lista_resultados.GetColumn(0).GetText() == "Título"
    assert frame.lista_resultados.GetColumn(1).GetText() == "Canal"
    assert frame.lista_resultados.GetColumn(2).GetText() == "Duración"
    assert frame.lista_resultados.GetColumn(3).GetText() == "Visitas"
    # Verificar celdas de los vídeos actualizadas
    assert frame.lista_resultados.GetItem(0, 1).GetText() == "Canal A"
    assert frame.lista_resultados.GetItem(0, 2).GetText() == "10:00"
    assert frame.lista_resultados.GetItem(0, 3).GetText() == "100.000"

    # 2. Ahora añadimos la canción de nuevo y eliminamos los 2 vídeos
    agregar_favorito(item_musica, 'TestRecalculo')
    frame.mostrar_favoritos_de_lista('TestRecalculo', push_state=False)
    assert frame.lista_resultados.GetItemCount() == 3
    assert frame.lista_resultados.GetColumn(1).GetText() == "Canal / Artista"

    # Eliminamos el primer vídeo (ítem 0)
    frame.lista_resultados.Select(0)
    with patch('ui.pedir_confirmacion_eliminar_favorito', return_value=True), patch('ui_mpv.pedir_confirmacion_eliminar_favorito', return_value=True):
        frame.eliminar_favorito_seleccion()
    # Aún queda 1 vídeo y 1 canción -> sigue en modo mixto
    assert frame.lista_resultados.GetItemCount() == 2
    assert frame.lista_resultados.GetColumn(1).GetText() == "Canal / Artista"

    # Eliminamos el segundo vídeo (ítem 0)
    frame.lista_resultados.Select(0)
    with patch('ui.pedir_confirmacion_eliminar_favorito', return_value=True), patch('ui_mpv.pedir_confirmacion_eliminar_favorito', return_value=True):
        frame.eliminar_favorito_seleccion()

    # ¡Ahora solo queda la canción!: las cabeceras deben haber cambiado automáticamente a modo música
    assert frame.lista_resultados.GetItemCount() == 1
    assert frame.lista_resultados.GetColumn(0).GetText() == "Título"
    assert frame.lista_resultados.GetColumn(1).GetText() == "Artista"
    assert frame.lista_resultados.GetColumn(2).GetText() == "Álbum"
    assert frame.lista_resultados.GetColumn(3).GetText() == "Duración"
    assert frame.lista_resultados.GetItem(0, 1).GetText() == "Artista Solitario"
    assert frame.lista_resultados.GetItem(0, 2).GetText() == "Álbum Uno (2024)"
    assert frame.lista_resultados.GetItem(0, 3).GetText() == "3:30"

    eliminar_lista_favoritos('TestRecalculo')
    frame.Destroy()
    print("  -> Recálculo dinámico de columnas al eliminar elementos validado con éxito.")


def test_mostrar_canciones_mismo_album_ui():
    print("\n[Extra] Probando acción 'Canciones del mismo álbum' en la interfaz...")
    import wx
    from unittest.mock import patch
    from ui import MainFrame
    app = wx.GetApp() or wx.App(False)
    frame = MainFrame()

    item_music = {
        'id': 'xyUleiHwNmU',
        'title': 'Caballo de batalla',
        'channel': 'Juan Pardo',
        'artist': 'Juan Pardo',
        'album': 'Caballo de Batalla',
        'album_id': 'MPREb_cdrcdVwL6HK',
        'duration': '4:10',
        'duration_seconds': 250,
        'views': '--',
        'url': 'https://music.youtube.com/watch?v=xyUleiHwNmU',
        'is_music': True,
        'tipo_item': 'music',
        'selected': False
    }

    mock_album_tracks = [
        {
            'index': 1,
            'id': 'E3ie3kI-G4o',
            'title': 'Amor bueno',
            'channel': 'Juan Pardo',
            'artist': 'Juan Pardo',
            'album': 'Caballo de Batalla',
            'album_id': 'MPREb_cdrcdVwL6HK',
            'duration': '3:40',
            'duration_seconds': 220,
            'views': '--',
            'url': 'https://music.youtube.com/watch?v=E3ie3kI-G4o',
            'is_music': True,
            'tipo_item': 'music',
            'selected': False
        },
        {
            'index': 2,
            'id': 'xyUleiHwNmU',
            'title': 'Caballo de batalla',
            'channel': 'Juan Pardo',
            'artist': 'Juan Pardo',
            'album': 'Caballo de Batalla',
            'album_id': 'MPREb_cdrcdVwL6HK',
            'duration': '4:10',
            'duration_seconds': 250,
            'views': '--',
            'url': 'https://music.youtube.com/watch?v=xyUleiHwNmU',
            'is_music': True,
            'tipo_item': 'music',
            'selected': False
        }
    ]

    frame.resultados = [item_music]
    frame.lista_resultados.DeleteAllItems()
    frame.lista_resultados.InsertItem(0, item_music['title'])
    frame.lista_resultados.Select(0)

    with patch.object(frame, 'ejecutar_busqueda_album_canciones') as mock_ejecutar:
        frame.mostrar_canciones_mismo_album(item_music)
        mock_ejecutar.assert_called_once_with('MPREb_cdrcdVwL6HK', album_title='Caballo de Batalla', artist_name='Juan Pardo')

    frame.last_search_kind = 'album_canciones'
    frame._on_search_completed(mock_album_tracks, "Canciones de Caballo de Batalla", append=False)
    assert frame.lista_resultados.GetItemCount() == 2
    assert frame.lista_resultados.GetColumn(1).GetText() == "Artista"
    assert frame.lista_resultados.GetColumn(2).GetText() == "Álbum"
    assert frame.lista_resultados.GetColumn(3).GetText() == "Duración"
    assert frame.lista_resultados.GetItem(0, 0).GetText() == "Amor bueno"
    assert frame.lista_resultados.GetItem(0, 1).GetText() == "Juan Pardo"
    assert frame.lista_resultados.GetItem(0, 2).GetText() == "Caballo de Batalla"
    assert frame.lista_resultados.GetItem(0, 3).GetText() == "3:40"
    assert not frame.btn_siguientes.IsEnabled()

    frame.Destroy()
    print("  -> Acción 'Canciones del mismo álbum' y visualización de pistas en la UI validada con éxito.")


def test_carpeta_descarga_youtube_music_en_opciones():
    print("\n[17/17] Probando configuración de carpeta dedicada para descargas de YouTube Music...")
    import tempfile
    from unittest.mock import patch
    import wx
    import ui
    import options_dialog
    import config_manager

    app = wx.App.Get() or wx.App(False)
    with tempfile.TemporaryDirectory() as tmp_base, tempfile.TemporaryDirectory() as tmp_music:
        cfg_mock = dict(config_manager.DEFAULT_CONFIG)
        cfg_mock['destino_dir'] = tmp_base
        cfg_mock['destino_music_dir'] = tmp_music

        with patch('options_dialog.cargar_configuracion', return_value=dict(cfg_mock)), \
             patch('options_dialog.guardar_configuracion') as mock_save, \
             patch('options_dialog.accessibility.speak'):
            dlg = options_dialog.OptionsDialog(None)
            assert dlg.txt_destino_musica.GetValue() == tmp_music

            # Guardar manteniendo la carpeta personalizada
            dlg.on_save(None)
            assert mock_save.call_args[0][0]['destino_music_dir'] == tmp_music

            # Limpiar el campo debe guardar '' para volver a usar la subcarpeta 'musica'
            dlg.txt_destino_musica.SetValue("   ")
            dlg.on_save(None)
            assert mock_save.call_args[0][0]['destino_music_dir'] == ""
            dlg.Destroy()

        with patch('ui.cargar_configuracion', return_value=dict(cfg_mock)):
            frame = ui.MainFrame()
            frame.choice_tipo_busqueda.SetSelection(3)  # YouTube Music
            assert frame.get_carpeta_raiz_descarga() == tmp_music

            # Sin carpeta específica configurada, vuelve a usar <destino_dir>/musica
            frame.destino_music_dir = ""
            frame.config['destino_music_dir'] = ""
            assert frame.get_carpeta_raiz_descarga() == os.path.join(tmp_base, "musica")
            frame.Destroy()

    print("  -> Carpeta de descarga de YouTube Music configurable validada con éxito.")


def test_total_resultados_rango_y_paginacion_ui():
    print("\n[18/19] Probando formato 'Encontrados X resultados, mostrando del 1 al 25' y paginación...")
    import wx
    from unittest.mock import patch
    import ui

    app = wx.App.Get() or wx.App(False)
    frame = ui.MainFrame()
    frame.config['max_results'] = 25

    def _make_batch(start, count):
        return [
            {
                'index': i,
                'id': f'vid_{i}',
                'title': f'Vídeo {i}',
                'channel': 'Canal Demo',
                'duration': '03:00',
                'duration_seconds': 180,
                'views': '10K visitas',
                'url': f'https://www.youtube.com/watch?v=vid_{i:04d}',
                'is_playlist': False,
                'is_channel': False,
                'selected': False,
            }
            for i in range(start, start + count)
        ]

    # 1. Lista con 158 vídeos totales: página 1 (1..25)
    anuncios = []
    with patch('ui.accessibility.speak', side_effect=lambda m, **kw: anuncios.append(m)):
        frame.last_search_kind = 'playlist_videos'
        frame._on_search_completed(_make_batch(1, 25), "Vídeos de la lista Demo", append=False, total_resultados=158)

        status_txt = frame.status_bar.GetStatusText(0)
        lbl_txt = frame.lbl_results_info.GetLabel()
        assert "Encontrados 158 resultados, mostrando del 1 al 25" in status_txt, f"Status inesperado: {status_txt}"
        assert "Encontrados 158 resultados, mostrando del 1 al 25" in anuncios[-1], f"Anuncio inesperado: {anuncios[-1]}"
        assert "encontrados 158, mostrando del 1 al 25" in lbl_txt.lower(), f"Label inesperado: {lbl_txt}"
        assert "25 resultados encontrados" not in status_txt
        assert frame.btn_siguientes.IsEnabled() is True
        assert frame.item_siguientes.IsEnabled() is True

        # Comprobar que btn_siguientes permanece dentro del ancho de la ventana tras cambiar btn_buscar a 'Limpiar resultados'
        frame.Layout()
        btn_rect = frame.btn_siguientes.GetRect()
        frame_w = frame.GetClientSize().Width
        assert btn_rect.GetRight() <= frame_w + 5, f"btn_siguientes recortado: right={btn_rect.GetRight()} > frame_w={frame_w}"

        # 2. Paginación (página 2: 26..50 de 158)
        frame._on_search_completed(_make_batch(26, 25), "Vídeos de la lista Demo", append=True, total_resultados=158)
        status_txt2 = frame.status_bar.GetStatusText(0)
        lbl_txt2 = frame.lbl_results_info.GetLabel()
        assert "Encontrados 158 resultados, mostrando del 1 al 50" in status_txt2, f"Status p2 inesperado: {status_txt2}"
        assert "encontrados 158, mostrando del 1 al 50" in lbl_txt2.lower(), f"Label p2 inesperado: {lbl_txt2}"
        assert frame.btn_siguientes.IsEnabled() is True

        # 3. Última página (llega al total 55 de 55 -> deshabilita btn_siguientes)
        frame._on_search_completed(_make_batch(1, 25), "Vídeos de la lista Corta", append=False, total_resultados=40)
        assert frame.btn_siguientes.IsEnabled() is True
        frame._on_search_completed(_make_batch(26, 15), "Vídeos de la lista Corta", append=True, total_resultados=40)
        assert frame.btn_siguientes.IsEnabled() is False
        assert "Encontrados 40 resultados, mostrando del 1 al 40" in frame.status_bar.GetStatusText(0)

        # 4. Canal con 5.945 vídeos totales (formato con separador de miles)
        frame.last_search_kind = 'canal_videos'
        frame._on_search_completed(_make_batch(1, 25), "Vídeos del canal TED", append=False, total_resultados=5945)
        assert "Encontrados 5.945 resultados, mostrando del 1 al 25" in frame.status_bar.GetStatusText(0)

        # 5. Total desconocido con más resultados disponibles (ej. YouTube Music) -> NO debe decir '25 resultados encontrados'
        frame.last_search_kind = 'search'
        frame._on_search_completed(_make_batch(1, 25), "Juan Pardo", append=False, total_resultados=None, has_more_results=True)
        st_unk = frame.status_bar.GetStatusText(0)
        assert "del 1 al 25" in st_unk and "25 resultados encontrados" not in st_unk, f"Status desconocido inesperado: {st_unk}"
        assert frame.btn_siguientes.IsEnabled() is True

    frame._is_shutting_down = True
    frame.Destroy()
    print("  -> Formato de total/rango y paginación validado con éxito.")


def test_atajos_siguientes_resultados_macos_y_windows():
    print("\n[19/19] Probando atajos de 'Siguientes resultados' en Windows y macOS (Option+S, Cmd+Shift+N, F3)...")
    import wx
    from unittest.mock import patch
    import ui

    app = wx.App.Get() or wx.App(False)
    frame = ui.MainFrame()

    class MockKeyEvt:
        def __init__(self, keycode, modifiers=0, unicode_key=0, raw_keycode=0):
            self._kc = keycode
            self._mod = modifiers
            self._uk = unicode_key
            self._rk = raw_keycode
            self.skipped = False
        def GetKeyCode(self):
            return self._kc
        def GetModifiers(self):
            return self._mod
        def GetUnicodeKey(self):
            return self._uk
        def GetRawKeyCode(self):
            return self._rk
        def Skip(self):
            self.skipped = True

    llamadas = []
    with patch.object(frame, 'on_btn_siguientes', side_effect=lambda e=None: llamadas.append('sig')):
        # Windows Alt+S
        frame.on_char_hook(MockKeyEvt(ord('S'), wx.MOD_ALT, ord('S')))
        assert len(llamadas) == 1

        # macOS Option+S traducido a 'ß' o 'Í'
        frame.on_char_hook(MockKeyEvt(0, wx.MOD_ALT, ord('ß')))
        assert len(llamadas) == 2
        frame.on_char_hook(MockKeyEvt(0, wx.MOD_ALT, ord('Í')))
        assert len(llamadas) == 3

        # macOS Option+S vía keycode físico kVK_ANSI_S = 1
        with patch('main_list_events_mixin.sys.platform', 'darwin'):
            frame.on_char_hook(MockKeyEvt(0, wx.MOD_ALT, 0, raw_keycode=1))
            assert len(llamadas) == 4

        # Ctrl+Shift+N / Cmd+Shift+N
        frame.on_char_hook(MockKeyEvt(ord('N'), wx.MOD_CONTROL | wx.MOD_SHIFT, ord('N')))
        assert len(llamadas) == 5

        # F3
        frame.on_char_hook(MockKeyEvt(wx.WXK_F3, 0, 0))
        assert len(llamadas) == 6

    frame._is_shutting_down = True
    frame.Destroy()
    print("  -> Atajos multiplataforma para 'Siguientes resultados' validados con éxito.")


def test_ordenacion_resultados_y_doble_pulsacion():
    print("\n[20/20] Probando ordenación (original, por visitas, por fecha) e inversión al pulsar dos veces...")
    import wx
    from unittest.mock import patch
    import ui

    app = wx.App.Get() or wx.App(False)
    frame = ui.MainFrame()

    # Al iniciar sin resultados, los botones de ordenación deben estar deshabilitados
    assert frame.btn_orden_original.IsEnabled() is False
    assert frame.btn_orden_visitas.IsEnabled() is False
    assert frame.btn_orden_fecha.IsEnabled() is False

    items = [
        {'index': 1, 'id': 'a', 'title': 'Video A', 'channel': 'C1', 'duration': '02:00', 'duration_seconds': 120,
         'views': '500K visitas', 'view_count': 500_000, 'timestamp': 1700000000, 'upload_date': '20231114',
         'url': 'https://www.youtube.com/watch?v=aaaaaaaaaaa', 'is_playlist': False, 'is_channel': False, 'selected': True},
        {'index': 2, 'id': 'b', 'title': 'Video B', 'channel': 'C2', 'duration': '03:00', 'duration_seconds': 180,
         'views': '2M visitas', 'view_count': 2_000_000, 'timestamp': 1600000000, 'upload_date': '20200913',
         'url': 'https://www.youtube.com/watch?v=bbbbbbbbbbb', 'is_playlist': False, 'is_channel': False, 'selected': False},
        {'index': 3, 'id': 'c', 'title': 'Video C', 'channel': 'C3', 'duration': '04:00', 'duration_seconds': 240,
         'views': '100K visitas', 'view_count': 100_000, 'timestamp': 1750000000, 'upload_date': '20250615',
         'url': 'https://www.youtube.com/watch?v=ccccccccccc', 'is_playlist': False, 'is_channel': False, 'selected': False},
        {'index': 4, 'id': 'd', 'title': 'Video D (sin datos)', 'channel': 'C4', 'duration': '01:00', 'duration_seconds': 60,
         'views': '--', 'view_count': None, 'timestamp': None, 'upload_date': '',
         'url': 'https://www.youtube.com/watch?v=ddddddddddd', 'is_playlist': False, 'is_channel': False, 'selected': False},
    ]

    anuncios = []
    with patch('ui.accessibility.speak', side_effect=lambda m, **kw: anuncios.append(m)):
        frame._on_search_completed(list(items), "Demo", append=False, total_resultados=4)
        assert frame.btn_orden_original.IsEnabled() is True
        assert frame.btn_orden_visitas.IsEnabled() is True
        assert frame.btn_orden_fecha.IsEnabled() is True
        assert [r['id'] for r in frame.resultados] == ['a', 'b', 'c', 'd']

        # 1. Por visitas (1ª pulsación: mayor a menor; sin datos al final)
        frame.ordenar_resultados('views')
        assert [r['id'] for r in frame.resultados] == ['b', 'a', 'c', 'd']
        assert "mayor a menor" in anuncios[-1].lower()
        # Preserva marca de selección en Video A (ahora en fila 1)
        assert frame.resultados[1]['selected'] is True
        assert frame.lista_resultados.GetItemText(1, 0).startswith("Marcado - Video A")

        # 2. Por visitas (2ª pulsación: invierte a menor a mayor; sin datos al final)
        frame.ordenar_resultados('views')
        assert [r['id'] for r in frame.resultados] == ['c', 'a', 'b', 'd']
        assert "menor a mayor" in anuncios[-1].lower()

        # 3. Por fecha (1ª pulsación: más recientes primero; sin datos al final)
        frame.ordenar_resultados('date')
        assert [r['id'] for r in frame.resultados] == ['c', 'a', 'b', 'd']
        assert "más recientes" in anuncios[-1].lower()

        # 4. Por fecha (2ª pulsación: invierte a más antiguos primero; sin datos al final)
        frame.ordenar_resultados('date')
        assert [r['id'] for r in frame.resultados] == ['b', 'a', 'c', 'd']
        assert "más antiguos" in anuncios[-1].lower()

        # 5. Original (1ª pulsación: restaura orden original)
        frame.ordenar_resultados('original')
        assert [r['id'] for r in frame.resultados] == ['a', 'b', 'c', 'd']
        assert "restaurado" in anuncios[-1].lower()

        # 6. Original (2ª pulsación: invierte el orden original)
        frame.ordenar_resultados('original')
        assert [r['id'] for r in frame.resultados] == ['d', 'c', 'b', 'a']
        assert "invertido" in anuncios[-1].lower()

        # 7. Atajos Ctrl+Shift+1 / 2 / 3 en on_char_hook
        class MockEvt:
            def __init__(self, kc, mod):
                self._kc, self._mod = kc, mod
            def GetKeyCode(self): return self._kc
            def GetModifiers(self): return self._mod
            def GetUnicodeKey(self): return self._kc
            def GetRawKeyCode(self): return 0
            def Skip(self): pass

        frame.on_char_hook(MockEvt(ord('2'), wx.MOD_CONTROL | wx.MOD_SHIFT))
        assert [r['id'] for r in frame.resultados] == ['b', 'a', 'c', 'd']
        frame.on_char_hook(MockEvt(ord('2'), wx.MOD_CONTROL | wx.MOD_SHIFT))
        assert [r['id'] for r in frame.resultados] == ['c', 'a', 'b', 'd']
        frame.on_char_hook(MockEvt(ord('1'), wx.MOD_CONTROL | wx.MOD_SHIFT))
        assert [r['id'] for r in frame.resultados] == ['a', 'b', 'c', 'd']

    frame._is_shutting_down = True
    frame.Destroy()
    print("  -> Ordenación por original, visitas y fecha con inversión en doble pulsación validada con éxito.")


def test_ordenacion_catalogo_completo_canal_y_paginacion_local():
    print("\n[21/21] Probando ordenación sobre catálogo completo del canal (array completo + paginación de 25 en 25)...")
    import wx
    from unittest.mock import patch
    import ui

    app = wx.App.Get() or wx.App(False)
    frame = ui.MainFrame()
    frame.config['max_results'] = 25

    # Simular un canal con 60 vídeos: los vídeos más vistos y los más antiguos están en las posiciones 26..60
    all_60 = []
    for i in range(1, 61):
        # Por defecto: los 25 primeros tienen pocas visitas (1000..25000) y son más recientes;
        # el vídeo #55 tiene 9.000.000 de visitas (el más visto del canal completo) y el #60 es el más antiguo.
        views = 9_000_000 if i == 55 else (8_000_000 if i == 40 else i * 1000)
        ts = 1_800_000_000 - i * 86400  # i=1 más reciente, i=60 más antiguo
        all_60.append({
            'index': i,
            'orig_index': i,
            'id': f'chv_{i:02d}',
            'title': f'Vídeo canal {i}',
            'channel': 'Canal Completo',
            'duration': '05:00',
            'duration_seconds': 300,
            'views': f'{views} visitas',
            'view_count': views,
            'timestamp': ts,
            'upload_date': '',
            'url': f'https://www.youtube.com/watch?v=chv_{i:02d}00000',
            'is_playlist': False,
            'is_channel': False,
            'selected': False,
        })

    anuncios = []
    with patch('ui.accessibility.speak', side_effect=lambda m, **kw: anuncios.append(m)):
        # 1. Llega página 1 (1..25) del canal (total 60) sin disparar red real (last_target_url vacía durante _on_search_completed)
        frame.last_search_kind = 'canal_videos'
        frame.last_target_url = ''
        frame._on_search_completed([dict(x) for x in all_60[:25]], "Vídeos del canal Completo", append=False, total_resultados=60)
        assert len(frame.resultados) == 25
        assert len(frame.resultados_completos) == 25
        assert frame.resultados[0]['id'] == 'chv_01'

        # 2. Simular que llega el bloque de fondo con los vídeos 26..60 y completa el catálogo
        gen_id = frame._catalog_generation
        frame._catalog_complete = False
        frame._on_catalog_chunk_loaded(gen_id, [dict(x) for x in all_60[25:]], is_finished=True)
        assert frame._catalog_complete is True
        assert len(frame.resultados_completos) == 60
        assert len(frame.resultados) == 25  # Sigue mostrando del 1 al 25

        # 3. Ordenar por visitas -> DEBE traer chv_55 (9M) y chv_40 (8M) al top 1 y 2 aunque estaban fuera de los 25 iniciales!
        frame.ordenar_resultados('views')
        assert len(frame.resultados) == 25
        assert frame.resultados[0]['id'] == 'chv_55', f"Esperado chv_55 en pos 0, obtenido {frame.resultados[0]['id']}"
        assert frame.resultados[1]['id'] == 'chv_40', f"Esperado chv_40 en pos 1, obtenido {frame.resultados[1]['id']}"
        assert "sobre 60 resultados, mostrando del 1 al 25" in anuncios[-1]
        assert frame.btn_siguientes.IsEnabled() is True

        # 4. Pulsar 'Siguientes resultados' -> pagina instantáneamente (0 red) los elementos 26..50 YA ORDENADOS por visitas
        frame.last_target_url = 'https://www.youtube.com/@demo'
        with patch.object(frame, 'verificar_libreria_ytdlp', return_value=True), \
             patch.object(frame.downloader, 'buscar_canal_videos', side_effect=AssertionError("No debe llamar a red si está en caché")):
            frame.on_btn_siguientes()
        assert len(frame.resultados) == 50
        assert frame.lista_resultados.GetItemCount() == 50
        # Verificar que toda la secuencia 1..50 es estrictamente descendente en visitas
        vc_list = [r['view_count'] for r in frame.resultados]
        assert vc_list == sorted(vc_list, reverse=True), "La paginación local debe respetar la ordenación global"
        assert "Encontrados 60 resultados, mostrando del 1 al 50" in anuncios[-1]

        # 5. Ordenar por fecha (1ª pulsación: más recientes -> chv_01 primero; 2ª pulsación: más antiguos -> chv_60 primero!)
        frame.ordenar_resultados('date')
        assert frame.resultados[0]['id'] == 'chv_01'
        frame.ordenar_resultados('date')
        assert frame.resultados[0]['id'] == 'chv_60', f"Esperado chv_60 (el más antiguo de los 60), obtenido {frame.resultados[0]['id']}"

        # 6. Original (1ª: restaura 1..50; 2ª: invierte el catálogo completo -> chv_60 primero!)
        frame.ordenar_resultados('original')
        assert frame.resultados[0]['id'] == 'chv_01'
        frame.ordenar_resultados('original')
        assert frame.resultados[0]['id'] == 'chv_60'

        # 7. Si el usuario pulsa ordenar ANTES de que termine la carga en segundo plano, queda pendiente y se aplica al terminar
        frame._catalog_complete = False
        frame._catalog_loading = True
        frame.last_target_url = 'https://www.youtube.com/@demo'
        frame.ordenar_resultados('views')
        assert frame._pending_sort_after_catalog == ('views', True)
        # Llega el cierre del catálogo
        frame._on_catalog_chunk_loaded(frame._catalog_generation, [], is_finished=True)
        assert frame._pending_sort_after_catalog is None
        assert frame.resultados[0]['id'] == 'chv_55'

        # 8. Simular macOS (darwin): al anexar siguientes resultados reconstruye la lista completa y enfoca el primer nuevo elemento
        with patch('main_search_mixin.sys.platform', 'darwin'):
            frame._on_search_completed([dict(x) for x in all_60[:25]], "Demo Mac", append=False, total_resultados=60)
            frame._on_search_completed([dict(x) for x in all_60[25:50]], "Demo Mac", append=True, total_resultados=60)
            assert frame.lista_resultados.GetItemCount() == 50
            assert frame.lista_resultados.GetFirstSelected() == 25
            assert frame.lista_resultados.GetItemText(25, 0) == "Vídeo canal 26"

    frame._is_shutting_down = True
    frame.Destroy()
    print("  -> Ordenación global sobre catálogo completo y paginación local validada con éxito.")


if __name__ == '__main__':
    test_gui_init_and_selection()
    test_config_persistence_and_paths()
    test_waiting_sound_system()
    test_menu_contextual_descripcion()
    test_navegacion_jerarquica_escape()
    test_barra_progreso_no_alcanzable_por_tabulador()
    test_f8_porcentaje_y_sonido_descripcion()
    test_coherencia_estados_interfaz_y_un_solo_item()
    test_modo_locuciones_y_deteccion_lector_pantalla()
    test_pegar_enlace_canal_o_lista()
    test_playlist_enter_y_menu_contextual()
    test_menu_contextual_youtube_music_adaptativo()
    test_columnas_adaptativas_youtube_music()
    test_favoritos_mixtos_columnas_y_menu_contextual()
    test_recalculo_columnas_al_eliminar_favoritos()
    test_mostrar_canciones_mismo_album_ui()
    test_carpeta_descarga_youtube_music_en_opciones()
    test_total_resultados_rango_y_paginacion_ui()
    test_atajos_siguientes_resultados_macos_y_windows()
    test_ordenacion_resultados_y_doble_pulsacion()
    test_ordenacion_catalogo_completo_canal_y_paginacion_local()
    print("\n[OK] Todas las pruebas de test_ui.py pasaron satisfactoriamente.")
    import os
    os._exit(0)
