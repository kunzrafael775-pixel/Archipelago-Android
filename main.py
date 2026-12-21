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

# Ordner auf der SD-Karte / im internen Speicher, damit Rafael eigene
# .apworld-Dateien und YAMLs ablegen kann: /storage/emulated/0/Archipelago
os.environ["XDG_DATA_HOME"] = "/storage/emulated/0"

# Popup fuer "Alle Dateien verwalten", damit der Archipelago-Ordner
# direkt auf der SD-Karte angelegt werden kann. Das muss vor dem
# Anlegen der Ordner und vor dem Installieren einer .apworld passieren.
try:
    from jnius import autoclass
    _Environment = autoclass("android.os.Environment")
    if not _Environment.isExternalStorageManager():
        _Intent = autoclass("android.content.Intent")
        _Settings = autoclass("android.provider.Settings")
        _Uri = autoclass("android.net.Uri")
        _activity = autoclass("org.kivy.android.PythonActivity").mActivity
        _intent = _Intent(_Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION)
        _intent.setData(_Uri.parse("package:" + _activity.getPackageName()))
        _activity.startActivity(_intent)
except Exception:
    pass

for _folder in ("worlds", "Players", "output"):
    try:
        os.makedirs(os.path.join("/storage/emulated/0/Archipelago", _folder), exist_ok=True)
    except Exception:
        pass
try:
    from android.permissions import request_permissions, Permission
    request_permissions([Permission.READ_EXTERNAL_STORAGE, Permission.WRITE_EXTERNAL_STORAGE])
except Exception:
    pass

# Wenn eine .apworld-Datei angetippt wurde: in den worlds-Ordner kopieren
# und "Dateiname.apworld successfully installed" anzeigen. Das passiert vor
# dem Einlesen der eigenen APWorlds weiter unten, damit die neue Welt
# direkt in diesem Start im Launcher auftaucht.
# Hinweis: Java-InputStream hat kein read(int); kopiert wird daher ueber
# java.nio-Channels mit ByteBuffer.
try:
    from jnius import autoclass
    _activity = autoclass("org.kivy.android.PythonActivity").mActivity
    _intent = _activity.getIntent()
    _data = _intent.getData() if _intent else None
    if _data is not None:
        _resolver = _activity.getContentResolver()
        _name = None
        try:
            _cursor = _resolver.query(_data, None, None, None, None)
            if _cursor is not None and _cursor.moveToFirst():
                _idx = _cursor.getColumnIndex("_display_name")
                if _idx >= 0:
                    _name = str(_cursor.getString(_idx) or "") or None
            if _cursor is not None:
                _cursor.close()
        except Exception:
            _name = None
        if not _name:
            _name = str(_data.getLastPathSegment() or "world.apworld")
        _name = os.path.basename(_name)
        if not _name.endswith(".apworld"):
            _name = _name + ".apworld"
        _dest_dir = "/storage/emulated/0/Archipelago/worlds"
        os.makedirs(_dest_dir, exist_ok=True)
        _stream = _resolver.openInputStream(_data)
        _Channels = autoclass("java.nio.channels.Channels")
        _ByteBuffer = autoclass("java.nio.ByteBuffer")
        _FileOutputStream = autoclass("java.io.FileOutputStream")
        _in_channel = _Channels.newChannel(_stream)
        _out_stream = _FileOutputStream(os.path.join(_dest_dir, _name))
        _out_channel = _out_stream.getChannel()
        _buffer = _ByteBuffer.allocate(8192)
        while _in_channel.read(_buffer) != -1:
            _buffer.flip()
            while _buffer.hasRemaining():
                _out_channel.write(_buffer)
            _buffer.clear()
        _out_stream.close()
        _stream.close()
        _Toast = autoclass("android.widget.Toast")
        _Toast.makeText(_activity, _name + " successfully installed", _Toast.LENGTH_LONG).show()
except Exception as _install_error:
    traceback.print_exc()
    try:
        from jnius import autoclass
        _activity = autoclass("org.kivy.android.PythonActivity").mActivity
        _Toast = autoclass("android.widget.Toast")
        _Toast.makeText(
            _activity,
            "APWorld install failed: " + str(_install_error),
            _Toast.LENGTH_LONG,
        ).show()
    except Exception:
        pass

# Nur eigene APWorlds von der SD-Karte laden, vorinstallierte ueberspringen,
# damit der Launcher schnell startet. Archipelago filtert ueber AP_TEST_WORLDS,
# wenn pytest geladen ist; daher hier ein leerer Platzhalter.
_custom = []
try:
    for _entry in os.listdir("/storage/emulated/0/Archipelago/worlds"):
        if _entry.endswith(".apworld"):
            _custom.append(_entry[:-len(".apworld")])
except Exception:
    pass
os.environ["AP_TEST_WORLDS"] = ",".join(_custom) if _custom else "generic"
sys.modules.setdefault("pytest", types.ModuleType("pytest"))

# Logdatei auf der SD-Karte, damit man sieht, wo das Laden haengt.
try:
    os.makedirs("/storage/emulated/0/Archipelago", exist_ok=True)
    _log_file = open("/storage/emulated/0/Archipelago/log.txt", "a", buffering=1)
    sys.stdout = _log_file
    sys.stderr = _log_file
    print("=== Archipelago Android start ===", flush=True)
except Exception:
    pass

# Worlds schon vor dem Launcher laden, damit die Loading-Sequenz
# im Launcher uebersprungen wird und es direkt in den Launcher geht.
try:
    print("Preloading worlds...", flush=True)
    import worlds  # noqa
    print("Worlds preloaded", flush=True)
except Exception:
    traceback.print_exc()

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
