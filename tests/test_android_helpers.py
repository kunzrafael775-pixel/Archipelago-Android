import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import background_loading
import native_shims
import sd_card


def make_apworld(path, manifest=True):
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("__init__.py", "")
        if manifest:
            zf.writestr("archipelago.json",
                        '{"game": "Test", "compatible_version": 7}')


class ValidateTest(unittest.TestCase):
    def test_valid(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.apworld")
            make_apworld(p)
            self.assertTrue(sd_card.validate_apworld(p)[0])

    def test_corrupt_is_rejected_individually(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "bad.apworld")
            with open(p, "wb") as f:
                f.write(b"not a zip")
            ok, reason = sd_card.validate_apworld(p)
            self.assertFalse(ok)
            self.assertTrue(reason)

    def test_empty_zip_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "empty.apworld")
            with zipfile.ZipFile(p, "w"):
                pass
            self.assertFalse(sd_card.validate_apworld(p)[0])


class ValidateManifestTest(unittest.TestCase):
    def test_missing_manifest_rejected(self):
        # Upstream wuerde sonst den ganzen worlds-Import abbrechen.
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.apworld")
            make_apworld(p, manifest=False)
            ok, reason = sd_card.validate_apworld(p)
            self.assertFalse(ok)
            self.assertIn("archipelago.json", reason)

    def test_manifest_without_game_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.apworld")
            with zipfile.ZipFile(p, "w") as zf:
                zf.writestr("__init__.py", "")
                zf.writestr("archipelago.json", "{}")
            self.assertFalse(sd_card.validate_apworld(p)[0])

    def test_clean_invalid_cache_removes_only_bad(self):
        with tempfile.TemporaryDirectory() as d:
            good = os.path.join(d, "good.apworld")
            bad = os.path.join(d, "bad.apworld")
            make_apworld(good)
            make_apworld(bad, manifest=False)
            removed = sd_card.clean_invalid_cache(d)
            self.assertEqual(removed, ["bad.apworld"])
            self.assertTrue(os.path.isfile(good))


class TreeSubfoldersTest(unittest.TestCase):
    def test_players_worlds_output(self):
        self.assertEqual(sd_card.TREE_SUBFOLDERS,
                         ("Players", "worlds", "output"))

    def test_no_tree_no_subfolders_no_crash(self):
        with tempfile.TemporaryDirectory() as d:
            sd_card._config_dir = d
            self.assertEqual(sd_card.ensure_tree_subfolders(), {})
            self.assertEqual(sd_card.mirror_players_to_cache(
                os.path.join(d, "Players")), [])
            self.assertEqual(sd_card.sync_output_to_tree(d), [])


class ErrorFormatTest(unittest.TestCase):
    def test_error_is_shown_not_log_hint(self):
        text = background_loading.format_error(
            ValueError, ValueError("kaputte World xyz"))
        self.assertIn("ValueError", text)
        self.assertIn("kaputte World xyz", text)
        self.assertNotIn("log.txt senden", text)


class FilterTest(unittest.TestCase):
    def test_no_test_worlds_filter(self):
        os.environ["AP_TEST_WORLDS"] = "generic"
        background_loading.ensure_no_world_filter()
        self.assertNotIn("AP_TEST_WORLDS", os.environ)


class MirrorWithoutTreeTest(unittest.TestCase):
    def test_no_tree_means_no_custom_worlds_but_no_crash(self):
        with tempfile.TemporaryDirectory() as d:
            sd_card._config_dir = d
            target = os.path.join(d, "worlds")
            self.assertEqual(sd_card.mirror_to_cache(target), [])
            self.assertTrue(os.path.isdir(target))


class ImportHookTest(unittest.TestCase):
    def test_hook_runs_once_before_worlds(self):
        calls = []
        hook = background_loading._WorldsImportHook(lambda: calls.append(1))
        self.assertIsNone(hook.find_spec("something_else"))
        self.assertEqual(calls, [])
        # worlds gibt es hier nicht; Hook darf trotzdem nicht crashen
        # und muss genau einmal laufen.
        hook.find_spec("worlds")
        hook.find_spec("worlds")
        self.assertEqual(calls, [1])


if __name__ == "__main__":
    unittest.main()


class EarlyTilesTest(unittest.TestCase):
    def test_text_client_tile_exists_immediately(self):
        self.assertIn("Text Client", background_loading.CORE_TILES)

    def test_hint_shows_progress(self):
        self.assertIn("42s", background_loading.format_hint(42.9, "oot"))
        self.assertIn("oot", background_loading.format_hint(42.9, "oot"))


class NativeShimsTest(unittest.TestCase):
    def test_orjson_roundtrip(self):
        native_shims.install()
        import orjson
        self.assertEqual(orjson.loads(b'{"a": 1}'), {"a": 1})
        self.assertEqual(
            orjson.loads(orjson.dumps({"b": 2, "a": 1},
                                      option=orjson.OPT_SORT_KEYS)),
            {"a": 1, "b": 2})

    def test_jellyfish_similarity(self):
        native_shims.install()
        import jellyfish
        self.assertGreater(
            jellyfish.jaro_winkler_similarity("martha", "marhta"), 0.9)
        self.assertEqual(
            jellyfish.levenshtein_distance("kitten", "sitting"), 3)

    def test_bsdiff4_imports_but_patch_is_clear_error(self):
        native_shims.install()
        import bsdiff4
        with self.assertRaises(RuntimeError):
            bsdiff4.patch(b"a", b"b")
