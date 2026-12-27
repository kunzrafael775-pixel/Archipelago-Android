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
import threading
import time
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



CORE_TILES = ["Text Client", "Generate", "Host", "Options Creator",
              "Install APWorld", "Generate Template Options"]


def format_hint(elapsed, current=""):
    text = f"Games werden im Hintergrund geladen ... ({int(elapsed)}s"
    if current:
        text += f", gerade: {current}"
    return text + ")"


def _add_early_tiles(app, hint_state):
    """Kern-Kacheln sofort zeigen, ohne auf den Weltlader zu warten.

    Die echten Karten baut finish_loading spaeter; _refresh_components
    leert das Layout vorher, daher entstehen keine Duplikate. Die
    Platzhalter stehen bewusst nicht in app.cards.
    """
    try:
        from kivymd.uix.card import MDCard
        from kivymd.uix.label import MDLabel
        layout = app.button_layout.layout
        if layout.children:
            return
        for name in CORE_TILES:
            card = MDCard(style="filled", padding="4dp",
                          size_hint=(1, None), height="75dp")
            card.add_widget(MDLabel(text=name, halign="center",
                                    pos_hint={"center_x": 0.5, "center_y": 0.5}))
            def _tap(_card, _name=name):
                if _name == "Text Client":
                    hint_state["queued_text_client"] = True
                    hint_state["hint"].text = (
                        "Text Client startet, sobald die Games geladen sind ...")
                else:
                    hint_state["hint"].text = (
                        f"{_name}: bitte warten, Games laden noch ...")
            card.bind(on_release=_tap)
            layout.add_widget(card)
        print("Kern-Kacheln sofort angezeigt", flush=True)
    except Exception:
        traceback.print_exc()


def show_main_screen_first():
    """kvui.MDScreenManager so patchen, dass der Hauptbildschirm
    sofort sichtbar ist, waehrend im Hintergrund geladen wird."""
    try:
        import logging
        import sys as _sys
        _handler = logging.StreamHandler(_sys.stdout)
        _handler.setFormatter(logging.Formatter("Worlds: %(message)s"))
        logging.getLogger("Worlds").addHandler(_handler)
    except Exception:
        pass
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
                    state = {"hint": hint, "start": time.monotonic(),
                             "finished": False, "queued_text_client": False,
                             "wrapped": False, "tiles": False}

                    def _wrap_finish(app):
                        if state["wrapped"] or app is None:
                            return
                        state["wrapped"] = True
                        original_finish = app.finish_loading
                        def finish_loading(dt):
                            try:
                                original_finish(dt)
                            except Exception:
                                traceback.print_exc()
                                hint.text = ("Fehler beim Laden der Games - "
                                             "bitte log.txt senden")
                                return
                            state["finished"] = True
                            print(f"Games geladen, {len(app.cards)} Karten",
                                  flush=True)
                            if hint.parent is not None:
                                hint.parent.remove_widget(hint)
                            if state["queued_text_client"]:
                                for card in app.cards:
                                    if card.component.display_name == "Text Client":
                                        app.component_action(card)
                                        break
                        app.finish_loading = finish_loading

                    def _check(dt):
                        from kivy.app import App
                        app = App.get_running_app()
                        if app is None:
                            return True
                        _wrap_finish(app)
                        if not state["tiles"]:
                            state["tiles"] = True
                            _add_early_tiles(app, state)
                        if state["finished"]:
                            return False
                        elapsed = time.monotonic() - state["start"]
                        current = ""
                        try:
                            current = app.loading_screen.label.text or ""
                            if current == "Loading...":
                                current = ""
                        except Exception:
                            pass
                        if not state["queued_text_client"]:
                            hint.text = format_hint(elapsed, current)
                        alive = any(t.name == "WorldLoading" and t.is_alive()
                                    for t in threading.enumerate())
                        # Thread weg, aber finish_loading nie gelaufen:
                        # Fehler sichtbar machen statt ewig "laden".
                        if elapsed > 10 and not alive and not app.cards:
                            hint.text = ("Games konnten nicht geladen werden - "
                                         "bitte log.txt senden")
                            print("WorldLoading-Thread beendet ohne Karten!",
                                  flush=True)
                            return False
                        return True

                    Clock.schedule_interval(_check, 0.5)

        kvui.MDScreenManager = MainFirstScreenManager
    except Exception:
        traceback.print_exc()
