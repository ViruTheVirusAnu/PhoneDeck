"""Party mode audio analysis, monitor discovery and the ref-counted capture."""
import asyncio
import math
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck import levels  # noqa: E402


def sine(freq, amplitude=16000, count=levels.CHUNK, rate=levels.RATE):
    return [int(amplitude * math.sin(2 * math.pi * freq * i / rate)) for i in range(count)]


class AnalysisTests(unittest.TestCase):
    def test_silence_is_flat(self):
        bands, rms, silent = levels.analyse([0] * levels.CHUNK)
        self.assertTrue(silent)
        self.assertEqual(rms, 0.0)
        self.assertEqual(bands, [0.0] * len(levels.BANDS))

    def test_a_sine_lights_its_own_band(self):
        bands, rms, silent = levels.analyse(sine(960))
        self.assertFalse(silent)
        self.assertGreater(rms, 0.1)
        self.assertEqual(max(range(len(bands)), key=lambda i: bands[i]), 4)   # 960 Hz is band 4
        self.assertGreater(bands[4], 0.9)
        self.assertLess(bands[0], 0.4)

    def test_a_bass_note_lights_the_first_band(self):
        bands, _, _ = levels.analyse(sine(120))
        self.assertEqual(max(range(len(bands)), key=lambda i: bands[i]), 1)

    def test_quiet_noise_does_not_light_the_show(self):
        bands, rms, silent = levels.analyse([5, -5] * (levels.CHUNK // 2))
        self.assertTrue(silent)
        self.assertEqual(rms, 0.0)
        self.assertEqual(bands, [0.0] * len(levels.BANDS))

    def test_decode_is_little_endian(self):
        self.assertEqual(levels.decode(struct.pack("<3h", -1, 0, 1234)), [-1, 0, 1234])

    def test_goertzel_returns_the_amplitude(self):
        self.assertAlmostEqual(levels._goertzel(sine(1000, 8000), 8000, 1000), 8000, delta=200)


class MonitorTests(unittest.IsolatedAsyncioTestCase):
    async def test_default_sink_becomes_its_monitor(self):
        async def fake_run(argv, timeout=3.0):
            self.assertEqual(argv, ["wpctl", "inspect", "@DEFAULT_AUDIO_SINK@"])
            return 0, 'id 52\n    node.name = "alsa_output.pci.analog-stereo"\n', ""

        with mock.patch.object(levels.system, "run", fake_run):
            self.assertEqual(await levels.monitor_target(), "alsa_output.pci.analog-stereo.monitor")

    async def test_pactl_is_used_when_wpctl_fails(self):
        async def fake_run(argv, timeout=3.0):
            if argv[0] == "wpctl":
                return 1, "", "no daemon"
            if argv[0] == "pactl":
                return 0, "alsa_output.hdmi-stereo\n", ""
            raise AssertionError(argv)

        with mock.patch.object(levels.system, "run", fake_run):
            self.assertEqual(await levels.monitor_target(), "alsa_output.hdmi-stereo.monitor")

    async def test_a_monitor_source_is_the_last_resort(self):
        nodes = [{"info": {"props": {"media.class": "Audio/Sink", "node.name": "sink"}}},
                 {"info": {"props": {"media.class": "Audio/Source", "node.name": "alsa.monitor"}}}]

        async def fake_run(argv, timeout=3.0):
            if argv[0] == "pw-dump":
                import json
                return 0, json.dumps(nodes), ""
            return 1, "", ""

        with mock.patch.object(levels.system, "run", fake_run):
            self.assertEqual(await levels.monitor_target(), "alsa.monitor")

    async def test_missing_monitor_is_explained(self):
        async def fake_run(argv, timeout=3.0):
            return 1, "", ""

        with mock.patch.object(levels.system, "run", fake_run):
            with self.assertRaises(levels.LevelsError) as ctx:
                await levels.monitor_target()
        self.assertIn("monitor", str(ctx.exception))


FAKE_PW_CAT = """#!/usr/bin/env python3
import math, struct, sys, time
rate = 8000
try:
    while True:
        frame = b"".join(struct.pack("<h", int(16000 * math.sin(2 * math.pi * 960 * i / rate)))
                         for i in range(400))
        sys.stdout.buffer.write(frame)
        sys.stdout.buffer.flush()
        time.sleep(0.01)
except (BrokenPipeError, KeyboardInterrupt):
    pass
"""

FAKE_PW_CAT_ONCE = """#!/usr/bin/env python3
import struct, sys
sys.stdout.buffer.write(b"".join(struct.pack("<h", 1000) for _ in range(400)))
sys.stdout.buffer.flush()
"""


class CaptureTests(unittest.IsolatedAsyncioTestCase):
    async def test_capture_turns_a_sine_into_bands(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "pw-cat"
            fake.write_text(FAKE_PW_CAT)
            fake.chmod(0o755)
            src = levels.LevelSource()
            with mock.patch.dict(os.environ, {"PATH": f"{tmp}:{os.environ.get('PATH', '')}"}), \
                 mock.patch.object(levels, "monitor_target",
                                   mock.AsyncMock(return_value="fake.monitor")):
                src.acquire()
                for _ in range(50):
                    await asyncio.sleep(0.02)
                    if src.snapshot()["bands"][4] > 0.5:
                        break
                snap = src.snapshot()
                await src.stop()
        self.assertTrue(snap["available"], snap)
        self.assertFalse(snap["silent"], snap)
        self.assertGreater(snap["bands"][4], 0.5, snap)

    async def test_missing_pw_cat_is_reported(self):
        src = levels.LevelSource()
        with mock.patch.object(levels.shutil, "which", return_value=None):
            src.acquire()
            for _ in range(30):
                await asyncio.sleep(0.01)
                if src.snapshot()["reason"]:
                    break
            snap = src.snapshot()
            await src.stop()
        self.assertFalse(snap["available"])
        self.assertIn("pw-cat", snap["reason"])

    async def test_a_capture_that_ends_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "pw-cat"
            fake.write_text(FAKE_PW_CAT_ONCE)
            fake.chmod(0o755)
            src = levels.LevelSource()
            with mock.patch.dict(os.environ, {"PATH": f"{tmp}:{os.environ.get('PATH', '')}"}), \
                 mock.patch.object(levels, "monitor_target",
                                   mock.AsyncMock(return_value="fake.monitor")):
                src.acquire()
                for _ in range(50):
                    await asyncio.sleep(0.02)
                    if src.snapshot()["reason"]:
                        break
                snap = src.snapshot()
                await src.stop()
        self.assertFalse(snap["available"], snap)
        self.assertIn("stopped", snap["reason"])

    async def test_acquire_is_ref_counted(self):
        src = levels.LevelSource()
        with mock.patch.object(src, "_run", mock.AsyncMock()):
            src.acquire()
            src.acquire()
            self.assertEqual(src.users, 2)
            task = src._task
            self.assertIsNotNone(task)
            src.release()
            self.assertEqual(src.users, 1)
            src.release()
            self.assertEqual(src.users, 0)
            await src.stop()
        self.assertTrue(task.cancelled() or task.done())


if __name__ == "__main__":
    unittest.main()
