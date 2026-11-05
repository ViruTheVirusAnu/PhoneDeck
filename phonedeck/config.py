"""Config storage and validation.

Everything lives in ~/.config/phonedeck/ as JSON.
  config.json   your pages, buttons, app allowlist and command allowlist
  devices.json  hashed tokens of paired phones

Safety rules this module follows:
  * A missing config.json is created from defaults. An existing one is NEVER overwritten
    by the server on startup, and a broken one raises an error instead of being replaced.
  * Every save first copies the current file to config.json.bak-<timestamp> (last 5 kept).
  * Writes are atomic (temp file + rename) and the files are chmod 600.
"""
import copy
import json
import logging
import os
import re
import time
from pathlib import Path

from . import migrations
from .registry import MEDIA_VALUES, REGISTRY, VOLUME_VALUES  # noqa: F401  (re-exported for older imports)

log = logging.getLogger("phonedeck.config")

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "phonedeck"
CONFIG_FILE = CONFIG_DIR / "config.json"
DEVICES_FILE = CONFIG_DIR / "devices.json"
BACKUPS_KEPT = 5

ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _btn(bid, label, icon, color, atype, value):
    return {"id": bid, "page": "main", "label": label, "icon": icon, "color": color,
            "action": {"type": atype, "value": value}}


DEFAULT_CONFIG = {
    "version": migrations.CURRENT_VERSION,
    "layout_rev": 1,
    "server": {"host": "0.0.0.0", "port": 8765},
    "media": {"preferred_player": "spotify"},
    # Allowlists: the phone can only trigger things listed here, by id.
    # Edit these on the PC. The phone can never add to them.
    "apps": [
        {"id": "firefox", "name": "Firefox", "icon": "🦊", "argv": ["firefox"]},
        {"id": "vscode", "name": "VS Code", "icon": "💻", "argv": ["code"]},
        {"id": "terminal", "name": "Terminal", "icon": "⌨️", "argv": ["konsole"]},
        {"id": "files", "name": "Files", "icon": "📁", "argv": ["dolphin"]},
        {"id": "steam", "name": "Steam", "icon": "🎮", "argv": ["steam"]},
        {"id": "discord", "name": "Discord", "icon": "💬", "argv": ["discord"]},
        {"id": "spotify", "name": "Spotify", "icon": "🎧", "argv": ["spotify"]},
    ],
    "commands": [
        {"id": "lock", "name": "Lock screen", "argv": ["loginctl", "lock-session"]},
        {"id": "hello", "name": "Test notification",
         "argv": ["notify-send", "PhoneDeck", "Hello from your phone"]},
    ],
    "pages": [{"id": "main", "name": "Main"}],
    "buttons": [
        _btn("b_playpause", "Play / Pause", "⏯️", "#4de2ff", "media", "play-pause"),
        _btn("b_prev", "Previous", "⏮️", "#8a6bff", "media", "previous"),
        _btn("b_next", "Next", "⏭️", "#8a6bff", "media", "next"),
        _btn("b_voldown", "Volume down", "🔉", "#35e0b0", "volume", "down"),
        _btn("b_volup", "Volume up", "🔊", "#35e0b0", "volume", "up"),
        _btn("b_mute", "Mute", "🔇", "#ff6161", "volume", "mute"),
        _btn("b_firefox", "Firefox", "🦊", "#ffb347", "app", "firefox"),
        _btn("b_vscode", "VS Code", "💻", "#4de2ff", "app", "vscode"),
        _btn("b_terminal", "Terminal", "⌨️", "#9bff6b", "app", "terminal"),
        _btn("b_steam", "Steam", "🎮", "#8a6bff", "app", "steam"),
        _btn("b_discord", "Discord", "💬", "#ff5c9d", "app", "discord"),
        _btn("b_lock", "Lock", "🔒", "#e8ecff", "command", "lock"),
    ],
}


class ConfigError(Exception):
    pass


def atomic_write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def _backup(path):
    path = Path(path)
    if not path.exists():
        return
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = path.with_name(f"{path.name}.bak-{stamp}")
    dest.write_bytes(path.read_bytes())
    dest.chmod(0o600)
    for old in sorted(path.parent.glob(path.name + ".bak-*"))[:-BACKUPS_KEPT]:
        old.unlink(missing_ok=True)


def _check_entries(cfg, key):
    seen = set()
    for item in cfg[key]:
        if not isinstance(item, dict) or not ID_RE.match(str(item.get("id", ""))):
            raise ConfigError(f'"{key}": every entry needs an id using letters, digits, - or _')
        if item["id"] in seen:
            raise ConfigError(f'"{key}": duplicate id "{item["id"]}"')
        seen.add(item["id"])
        argv = item.get("argv")
        if not (isinstance(argv, list) and argv and all(isinstance(a, str) for a in argv)):
            raise ConfigError(f'"{key}" entry "{item["id"]}": argv must be a list of strings, e.g. ["firefox"]')
        item.setdefault("name", item["id"])


