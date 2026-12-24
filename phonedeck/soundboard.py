"""Desktop soundboard: discover and trigger sound effects on desktop output.

Linux uses PipeWire (pw-cat), PulseAudio (paplay) or ALSA (aplay), Windows uses
winsound/MCI and macOS uses afplay. No shell=True is used anywhere.
"""

import asyncio
import logging
import os
import shutil
from pathlib import Path

from . import compat
from .errors import ActionError


log = logging.getLogger("phonedeck.soundboard")

_SOUNDS_CACHE = None


def get_sound_dirs():
    dirs = []
    if compat.is_windows():
        windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
        candidates = [compat.data_dir() / "sounds", windir / "Media"]
    elif compat.is_macos():
        home = Path.home()
        candidates = [
            home / "Library" / "Sounds",
            Path("/Library/Sounds"),
            Path("/System/Library/Sounds"),
            compat.data_dir() / "sounds",
        ]
    else:
        candidates = [
            Path.home() / ".local" / "share" / "sounds",
            Path("/usr/share/sounds"),
        ]
    for path in candidates:
        if path.exists() and path not in dirs:
            dirs.append(path)
    return dirs


def list_sounds(force_refresh=False):
    """Return available desktop audio clips sorted by friendly name."""
    global _SOUNDS_CACHE
    if _SOUNDS_CACHE is not None and not force_refresh:
        return list(_SOUNDS_CACHE)

    found = []
    seen_ids = set()

    for d in get_sound_dirs():
        try:
            for ext in ("*.oga", "*.ogg", "*.wav", "*.mp3", "*.flac", "*.aiff", "*.aif", "*.m4a", "*.caf"):
                for p in d.glob(f"**/{ext}"):
                    raw_id = p.stem.lower().replace(" ", "_")
                    if raw_id in seen_ids:
                        continue
                    seen_ids.add(raw_id)
                    # Create readable title
                    title = p.stem.replace("-", " ").replace("_", " ").title()
                    found.append({
                        "id": raw_id,
                        "name": title,
                        "path": str(p),
                        "ext": p.suffix.lstrip("."),
                    })
        except Exception as e:
            log.debug("Error scanning sounds in %s: %s", d, e)

    found.sort(key=lambda s: s["name"])
    _SOUNDS_CACHE = found
    return list(_SOUNDS_CACHE)


def get_sound(sound_id: str):
    """Only ids/names from the scanned sound directories are accepted. Caller paths are not filenames."""
    for s in list_sounds():
        if s["id"] == sound_id or s["name"].lower() == str(sound_id).lower():
            return s
    return None


def _play_windows_wav(path):
    import winsound
    try:
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except RuntimeError as e:
        raise ActionError(f"Failed to play sound: {e}", "failed")


def _play_windows_mci(path):
    """Play WAV/MP3/other MCI formats asynchronously and close the device when done."""
    import ctypes
    import threading
    import time
    winmm = ctypes.WinDLL("winmm")
    winmm.mciSendStringW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p]
    winmm.mciSendStringW.restype = ctypes.c_uint
    alias = f"pd{os.getpid()}_{int(time.time() * 1000) % 100000}"
    buf = ctypes.create_unicode_buffer(256)
    out = ctypes.cast(buf, ctypes.c_wchar_p)

    def send(command):
        return winmm.mciSendStringW(command, out, 255, None)

    if send(f'open "{path}" alias {alias}') != 0:
        raise ActionError(f"Windows could not open this audio format ({Path(path).suffix or 'unknown'})", "failed")
    if send(f"play {alias}") != 0:
        send(f"close {alias}")
        raise ActionError("Windows could not play this audio file", "failed")

    def finish():
        for _ in range(600):
            time.sleep(0.5)
            if send(f"status {alias} mode") == 0 and buf.value.strip().lower() == "stopped":
                break
        send(f"close {alias}")

    threading.Thread(target=finish, name="phonedeck-sound", daemon=True).start()


async def _play_windows(path):
    ext = Path(path).suffix.lower()
    try:
        if ext == ".wav":
            await asyncio.to_thread(_play_windows_wav, path)
        else:
            await asyncio.to_thread(_play_windows_mci, path)
    except ActionError:
        raise
    except Exception as e:
        raise ActionError(f"Failed to play sound: {e}", "failed")


async def play_sound(sound_id_or_path: str):
    """Play a previously discovered sound clip through the system's default audio sink."""
    sound = get_sound(sound_id_or_path)
    if sound is None:
        raise ActionError(f"Sound clip '{sound_id_or_path}' is not in the soundboard", "not_found")
    target_path = sound["path"]

    if not os.path.exists(target_path):
        raise ActionError(f"Sound clip '{sound_id_or_path}' not found", "not_found")

    if compat.is_windows():
        await _play_windows(target_path)
        return

    player = None
    if compat.is_macos():
        if shutil.which("afplay"):
            player = ["afplay", target_path]
        if not player:
            raise ActionError("afplay was not found on macOS", "failed")
    elif shutil.which("paplay"):
        player = ["paplay", target_path]
    elif shutil.which("pw-cat"):
        player = ["pw-cat", "-p", target_path]
    elif shutil.which("aplay"):
        player = ["aplay", "-q", target_path]

    if not player:
        raise ActionError("No audio player (paplay/pw-cat/aplay) found on laptop", "failed")

    try:
        proc = await asyncio.create_subprocess_exec(
            *player,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL
        )
        # Detach playback so long audio files don't block the connection
        asyncio.create_task(proc.wait())
    except Exception as e:
        raise ActionError(f"Failed to play sound: {e}", "failed")
