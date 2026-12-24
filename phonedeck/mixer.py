"""Per-application volume mixer (PipeWire).

The list of playing apps comes from `pw-dump` (one JSON document), and changes go
through `wpctl` one stream at a time.  A stream id is always checked against the live
list first, so a phone can never address an arbitrary PipeWire node.

Nothing is created, moved or unlinked here, so routing -- including Soundux virtual
devices -- is never touched.  Only the volume and mute flag of an existing playback
stream are changed.
"""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import time

from . import compat
from .errors import ActionError
from .system import parse_volume, run

MAX_STREAMS = 40
DUMP_TIMEOUT = 4.0
STREAM_ID_RE = re.compile(r"[0-9]{1,9}\Z")
_LEVEL_MAX = 100
# A change followed directly by a refresh should not run pw-dump twice (and a burst of
# phone polls should not spawn a process each time).  Short enough to feel live.
CACHE_TTL = 0.8

_cache = None
_cache_at = 0.0


def reset_cache():
    """Forget the cached stream list (used after a change and by tests)."""
    global _cache, _cache_at
    _cache = None
    _cache_at = 0.0


def _clean(value, limit=80):
    if not isinstance(value, str):
        return ""
    return " ".join(value.replace("\x00", " ").split())[:limit]


def app_key(stream):
    """Stable identity for a stream across restarts: the binary name, else the app name."""
    if not isinstance(stream, dict):
        return ""
    return _clean(stream.get("app") or stream.get("name") or "").lower()


def _level_of(info):
    """Read (level_percent, muted) from a node's Props parameter."""
    params = info.get("params") if isinstance(info.get("params"), dict) else {}
    entries = params.get("Props")
    if not isinstance(entries, list) or not entries or not isinstance(entries[0], dict):
        return None, False
    first = entries[0]
    channels = first.get("channelVolumes")
    if isinstance(first.get("volume"), (int, float)) and not isinstance(first.get("volume"), bool):
        level = float(first["volume"])
    elif isinstance(channels, list) and channels and all(
            isinstance(c, (int, float)) and not isinstance(c, bool) for c in channels):
        level = sum(channels) / len(channels)
    else:
        return None, bool(first.get("mute"))
    return max(0, min(_LEVEL_MAX, round(level * 100))), bool(first.get("mute"))