def _upgrade(path, cfg, write):
    """Bring an older config file up to date. The original is copied aside first and kept for good."""
    version = cfg.get("version", 1)
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise ConfigError(f'{path}: "version" must be a positive whole number')
    if version > migrations.CURRENT_VERSION:
        raise ConfigError(
            f"{path} was written by a newer PhoneDeck (config version {version}; this one understands up to "
            f"{migrations.CURRENT_VERSION}). Not starting, so nothing gets damaged.")
    if version == migrations.CURRENT_VERSION:
        return cfg
    cfg, notes = migrations.migrate(cfg)
    if write:
        backup = path.with_name(f"{path.name}.v{version}-backup-{time.strftime('%Y%m%d-%H%M%S')}")
        backup.write_bytes(path.read_bytes())
        backup.chmod(0o600)
        atomic_write_json(path, cfg)
        log.info("Upgraded %s from version %s to %s (backup: %s): %s",
                 path, version, migrations.CURRENT_VERSION, backup.name, "; ".join(notes))
    return cfg


def load_config(path=None, upgrade=True):
    """Load and validate the config. upgrade=False never writes anything (used by `phonedeck doctor`)."""
    path = Path(path) if path else CONFIG_FILE
    if not path.exists() and upgrade:
        atomic_write_json(path, DEFAULT_CONFIG)
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise ConfigError(f"{path} is not valid JSON ({e}). Fix it or move it aside; it was left untouched.")
    if not isinstance(cfg, dict):
        raise ConfigError(f"{path} must contain a JSON object")
    cfg = _upgrade(path, cfg, write=upgrade)
    for k, v in DEFAULT_CONFIG.items():
        cfg.setdefault(k, copy.deepcopy(v))
    for k, v in DEFAULT_CONFIG["server"].items():
        cfg["server"].setdefault(k, v)
    cfg["media"].setdefault("preferred_player", "")
    _check_entries(cfg, "apps")
    _check_entries(cfg, "commands")
    try:
        validate_layout({"pages": cfg["pages"], "buttons": cfg["buttons"]}, cfg)
    except ValueError as e:
        raise ConfigError(f"{path}: {e}")
    return cfg


def save_config(cfg, path=None):
    path = Path(path) if path else CONFIG_FILE
    _backup(path)
    atomic_write_json(path, cfg)


def check_action(action, cfg):
    """Return a clean copy of a deck-button action, or raise ValueError if it is not allowed."""
    return REGISTRY.validate(action, cfg, for_button=True)


def validate_layout(layout, cfg):
    """Check pages + buttons sent by the phone. Returns a cleaned copy (unknown fields dropped)."""
    if not isinstance(layout, dict):
        raise ValueError("Invalid layout")
    pages_in, buttons_in = layout.get("pages"), layout.get("buttons")
    if not isinstance(pages_in, list) or not isinstance(buttons_in, list):
        raise ValueError("Layout needs pages and buttons lists")
    if not (1 <= len(pages_in) <= 12) or len(buttons_in) > 150:
        raise ValueError("Too many or too few pages/buttons (max 12 pages, 150 buttons)")

    pages, page_ids = [], set()
    for p in pages_in:
        p = p if isinstance(p, dict) else {}
        pid, name = p.get("id", ""), p.get("name", "")
        if not ID_RE.match(str(pid)) or pid in page_ids:
            raise ValueError("Invalid or duplicate page id")
        if not isinstance(name, str) or not (1 <= len(name.strip()) <= 24):
            raise ValueError("Page names must be 1 to 24 characters")
        page_ids.add(pid)
        pages.append({"id": pid, "name": name.strip()})

    buttons, button_ids = [], set()
    for b in buttons_in:
        b = b if isinstance(b, dict) else {}
        bid = b.get("id", "")
        if not ID_RE.match(str(bid)) or bid in button_ids:
            raise ValueError("Invalid or duplicate button id")
        if b.get("page") not in page_ids:
            raise ValueError("Button points to a page that does not exist")
        label, icon, color = b.get("label", ""), b.get("icon", ""), b.get("color", "")
        if not isinstance(label, str) or len(label.strip()) > 24:
            raise ValueError("Button labels can be up to 24 characters")
        if not isinstance(icon, str) or not (1 <= len(icon) <= 16):
            raise ValueError("Each button needs an icon (an emoji works well)")
        if not HEX_RE.match(str(color)):
            raise ValueError("Button color must look like #4de2ff")
        button_ids.add(bid)
        buttons.append({
            "id": bid, "page": b["page"], "label": label.strip(), "icon": icon, "color": color,
            "action": check_action(b.get("action"), cfg), "confirm": bool(b.get("confirm", False)),
        })
    return {"pages": pages, "buttons": buttons}


def public_view(cfg):
    """What the phone is allowed to see. Command lines (argv) are never sent."""
    return {
        "rev": cfg["layout_rev"],
        "pages": cfg["pages"],
        "buttons": cfg["buttons"],
        "apps": [{"id": a["id"], "name": a["name"], "icon": a.get("icon", "🚀")} for a in cfg["apps"]],
        "commands": [{"id": c["id"], "name": c["name"]} for c in cfg["commands"]],
    }
