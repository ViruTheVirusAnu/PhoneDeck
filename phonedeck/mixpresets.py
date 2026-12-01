"""Saved per-app volume scenes ("mix presets").

A scene keeps the volume and mute flag of each app that was playing when it was saved,
keyed by binary/app name rather than by PipeWire stream id (ids change every session).
Applying a scene only touches apps that are playing at that moment.
"""
import re
import secrets

from .mixer import app_key

MAX_PRESETS = 12
MAX_NAME = 40
MAX_APPS = 60
ID_RE = re.compile(r"^mix_[a-z0-9]{8}$")


def _clean_name(value):
    if not isinstance(value, str):
        raise ValueError("Scene name must be text")
    name = " ".join(value.split())[:MAX_NAME]
    if not name:
        raise ValueError("Scene name cannot be empty")
    return name


def _clean_volumes(value):
    result = {}
    if not isinstance(value, dict):
        return result
    for key, entry in value.items():
        if not isinstance(key, str) or not key or len(key) > 80 or not isinstance(entry, dict):
            continue
        level = entry.get("volume")
        if isinstance(level, bool) or not isinstance(level, int) or not 0 <= level <= 100:
            level = None
        result[key.lower()] = {"volume": level, "muted": bool(entry.get("muted"))}
        if len(result) >= MAX_APPS:
            break
    return result


def sanitize(value):
    """Drop malformed scenes without raising, so a hand-edited config still starts."""
    if not isinstance(value, list):
        return []
    cleaned, seen = [], set()
    for entry in value:
        if not isinstance(entry, dict):
            continue
        preset_id = entry.get("id")
        if not isinstance(preset_id, str) or not ID_RE.match(preset_id) or preset_id in seen:
            continue
        try:
            name = _clean_name(entry.get("name"))
        except ValueError:
            continue
        seen.add(preset_id)
        cleaned.append({"id": preset_id, "name": name, "volumes": _clean_volumes(entry.get("volumes"))})
        if len(cleaned) >= MAX_PRESETS:
            break
    return cleaned


def public(cfg):
    """What the phone sees: id, name and how many apps the scene covers."""
    return [{"id": p["id"], "name": p["name"], "apps": len(p["volumes"])}
            for p in cfg.get("mix_presets", [])]


def find(cfg, preset_id):
    return next((p for p in cfg.get("mix_presets", []) if p.get("id") == preset_id), None)


def save(cfg, name, streams):
    """Capture the current mix. Saving the same name again updates that scene."""
    name = _clean_name(name)
    volumes = {}
    for stream in streams:
        key = app_key(stream)
        if not key:
            continue
        level = stream.get("volume")
        volumes[key] = {"volume": level if isinstance(level, int) else None,
                        "muted": bool(stream.get("muted"))}
        if len(volumes) >= MAX_APPS:
            break
    if not volumes:
        raise ValueError("Nothing is playing, so there is no mix to save")
    presets = [dict(p) for p in cfg.get("mix_presets", [])]
    existing = next((p for p in presets if p["name"].lower() == name.lower()), None)
    if existing:
        existing["volumes"] = volumes
        preset = existing
    else:
        if len(presets) >= MAX_PRESETS:
            raise ValueError(f"You can keep up to {MAX_PRESETS} scenes; delete one first")
        preset = {"id": "mix_" + secrets.token_hex(4), "name": name, "volumes": volumes}
        presets.append(preset)
    new_cfg = {**cfg, "mix_presets": presets}
    return new_cfg, {"id": preset["id"], "name": preset["name"], "apps": len(volumes)}


def delete(cfg, preset_id):
    presets = cfg.get("mix_presets", [])
    kept = [p for p in presets if p.get("id") != preset_id]
    if len(kept) == len(presets):
        raise KeyError(preset_id)
    return {**cfg, "mix_presets": kept}, True
