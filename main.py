import os
import sys
import traceback
import types

base = os.path.dirname(os.path.abspath(__file__))
ap = os.path.join(base, "Archipelago")
sys.path.insert(0, ap)
os.chdir(ap)

# ModuleUpdate prueft die Python-Version und installiert Pakete per pip.
# Beides geht auf Android nicht, daher wird es durch einen leeren Ersatz ersetzt.
mu = types.ModuleType("ModuleUpdate")
mu.update_ran = True
mu.requirements_files = set()
mu.local_dir = ap
mu.update = lambda *a, **k: None
mu.update_command = lambda *a, **k: None
mu.install_command = lambda *a, **k: None
mu.confirm = lambda *a, **k: None
mu.install_pkg_resources = lambda *a, **k: None
sys.modules["ModuleUpdate"] = mu

if __name__ == "__main__":
    try:
        # In der APK liegen die Archipelago-Dateien als .pyc vor, nicht als .py.
        # Deshalb den Launcher importieren statt Launcher.py als Datei zu oeffnen.
        import Launcher

        Launcher.main(
            {
                "update_settings": False,
                "Patch|Game|Component|url": None,
                "args": (),
            }
        )
    except Exception:
        # Fehler sichtbar machen statt die App kommentarlos zu schliessen.
        traceback.print_exc()
        try:
            from kivy.app import App
            from kivy.uix.label import Label
            from kivy.uix.scrollview import ScrollView

            error_text = traceback.format_exc()

            class ErrorApp(App):
                def build(self):
                    label = Label(
                        text=error_text,
                        size_hint_y=None,
                        valign="top",
                        halign="left",
                    )
                    label.bind(
                        width=lambda *_: setattr(label, "text_size", (label.width, None))
                    )
                    label.bind(
                        texture_size=lambda *_: setattr(label, "height", label.texture_size[1])
                    )
                    scroll = ScrollView()
                    scroll.add_widget(label)
                    return scroll

            ErrorApp().run()
        except Exception:
            traceback.print_exc()
            raise
