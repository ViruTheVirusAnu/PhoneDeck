"""Device management tests: names, last-seen tracking, the 'manage' capability, least-privilege listing."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck.auth import KNOWN_CAPS, Auth  # noqa: E402


class DeviceManagementTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "devices.json"
        self.auth = Auth(self.path)
        code, _ = self.auth.new_pairing_code()
        self.token = self.auth.pair(code, "Pixel", "192.168.1.23")
        self.id = self.auth.verify(self.token)

    def tearDown(self):
        self.tmp.cleanup()

    def on_disk(self):
        return json.loads(self.path.read_text())["devices"][0]

    # ---------- shape ----------
    def test_pairing_records_address_and_time(self):
        device = self.auth.get_device(self.id)
        self.assertEqual(device["last_ip"], "192.168.1.23")
        self.assertIsInstance(device["last_seen"], int)

    def test_a_device_never_leaves_the_class_with_its_hash(self):
        for shape in (self.auth.get_device(self.id), self.auth.list_devices()):
            text = json.dumps(shape)
            self.assertNotIn("hash", text)
            self.assertNotIn(self.token, text)
        self.assertIsNone(self.auth.get_device("nobody"))

    def test_devices_paired_before_this_version_list_without_crashing(self):
        self.path.write_text(json.dumps({"devices": [{"id": "old", "name": "Old", "hash": "x", "created": 5}]}))
        listing = Auth(self.path).list_devices()[0]
        self.assertEqual((listing["last_seen"], listing["last_ip"], listing["caps"]), (None, None, ["deck"]))

    # ---------- rename ----------
    def test_rename_cleans_the_name_and_persists(self):
        self.assertTrue(self.auth.rename(self.id, "  Living   room \x07 phone \n"))
        self.assertEqual(self.auth.get_device(self.id)["name"], "Living room phone")
        self.assertEqual(Auth(self.path).get_device(self.id)["name"], "Living room phone")

    def test_rename_rejects_unusable_names_and_unknown_devices(self):
        for bad in ("", "   ", "\x00\x01", "x" * 41):
            with self.assertRaises(ValueError, msg=repr(bad)):
                self.auth.rename(self.id, bad)
        self.assertEqual(self.auth.get_device(self.id)["name"], "Pixel")
        self.assertFalse(self.auth.rename("nobody", "Fine"))
        self.assertTrue(self.auth.rename(self.id, "x" * 40))

    # ---------- last seen ----------
    def test_touch_updates_memory_always_and_disk_only_when_needed(self):
        with mock.patch("phonedeck.auth.time.time", return_value=2_000_000_000):
            self.auth.touch(self.id, "192.168.1.99")
        self.assertEqual(self.auth.get_device(self.id)["last_seen"], 2_000_000_000)
        self.assertEqual(self.auth.get_device(self.id)["last_ip"], "192.168.1.99")
        self.assertNotEqual(self.on_disk()["last_seen"], 2_000_000_000)      # throttled: no disk write yet
        with mock.patch("phonedeck.auth.time.time", return_value=2_000_000_050):
            self.auth.touch(self.id, force=True)                              # e.g. on disconnect
        self.assertEqual(self.on_disk()["last_seen"], 2_000_000_050)
        self.assertEqual(self.on_disk()["last_ip"], "192.168.1.99")           # address kept when none is given

    def test_touching_an_unknown_device_is_harmless(self):
        self.auth.touch("nobody", "1.2.3.4", force=True)
        self.assertEqual(len(self.auth.devices), 1)

    # ---------- manage capability ----------
    def test_manage_is_known_and_off_by_default(self):
        self.assertIn("manage", KNOWN_CAPS)
        self.assertFalse(self.auth.has_cap(self.id, "manage"))
        self.assertTrue(self.auth.set_cap(self.id, "manage", True))
        self.assertTrue(Auth(self.path).has_cap(self.id, "manage"))
        self.assertEqual(self.auth.get_device(self.id)["caps"], ["deck", "manage"])


if __name__ == "__main__":
    unittest.main()
