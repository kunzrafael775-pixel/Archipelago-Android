"""Echte SD-Karte ueber Android Storage Access Framework (SAF).

Die .apworld-Dateien liegen in dem Ordner, den die Person im
System-Dateiauswahldialog auswaehlt (z. B. auf der eingelegten SD-Karte).
Archipelagos Weltlader braucht aber echte Dateipfade, keine SAF-URIs.
Deshalb werden die Dateien beim Laden in einen app-privaten Cache
gespiegelt (siehe README_SD_CARD.md). Gespeichert/installiert wird
immer im ausgewaehlten SAF-Ordner, nie fest in /storage/emulated/0.
"""
import json
import os
import threading
import traceback
import zipfile

PICK_TREE_REQUEST = 4711
# Unterordner im gewaehlten Archipelago-Ordner (pro Geraet gewaehlt:
# auf dem Tablet z. B. im internen Hauptspeicher, auf dem Handy auf
# der SD-Karte - die App erzwingt keinen Ort, SAF-Auswahl gilt pro
# Geraet und wird nur auf diesem Geraet gespeichert).
TREE_SUBFOLDERS = ("Players", "worlds", "output")
DIRECTORY_MIME = "vnd.android.document/directory"
_config_dir = None
_install_thread = None
_pending_install_uri = None


def _activity():
    from jnius import autoclass
    return autoclass("org.kivy.android.PythonActivity").mActivity


def private_dir():
    """App-privater Ordner (intern, nur fuer Config/Cache/Log)."""
    global _config_dir
    if _config_dir:
        return _config_dir
    try:
        _config_dir = str(_activity().getFilesDir().getAbsolutePath())
    except Exception:
        _config_dir = os.path.join(os.path.expanduser("~"), ".archipelago-android")
    os.makedirs(_config_dir, exist_ok=True)
    return _config_dir


def external_dir():
    """Von aussen erreichbarer App-Ordner:
    Android/data/org.archipelago.unofficial.archipelago/files/
    (im Dateimanager sichtbar, anders als der app-private Ordner)."""
    try:
        ext = _activity().getExternalFilesDir(None)
        if ext is not None:
            path = str(ext.getAbsolutePath())
            os.makedirs(path, exist_ok=True)
            return path
    except Exception:
        pass
    return None


def log_file_path():
    """log.txt dorthin, wo Rafael sie auch findet: bevorzugt in den
    externen App-Ordner, sonst app-privat. Zusaetzlich wird sie bei
    einem Ladefehler in den gewaehlten SD-Karten-Ordner kopiert
    (export_log_to_tree)."""
    base = external_dir() or private_dir()
    return os.path.join(base, "log.txt")


def _config_path():
    return os.path.join(private_dir(), "sd_card.json")


def load_tree_uri():
    try:
        with open(_config_path(), encoding="utf-8") as f:
            return json.load(f).get("tree_uri") or None
    except Exception:
        return None


def save_tree_uri(uri):
    with open(_config_path(), "w", encoding="utf-8") as f:
        json.dump({"tree_uri": str(uri)}, f)


def toast(text):
    try:
        from jnius import autoclass
        activity = _activity()
        toast_cls = autoclass("android.widget.Toast")

        def _show():
            toast_cls.makeText(activity, text, toast_cls.LENGTH_LONG).show()
        # Toasts nur auf dem UI-Thread zeigen.
        try:
            from kivy.clock import Clock
            Clock.schedule_once(lambda dt: _show())
        except Exception:
            _show()
    except Exception:
        print(text, flush=True)


def validate_apworld(path):
    """(ok, grund). Streng pruefen, BEVOR die Datei zum Weltlader darf:
    Upstream bricht bei einer APworld ohne lesbares Manifest
    (archipelago.json mit game/compatible_version) den GESAMTEN
    worlds-Import ab (InvalidDataError wird erneut geworfen bzw.
    sys.exit) - dann laedt gar kein Game, auch kein offizielles.
    Deshalb hier dieselben Bedingungen pruefen und eine kaputte
    APworld einzeln ueberspringen."""
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            if not names:
                return False, "leere Zip-Datei"
            if "__init__.py" not in names and "__init__.pyc" not in names:
                return False, "kein __init__.py im Wurzelverzeichnis"
            manifest_name = None
            for name in names:
                if name == "archipelago.json" or name.endswith("/archipelago.json"):
                    manifest_name = name
                    break
            if manifest_name is None:
                return False, "keine archipelago.json (Manifest fehlt)"
            try:
                manifest = json.loads(zf.read(manifest_name))
            except Exception as exc:
                return False, f"archipelago.json nicht lesbar: {exc}"
            if not manifest.get("game"):
                return False, "archipelago.json ohne game-Eintrag"
            compatible = manifest.get("compatible_version")
            if compatible is None:
                return False, "archipelago.json ohne compatible_version"
            if compatible > 7:
                return False, (f"compatible_version {compatible} zu neu "
                               "fuer diese Archipelago-Version")
        return True, ""
    except Exception as exc:
        return False, str(exc)


