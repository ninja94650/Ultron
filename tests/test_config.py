import os
import tempfile
import unittest
from pathlib import Path

from core.config import data_path, env_bool, load_dotenv


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.keys = []

    def tearDown(self):
        for k in self.keys:
            os.environ.pop(k, None)

    def _env(self, text):
        p = self.dir / ".env"
        p.write_text(text, encoding="utf-8")
        return p

    def test_parses_comments_quotes_and_export(self):
        p = self._env(
            "# comment\n"
            "ULTRON_TEST_A=plain   # trailing comment\n"
            "ULTRON_TEST_B='quoted value'\n"
            'ULTRON_TEST_C="with # hash"\n'
            "export ULTRON_TEST_D=exported\n"
            "ULTRON_TEST_E=https://example.com/?q={q}\n"
            "\n"
            "not a pair\n"
        )
        self.keys += ["ULTRON_TEST_A", "ULTRON_TEST_B", "ULTRON_TEST_C", "ULTRON_TEST_D", "ULTRON_TEST_E"]
        for k in self.keys:
            os.environ.pop(k, None)
        self.assertEqual(load_dotenv(p), 5)
        self.assertEqual(os.environ["ULTRON_TEST_A"], "plain")
        self.assertEqual(os.environ["ULTRON_TEST_B"], "quoted value")
        self.assertEqual(os.environ["ULTRON_TEST_C"], "with # hash")
        self.assertEqual(os.environ["ULTRON_TEST_D"], "exported")
        self.assertEqual(os.environ["ULTRON_TEST_E"], "https://example.com/?q={q}")

    def test_never_overrides_existing_environment(self):
        os.environ["ULTRON_TEST_OVR"] = "real"
        self.keys.append("ULTRON_TEST_OVR")
        load_dotenv(self._env("ULTRON_TEST_OVR=from_file\n"))
        self.assertEqual(os.environ["ULTRON_TEST_OVR"], "real")

    def test_missing_file_is_fine(self):
        self.assertEqual(load_dotenv(self.dir / "nope.env"), 0)

    def test_private_env_file_can_be_selected_without_printing_values(self):
        p = self._env("ULTRON_TEST_PRIVATE=loaded\n")
        self.keys += ["ULTRON_TEST_PRIVATE", "ULTRON_ENV_FILE"]
        os.environ.pop("ULTRON_TEST_PRIVATE", None)
        os.environ["ULTRON_ENV_FILE"] = str(p)
        self.assertEqual(load_dotenv(), 1)
        self.assertEqual(os.environ["ULTRON_TEST_PRIVATE"], "loaded")

    def test_data_path_respects_override(self):
        old = os.environ.get("ULTRON_DATA_DIR")
        os.environ["ULTRON_DATA_DIR"] = str(self.dir / "data")
        try:
            self.assertTrue(data_path("x.sqlite3").endswith("x.sqlite3"))
            self.assertTrue((self.dir / "data").is_dir())
        finally:
            if old is None:
                os.environ.pop("ULTRON_DATA_DIR", None)
            else:
                os.environ["ULTRON_DATA_DIR"] = old

    def test_default_data_path_is_in_user_profile(self):
        from unittest.mock import patch

        old = os.environ.pop("ULTRON_DATA_DIR", None)
        try:
            with patch("core.config.Path.home", return_value=self.dir):
                path = Path(data_path("x.sqlite3"))
            self.assertEqual(path.parent, self.dir / ".ultron" / "data")
        finally:
            if old is not None:
                os.environ["ULTRON_DATA_DIR"] = old

    def test_env_bool(self):
        os.environ["ULTRON_TEST_BOOL"] = "On"
        self.keys.append("ULTRON_TEST_BOOL")
        self.assertTrue(env_bool("ULTRON_TEST_BOOL", False))
        os.environ["ULTRON_TEST_BOOL"] = "no"
        self.assertFalse(env_bool("ULTRON_TEST_BOOL", True))


if __name__ == "__main__":
    unittest.main()
