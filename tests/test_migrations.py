"""Config migration tests: V1 files upgrade safely, with a backup, and nothing is lost."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck import config as C       # noqa: E402
from phonedeck.migrations import CURRENT_VERSION, migrate  # noqa: E402


def v1_config():
    cfg = json.loads(json.dumps(C.DEFAULT_CONFIG))
    cfg["version"] = 1
    del cfg["layout_rev"]
    cfg["server"]["port"] = 9999                                  # a user customisation
    cfg["buttons"].append({"id": "mine", "page": "main", "label": "Mine", "icon": "⭐", "color": "#ff5c9d",
                           "action": {"type": "app", "value": "firefox"}})
    return cfg


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.path = self.dir / "config.json"

    def tearDown(self):
        self.tmp.cleanup()

    def backups(self):
        return sorted(self.dir.glob("config.json.v1-backup-*"))

    def test_v1_file_is_upgraded_with_a_permanent_backup(self):
        original = json.dumps(v1_config(), indent=2)
        self.path.write_text(original)
        cfg = C.load_config(self.path)
        self.assertEqual(cfg["version"], CURRENT_VERSION)
        self.assertEqual(cfg["layout_rev"], 1)
        self.assertEqual(json.loads(self.path.read_text())["version"], CURRENT_VERSION)   # file was upgraded
        self.assertEqual(len(self.backups()), 1)
        self.assertEqual(self.backups()[0].read_text(), original)                          # backup is the untouched original

    def test_user_customisations_survive(self):
        self.path.write_text(json.dumps(v1_config()))
        cfg = C.load_config(self.path)
        self.assertEqual(cfg["server"]["port"], 9999)
        self.assertIn("mine", [b["id"] for b in cfg["buttons"]])
        self.assertEqual(len(cfg["buttons"]), len(C.DEFAULT_CONFIG["buttons"]) + 1)

    def test_second_start_does_not_migrate_or_back_up_again(self):
        self.path.write_text(json.dumps(v1_config()))
        C.load_config(self.path)
        C.load_config(self.path)
        self.assertEqual(len(self.backups()), 1)

    def test_read_only_mode_changes_nothing(self):
        original = json.dumps(v1_config())
        self.path.write_text(original)
        cfg = C.load_config(self.path, upgrade=False)
        self.assertEqual(cfg["version"], CURRENT_VERSION)           # validated as if upgraded
        self.assertEqual(self.path.read_text(), original)           # but the file is untouched
        self.assertEqual(self.backups(), [])

    def test_newer_config_is_refused_and_left_alone(self):
        text = json.dumps({**v1_config(), "version": CURRENT_VERSION + 1})
        self.path.write_text(text)
        with self.assertRaises(C.ConfigError) as cm:
            C.load_config(self.path)
        self.assertIn("newer PhoneDeck", str(cm.exception))
        self.assertEqual(self.path.read_text(), text)

    def test_nonsense_versions_are_refused(self):
        for bad in ("2", 0, -1, True, None, 1.5):
            self.path.write_text(json.dumps({**v1_config(), "version": bad}))
            with self.assertRaises(C.ConfigError, msg=repr(bad)):
                C.load_config(self.path)

    def test_fresh_install_starts_at_current_version(self):
        cfg = C.load_config(self.path)
        self.assertEqual((cfg["version"], cfg["layout_rev"]), (CURRENT_VERSION, 1))
        self.assertEqual(self.backups(), [])

    def test_public_view_carries_the_revision(self):
        self.assertEqual(C.public_view(C.load_config(self.path))["rev"], 1)

    def test_migrate_function_is_pure_and_idempotent(self):
        cfg, notes = migrate(v1_config())
        self.assertTrue(notes)
        cfg2, notes2 = migrate(cfg)
        self.assertEqual((cfg2, notes2), (cfg, []))


if __name__ == "__main__":
    unittest.main()
