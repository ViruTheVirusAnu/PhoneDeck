"""Audio levels for Party mode: capture the default output monitor and turn it into 8 bands.

This is what makes the phone's light show react to the laptop's *actual* audio. It is read-only:
we record the monitor of the default sink (never the microphone, never a virtual source) and we
never touch routing or volume.

Capture is ref-counted: the first phone that opens Party mode starts one `pw-cat` process, and the
last one to leave stops it (after a short linger, so rotating the phone does not restart it).
"""
import asyncio
import contextlib
import json
import logging
import math
import re
import shutil
import sys
from array import array

from . import compat, system

log = logging.getLogger("phonedeck.levels")

RATE = 8000                 # 8 kHz mono is plenty for a light show and costs almost nothing
CHUNK = 400                 # 50 ms per frame -> 20 frames per second
INTERVAL = 0.05
BANDS = (60, 120, 240, 480, 960, 1600, 2400, 3200)
LINGER = 8.0                # keep capturing this long after the last phone leaves

_DB_FLOOR = -55.0           # quietest level that still lights a bar
_PEAK = 32768.0


class LevelsError(Exception):
    """The visualizer cannot work here, with a message meant for the phone."""


# ---------- pure analysis (unit-tested without any audio hardware) ----------

def _goertzel(samples, rate, freq):
    """Amplitude of `freq` in `samples` (a real sine of amplitude A gives back about A)."""
    n = len(samples)
    if n == 0:
        return 0.0
    k = int(0.5 + n * freq / rate)
    if k <= 0 or k >= n / 2:
        return 0.0
    w = 2.0 * math.pi * k / n
    coeff = 2.0 * math.cos(w)
    s1 = s2 = 0.0
    for x in samples:
        s0 = x + coeff * s1 - s2
        s2, s1 = s1, s0
    power = s1 * s1 + s2 * s2 - coeff * s1 * s2
    return math.sqrt(max(0.0, power)) * 2.0 / n


def _level(amplitude, index):
    """Map an amplitude to 0..1 on a dB scale, with a little lift for the higher bands."""
    db = 20.0 * math.log10(amplitude / _PEAK + 1e-9)
    value = (db - _DB_FLOOR) / -_DB_FLOOR
    value = value * (1.0 + index * 0.06)
    return max(0.0, min(1.0, value))


def analyse(samples):
    """Return (bands, rms, silent) for one chunk of s16 samples."""
    if not samples:
        return [0.0] * len(BANDS), 0.0, True
    energy = sum(x * x for x in samples) / len(samples)
    rms = math.sqrt(energy) / _PEAK
    if rms < 0.0006:                       # about -64 dB: treat as silence, not as a quiet signal
        return [0.0] * len(BANDS), 0.0, True
    bands = [_level(_goertzel(samples, RATE, freq), i) for i, freq in enumerate(BANDS)]
    return bands, min(1.0, rms * 2.2), False


def decode(raw):
    """Decode little-endian s16 mono PCM into a list of ints."""
    values = array("h")
    values.frombytes(raw[: len(raw) - (len(raw) % 2)])
    if sys.byteorder == "big":
        values.byteswap()
    return values.tolist()


# ---------- finding the monitor to listen to ----------

async def _default_sink_name():
    """The node name of the default output, or "" when it cannot be read."""
    for argv in (["wpctl", "inspect", system.SINK], ["pactl", "get-default-sink"]):
        try:
            rc, out, _ = await system.run(argv, timeout=1.5)
        except system.ActionError:
            continue
        if rc != 0 or not out.strip():
            continue
        if argv[0] == "pactl":
            return out.strip().splitlines()[0].strip()
        match = re.search(r'node\.name\s*=\s*"([^"]+)"', out)
        if match:
            return match.group(1)
    return ""


