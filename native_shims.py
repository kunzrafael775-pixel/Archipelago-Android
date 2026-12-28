"""Pure-Python-Ersatz fuer native Pakete ohne ARM64-Recipe.

APK 21 enthielt x86-64-ELF-Dateien (EM_X86_64=62 statt EM_AARCH64=183)
fuer orjson, jellyfish, bsdiff4 und cymem, weil python-for-android fuer
sie kein Recipe hat und pip die manylinux-x86_64-Wheels des Build-Rechners
eingepackt hat. Beim Worlds-Import (worlds/Files.py importiert bsdiff4,
mehrere Worlds importieren orjson) starb der WorldLoading-Thread.

Diese Pakete stehen deshalb NICHT mehr in den requirements. Stattdessen
installiert dieses Modul vor dem Launcher-Start reine Python-Ersatzmodule
in sys.modules, damit alle Worlds importieren koennen:
- orjson: JSON ueber das Standardmodul json (loads/dumps/OPT_*).
- jellyfish: Jaro/Jaro-Winkler/Levenshtein in reinem Python
  (Utils.get_fuzzy_results nutzt jaro_winkler_similarity).
- bsdiff4: Import geht, echtes Patchen meldet einen klaren Fehler
  statt die App zu toeten (ROM-Patchen geht auf Android damit nicht).
"""
import json as _json
import sys
import types


def _make_orjson():
    module = types.ModuleType("orjson")
    module.__version__ = "0+android-shim"
    module.JSONDecodeError = _json.JSONDecodeError
    module.JSONEncodeError = TypeError
    # orjson-Optionen (Bitflags), Werte nur als Marker gebraucht.
    for i, name in enumerate([
            "OPT_APPEND_NEWLINE", "OPT_INDENT_2", "OPT_NAIVE_UTC",
            "OPT_NON_STR_KEYS", "OPT_OMIT_MICROSECONDS",
            "OPT_PASSTHROUGH_DATACLASS", "OPT_PASSTHROUGH_DATETIME",
            "OPT_PASSTHROUGH_SUBCLASS", "OPT_SERIALIZE_DATACLASS",
            "OPT_SERIALIZE_NUMPY", "OPT_SERIALIZE_UUID",
            "OPT_SORT_KEYS", "OPT_STRICT_INTEGER", "OPT_UTC_Z"]):
        setattr(module, name, 1 << i)

    def loads(data):
        if isinstance(data, (bytes, bytearray, memoryview)):
            data = bytes(data).decode("utf-8")
        return _json.loads(data)

    def dumps(obj, default=None, option=None):
        kwargs = {}
        if default is not None:
            kwargs["default"] = default
        if option:
            if option & module.OPT_SORT_KEYS:
                kwargs["sort_keys"] = True
            if option & module.OPT_INDENT_2:
                kwargs["indent"] = 2
        text = _json.dumps(obj, ensure_ascii=False,
                           separators=(",", ":"), **kwargs)
        if option and option & module.OPT_APPEND_NEWLINE:
            text += "\n"
        return text.encode("utf-8")

    module.loads = loads
    module.dumps = dumps
    return module


def _jaro(s1, s2):
    if s1 == s2:
        return 1.0
    len1, len2 = len(s1), len(s2)
    if not len1 or not len2:
        return 0.0
    match_distance = max(len1, len2) // 2 - 1
    if match_distance < 0:
        match_distance = 0
    s1_matches = [False] * len1
    s2_matches = [False] * len2
    matches = 0
    for i in range(len1):
        start = max(0, i - match_distance)
        end = min(i + match_distance + 1, len2)
        for j in range(start, end):
            if not s2_matches[j] and s1[i] == s2[j]:
                s1_matches[i] = s2_matches[j] = True
                matches += 1
                break
    if not matches:
        return 0.0
    transpositions = 0
    j = 0
    for i in range(len1):
        if s1_matches[i]:
            while not s2_matches[j]:
                j += 1
            if s1[i] != s2[j]:
                transpositions += 1
            j += 1
    transpositions //= 2
    return (matches / len1 + matches / len2
            + (matches - transpositions) / matches) / 3


def _levenshtein(s1, s2):
    if len(s1) < len(s2):
        s1, s2 = s2, s1
    previous = list(range(len(s2) + 1))
    for i, c1 in enumerate(s1, 1):
        current = [i]
        for j, c2 in enumerate(s2, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1,
                               previous[j - 1] + (c1 != c2)))
        previous = current
    return previous[-1]


def _make_jellyfish():
    module = types.ModuleType("jellyfish")
    module.__version__ = "0+android-shim"
    module.jaro_similarity = _jaro

    def jaro_winkler_similarity(s1, s2, long_tolerance=False):
        jaro = _jaro(s1, s2)
        prefix = 0
        for c1, c2 in zip(s1, s2):
            if c1 == c2 and prefix < 4:
                prefix += 1
            else:
                break
        return jaro + prefix * 0.1 * (1 - jaro)

    module.jaro_winkler_similarity = jaro_winkler_similarity
    module.levenshtein_distance = _levenshtein
    module.damerau_levenshtein_distance = _levenshtein
    module.hamming_distance = lambda a, b: sum(
        c1 != c2 for c1, c2 in zip(a, b)) + abs(len(a) - len(b))
    return module


def _make_bsdiff4():
    module = types.ModuleType("bsdiff4")
    module.__version__ = "0+android-shim"

    def _unavailable(*args, **kwargs):
        raise RuntimeError(
            "bsdiff4-Patchen ist in der Android-App nicht verfuegbar "
            "(kein ARM64-Build); bitte auf dem PC patchen.")

    for name in ("diff", "patch", "file_diff", "file_patch"):
        setattr(module, name, _unavailable)
    return module


def install():
    """Ersatzmodule eintragen, aber echte Installationen nie ersetzen."""
    for name, maker in (("orjson", _make_orjson),
                        ("jellyfish", _make_jellyfish),
                        ("bsdiff4", _make_bsdiff4)):
        if name not in sys.modules:
            sys.modules[name] = maker()
