"""Per-device capability tests."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck.auth import Auth  # noqa: E402


class CapabilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "devices.json"
        self.auth = Auth(self.path)
        code, _ = self.auth.new_pairing_code()
        self.token = self.auth.pair(code, "Pixel", "10.0.0.2")
        self.id = self.auth.verify(self.token)

    def tearDown(self):
        self.tmp.cleanup()

    def test_new_devices_get_deck_only(self):
        self.assertTrue(self.auth.has_cap(self.id, "deck"))
        self.assertFalse(self.auth.has_cap(self.id, "input"))
        self.assertFalse(self.auth.has_cap(self.id, "thermal"))

    def test_phones_paired_by_v1_keep_working_with_deck_only(self):
        self.path.write_text(json.dumps({"devices": [{
            "id": "old1", "name": "Old", "hash": hashlib.sha256(b"t").hexdigest(), "created": 1}]}))
        old = Auth(self.path)
        self.assertTrue(old.has_cap("old1", "deck"))
        self.assertFalse(old.has_cap("old1", "input"))
        self.assertEqual(old.list_devices()[0]["caps"], ["deck"])

    def test_allow_and_deny_take_effect_and_persist(self):
        self.assertTrue(self.auth.set_cap(self.id, "input", True))
        self.assertTrue(self.auth.has_cap(self.id, "input"))
        self.assertTrue(Auth(self.path).has_cap(self.id, "input"))      # survives a restart
        self.assertTrue(self.auth.set_cap(self.id, "input", False))
        self.assertFalse(self.auth.has_cap(self.id, "input"))
        self.assertTrue(self.auth.has_cap(self.id, "deck"))              # untouched

    def test_thermal_can_be_granted_and_persists(self):
        self.assertTrue(self.auth.set_cap(self.id, "thermal", True))
        self.assertTrue(self.auth.has_cap(self.id, "thermal"))
        self.assertTrue(Auth(self.path).has_cap(self.id, "thermal"))
        self.assertTrue(self.auth.set_cap(self.id, "thermal", False))
        self.assertFalse(self.auth.has_cap(self.id, "thermal"))

    def test_unknown_capability_and_device(self):
        with self.assertRaises(ValueError):
            self.auth.set_cap(self.id, "root", True)
        self.assertFalse(self.auth.set_cap("nobody", "input", True))
        self.assertFalse(self.auth.has_cap("nobody", "deck"))

    def test_listing_shows_caps_and_never_the_hash(self):
        self.auth.set_cap(self.id, "input", True)
        listing = self.auth.list_devices()
        self.assertEqual(listing[0]["caps"], ["deck", "input"])
        self.assertNotIn("hash", json.dumps(listing))

    def test_revoked_device_has_no_caps(self):
        self.auth.revoke(self.id)
        self.assertFalse(self.auth.has_cap(self.id, "deck"))


if __name__ == "__main__":
    unittest.main()
