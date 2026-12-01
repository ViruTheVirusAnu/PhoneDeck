"""Fan status and the narrow Auto/Max helper, tested without real hardware."""

import shlex
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck import fans  # noqa: E402
from phonedeck.errors import ActionError  # noqa: E402


class FanStatusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name) / "hwmon"
        self.chip = self.base / "hwmon0"
        self.chip.mkdir(parents=True)
        (self.chip / "name").write_text("hp\n", encoding="utf-8")
        (self.chip / "fan1_input").write_text("2582\n", encoding="utf-8")
        (self.chip / "fan2_input").write_text("2401\n", encoding="utf-8")
        (self.chip / "pwm1_enable").write_text("2\n", encoding="utf-8")
        self.helper = Path(self.tmp.name) / "phonedeck-fan"
        self.helper.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        self.helper.chmod(0o755)

    def tearDown(self):
        self.tmp.cleanup()

    def _status(self, **patches):
        defaults = {
            "HWMON_ROOT": self.base,
            "HELPER": self.helper,
            "DIRECT": True,
            "SUDO": None,
        }
        defaults.update(patches)
        stack = mock.patch.multiple(fans, **defaults)
        with stack:
            return fans.status()

    def test_find_controller_prefers_the_hp_node_with_a_mode_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            first = base / "hwmon0"
            first.mkdir()
            (first / "name").write_text("hp\n", encoding="utf-8")
            second = base / "hwmon1"
            second.mkdir()
            (second / "name").write_text("hp\n", encoding="utf-8")
            (second / "pwm1_enable").write_text("2\n", encoding="utf-8")
            self.assertEqual(fans.find_controller(base), second)

    def test_status_reads_hp_fans_and_auto_mode(self):
        status = self._status()
        self.assertTrue(status["supported"])
        self.assertTrue(status["control"])
        self.assertFalse(status["manual"])
        self.assertEqual(status["mode"], "auto")
        self.assertEqual(status["fans"], [
            {"label": "Fan 1", "rpm": 2582},
            {"label": "Fan 2", "rpm": 2401},
        ])
        self.assertTrue(status["helper"])
        self.assertTrue(status["ready"])
        self.assertIn("Auto/Max", status["reason"])

    def test_status_maps_max_and_manual_modes(self):
        (self.chip / "pwm1_enable").write_text("0\n", encoding="utf-8")
        status = self._status()
        self.assertEqual(status["mode"], "max")

        (self.chip / "pwm1_enable").write_text("1\n", encoding="utf-8")
        (self.chip / "pwm1").write_text("128\n", encoding="utf-8")
        status = self._status()
        self.assertEqual(status["mode"], "manual")
        self.assertTrue(status["manual"])
        self.assertIn("manual PWM", status["reason"])

    def test_status_without_hp_controller_is_unsupported(self):
        other = self.base / "hwmon1"
        other.mkdir()
        (other / "name").write_text("coretemp\n", encoding="utf-8")
        (self.chip / "name").write_text("coretemp\n", encoding="utf-8")
        status = self._status()
        self.assertFalse(status["supported"])
        self.assertFalse(status["control"])
        self.assertEqual(status["fans"], [])
        self.assertIn("No HP", status["reason"])

    def test_missing_helper_is_not_ready(self):
        status = self._status(HELPER=Path(self.tmp.name) / "missing")
        self.assertFalse(status["helper"])
        self.assertFalse(status["ready"])
        self.assertIn("not installed", status["reason"])

    def test_non_executable_helper_is_not_ready(self):
        self.helper.chmod(0o644)
        status = self._status()
        self.assertFalse(status["helper"])
        self.assertFalse(status["ready"])

    def test_sudo_is_required_when_not_using_a_direct_test_helper(self):
        status = self._status(DIRECT=False, SUDO=None)
        self.assertFalse(status["ready"])
        self.assertIn("sudo", status["reason"])


class FanModeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name) / "hwmon"
        self.chip = self.base / "hwmon0"
        self.chip.mkdir(parents=True)
        (self.chip / "name").write_text("hp\n", encoding="utf-8")
        (self.chip / "fan1_input").write_text("2500\n", encoding="utf-8")
        (self.chip / "pwm1_enable").write_text("2\n", encoding="utf-8")
        self.helper = Path(self.tmp.name) / "phonedeck-fan"
        self._write_helper(
            f"""#!/bin/sh
case "$1" in
  auto) printf '2\\n' > {shlex.quote(str(self.chip / "pwm1_enable"))} ;;
  max)  printf '0\\n' > {shlex.quote(str(self.chip / "pwm1_enable"))} ;;
  *) exit 64 ;;
esac
"""
        )

    def tearDown(self):
        self.tmp.cleanup()

    def _write_helper(self, text):
        self.helper.write_text(text, encoding="utf-8")
        self.helper.chmod(0o755)

    def _patches(self, **extra):
        values = {
            "HWMON_ROOT": self.base,
            "HELPER": self.helper,
            "DIRECT": True,
            "SUDO": None,
        }
        values.update(extra)
        return mock.patch.multiple(fans, **values)

    async def test_set_mode_calls_helper_and_confirms_max_then_auto(self):
        with self._patches():
            status = await fans.set_mode("max")
            self.assertEqual(status["mode"], "max")
            self.assertEqual((self.chip / "pwm1_enable").read_text().strip(), "0")

            status = await fans.set_mode("auto")
            self.assertEqual(status["mode"], "auto")
            self.assertEqual((self.chip / "pwm1_enable").read_text().strip(), "2")

    async def test_set_mode_rejects_unknown_mode(self):
        with self._patches():
            with self.assertRaises(ActionError):
                await fans.set_mode("turbo")

    async def test_set_mode_rejects_missing_helper(self):
        with self._patches(HELPER=Path(self.tmp.name) / "missing"):
            with self.assertRaises(ActionError) as cm:
                await fans.set_mode("max")
        self.assertIn("not installed", str(cm.exception))

    async def test_set_mode_requires_sudo_when_not_direct(self):
        with self._patches(DIRECT=False, SUDO=None):
            with self.assertRaises(ActionError) as cm:
                await fans.set_mode("max")
        self.assertIn("sudo", str(cm.exception))

    async def test_set_mode_surfaces_helper_failure(self):
        self._write_helper("#!/bin/sh\necho 'nope' >&2\nexit 3\n")
        with self._patches():
            with self.assertRaises(ActionError) as cm:
                await fans.set_mode("max")
        self.assertIn("nope", str(cm.exception))

    async def test_no_new_privileges_failure_has_a_fix(self):
        self._write_helper("#!/bin/sh\necho 'sudo: The \"no new privileges\" flag is set' >&2\nexit 1\n")
        with self._patches():
            with self.assertRaises(ActionError) as cm:
                await fans.set_mode("max")
        self.assertIn("NoNewPrivileges", str(cm.exception))
        self.assertIn("install.sh", str(cm.exception))

    async def test_set_mode_without_controller_never_runs_helper(self):
        (self.chip / "name").write_text("coretemp\n", encoding="utf-8")
        with self._patches():
            with self.assertRaises(ActionError) as cm:
                await fans.set_mode("max")
        self.assertIn("does not expose", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