def parse_pw_dump(text):
    """Return output audio streams from a `pw-dump` document, or None if it is not JSON."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, list):
        return None
    streams = []
    for node in data:
        if not isinstance(node, dict) or node.get("type") != "PipeWire:Interface:Node":
            continue
        info = node.get("info") if isinstance(node.get("info"), dict) else {}
        props = info.get("props") if isinstance(info.get("props"), dict) else {}
        if props.get("media.class") != "Stream/Output/Audio":
            continue
        node_id = node.get("id")
        if isinstance(node_id, bool) or not isinstance(node_id, int) or node_id <= 0:
            continue
        level, muted = _level_of(info)
        streams.append({
            "id": str(node_id),
            "name": _clean(props.get("application.name") or props.get("node.description")
                           or props.get("node.name") or "Audio stream"),
            "app": _clean(props.get("application.process.binary") or ""),
            "media": _clean(props.get("media.name") or ""),
            "volume": level,
            "muted": muted,
        })
    streams.sort(key=lambda s: (s["name"].lower(), int(s["id"])))
    return streams[:MAX_STREAMS]


def tool_status():
    """Which external tools this feature needs are present."""
    if not compat.is_linux():
        return {"pw-dump": False, "wpctl": False}
    return {
        "pw-dump": bool(shutil.which("pw-dump")),
        "wpctl": bool(shutil.which("wpctl")),
    }


def available():
    """True when both PipeWire tools this feature needs are installed."""
    if not compat.is_linux():
        return False
    return all(tool_status().values())


def availability_reason():
    """A precise, user-facing reason when the mixer cannot work, else None."""
    if not compat.is_linux():
        return ("The per-app volume mixer requires PipeWire and is only available on Linux "
                f"(this host is {compat.platform_name()})")
    status = tool_status()
    problems = []
    if not status["pw-dump"]:
        problems.append("pw-dump is not installed (package: pipewire)")
    if not status["wpctl"]:
        problems.append("wpctl is not installed (package: wireplumber)")
    return "; ".join(problems) or None


async def _fill_missing_levels(streams):
    """Older builds omit node params from pw-dump; ask wpctl for those levels."""
    missing = [s for s in streams if s["volume"] is None]
    if not missing or not shutil.which("wpctl"):
        return

    async def one(stream):
        try:
            rc, out, _ = await run(["wpctl", "get-volume", stream["id"]], timeout=2.0)
        except ActionError:
            return
        parsed = parse_volume(out) if rc == 0 else None
        if parsed:
            stream["volume"], stream["muted"] = parsed["level"], parsed["muted"]

    await asyncio.gather(*(one(stream) for stream in missing))


async def list_streams(force=False):
    """Return the apps currently playing audio, sorted by name."""
    global _cache, _cache_at
    if not compat.is_linux():
        return []
    now = time.monotonic()
    if not force and _cache is not None and now - _cache_at < CACHE_TTL:
        return [dict(stream) for stream in _cache]
    if not shutil.which("pw-dump"):
        return []
    try:
        rc, out, _ = await run(["pw-dump"], timeout=DUMP_TIMEOUT)
    except ActionError:
        return []
    if rc != 0:
        return []
    streams = parse_pw_dump(out)
    if streams is None:
        return []
    await _fill_missing_levels(streams)
    _cache, _cache_at = streams, time.monotonic()
    return [dict(stream) for stream in streams]


def _stream_id(value):
    if not isinstance(value, str) or not STREAM_ID_RE.match(value):
        raise ActionError("Unknown audio stream", "bad_request")
    return value


async def _known(stream_id):
    """Accept only ids that are playing right now."""
    if not compat.is_linux():
        raise ActionError(availability_reason(), "unavailable")
    sid = _stream_id(stream_id)
    if not any(stream["id"] == sid for stream in await list_streams()):
        raise ActionError("That app is no longer playing audio", "not_found")
    return sid


async def _wpctl(args):
    if not compat.is_linux():
        raise ActionError(availability_reason(), "unavailable")
    rc, _, err = await run(["wpctl", *args])
    if rc != 0:
        raise ActionError((err.strip() or "wpctl could not change this app's volume")[:120])


async def set_stream_volume(stream_id, level):
    if isinstance(level, bool) or not isinstance(level, (int, float)) \
            or not float(level).is_integer() or not 0 <= level <= _LEVEL_MAX:
        raise ActionError("Volume must be a whole number from 0 to 100", "bad_request")
    sid = await _known(stream_id)
    await _wpctl(["set-volume", sid, f"{int(level) / 100:.2f}"])
    reset_cache()
    return int(level)


async def set_stream_mute(stream_id, muted):
    if not isinstance(muted, bool):
        raise ActionError("Mute must be true or false", "bad_request")
    sid = await _known(stream_id)
    await _wpctl(["set-mute", sid, "1" if muted else "0"])
    reset_cache()
    return muted


async def set_all_muted(muted):
    """Mute or unmute every app that is playing right now."""
    if not isinstance(muted, bool):
        raise ActionError("Mute must be true or false", "bad_request")
    if not compat.is_linux():
        raise ActionError(availability_reason(), "unavailable")
    streams = await list_streams(force=True)
    for stream in streams:
        await _wpctl(["set-mute", stream["id"], "1" if muted else "0"])
    if streams:
        reset_cache()
    return len(streams)


async def solo_stream(stream_id):
    """Unmute one app and mute every other one."""
    sid = await _known(stream_id)
    for stream in await list_streams():
        await _wpctl(["set-mute", stream["id"], "0" if stream["id"] == sid else "1"])
    reset_cache()
    return sid


async def apply_preset(preset):
    """Apply a saved {app_key: {volume, muted}} scene to the apps playing now."""
    if not compat.is_linux():
        raise ActionError(availability_reason(), "unavailable")
    wanted = preset.get("volumes") if isinstance(preset, dict) else None
    if not isinstance(wanted, dict) or not wanted:
        return 0
    applied = 0
    for stream in await list_streams(force=True):
        target = wanted.get(app_key(stream))
        if not isinstance(target, dict):
            continue
        level = target.get("volume")
        if isinstance(level, int) and not isinstance(level, bool) and 0 <= level <= _LEVEL_MAX:
            await _wpctl(["set-volume", stream["id"], f"{level / 100:.2f}"])
        await _wpctl(["set-mute", stream["id"], "1" if target.get("muted") else "0"])
        applied += 1
    if applied:
        reset_cache()
    return applied
