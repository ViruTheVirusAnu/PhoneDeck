"""Small cross-platform helpers shared by the desktop integrations.

Linux is the original target and keeps all of its existing paths and tool
integrations.  Windows and macOS get native config locations and safe
fallbacks without adding any Python dependencies.
"""
from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path


def is_windows() -> bool:
    return os.name == "nt" or sys.platform.startswith("win")


def is_macos() -> bool:
    return sys.platform == "darwin"


def is_linux() -> bool:
    return not is_windows() and not is_macos()


def platform_name() -> str:
    if is_windows():
        return "Windows"
    if is_macos():
        return "macOS"
    return "Linux"


def config_dir() -> Path:
    """Per-user runtime config directory (config.json, devices.json, icons/)."""
    if is_windows():
        base = os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming")
        return Path(base) / "PhoneDeck"
    if is_macos():
        return Path.home() / "Library" / "Application Support" / "PhoneDeck"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "phonedeck"


def data_dir() -> Path:
    """Per-user data directory used by the soundboard on desktop platforms."""
    if is_windows():
        base = os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming")
        return Path(base) / "PhoneDeck"
    if is_macos():
        return Path.home() / "Library" / "Application Support" / "PhoneDeck"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "phonedeck"


def default_config_dir() -> Path:
    """Backward-compatible name for callers that only need the config path."""
    return config_dir()


def restrict_file(fd: int, mode: int = 0o600) -> None:
    """Set private permissions when the platform supports file descriptors."""
    if not is_windows() and hasattr(os, "fchmod"):
        os.fchmod(fd, mode)


def restrict_path(path, mode: int = 0o600) -> None:
    """Apply private permissions to a path on POSIX; Windows uses user-profile ACLs."""
    if not is_windows():
        try:
            os.chmod(path, mode)
        except OSError:
            pass


def restart_hint() -> str:
    if is_linux():
        return "systemctl --user status phonedeck"
    if is_windows():
        return "start PhoneDeck again from a terminal with:  py -m phonedeck"
    return "start PhoneDeck again from a terminal with:  python3 -m phonedeck"


def service_error() -> str:
    return f"Could not reach PhoneDeck. Is it running?  {restart_hint()}"


def detached_process_kwargs() -> dict:
    """Popen keyword arguments that keep a launched app alive after the server exits."""
    if is_windows():
        flags = 0
        for name in ("DETACHED_PROCESS", "CREATE_NEW_PROCESS_GROUP"):
            flags |= getattr(subprocess, name, 0)
        return {"creationflags": flags, "close_fds": True}
    return {"start_new_session": True}


def no_window_kwargs() -> dict:
    """Popen keyword arguments that stop helper probes flashing a console on Windows."""
    if not is_windows():
        return {}
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return {"creationflags": flags} if flags else {}


def split_command_line(text: str) -> list[str]:
    """Split an argv string. POSIX uses shlex; Windows keeps backslashes in paths."""
    if not is_windows():
        return shlex.split(text)
    args, cur, quoted = [], [], False
    i = 0
    while i < len(text):
        ch = text[i]
        if ch in " \t\r\n":
            if quoted:
                cur.append(ch)
            elif cur:
                args.append("".join(cur))
                cur = []
        elif ch == '"':
            quoted = not quoted
        elif ch == "\\" and i + 1 < len(text) and text[i + 1] == '"':
            cur.append('"')
            i += 1
        else:
            cur.append(ch)
        i += 1
    if quoted:
        raise ValueError("No closing quotation")
    if cur:
        args.append("".join(cur))
    return args
