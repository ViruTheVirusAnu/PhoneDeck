"""Clipboard bridge: move short text between the phone and the desktop.

Windows uses PowerShell's Set-Clipboard/Get-Clipboard over UTF-8 standard streams,
macOS uses pbcopy/pbpaste, Wayland uses wl-copy/wl-paste and X11 uses xclip or
xsel. Everything runs through create_subprocess_exec with list arguments (never a
shell), and text is capped so a phone cannot push megabytes into the clipboard.
"""
import asyncio
import os
import shutil

from . import compat
from .errors import ActionError

MAX_CHARS = 20_000
TIMEOUT = 5.0


def _wayland():
    return bool(os.environ.get("WAYLAND_DISPLAY"))


# Explicit UTF-8 standard streams avoid depending on the console code page (and
# work when PhoneDeck runs without an attached console).
_WIN_WRITE = ("$enc = [System.Text.UTF8Encoding]::new($false); "
              "$r = [System.IO.StreamReader]::new([Console]::OpenStandardInput(), $enc); "
              "$t = $r.ReadToEnd(); Set-Clipboard -Value $t")
_WIN_READ = ("$t = Get-Clipboard -Raw; if ($null -eq $t) { $t = '' }; "
             "$enc = [System.Text.UTF8Encoding]::new($false); "
             "$b = $enc.GetBytes($t); "
             "$o = [Console]::OpenStandardOutput(); $o.Write($b, 0, $b.Length); $o.Flush()")


def _windows_powershell():
    return shutil.which("powershell.exe") or shutil.which("powershell") or shutil.which("pwsh")


def writer_commands():
    """Ordered by preference for the current session."""
    if compat.is_windows():
        ps = _windows_powershell()
        return [[ps, "-NoProfile", "-NonInteractive", "-Command", _WIN_WRITE]] if ps else []
    if compat.is_macos():
        return [["pbcopy"]] if shutil.which("pbcopy") else []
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
    if compat.is_windows():
        ps = _windows_powershell()
        return [[ps, "-NoProfile", "-NonInteractive", "-Command", _WIN_READ]] if ps else []
    if compat.is_macos():
        return [["pbpaste"]] if shutil.which("pbpaste") else []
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


def _unavailable(read):
    if compat.is_windows():
        return "Windows PowerShell was not found. Clipboard buttons need PowerShell."
    if compat.is_macos():
        return "No clipboard tool found (pbcopy and pbpaste are part of macOS)"
    if read:
        return "No clipboard tool found (install wl-paste, xclip or xsel)"
    return "No clipboard tool found (install wl-copy, xclip or xsel)"


async def _call(argv, data=None):
    extra = compat.no_window_kwargs()
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.PIPE if data is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            **extra,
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
        raise ActionError(_unavailable(False), "unavailable")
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
        raise ActionError(_unavailable(True), "unavailable")
    last = None
    for argv in cmds:
        try:
            out = (await _call(argv)).decode("utf-8", errors="replace").replace("\x00", "")
            return out[:MAX_CHARS]
        except ActionError as e:
            last = e
    raise last
