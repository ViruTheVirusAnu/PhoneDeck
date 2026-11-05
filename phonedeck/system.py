"""Talking to the desktop: subprocess helper, volume (wpctl) and app launching.

Volume uses `wpctl` (WirePlumber). It only changes the level/mute of the default output.
It never creates, moves or removes PipeWire links, so Soundux/virtual-mic routing is untouched.
"""
import asyncio
import re
import shutil
import subprocess

from .errors import ActionError  # noqa: F401  (re-exported: other modules import it from here)


async def run(argv, timeout=3.0):
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    except FileNotFoundError:
        raise ActionError(f"'{argv[0]}' is not installed")
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise ActionError(f"'{argv[0]}' did not respond")
    return proc.returncode, out.decode(errors="replace"), err.decode(errors="replace")


SINK = "@DEFAULT_AUDIO_SINK@"
STEP = "5%"


def parse_volume(text):
    """'Volume: 0.45 [MUTED]' -> {'level': 45, 'muted': True}"""
    m = re.search(r"Volume:\s*([0-9.]+)", text)
    if not m:
        return None
    return {"level": round(float(m.group(1)) * 100), "muted": "[MUTED]" in text}


async def get_volume():
    rc, out, _ = await run(["wpctl", "get-volume", SINK])
    return parse_volume(out) if rc == 0 else None


async def set_volume(level):
    try:
        pct = max(0, min(100, int(level)))
    except (TypeError, ValueError):
        raise ActionError("Volume must be a number from 0 to 100")
    await _wpctl(["set-volume", SINK, f"{pct / 100:.2f}"])


async def _wpctl(args):
    """Run wpctl and report a failure instead of ignoring it."""
    rc, _, err = await run(["wpctl", *args])
    if rc != 0:
        raise ActionError((err.strip() or "wpctl could not change the volume")[:120])


async def volume_action(value):
    if value == "up":
        await _wpctl(["set-volume", "-l", "1.0", SINK, f"{STEP}+"])
    elif value == "down":
        await _wpctl(["set-volume", SINK, f"{STEP}-"])
    elif value == "mute":
        await _wpctl(["set-mute", SINK, "toggle"])
    else:
        raise ActionError("Unknown volume action")


async def launch(argv):
    """Start a program detached from this service.

    `systemd-run --user` puts it in its own transient unit, so restarting PhoneDeck does not
    close your apps, and it inherits the Wayland environment Plasma gave the user session.
    """
    exe = shutil.which(argv[0])
    if not exe:
        raise ActionError(f"'{argv[0]}' was not found. Install it or fix the entry in config.json")
    if shutil.which("systemd-run"):
        rc, _, err = await run(
            ["systemd-run", "--user", "--collect", "--quiet", "--", exe, *argv[1:]], timeout=5)
        if rc != 0:
            raise ActionError((err.strip() or "Could not start the program")[:120])
    else:
        subprocess.Popen([exe, *argv[1:]], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