def clean_invalid_cache(target_dir):
    """Ungueltige .apworld-Dateien aus dem Cache entfernen, damit ein
    alter kaputter Stand nicht jeden Start erneut abbricht.
    Gibt die Liste der entfernten Dateinamen zurueck."""
    removed = []
    try:
        entries = os.listdir(target_dir)
    except Exception:
        return removed
    for name in entries:
        if not name.lower().endswith(".apworld"):
            continue
        path = os.path.join(target_dir, name)
        ok, reason = validate_apworld(path)
        if not ok:
            print(f"Ungueltige APworld aus Cache entfernt: {name}: {reason}",
                  flush=True)
            try:
                os.remove(path)
                removed.append(name)
            except Exception:
                pass
    return removed


def _copy_stream_to_file(stream, dest):
    from jnius import autoclass
    channels = autoclass("java.nio.channels.Channels")
    byte_buffer = autoclass("java.nio.ByteBuffer")
    file_output = autoclass("java.io.FileOutputStream")
    in_channel = channels.newChannel(stream)
    out_stream = file_output(dest)
    try:
        out_channel = out_stream.getChannel()
        buffer = byte_buffer.allocate(65536)
        while in_channel.read(buffer) != -1:
            buffer.flip()
            while buffer.hasRemaining():
                out_channel.write(buffer)
            buffer.clear()
    finally:
        out_stream.close()
        stream.close()


def _tree_children(resolver, tree_uri):
    """Liste (document_id, name, mime) der direkten Kinder des SAF-Ordners."""
    from jnius import autoclass
    documents = autoclass("android.provider.DocumentsContract")
    tree_doc_id = documents.getTreeDocumentId(tree_uri)
    children_uri = documents.buildChildDocumentsUriUsingTree(tree_uri, tree_doc_id)
    cursor = resolver.query(children_uri, None, None, None, None)
    result = []
    if cursor is None:
        return result
    try:
        id_idx = cursor.getColumnIndex("document_id")
        name_idx = cursor.getColumnIndex("_display_name")
        mime_idx = cursor.getColumnIndex("mime_type")
        while cursor.moveToNext():
            result.append((str(cursor.getString(id_idx)),
                           str(cursor.getString(name_idx) or ""),
                           str(cursor.getString(mime_idx) or "")))
    finally:
        cursor.close()
    return result


def _children_of(resolver, tree_uri, parent_doc_id):
    from jnius import autoclass
    documents = autoclass("android.provider.DocumentsContract")
    children_uri = documents.buildChildDocumentsUriUsingTree(
        tree_uri, parent_doc_id)
    cursor = resolver.query(children_uri, None, None, None, None)
    result = []
    if cursor is None:
        return result
    try:
        id_idx = cursor.getColumnIndex("document_id")
        name_idx = cursor.getColumnIndex("_display_name")
        mime_idx = cursor.getColumnIndex("mime_type")
        while cursor.moveToNext():
            result.append((str(cursor.getString(id_idx)),
                           str(cursor.getString(name_idx) or ""),
                           str(cursor.getString(mime_idx) or "")))
    finally:
        cursor.close()
    return result


def _ensure_subfolder(resolver, tree_uri, name):
    """Unterordner (Players/worlds/output) im gewaehlten Ordner
    finden oder anlegen. Gibt die document_id zurueck oder None."""
    from jnius import autoclass
    documents = autoclass("android.provider.DocumentsContract")
    try:
        children = _tree_children(resolver, tree_uri)
    except Exception:
        # z. B. SecurityException, wenn die persistierte SAF-
        # Berechtigung weg ist: nicht die ganze Spiegelung abbrechen,
        # der Aufrufer loggt den Fehler und laedt offizielle Games.
        print(f"Unterordner {name}: Ordner nicht lesbar", flush=True)
        traceback.print_exc()
        return None
    for doc_id, child_name, mime in children:
        if child_name == name and mime == DIRECTORY_MIME:
            return doc_id
    try:
        tree_doc_id = documents.getTreeDocumentId(tree_uri)
        parent_uri = documents.buildDocumentUriUsingTree(
            tree_uri, tree_doc_id)
        created = documents.createDocument(
            resolver, parent_uri, DIRECTORY_MIME, name)
        doc_id = documents.getDocumentId(created)
        print(f"Unterordner im Archipelago-Ordner angelegt: {name}",
              flush=True)
        return str(doc_id)
    except Exception:
        print(f"Unterordner {name} konnte nicht angelegt werden",
              flush=True)
        traceback.print_exc()
        return None


