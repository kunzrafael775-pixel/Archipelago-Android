import os
import sys
import traceback
import types

base = os.path.dirname(os.path.abspath(__file__))
ap = os.path.join(base, "Archipelago")
sys.path.insert(0, ap)
sys.path.insert(0, base)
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

# Neue Logik liegt in Extra-Dateien: sd_card.py (echte SD-Karte per
# Storage Access Framework) und background_loading.py (Hauptbildschirm
# sofort, Worlds im Hintergrund). Siehe README_SD_CARD.md.
import background_loading
import sd_card

# App-privater Ordner fuer Config, Cache-Spiegel der APworlds, Players,
# output und Log. Die .apworld-Dateien selbst liegen auf der SD-Karte
# im per SAF ausgewaehlten Ordner, nicht hier und nicht fest in
# /storage/emulated/0 (das waere der interne gemeinsame Speicher).
os.environ["XDG_DATA_HOME"] = sd_card.private_dir()

try:
    _log_file = open(os.path.join(sd_card.private_dir(), "log.txt"),
                     "a", buffering=1)
    sys.stdout = _log_file
    sys.stderr = _log_file
    print("=== Archipelago Android start ===", flush=True)
except Exception:
    pass

# Kein AP_TEST_WORLDS-Filter: offizielle Games UND eigene APworlds laden.
background_loading.ensure_no_world_filter()


def _mirror_sd_worlds():
    # Laeuft im WorldLoading-Hintergrundthread, kurz bevor der
    # unveraenderte Archipelago-Weltlader "worlds" importiert.
    sd_card.wait_for_install()
    import Utils
    if Utils.user_path() != Utils.local_path():
        target = Utils.user_path("worlds")
    else:
        target = Utils.user_path("custom_worlds")
    print(f"APworld-Cache: {target}", flush=True)
    sd_card.mirror_to_cache(target)


background_loading.install_worlds_hook(_mirror_sd_worlds)
background_loading.show_main_screen_first()
sd_card.prepare()

if __name__ == "__main__":
    try:
        # In der APK liegen die Archipelago-Dateien als .pyc vor, nicht als .py.
        # Deshalb den Launcher importieren statt Launcher.py als Datei zu oeffnen.
        # Der Launcher zeigt sofort den Hauptbildschirm und laedt die
        # Worlds in seinem WorldLoading-Thread im Hintergrund; danach
        # aktualisiert er die Game-Liste per Clock.schedule_once.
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
