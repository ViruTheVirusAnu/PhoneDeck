"""Clipboard bridge: move short text between the phone and the desktop.

Wayland uses wl-copy/wl-paste, X11 uses xclip or xsel. Everything runs through
create_subprocess_exec with list arguments (never a shell), and text is capped so a
phone cannot push megabytes into the desktop clipboard.
"""
import asyncio
import os
import shutil

from .errors import ActionError

MAX_CHARS = 20_000
TIMEOUT = 5.0


def _wayland():
    return bool(os.environ.get("WAYLAND_DISPLAY"))


def writer_commands():
    """Ordered by preference for the current session."""
    if _wayland() and shutil.which("wl-copy"):
        return [["wl-copy"]]
    cmds = []
    if shutil.which("xclip"):
        cmds.append(["xclip", "-selection", "clipboard"])
    if shutil.which("xsel"):
        cmds.append(["xsel", "-b", "-i"])
    if shutil.which("wl-copy"):
        cmds.append(["wl-copy"])
    return cmds


def reader_commands():
    if _wayland() and shutil.which("wl-paste"):
        return [["wl-paste", "-n"]]
    cmds = []
    if shutil.which("xclip"):
        cmds.append(["xclip", "-o", "-selection", "clipboard"])
    if shutil.which("xsel"):
        cmds.append(["xsel", "-b", "-o"])
    if shutil.which("wl-paste"):
        cmds.append(["wl-paste", "-n"])
    return cmds


async def _call(argv, data=None):
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.PIPE if data is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        out, err = await asyncio.wait_for(proc.communicate(data), TIMEOUT)
    except FileNotFoundError:
        raise ActionError(f"'{argv[0]}' is not installed")
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise ActionError(f"'{argv[0]}' did not respond")
    except OSError as e:
        raise ActionError(f"Could not run '{argv[0]}': {e}")
    if proc.returncode != 0:
        raise ActionError((err.decode(errors="replace").strip() or f"'{argv[0]}' failed")[:120])
    return out


async def set_text(text):
    """Copy text from the phone to the desktop clipboard. Returns the character count."""
    if not isinstance(text, str):
        raise ActionError("Text must be a string", "bad_request")
    clean = text.replace("\x00", "").strip()
    if not clean:
        raise ActionError("Type some text first", "bad_request")
    if len(clean) > MAX_CHARS:
        raise ActionError(f"Text is too long (max {MAX_CHARS} characters)", "bad_request")
    cmds = writer_commands()
    if not cmds:
        raise ActionError("No clipboard tool found (install wl-copy, xclip or xsel)", "unavailable")
    last = None
    for argv in cmds:
        try:
            await _call(argv, clean.encode("utf-8"))
            return len(clean)
        except ActionError as e:
            last = e
    raise last


async def get_text():
    """Read the desktop clipboard so the phone can share it onwards."""
    cmds = reader_commands()
    if not cmds:
        raise ActionError("No clipboard tool found (install wl-paste, xclip or xsel)", "unavailable")
    last = None
    for argv in cmds:
        try:
            out = (await _call(argv)).decode("utf-8", errors="replace").replace("\x00", "")
            return out[:MAX_CHARS]
        except ActionError as e:
            last = e
    raise last
