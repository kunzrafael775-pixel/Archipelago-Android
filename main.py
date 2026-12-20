import os, sys, traceback
base = os.path.dirname(os.path.abspath(__file__))
ap = os.path.join(base, "Archipelago")
sys.path.insert(0, ap)
os.chdir(ap)

try:
    import orjson
except ImportError:
    import json, types
    m = types.ModuleType("orjson")
    m.OPT_INDENT_2 = 1
    m.OPT_NON_STR_KEYS = 2
    m.OPT_SORT_KEYS = 4
    m.JSONDecodeError = json.JSONDecodeError
    m.dumps = lambda o, default=None, option=None: json.dumps(
        o, default=default, indent=2 if option and option & 1 else None).encode()
    m.loads = lambda s: json.loads(s)
    sys.modules["orjson"] = m

try:
    import ModuleUpdate
    ModuleUpdate.update_ran = True
except Exception:
    pass

try:
    from android.storage import app_storage_path
    os.environ["XDG_DATA_HOME"] = app_storage_path()
    os.environ["HOME"] = app_storage_path()
except Exception:
    pass

try:
    import CommonClient
    CommonClient.run_as_textclient()
except Exception:
    err = traceback.format_exc()
    print(err)
    from kivy.app import App
    from kivy.uix.label import Label
    from kivy.uix.scrollview import ScrollView

    class ErrorApp(App):
        def build(self):
            sv = ScrollView()
            sv.add_widget(Label(text=err, size_hint_y=None, text_size=(700, None)))
            return sv

    ErrorApp().run()
