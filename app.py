"""
Punto de entrada principal para el Descargador de YouTube.
"""

import sys
import os
import wx

# Asegurar que el directorio del proyecto esté en sys.path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import accessibility
import sound_manager
from ui import MainFrame


def confirm_update_ready():
    """Confirmar al instalador de la actualización que la aplicación ha arrancado correctamente."""
    ready_targets = []
    env_ready = os.environ.pop("YT_UPDATE_READY", None)
    if env_ready:
        ready_targets.append(env_ready)

    args = sys.argv[1:]
    for i, arg in enumerate(args):
        if arg == "--update-ready" and i + 1 < len(args):
            ready_targets.append(args[i + 1])
        elif arg.startswith("--update-ready="):
            ready_targets.append(arg.split("=", 1)[1])

    for target in ready_targets:
        clean_target = target.strip('\'"')
        if clean_target:
            try:
                os.makedirs(os.path.dirname(os.path.abspath(clean_target)), exist_ok=True)
                with open(clean_target, "w", encoding="utf-8") as f:
                    f.write("ready")
            except Exception:
                pass


class YouTubeApp(wx.App):
    def OnInit(self):
        # Configurar certificados CA (certifi / /etc/ssl/cert.pem) antes de cualquier consulta HTTPS en macOS .app
        from config_manager import init_wx_spanish_locale, configure_ssl_certs
        configure_ssl_certs()
        # Asegurar idioma castellano (español) en wxWidgets / wxPython
        init_wx_spanish_locale(self)

        # Inicializar subsistema de accesibilidad
        accessibility.init_accessibility()
        
        # Crear y mostrar la ventana principal
        try:
            self.frame = MainFrame()
            self.SetTopWindow(self.frame)
            self.frame.Show(True)
        except Exception as e:
            try:
                import traceback
                from config_manager import get_config_dir
                err_log = os.path.join(get_config_dir(), 'startup_error.log')
                with open(err_log, 'w', encoding='utf-8') as ef:
                    ef.write(traceback.format_exc())
            except Exception:
                pass
            if '--smoke-test' in sys.argv:
                raise
            try:
                wx.MessageBox(f"Error al iniciar la aplicación:\n\n{e}", "Error de inicio", wx.OK | wx.ICON_ERROR)
            except Exception:
                pass
            return False

        confirm_update_ready()
        wx.CallAfter(self._confirm_update_ready)

        if '--smoke-test' in sys.argv:
            wx.CallLater(1200, self._run_smoke_checks_and_exit)
        return True

    def _run_smoke_checks_and_exit(self):
        """Ejecuta verificación integral dentro del binario congelado y cierra limpiamente."""
        import subprocess
        import config_manager
        import ui_mpv
        errors = []
        print("SMOKE: platform=", sys.platform, "arch=", config_manager.get_arch(), "frozen=", getattr(sys, 'frozen', False), flush=True)
        print("SMOKE: config_dir=", config_manager.get_config_dir(), flush=True)
        print("SMOKE: docs_dir=", config_manager.get_docs_dir(), "exists=", os.path.isdir(config_manager.get_docs_dir()), flush=True)
        print("SMOKE: resources_dir=", config_manager.get_resources_dir(), "exists=", os.path.isdir(config_manager.get_resources_dir()), flush=True)

        # Inicializar libmpv PRIMERO para verificar que no contamina DYLD_LIBRARY_PATH de yt-dlp
        mpv_mod = ui_mpv.get_mpv_module()
        print("SMOKE: mpv_mod=", mpv_mod is not None, flush=True)
        if not mpv_mod:
            errors.append("mpv_mod es None")
        else:
            try:
                p = mpv_mod.MPV(hwdec='no', osc=False, ytdl=False)
                p.terminate()
                print("SMOKE: mpv instance OK", flush=True)
            except Exception as ex:
                errors.append(f"mpv instancia fallo: {ex}")

        if sys.platform == 'darwin':
            dyld_cur = os.environ.get('DYLD_LIBRARY_PATH', '')
            if '.app/Contents/' in dyld_cur:
                errors.append(f"DYLD_LIBRARY_PATH contaminado: {dyld_cur}")

        ca_bundle = config_manager.get_ca_bundle_path()
        print("SMOKE: ca_bundle=", ca_bundle, flush=True)
        if sys.platform == 'darwin' and not ca_bundle:
            errors.append("No se encontró bundle CA (certifi ni /etc/ssl/cert.pem) para HTTPS en macOS")
        try:
            import urllib.request
            import updater
            req_upd = urllib.request.Request(updater.CHECK_UPDATE_URL, headers={"User-Agent": "YouTubeDownloader-SmokeTest"})
            with config_manager.urlopen_with_ssl(req_upd, timeout=10) as resp_upd:
                print("SMOKE: update HTTPS status=", resp_upd.status, flush=True)
                if resp_upd.status != 200:
                    errors.append(f"Consulta HTTPS version.json devolvió status {resp_upd.status}")
        except Exception as ex:
            errors.append(f"Consulta HTTPS version.json falló (SSL): {ex}")

        clean_env = config_manager.get_clean_subprocess_env()
        ytdlp = config_manager.get_external_ytdlp_exe()
        print("SMOKE: ytdlp=", ytdlp, flush=True)
        if not ytdlp:
            errors.append("yt-dlp no encontrado")
        else:
            try:
                r = subprocess.run([ytdlp, '--version'], capture_output=True, text=True, timeout=15, env=clean_env)
                print("SMOKE: ytdlp (clean env) --version rc=", r.returncode, "out=", r.stdout.strip(), "err=", r.stderr.strip(), flush=True)
                if r.returncode != 0:
                    errors.append(f"yt-dlp fallo rc={r.returncode}: {r.stderr.strip()}")
                r_def = subprocess.run([ytdlp, '--version'], capture_output=True, text=True, timeout=15)
                print("SMOKE: ytdlp (default env) --version rc=", r_def.returncode, "out=", r_def.stdout.strip(), flush=True)
                if r_def.returncode != 0:
                    errors.append(f"yt-dlp default env fallo rc={r_def.returncode}: {r_def.stderr.strip()}")
            except Exception as ex:
                errors.append(f"yt-dlp excepcion: {ex}")

        ffdir = config_manager.get_ffmpeg_dir()
        print("SMOKE: ffmpeg_dir=", ffdir, flush=True)
        if not ffdir:
            errors.append("ffmpeg no encontrado")
        else:
            try:
                ffexe = os.path.join(ffdir, config_manager.get_exe_name('ffmpeg'))
                r = subprocess.run([ffexe, '-version'], capture_output=True, text=True, timeout=15, env=clean_env)
                print("SMOKE: ffmpeg -version rc=", r.returncode, "first_line=", (r.stdout.splitlines() or [''])[0], flush=True)
                if r.returncode != 0:
                    errors.append(f"ffmpeg fallo rc={r.returncode}")
            except Exception as ex:
                errors.append(f"ffmpeg excepcion: {ex}")

        self._smoke_errors = errors
        try:
            self.frame._is_shutting_down = True
            self.frame.Destroy()
        except Exception:
            pass
        sys.stdout.flush()
        sys.stderr.flush()
        if errors:
            print("SMOKE_ERRORS:", errors, file=sys.stderr, flush=True)
            os._exit(1)
        print("SMOKE_OK", flush=True)
        os._exit(0)

    def _confirm_update_ready(self):
        """Confirmar al instalador que la interfaz ya procesa eventos."""
        confirm_update_ready()

    def OnExit(self):
        try:
            sound_manager.stop_waiting_sound()
        except Exception:
            pass
        accessibility.shutdown_accessibility()
        try:
            if 'pythoncom' in sys.modules:
                import pythoncom
                pythoncom.CoUninitialize()
        except Exception:
            pass
        return super().OnExit()




def main():
    confirm_update_ready()
    app = YouTubeApp(False)
    app.MainLoop()


if __name__ == '__main__':
    main()
