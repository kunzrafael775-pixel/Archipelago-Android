"""Hauptbildschirm sofort zeigen, Worlds im Hintergrund laden.

Der Archipelago-Launcher laedt die Worlds bereits in einem eigenen
Thread ("WorldLoading") und ruft danach per Clock.schedule_once
finish_loading auf, das die Game-Karten genau einmal baut und die
Liste vorher leert (keine Duplikate). Was den Start bisher blockiert
hat, war unsere synchrone Vorladung in main.py plus der LoadingScreen
als erster Bildschirm. Beides wird hier entfernt, ohne die Bedeutung
des Weltladers zu aendern:

- Kein AP_TEST_WORLDS-Filter und kein Fake-pytest: offizielle Games
  und eigene APworlds werden alle geladen.
- Der ScreenManager zeigt sofort den Hauptbildschirm statt des
  LoadingScreens; ein Hinweis-Label verschwindet, sobald die Karten da
  sind (UI-Aenderung nur ueber Clock, also auf dem UI-Thread).
- Ein Import-Hook spiegelt die APworlds von der SD-Karte in den Cache,
  sobald der WorldLoading-Thread "worlds" importiert - also im
  Hintergrund, bevor der unveraenderte Weltlader sie einliest.
"""
import importlib.abc
import importlib.machinery
import os
import sys
import traceback


def ensure_no_world_filter():
    os.environ.pop("AP_TEST_WORLDS", None)
    # Frueherer Fake-pytest-Platzhalter darf den Filter nicht aktivieren.
    module = sys.modules.get("pytest")
    if module is not None and not hasattr(module, "__file__"):
        del sys.modules["pytest"]


class _WorldsImportHook(importlib.abc.MetaPathFinder):
    """Laeuft im Thread, der "worlds" importiert (WorldLoading)."""

    def __init__(self, before_import):
        self._before_import = before_import
        self._done = False

    def find_spec(self, fullname, path=None, target=None):
        if fullname != "worlds" or self._done:
            return None
        self._done = True
        try:
            self._before_import()
        except Exception:
            traceback.print_exc()
        # Echten Spec ueber den normalen Finder holen (ohne uns selbst).
        for finder in sys.meta_path:
            if finder is self:
                continue
            spec = finder.find_spec(fullname, path, target)
            if spec is not None:
                return spec
        return importlib.machinery.PathFinder.find_spec(fullname, path, target)


def install_worlds_hook(before_import):
    sys.meta_path.insert(0, _WorldsImportHook(before_import))


def show_main_screen_first():
    """kvui.MDScreenManager so patchen, dass der Hauptbildschirm
    sofort sichtbar ist, waehrend im Hintergrund geladen wird."""
    try:
        import kvui
        from kivy.clock import Clock
        from kivy.uix.label import Label

        original = kvui.MDScreenManager

        class MainFirstScreenManager(original):
            def add_widget(self, widget, *args, **kwargs):
                super().add_widget(widget, *args, **kwargs)
                if getattr(widget, "name", None) == "main":
                    self.current = "main"
                    hint = Label(
                        text="Games werden im Hintergrund geladen ...",
                        size_hint=(1, None), height=48,
                        pos_hint={"center_x": 0.5, "top": 1},
                    )
                    widget.add_widget(hint)

                    def _check(dt):
                        from kivy.app import App
                        app = App.get_running_app()
                        if app is not None and getattr(app, "cards", None):
                            if hint.parent is not None:
                                hint.parent.remove_widget(hint)
                            return False  # Intervall stoppen
                        return True

                    Clock.schedule_interval(_check, 0.5)

        kvui.MDScreenManager = MainFirstScreenManager
    except Exception:
        traceback.print_exc()
