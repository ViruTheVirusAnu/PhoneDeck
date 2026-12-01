"""Output-device switching: wpctl status parsing, validation and the narrow set-default call."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck import outputs  # noqa: E402
from phonedeck.errors import ActionError  # noqa: E402

STATUS = """PipeWire 'pipewire-0' [1.0.5, user@host, cookie:123]
 └─ Clients:
        32. WirePlumber                         [1.0.5, user@host, pid:1234]
        40. Firefox                             [1.0.5, user@host, pid:2345]

Audio
 ├─ Devices:
 │      44. Built-in Audio Analog Stereo      [vol: 0.40]
 │      46. HDMI Audio                        [vol: 0.40]
 │
 ├─ Sinks:
 │  *   48. Built-in Audio Analog Stereo      [vol: 0.40]
 │      50. HDMI Audio                        [vol: 0.40]
 │
 ├─ Sources:
 │      52. Built-in Audio Analog Stereo      [vol: 1.00]
 │
 ├─ Streams:
 │      68. Firefox                           [vol: 0.73]
"""


class ParseTests(unittest.TestCase):
    def test_only_sinks_are_listed_and_the_default_is_marked(self):
        result = outputs.parse_status(STATUS)
        self.assertEqual(result, [
            {"id": "48", "name": "Built-in Audio Analog Stereo", "default": True},
            {"id": "50", "name": "HDMI Audio", "default": False},
        ])

    def test_empty_or_malformed_status_is_safe(self):
        self.assertEqual(outputs.parse_status(""), [])
        self.assertEqual(outputs.parse_status("Audio\n ├─ Sinks:\n │  not an id\n"), [])

    def test_output_count_is_capped(self):
        rows = "\n".join(f" │      {i}. Sink {i} [vol: 0.40]" for i in range(1, 40))
        self.assertEqual(len(outputs.parse_status(" ├─ Sinks:\n" + rows)), 20)

    def test_bad_ids_are_rejected(self):
        for bad in ("1; rm -rf /", "abc", "", "-1", "1" * 12, None, True, 1.5):
            with self.assertRaises(ActionError):
                outputs._output_id(bad)


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_wpctl_is_reported(self):
        with mock.patch.object(outputs.shutil, "which", return_value=None):
            self.assertFalse(outputs.available())
            self.assertIn("wireplumber", outputs.availability_reason())
            self.assertEqual(await outputs.list_outputs(), [])

    async def test_status_marks_the_default_sink(self):
        async def fake_run(args, timeout=3.0):
            return 0, STATUS, ""

        with mock.patch.object(outputs.shutil, "which", return_value="/usr/bin/wpctl"), \
             mock.patch.object(outputs, "run", fake_run):
            data = await outputs.status()
        self.assertTrue(data["available"])
        self.assertEqual(data["default"], "48")
        self.assertEqual([o["name"] for o in data["outputs"]], ["Built-in Audio Analog Stereo", "HDMI Audio"])

    async def test_set_default_uses_the_validated_id(self):
        calls = []

        async def fake_run(args, timeout=3.0):
            calls.append(args)
            return 0, "", ""

        with mock.patch.object(outputs, "list_outputs",
                               mock.AsyncMock(return_value=[{"id": "48", "name": "Speakers", "default": True},
                                                            {"id": "50", "name": "HDMI", "default": False}])), \
             mock.patch.object(outputs, "run", fake_run):
            chosen = await outputs.set_default(50)
        self.assertEqual(chosen["name"], "HDMI")
        self.assertEqual(calls, [["wpctl", "set-default", "50"]])

    async def test_set_default_refuses_a_sink_that_is_gone(self):
        with mock.patch.object(outputs, "list_outputs",
                               mock.AsyncMock(return_value=[{"id": "48", "name": "Speakers", "default": True}])):
            with self.assertRaises(ActionError) as cm:
                await outputs.set_default("50")
        self.assertEqual(cm.exception.code, "not_found")


if __name__ == "__main__":
    unittest.main()
