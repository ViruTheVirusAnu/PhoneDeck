"""`phonedeck doctor` tests: every check is read-only and reports problems in plain words."""
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck import config as C, doctor  # noqa: E402


class DoctorTests(unittest.TestCase):
    def test_missing_tools_are_reported_with_a_fix(self):
        with mock.patch.object(doctor.shutil, "which", return_value=None):
            results = doctor.check_tools()
        text = " | ".join(t for _, t in results)
        self.assertIn("wpctl not found", text)
        self.assertIn("sudo pacman -S playerctl", text)
        self.assertEqual([s for s, _ in results[:2]], [doctor.FAIL, doctor.FAIL])

    def test_missing_clipboard_tool_is_reported(self):
        with mock.patch.object(doctor.shutil, "which", return_value=None):
            results = doctor.check_tools()
        text = " | ".join(t for _, t in results)
        self.assertIn("wl-clipboard", text)
        status, _ = next((s, t) for s, t in results if "wl-clipboard" in t)
        self.assertEqual(status, doctor.FAIL)

    def test_working_tools(self):
        outputs = {"wpctl": (0, "Volume: 0.40"), "playerctl": (0, "spotify\nfirefox")}
        with mock.patch.object(doctor.shutil, "which", return_value="/usr/bin/x"), \
                mock.patch.object(doctor, "_run", side_effect=lambda argv: outputs[argv[0]]):
            results = doctor.check_tools()
        self.assertTrue(all(s == doctor.OK for s, _ in results))
        self.assertIn("spotify, firefox", results[1][1])

    def test_service_down(self):
        with mock.patch.object(doctor, "_get_json", side_effect=urllib.error.URLError("refused")):
            [(status, text)] = doctor.check_service(8765)
        self.assertEqual(status, doctor.FAIL)
        self.assertIn("systemctl --user status phonedeck", text)

    def test_service_up_with_and_without_devices(self):
        def fake(url, headers=None):
            return {"ok": True, "protocol": 2} if url.endswith("health") else {"devices": []}
        with mock.patch.object(doctor, "_get_json", side_effect=fake):
            results = doctor.check_service(8765)
        self.assertEqual(results[0][0], doctor.OK)
        self.assertEqual(results[1][0], doctor.WARN)
        self.assertIn("phonedeck pair", results[1][1])

    def test_config_checks_never_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            with mock.patch.object(C, "CONFIG_FILE", path):
                self.assertEqual(doctor.check_config()[0], doctor.WARN)         # missing: reported, not created
                self.assertFalse(path.exists())

                v1 = json.loads(json.dumps(C.DEFAULT_CONFIG))
                v1["version"] = 1
                del v1["layout_rev"]
                path.write_text(json.dumps(v1))
                status, text = doctor.check_config()
                self.assertEqual(status, doctor.OK)
                self.assertIn("upgraded with a backup", text)
                self.assertEqual(json.loads(path.read_text())["version"], 1)     # untouched
                self.assertEqual(len(list(Path(tmp).iterdir())), 1)              # and no backup created

                path.write_text("{ broken")
                self.assertEqual(doctor.check_config()[0], doctor.FAIL)

    def test_active_firewall_is_mentioned(self):
        with mock.patch.object(doctor.shutil, "which", return_value="/usr/bin/systemctl"), \
                mock.patch.object(doctor, "_run", side_effect=lambda argv: (0, "active" if argv[-1] == "ufw" else "inactive")):
            status, text = doctor.check_firewall(8765)
        self.assertEqual(status, doctor.WARN)
        self.assertIn("ufw", text)


if __name__ == "__main__":
    unittest.main()
