"""Linux soundboard: discover and trigger sound effects on desktop output.

Uses PipeWire (pw-cat), PulseAudio (paplay), or ALSA (aplay) to play audio clips without shell=True.
"""

import asyncio
import logging
import os
import shutil
from pathlib import Path

from .errors import ActionError


log = logging.getLogger("phonedeck.soundboard")

_SOUNDS_CACHE = None


def get_sound_dirs():
    dirs = []
    user_sounds = Path.home() / ".local" / "share" / "sounds"
    if user_sounds.exists():
        dirs.append(user_sounds)
    sys_sounds = Path("/usr/share/sounds")
    if sys_sounds.exists():
        dirs.append(sys_sounds)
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
            for ext in ("*.oga", "*.ogg", "*.wav", "*.mp3", "*.flac"):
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


async def play_sound(sound_id_or_path: str):
    """Play a previously discovered sound clip through the system's default audio sink."""
    sound = get_sound(sound_id_or_path)
    if sound is None:
        raise ActionError(f"Sound clip '{sound_id_or_path}' is not in the soundboard", "not_found")
    target_path = sound["path"]

    if not os.path.exists(target_path):
        raise ActionError(f"Sound clip '{sound_id_or_path}' not found", "not_found")

    player = None
    if shutil.which("paplay"):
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
