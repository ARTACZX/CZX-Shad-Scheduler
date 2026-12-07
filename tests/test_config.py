import json
import tempfile
import time
import unittest
from pathlib import Path

from utils.config import Config


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "sub" / "config.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_config_gives_defaults(self):
        cfg = Config(self.path).load()
        self.assertIsNone(cfg.selected_group)
        self.assertTrue(cfg.get_setting("persian_shaping"))
        self.assertIsNone(cfg.load_warning)

    def test_save_load_roundtrip_utf8(self):
        cfg = Config(self.path)
        cfg.set_group("گروه آزمایشی", "g0TEST", True)
        raw = self.path.read_text(encoding="utf-8")
        self.assertIn("گروه آزمایشی", raw)  # not escaped
        loaded = Config(self.path).load()
        self.assertEqual(loaded.selected_group["title"], "گروه آزمایشی")
        self.assertEqual(loaded.selected_group["guid"], "g0TEST")

    def test_corrupt_file_is_handled(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{not json", encoding="utf-8")
        cfg = Config(self.path).load()
        self.assertIsNotNone(cfg.load_warning)
        self.assertIsNone(cfg.selected_group)

    def test_non_object_root(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("[1,2]", encoding="utf-8")
        self.assertIsNotNone(Config(self.path).load().load_warning)

    def test_partial_settings_merge_with_defaults(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({"settings": {"colors": False}}), encoding="utf-8")
        cfg = Config(self.path).load()
        self.assertFalse(cfg.get_setting("colors"))
        self.assertTrue(cfg.get_setting("persian_shaping"))

    def test_fingerprints_only_count_future(self):
        cfg = Config(self.path)
        cfg.add_fingerprint("a", time.time() + 1000)
        cfg.add_fingerprint("b", time.time() - 10)
        self.assertTrue(cfg.has_fingerprint("a"))
        self.assertFalse(cfg.has_fingerprint("b"))

    def test_history_capped_and_cleared(self):
        cfg = Config(self.path)
        for i in range(250):
            cfg.history.append({"i": i}) if False else cfg.add_history({"i": i})
        self.assertEqual(len(cfg.history), 200)
        cfg.clear_history()
        self.assertEqual(cfg.history, [])

    def test_no_secret_keys_stored(self):
        cfg = Config(self.path)
        cfg.set_group("x", "y")
        text = self.path.read_text(encoding="utf-8").lower()
        for word in ("otp", "password", "token", "phone"):
            self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()