async def _first_monitor():
    """Any PipeWire monitor source, used when the default sink cannot be resolved."""
    try:
        rc, out, _ = await system.run(["pw-dump"], timeout=3.0)
    except system.ActionError:
        return ""
    if rc != 0:
        return ""
    try:
        nodes = json.loads(out)
    except ValueError:
        return ""
    for node in nodes if isinstance(nodes, list) else []:
        props = ((node or {}).get("info") or {}).get("props") or {}
        name = str(props.get("node.name") or "")
        if props.get("media.class") == "Audio/Source" and name.endswith(".monitor"):
            return name
    return ""


async def monitor_target():
    """The PipeWire node to record: the default sink's monitor, or any monitor as a fallback."""
    if not compat.is_linux():
        raise LevelsError("Party mode audio reactivity requires PipeWire on Linux and is unavailable "
                          f"on {compat.platform_name()}")
    sink = await _default_sink_name()
    if sink:
        return f"{sink}.monitor"
    monitor = await _first_monitor()
    if monitor:
        return monitor
    raise LevelsError("No audio output monitor was found. Is PipeWire running?")


# ---------- the shared capture ----------

class LevelSource:
    def __init__(self):
        self.users = 0
        self._task = None
        self._linger = None
        self._bands = [0.0] * len(BANDS)
        self._rms = 0.0
        self._silent = True
        self._reason = None

    # -- subscribers --
    def acquire(self):
        """Start capturing if needed. Returns immediately; failures show up in snapshot()."""
        self.users += 1
        if self._linger:
            self._linger.cancel()
            self._linger = None
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run())

    def release(self):
        self.users = max(0, self.users - 1)
        if self.users == 0 and self._task is not None and self._linger is None:
            self._linger = asyncio.create_task(self._stop_after_linger())

    async def _stop_after_linger(self):
        try:
            await asyncio.sleep(LINGER)
            if self.users == 0:
                self._linger = None
                await self.stop()
        except asyncio.CancelledError:
            pass

    async def stop(self):
        """Stop now (tests and shutdown use this)."""
        linger, self._linger = self._linger, None
        if linger is not None and linger is not asyncio.current_task():
            linger.cancel()
        task, self._task = self._task, None
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._bands = [0.0] * len(BANDS)
        self._rms = 0.0
        self._silent = True

    def snapshot(self):
        return {
            "bands": [round(b, 3) for b in self._bands],
            "rms": round(self._rms, 3),
            "silent": self._silent,
            "available": self._reason is None,
            "reason": self._reason,
        }

    # -- capture --
    async def _run(self):
        proc = None
        self._reason = None
        try:
            if not compat.is_linux():
                raise LevelsError("Party mode audio reactivity requires PipeWire on Linux and is "
                                  f"unavailable on {compat.platform_name()}")
            if not shutil.which("pw-cat"):
                raise LevelsError("pw-cat is not installed (package: pipewire)")
            target = await monitor_target()
            proc = await asyncio.create_subprocess_exec(
                "pw-cat", "--record", "--raw", "--format", "s16",
                "--rate", str(RATE), "--channels", "1", "--target", target, "-",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            while True:
                raw = await proc.stdout.readexactly(CHUNK * 2)
                bands, rms, silent = analyse(decode(raw))
                self._smooth(bands, rms, silent)
        except LevelsError as e:
            self._reason = str(e)
        except asyncio.IncompleteReadError:
            self._reason = "Audio capture stopped"      # the sink disappeared or pw-cat died
        except asyncio.CancelledError:
            pass
        except Exception:
            log.exception("Audio capture failed")
            self._reason = "Audio capture stopped unexpectedly"
        finally:
            if proc is not None and proc.returncode is None:
                proc.terminate()
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(proc.wait(), 1.0)

    def _smooth(self, bands, rms, silent):
        for i, value in enumerate(bands):
            # fast attack, slower release: bars jump on a beat and fall back gracefully
            self._bands[i] = value if value >= self._bands[i] else self._bands[i] * 0.82 + value * 0.18
        self._rms = rms if rms >= self._rms else self._rms * 0.85 + rms * 0.15
        self._silent = silent


source = LevelSource()
