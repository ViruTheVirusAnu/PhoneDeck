"""Logic tests that need no network, no FastAPI and no desktop session.
Run:  python3 -m unittest discover -s tests -v
"""
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck import config as C            # noqa: E402
from phonedeck.auth import Auth, PairingError  # noqa: E402
from phonedeck.media import parse_now_playing, players_arg  # noqa: E402
from phonedeck.system import parse_volume    # noqa: E402


class ParseTests(unittest.TestCase):
    def test_volume(self):
        self.assertEqual(parse_volume("Volume: 0.45\n"), {"level": 45, "muted": False})
        self.assertEqual(parse_volume("Volume: 1.00 [MUTED]"), {"level": 100, "muted": True})
        self.assertIsNone(parse_volume("nonsense"))

    def test_now_playing(self):
        np = parse_now_playing("Playing\tDaft Punk\tAround the World\thttps://x/y.jpg\tspotify\n")
        self.assertEqual(np["title"], "Around the World")
        self.assertEqual(np["art"], "https://x/y.jpg")
        self.assertEqual(parse_now_playing("Paused\t\t\tfile:///a.png\tvlc")["art"], "file:///a.png")
        self.assertEqual(parse_now_playing("Playing\t\t\tjavascript:alert(1)\tx")["art"], "")
        self.assertEqual(parse_now_playing("")["status"], "Stopped")

    def test_players_arg(self):
        self.assertEqual(players_arg({"media": {"preferred_player": "spotify"}}), "spotify,%any")
        self.assertEqual(players_arg({"media": {"preferred_player": ""}}), "%any")


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "config.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_creates_defaults_and_never_overwrites(self):
        cfg = C.load_config(self.path)
        self.assertTrue(self.path.exists())
        self.assertEqual(cfg["server"]["port"], 8765)
        mine = json.loads(self.path.read_text())
        mine["server"]["port"] = 9999
        self.path.write_text(json.dumps(mine))
        self.assertEqual(C.load_config(self.path)["server"]["port"], 9999)

    def test_broken_json_is_left_alone(self):
        self.path.write_text("{ not json")
        with self.assertRaises(C.ConfigError):
            C.load_config(self.path)
        self.assertEqual(self.path.read_text(), "{ not json")

    def test_save_makes_backup(self):
        cfg = C.load_config(self.path)
        C.save_config(cfg, self.path)
        self.assertEqual(len(list(Path(self.tmp.name).glob("config.json.bak-*"))), 1)

    def test_allowlist_blocks_arbitrary_actions(self):
        cfg = C.load_config(self.path)
        for bad in [{"type": "shell", "value": "rm -rf ~"},
                    {"type": "command", "value": "not-listed"},
                    {"type": "app", "value": "../../bin/sh"},
                    {"type": "media", "value": "play-pause; reboot"}]:
            with self.assertRaises(ValueError):
                C.check_action(bad, cfg)
        self.assertEqual(C.check_action({"type": "app", "value": "firefox"}, cfg)["value"], "firefox")

    def test_layout_validation(self):
        cfg = C.load_config(self.path)
        good = {"pages": cfg["pages"], "buttons": cfg["buttons"]}
        self.assertEqual(len(C.validate_layout(good, cfg)["buttons"]), len(cfg["buttons"]))
        bad_page = {"pages": cfg["pages"], "buttons": [{**cfg["buttons"][0], "page": "nope"}]}
        with self.assertRaises(ValueError):
            C.validate_layout(bad_page, cfg)
        bad_color = {"pages": cfg["pages"], "buttons": [{**cfg["buttons"][0], "color": "red"}]}
        with self.assertRaises(ValueError):
            C.validate_layout(bad_color, cfg)
        extra = {"pages": cfg["pages"], "buttons": [{**cfg["buttons"][0], "argv": ["evil"]}]}
        self.assertNotIn("argv", C.validate_layout(extra, cfg)["buttons"][0])

    def test_public_view_hides_commands(self):
        view = C.public_view(C.load_config(self.path))
        self.assertNotIn("argv", json.dumps(view))


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.auth = Auth(Path(self.tmp.name) / "devices.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_pair_and_verify(self):
        code, _ = self.auth.new_pairing_code()
        token = self.auth.pair(code, "Pixel", "192.168.1.20")
        self.assertTrue(self.auth.verify(token))
        self.assertIsNone(self.auth.verify("wrong"))
        self.assertNotIn(token, (Path(self.tmp.name) / "devices.json").read_text())  # only hash stored
        with self.assertRaises(PairingError):  # codes work once
            self.auth.pair(code, "Pixel", "192.168.1.20")

    def test_rate_limit_and_code_burn(self):
        code, _ = self.auth.new_pairing_code()
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            with self.assertRaises(PairingError):
                self.auth.pair(wrong, "x", "10.0.0.5")
        with self.assertRaises(PairingError) as cm:
            self.auth.pair(code, "x", "10.0.0.5")
        self.assertEqual(cm.exception.status, 429)

    def test_expiry_and_persistence(self):
        code, _ = self.auth.new_pairing_code()
        self.auth._expires = time.time() - 1
        with self.assertRaises(PairingError):
            self.auth.pair(code, "x", "10.0.0.6")
        code, _ = self.auth.new_pairing_code()
        token = self.auth.pair(code, "x", "10.0.0.6")
        self.assertTrue(Auth(Path(self.tmp.name) / "devices.json").verify(token))
        self.assertEqual(self.auth.revoke_all(), 1)
        self.assertIsNone(self.auth.verify(token))


if __name__ == "__main__":
    unittest.main()