def ensure_tree_subfolders():
    """Players/worlds/output im gewaehlten Ordner anlegen (falls ein
    Ordner gewaehlt ist). Fehler blockieren nichts."""
    tree_uri_text = load_tree_uri()
    if not tree_uri_text:
        return {}
    try:
        from jnius import autoclass
        resolver = _activity().getContentResolver()
        tree_uri = autoclass("android.net.Uri").parse(tree_uri_text)
        return {name: _ensure_subfolder(resolver, tree_uri, name)
                for name in TREE_SUBFOLDERS}
    except Exception:
        traceback.print_exc()
        return {}


def mirror_to_cache(target_dir):
    """SAF-Ordner -> app-privater Cache. Laeuft im Hintergrund-Thread
    (WorldLoading), blockiert also nie den Hauptbildschirm.
    Jede Datei einzeln: Fehler werden geloggt und uebersprungen."""
    os.makedirs(target_dir, exist_ok=True)
    manifest_path = os.path.join(target_dir, ".mirrored.json")
    try:
        with open(manifest_path, encoding="utf-8") as f:
            previously = set(json.load(f))
    except Exception:
        previously = set()
    tree_uri_text = load_tree_uri()
    if not tree_uri_text:
        print("Kein SD-Karten-Ordner ausgewaehlt, nur offizielle Games.",
              flush=True)
        return []
    mirrored = []
    try:
        from jnius import autoclass
        activity = _activity()
        resolver = activity.getContentResolver()
        uri_cls = autoclass("android.net.Uri")
        documents = autoclass("android.provider.DocumentsContract")
        tree_uri = uri_cls.parse(tree_uri_text)
        for sub in TREE_SUBFOLDERS:
            _ensure_subfolder(resolver, tree_uri, sub)
        worlds_id = _ensure_subfolder(resolver, tree_uri, "worlds")
        children = (_children_of(resolver, tree_uri, worlds_id)
                    if worlds_id else [])
        if not any(n.lower().endswith(".apworld")
                   for _i, n, _m in children):
            # Altbestand: APworlds direkt im gewaehlten Ordner.
            children = children + _tree_children(resolver, tree_uri)
        for doc_id, name, _mime in children:
            if not name.lower().endswith(".apworld"):
                continue
            safe_name = os.path.basename(name)
            tmp_path = os.path.join(target_dir, safe_name + ".tmp")
            dest_path = os.path.join(target_dir, safe_name)
            try:
                doc_uri = documents.buildDocumentUriUsingTree(tree_uri, doc_id)
                stream = resolver.openInputStream(doc_uri)
                _copy_stream_to_file(stream, tmp_path)
                ok, reason = validate_apworld(tmp_path)
                if not ok:
                    print(f"APworld uebersprungen: {safe_name}: {reason}",
                          flush=True)
                    os.remove(tmp_path)
                    continue
                os.replace(tmp_path, dest_path)
                mirrored.append(safe_name)
            except Exception:
                print(f"APworld konnte nicht geladen werden: {safe_name}",
                      flush=True)
                traceback.print_exc()
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
    except Exception as exc:
        print("SD-Karten-Ordner konnte nicht gelesen werden "
              f"({type(exc).__name__}: {exc})", flush=True)
        traceback.print_exc()
        if "SecurityException" in type(exc).__name__ or \
                "Permission" in str(exc):
            # Persistierte Berechtigung weg: gespeicherte URI loeschen,
            # damit beim naechsten Start der Ordnerdialog wieder kommt
            # statt bei jedem Start still zu scheitern.
            try:
                os.remove(_config_path())
                print("Gespeicherte Ordner-Berechtigung geloescht, "
                      "Dialog kommt beim naechsten Start wieder.",
                      flush=True)
            except Exception:
                pass
        return []
    # Nur frueher gespiegelte, jetzt fehlende Dateien aus dem Cache nehmen.
    for stale in previously - set(mirrored):
        try:
            os.remove(os.path.join(target_dir, os.path.basename(stale)))
        except Exception:
            pass
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(mirrored, f)
    print(f"APworlds von SD-Karte gespiegelt: {mirrored}", flush=True)
    return mirrored


