"""Media control through platform players.

On Linux this uses MPRIS through the `playerctl` command (Spotify, Firefox, VLC, mpv
and anything else that speaks MPRIS).  macOS uses AppleScript for Spotify and Music
when one of them is running.  Windows sends the standard media keys without shelling
out; now-playing metadata is not read on Windows, so it reports the stopped shape
with ``controllable: True`` to keep the media controls enabled.
"""
import asyncio
import shutil

from . import compat
from .system import ActionError, run

FIELDS = "{{status}}\t{{artist}}\t{{title}}\t{{mpris:artUrl}}\t{{playerName}}"
STOPPED = {"status": "Stopped", "artist": "", "title": "", "art": "", "player": ""}
WINDOWS_IDLE = {**STOPPED, "controllable": True}

_MAC_PLAYERS = (
    ("Spotify", '''if application "Spotify" is running then
  tell application "Spotify"
    set d to (ASCII character 9)
    set st to player state as string
    if st is "stopped" then return "Stopped" & d & "" & d & "" & d & "" & d & "Spotify"
    set t to current track
    return st & d & (artist of t) & d & (name of t) & d & (artwork url of t) & d & "Spotify"
  end tell
end if
return ""'''),
    ("Music", '''if application "Music" is running then
  tell application "Music"
    set d to (ASCII character 9)
    set st to player state as string
    if st is "stopped" then return "Stopped" & d & "" & d & "" & d & "" & d & "Music"
    set t to current track
    return st & d & (artist of t) & d & (name of t) & d & "" & d & "Music"
  end tell
end if
return ""'''),
)

_MAC_COMMANDS = {
    "play-pause": "playpause", "play": "play", "pause": "pause",
    "next": "next track", "previous": "previous track", "stop": "stop",
}

_WIN_MEDIA_KEYS = {"play-pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}


def players_arg(cfg):
    pref = (cfg.get("media", {}).get("preferred_player") or "").strip()
    return f"{pref},%any" if pref else "%any"


def parse_now_playing(text):
    parts = (text.rstrip("\n").split("\t") + [""] * 5)[:5]
    status, artist, title, art, player = parts
    return {
        "status": status or "Stopped", "artist": artist, "title": title,
        "art": art if art.startswith(("http://", "https://", "file://")) else "", "player": player,
    }


def _parse_macos_now_playing(text, player):
    parts = (text.rstrip("\n").split("\t") + [""] * 4)[:4]

    def clean(value):
        return " ".join(value.replace("\x00", " ").split())

    status = clean(parts[0]).capitalize() or "Stopped"
    if status == "Stopped":
        return dict(STOPPED)
    return parse_now_playing("\t".join((status, clean(parts[1]), clean(parts[2]),
                                        clean(parts[3]), player)))


async def _macos_running_player():
    if not shutil.which("pgrep"):
        return ""
    for name in ("Spotify", "Music"):
        try:
            rc, _, _ = await run(["pgrep", "-x", name], timeout=1.0)
        except ActionError:
            return ""
        if rc == 0:
            return name
    return ""


async def _macos_now_playing():
    name = await _macos_running_player()
    if not name:
        return dict(STOPPED)
    script = next(script for player, script in _MAC_PLAYERS if player == name)
    try:
        rc, out, _ = await run(["osascript", "-e", script], timeout=2.0)
    except ActionError:
        return dict(STOPPED)
    if rc != 0 or not out.strip():
        return dict(STOPPED)
    return _parse_macos_now_playing(out, name)


async def _macos_control(value):
    name = await _macos_running_player()
    if not name:
        raise ActionError("No media player is running on the laptop")
    command = _MAC_COMMANDS.get(value)
    if command is None:
        raise ActionError("Unknown media action")
    script = f'if application "{name}" is running then tell application "{name}" to {command}'
    try:
        rc, _, err = await run(["osascript", "-e", script], timeout=2.0)
    except ActionError as e:
        raise ActionError(str(e)) from e
    if rc != 0:
        raise ActionError((err.strip() or "The media player did not respond")[:120])


def _windows_media_control(value):
    vk = _WIN_MEDIA_KEYS.get(value)
    if vk is None:
        raise ActionError("Unknown media action")
    try:
        import ctypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_uint32, ctypes.c_size_t]
        user32.keybd_event.restype = None
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, 2, 0)   # KEYEVENTF_KEYUP
    except Exception as e:
        raise ActionError(f"Windows could not send the media key: {e}"[:120])


async def now_playing(cfg):
    if compat.is_windows():
        return dict(WINDOWS_IDLE)
    if compat.is_macos():
        return await _macos_now_playing()
    rc, out, _ = await run(["playerctl", "-p", players_arg(cfg), "metadata", "--format", FIELDS])
    return parse_now_playing(out) if rc == 0 and out.strip() else dict(STOPPED)


async def control(cfg, value):
    if compat.is_windows():
        await asyncio.to_thread(_windows_media_control, value)
        return
    if compat.is_macos():
        await _macos_control(value)
        return
    rc, _, _ = await run(["playerctl", "-p", players_arg(cfg), value])
    if rc != 0:
        raise ActionError("No media player is running on the laptop")
