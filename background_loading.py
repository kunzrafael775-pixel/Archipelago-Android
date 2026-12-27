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


# Letzter Fehler des WorldLoading-Threads, damit er oben in der App
# angezeigt werden kann statt nur "bitte log.txt senden".
_last_thread_error = {"text": ""}
_excepthook_installed = False


def format_error(exc_type, exc_value):
    """Kurze, abfotografierbare Fehlermeldung fuer die Hinweiszeile."""
    name = getattr(exc_type, "__name__", str(exc_type))
    message = str(exc_value).strip() or "(ohne Meldung)"
    if len(message) > 220:
        message = message[:220] + "..."
    return f"Games konnten nicht geladen werden: {name}: {message}"


def install_thread_error_capture():
    global _excepthook_installed
    if _excepthook_installed:
        return
    _excepthook_installed = True
    previous = threading.excepthook

    def _hook(args):
        if args.thread is not None and args.thread.name == "WorldLoading":
            _last_thread_error["text"] = format_error(
                args.exc_type, args.exc_value)
            print("WorldLoading-Thread abgestuerzt:", flush=True)
            traceback.print_exception(
                args.exc_type, args.exc_value, args.exc_traceback)
        if previous is not None:
            previous(args)

    threading.excepthook = _hook


def last_thread_error():
    return _last_thread_error["text"]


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


def _export_log_async():
    def _run():
        try:
            import sd_card
            sd_card.export_log_to_tree()
        except Exception:
            traceback.print_exc()
    threading.Thread(target=_run, name="LogExport", daemon=True).start()


def _attempt_recovery(app, hint, state):
    """Ein zweiter Ladeversuch: kaputte APworlds aus dem Cache nehmen,
    halb importierte worlds-Module verwerfen und erneut laden.
    Hilft z. B., wenn eine eigene APworld den ganzen Import
    abgebrochen hat; offizielle Games laden dann trotzdem."""
    def _recover():
        try:
            import sd_card
            import Utils
            if Utils.user_path() != Utils.local_path():
                target = Utils.user_path("worlds")
            else:
                target = Utils.user_path("custom_worlds")
            removed = sd_card.clean_invalid_cache(target)
            print(f"Recovery: entfernte kaputte APworlds: {removed}",
                  flush=True)
            for name in [n for n in sys.modules
                         if n == "worlds" or n.startswith("worlds.")]:
                del sys.modules[name]
            import importlib
            importlib.import_module("worlds")
            app.load_filter()
            from kivy.clock import Clock
            Clock.schedule_once(app.finish_loading)
        except Exception as exc:
            traceback.print_exc()
            _last_thread_error["text"] = format_error(type(exc), exc)
            _export_log_async()
            from kivy.clock import Clock
            def _show(dt):
                hint.height = 96
                hint.text = (_last_thread_error["text"] +
                             " (log.txt liegt im gewaehlten SD-Ordner)")
            Clock.schedule_once(_show)

    threading.Thread(target=_recover, name="WorldLoading",
                     daemon=True).start()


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
    install_thread_error_capture()
    try:
        import kvui
        from kivy.clock import Clock
        from kivy.uix.label import Label

        # Upstream setzt das Loading-Label direkt aus dem
        # WorldLoading-Thread (LogtoLoadingScreen). Kivy-Widgets aus
        # einem Worker-Thread zu aendern kann auf Android haengen oder
        # abstuerzen; deshalb hier auf den UI-Thread umleiten.
        _original_update_text = kvui.LoadingScreen.update_text

        def _thread_safe_update_text(self, text):
            Clock.schedule_once(
                lambda dt: _original_update_text(self, text))

        kvui.LoadingScreen.update_text = _thread_safe_update_text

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
                    hint.bind(width=lambda *_: setattr(
                        hint, "text_size", (hint.width, None)))
                    widget.add_widget(hint)
                    state = {"hint": hint, "start": time.monotonic(),
                             "finished": False, "queued_text_client": False,
                             "wrapped": False, "tiles": False,
                             "recovery_tried": False, "checks": 0}

                    def _wrap_finish(app):
                        if state["wrapped"] or app is None:
                            return
                        state["wrapped"] = True
                        original_finish = app.finish_loading
                        def finish_loading(dt):
                            try:
                                original_finish(dt)
                            except Exception as exc:
                                traceback.print_exc()
                                hint.height = 96
                                hint.text = format_error(type(exc), exc)
                                _export_log_async()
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
                        # Generierte Spiele regelmaessig in den
                        # output-Unterordner des gewaehlten Ordners
                        # kopieren (Hintergrund-Thread, ca. alle 30s).
                        state["checks"] += 1
                        if state["checks"] % 60 == 0:
                            def _sync_output():
                                try:
                                    import sd_card
                                    import Utils
                                    sd_card.sync_output_to_tree(
                                        Utils.user_path("output"))
                                except Exception:
                                    traceback.print_exc()
                            threading.Thread(
                                target=_sync_output, name="OutputSync",
                                daemon=True).start()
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
                            error = last_thread_error()
                            print("WorldLoading-Thread beendet ohne Karten! "
                                  + error, flush=True)
                            _export_log_async()
                            if not state["recovery_tried"]:
                                state["recovery_tried"] = True
                                state["start"] = time.monotonic()
                                hint.height = 96
                                hint.text = (
                                    (error or "Games konnten nicht "
                                              "geladen werden") +
                                    " - zweiter Versuch ohne kaputte "
                                    "APworlds ...")
                                _attempt_recovery(app, hint, state)
                                return True
                            hint.height = 96
                            hint.text = (
                                (error or "Games konnten nicht geladen "
                                          "werden") +
                                " (log.txt liegt im gewaehlten SD-Ordner "
                                "und in Android/data/"
                                "org.archipelago.unofficial.archipelago/"
                                "files/)")
                            return False
                        return True

                    Clock.schedule_interval(_check, 0.5)

        kvui.MDScreenManager = MainFirstScreenManager
    except Exception:
        traceback.print_exc()