def mirror_players_to_cache(target_dir):
    """YAMLs aus dem Players-Unterordner in den App-Players-Ordner
    spiegeln, damit Generate sie sieht. Einzeln, Fehler ueberspringen."""
    os.makedirs(target_dir, exist_ok=True)
    tree_uri_text = load_tree_uri()
    if not tree_uri_text:
        return []
    copied = []
    try:
        from jnius import autoclass
        resolver = _activity().getContentResolver()
        uri_cls = autoclass("android.net.Uri")
        documents = autoclass("android.provider.DocumentsContract")
        tree_uri = uri_cls.parse(tree_uri_text)
        players_id = _ensure_subfolder(resolver, tree_uri, "Players")
        if not players_id:
            return []
        for doc_id, name, _mime in _children_of(
                resolver, tree_uri, players_id):
            if not name.lower().endswith((".yaml", ".yml")):
                continue
            safe_name = os.path.basename(name)
            try:
                doc_uri = documents.buildDocumentUriUsingTree(
                    tree_uri, doc_id)
                stream = resolver.openInputStream(doc_uri)
                _copy_stream_to_file(
                    stream, os.path.join(target_dir, safe_name))
                copied.append(safe_name)
            except Exception:
                print(f"YAML konnte nicht geladen werden: {safe_name}",
                      flush=True)
                traceback.print_exc()
    except Exception:
        traceback.print_exc()
    print(f"Player-YAMLs gespiegelt: {copied}", flush=True)
    return copied


def sync_output_to_tree(source_dir):
    """Generierte Spiele aus dem App-output-Ordner in den
    output-Unterordner des gewaehlten Ordners kopieren (nur neue/
    geaenderte Dateien, per Manifest gemerkt)."""
    try:
        names = [n for n in os.listdir(source_dir)
                 if os.path.isfile(os.path.join(source_dir, n))]
    except Exception:
        return []
    if not names or not load_tree_uri():
        return []
    manifest_path = os.path.join(private_dir(), ".output_synced.json")
    try:
        with open(manifest_path, encoding="utf-8") as f:
            synced = json.load(f)
    except Exception:
        synced = {}
    todo = []
    for name in names:
        path = os.path.join(source_dir, name)
        stamp = f"{os.path.getsize(path)}:{int(os.path.getmtime(path))}"
        if synced.get(name) != stamp:
            todo.append((name, path, stamp))
    if not todo:
        return []
    copied = []
    try:
        from jnius import autoclass
        resolver = _activity().getContentResolver()
        uri_cls = autoclass("android.net.Uri")
        documents = autoclass("android.provider.DocumentsContract")
        tree_uri = uri_cls.parse(load_tree_uri())
        output_id = _ensure_subfolder(resolver, tree_uri, "output")
        if not output_id:
            return []
        existing = {n: i for i, n, _m in _children_of(
            resolver, tree_uri, output_id)}
        for name, path, stamp in todo:
            try:
                if name in existing:
                    old_uri = documents.buildDocumentUriUsingTree(
                        tree_uri, existing[name])
                    documents.deleteDocument(resolver, old_uri)
                parent_uri = documents.buildDocumentUriUsingTree(
                    tree_uri, output_id)
                dest_uri = documents.createDocument(
                    resolver, parent_uri, "application/octet-stream", name)
                file_input = autoclass("java.io.FileInputStream")
                channels = autoclass("java.nio.channels.Channels")
                byte_buffer = autoclass("java.nio.ByteBuffer")
                in_stream = file_input(path)
                out_stream = resolver.openOutputStream(dest_uri, "wt")
                try:
                    in_channel = channels.newChannel(in_stream)
                    out_channel = channels.newChannel(out_stream)
                    buffer = byte_buffer.allocate(65536)
                    while in_channel.read(buffer) != -1:
                        buffer.flip()
                        while buffer.hasRemaining():
                            out_channel.write(buffer)
                        buffer.clear()
                finally:
                    in_stream.close()
                    out_stream.close()
                synced[name] = stamp
                copied.append(name)
            except Exception:
                print(f"Output-Datei nicht kopiert: {name}", flush=True)
                traceback.print_exc()
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(synced, f)
    except Exception:
        traceback.print_exc()
    if copied:
        print(f"Output in gewaehlten Ordner kopiert: {copied}", flush=True)
    return copied


