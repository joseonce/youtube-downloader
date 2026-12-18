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
        # Asegurar idioma castellano (español) en wxWidgets / wxPython
        from config_manager import init_wx_spanish_locale
        init_wx_spanish_locale(self)

        # Inicializar subsistema de accesibilidad
        accessibility.init_accessibility()
        
        # Crear y mostrar la ventana principal
        self.frame = MainFrame()
        self.SetTopWindow(self.frame)
        self.frame.Show(True)
        confirm_update_ready()
        wx.CallAfter(self._confirm_update_ready)
        return True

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