def export_log_to_tree(log_path=None):
    """log.txt in den per SAF gewaehlten Ordner auf der SD-Karte
    kopieren, damit Rafael sie dort findet und senden kann.
    Laeuft im Hintergrund-Thread, Fehler werden nur geloggt."""
    try:
        log_path = log_path or log_file_path()
        if not os.path.isfile(log_path):
            return False
        tree_uri_text = load_tree_uri()
        if not tree_uri_text:
            return False
        from jnius import autoclass
        activity = _activity()
        resolver = activity.getContentResolver()
        uri_cls = autoclass("android.net.Uri")
        documents = autoclass("android.provider.DocumentsContract")
        tree_uri = uri_cls.parse(tree_uri_text)
        for doc_id, child_name, _mime in _tree_children(resolver, tree_uri):
            if child_name == "log.txt":
                old_uri = documents.buildDocumentUriUsingTree(tree_uri, doc_id)
                documents.deleteDocument(resolver, old_uri)
        tree_doc_id = documents.getTreeDocumentId(tree_uri)
        parent_uri = documents.buildDocumentUriUsingTree(tree_uri, tree_doc_id)
        dest_uri = documents.createDocument(
            resolver, parent_uri, "text/plain", "log.txt")
        file_input = autoclass("java.io.FileInputStream")
        channels = autoclass("java.nio.channels.Channels")
        byte_buffer = autoclass("java.nio.ByteBuffer")
        in_stream = file_input(log_path)
        out_stream = resolver.openOutputStream(dest_uri, "wt")
        try:
            in_channel = channels.newChannel(in_stream)
            out_channel = channels.newChannel(out_stream)
            buffer = byte_buffer.allocate(65536)
            while in_channel.read(buffer) != -1:
                buffer.flip()
                while buffer.hasRemaining():
                    out_channel.write(buffer)
                buffer.clear()
        finally:
            in_stream.close()
            out_stream.close()
        print("log.txt in SD-Karten-Ordner kopiert", flush=True)
        return True
    except Exception:
        traceback.print_exc()
        return False


def _install_into_tree(source_uri):
    """Angetippte .apworld in den SAF-Ordner auf der SD-Karte kopieren."""
    from jnius import autoclass
    activity = _activity()
    resolver = activity.getContentResolver()
    uri_cls = autoclass("android.net.Uri")
    documents = autoclass("android.provider.DocumentsContract")
    tree_uri = uri_cls.parse(load_tree_uri())
    name = None
    cursor = resolver.query(source_uri, None, None, None, None)
    try:
        if cursor is not None and cursor.moveToFirst():
            idx = cursor.getColumnIndex("_display_name")
            if idx >= 0:
                name = str(cursor.getString(idx) or "") or None
    finally:
        if cursor is not None:
            cursor.close()
    if not name:
        name = str(source_uri.getLastPathSegment() or "world.apworld")
    name = os.path.basename(name)
    if not name.lower().endswith(".apworld"):
        name += ".apworld"
    # In den worlds-Unterordner installieren (Players/worlds/output
    # werden angelegt, falls sie noch fehlen).
    for sub in TREE_SUBFOLDERS:
        _ensure_subfolder(resolver, tree_uri, sub)
    worlds_id = _ensure_subfolder(resolver, tree_uri, "worlds")
    parent_id = worlds_id or documents.getTreeDocumentId(tree_uri)
    # Gleichnamige alte Datei ersetzen statt "name (1).apworld" zu erzeugen.
    for doc_id, child_name, _mime in _children_of(
            resolver, tree_uri, parent_id):
        if child_name == name:
            old_uri = documents.buildDocumentUriUsingTree(tree_uri, doc_id)
            documents.deleteDocument(resolver, old_uri)
    parent_uri = documents.buildDocumentUriUsingTree(tree_uri, parent_id)
    dest_uri = documents.createDocument(
        resolver, parent_uri, "application/octet-stream", name)
    stream = resolver.openInputStream(source_uri)
    # Ueber eine Temp-Datei kopieren, dann in den SAF-Stream schreiben.
    tmp_path = os.path.join(private_dir(), "install.tmp")
    _copy_stream_to_file(stream, tmp_path)
    ok, reason = validate_apworld(tmp_path)
    if not ok:
        documents.deleteDocument(resolver, dest_uri)
        os.remove(tmp_path)
        raise ValueError(f"{name} ist keine gueltige APworld: {reason}")
    from jnius import autoclass as _ac
    file_input = _ac("java.io.FileInputStream")
    channels = _ac("java.nio.channels.Channels")
    byte_buffer = _ac("java.nio.ByteBuffer")
    in_stream = file_input(tmp_path)
    out_stream = resolver.openOutputStream(dest_uri, "wt")
    try:
        in_channel = channels.newChannel(in_stream)
        out_channel = channels.newChannel(out_stream)
        buffer = byte_buffer.allocate(65536)
        while in_channel.read(buffer) != -1:
            buffer.flip()
            while buffer.hasRemaining():
                out_channel.write(buffer)
            buffer.clear()
    finally:
        in_stream.close()
        out_stream.close()
        os.remove(tmp_path)
    toast(name + " successfully installed")
    print(f"APworld in worlds-Ordner installiert: {name}", flush=True)


def _install_worker(source_uri):
    try:
        _install_into_tree(source_uri)
    except Exception as exc:
        traceback.print_exc()
        toast("APWorld install failed: " + str(exc))


def wait_for_install(timeout=120):
    """Vom Hintergrund-Lader aufgerufen, damit eine gerade installierte
    APworld noch in diesem Start mitgeladen wird."""
    if _install_thread is not None:
        _install_thread.join(timeout)


def launch_tree_picker():
    """Systemdialog: Ordner auf der echten SD-Karte auswaehlen."""
    try:
        from jnius import autoclass
        intent_cls = autoclass("android.content.Intent")
        intent = intent_cls(intent_cls.ACTION_OPEN_DOCUMENT_TREE)
        flags = (intent_cls.FLAG_GRANT_READ_URI_PERMISSION
                 | intent_cls.FLAG_GRANT_WRITE_URI_PERMISSION
                 | intent_cls.FLAG_GRANT_PERSISTABLE_URI_PERMISSION
                 | intent_cls.FLAG_GRANT_PREFIX_URI_PERMISSION)
        intent.addFlags(flags)
        _activity().startActivityForResult(intent, PICK_TREE_REQUEST)
    except Exception:
        traceback.print_exc()
        toast("SD-Karten-Ordner konnte nicht geoeffnet werden")


def _on_activity_result(request_code, result_code, intent):
    global _install_thread, _pending_install_uri
    if request_code != PICK_TREE_REQUEST:
        return
    if result_code != -1 or intent is None:  # RESULT_OK = -1
        toast("Kein Archipelago-Ordner ausgewaehlt. "
              "Beim naechsten Start wirst du wieder gefragt.")
        return
    try:
        from jnius import autoclass
        tree_uri = intent.getData()
        flags = intent.getFlags() & 3  # read | write
        resolver = _activity().getContentResolver()
        resolver.takePersistableUriPermission(tree_uri, flags)
        save_tree_uri(tree_uri)
        print(f"SD-Karten-Ordner gespeichert: {tree_uri}", flush=True)
        if _pending_install_uri is not None:
            source = _pending_install_uri
            _pending_install_uri = None
            _install_thread = threading.Thread(
                target=_install_worker, args=(source,),
                name="APWorldInstall", daemon=True)
            _install_thread.start()
            toast("Archipelago-Ordner gespeichert. APworld wird "
                  "installiert; bitte App danach neu starten.")
        else:
            toast("Archipelago-Ordner gespeichert. Bitte App neu "
                  "starten, damit deine APworlds geladen werden.")
    except Exception:
        traceback.print_exc()
        toast("SD-Karten-Berechtigung konnte nicht gespeichert werden")


def prepare():
    """Vor dem Launcher aufrufen: Ergebnis-Callback registrieren,
    angetippte .apworld im Hintergrund installieren und, falls noch
    kein Ordner gewaehlt ist, den SAF-Dialog nach dem Start zeigen."""
    global _install_thread, _pending_install_uri
    try:
        from android import activity as android_activity
        android_activity.bind(on_activity_result=_on_activity_result)
    except Exception:
        traceback.print_exc()
    needs_picker = load_tree_uri() is None
    try:
        intent = _activity().getIntent()
        data = intent.getData() if intent else None
    except Exception:
        data = None
    if data is not None:
        if needs_picker:
            _pending_install_uri = data
        else:
            _install_thread = threading.Thread(
                target=_install_worker, args=(data,),
                name="APWorldInstall", daemon=True)
            _install_thread.start()
    if needs_picker:
        try:
            from kivy.clock import Clock
            Clock.schedule_once(lambda dt: launch_tree_picker(), 1)
        except Exception:
            traceback.print_exc()
