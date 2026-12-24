"""Config storage and validation.

Everything lives in the per-user config directory as JSON
(Linux ~/.config/phonedeck, Windows %APPDATA%/PhoneDeck, macOS ~/Library/Application Support/PhoneDeck).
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
import tempfile
import threading
import time
from pathlib import Path

from . import compat, icons, migrations, mixpresets
from .registry import MEDIA_VALUES, REGISTRY, VOLUME_VALUES  # noqa: F401  (re-exported for older imports)

log = logging.getLogger("phonedeck.config")

CONFIG_DIR = compat.config_dir()
CONFIG_FILE = CONFIG_DIR / "config.json"
DEVICES_FILE = CONFIG_DIR / "devices.json"
BACKUPS_KEPT = 5

ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
ICON_REF_MAX = 512


def _clean_icon_ref(value):
    """Validate an optional icon theme name or absolute image path."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Icon reference must be a string")
    value = value.strip()
    if not value:
        return None
    if len(value) > ICON_REF_MAX:
        raise ValueError(f"Icon reference can be up to {ICON_REF_MAX} characters")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError("Icon reference cannot contain control characters")
    return value


def _clean_page_match(value):
    """Validate optional per-page active-window triggers."""
    if value is None:
        return []
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list):
        raise ValueError("Page triggers must be a list of app names")
    if len(value) > 8:
        raise ValueError("A page can have up to 8 app triggers")
    cleaned = []
    for item in value:
        if not isinstance(item, str):
            raise ValueError("Page triggers must be strings")
        item = item.strip()
        if not item:
            continue
        if len(item) > 64:
            raise ValueError("Each page trigger can be up to 64 characters")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in item):
            raise ValueError("Page triggers cannot contain control characters")
        if item.casefold() not in {x.casefold() for x in cleaned}:
            cleaned.append(item)
    return cleaned


def _btn(bid, label, icon, color, atype, value):
    return {"id": bid, "page": "main", "label": label, "icon": icon, "color": color,
            "action": {"type": atype, "value": value}}


_MAC_LOCK_SCRIPT = 'tell application "System Events" to keystroke "q" using {command down, control down}'
_MAC_HELLO_SCRIPT = 'display notification "Hello from your phone" with title "PhoneDeck"'
_WIN_HELLO_SCRIPT = ("Add-Type -AssemblyName System.Windows.Forms; "
                     "[System.Windows.Forms.MessageBox]::Show('Hello from your phone','PhoneDeck') | Out-Null")


def _default_apps():
    if compat.is_windows():
        # ShellExecute (system.launch) resolves App Paths and registered URI
        # handlers for these single-target entries, so no PATH setup is needed.
        return [
            {"id": "firefox", "name": "Firefox", "icon": "🦊", "icon_ref": "firefox", "argv": ["firefox"]},
            {"id": "vscode", "name": "VS Code", "icon": "💻", "icon_ref": "vscode", "argv": ["code"]},
            {"id": "terminal", "name": "Terminal", "icon": "⌨️", "icon_ref": "utilities-terminal",
             "argv": ["powershell.exe"]},
            {"id": "files", "name": "Files", "icon": "📁", "icon_ref": "system-file-manager",
             "argv": ["explorer.exe"]},
            {"id": "steam", "name": "Steam", "icon": "🎮", "icon_ref": "steam", "argv": ["steam://open/main"]},
            {"id": "discord", "name": "Discord", "icon": "💬", "icon_ref": "discord", "argv": ["discord://"]},
            {"id": "spotify", "name": "Spotify", "icon": "🎧", "icon_ref": "spotify", "argv": ["spotify:"]},
        ]
    if compat.is_macos():
        return [
            {"id": "firefox", "name": "Firefox", "icon": "🦊", "icon_ref": "firefox",
             "argv": ["open", "-a", "Firefox"]},
            {"id": "vscode", "name": "VS Code", "icon": "💻", "icon_ref": "vscode",
             "argv": ["open", "-a", "Visual Studio Code"]},
            {"id": "terminal", "name": "Terminal", "icon": "⌨️", "icon_ref": "utilities-terminal",
             "argv": ["open", "-a", "Terminal"]},
            {"id": "files", "name": "Files", "icon": "📁", "icon_ref": "system-file-manager",
             "argv": ["open", str(Path.home())]},
            {"id": "steam", "name": "Steam", "icon": "🎮", "icon_ref": "steam",
             "argv": ["open", "-a", "Steam"]},
            {"id": "discord", "name": "Discord", "icon": "💬", "icon_ref": "discord",
             "argv": ["open", "-a", "Discord"]},
            {"id": "spotify", "name": "Spotify", "icon": "🎧", "icon_ref": "spotify",
             "argv": ["open", "-a", "Spotify"]},
        ]
    return [
        {"id": "firefox", "name": "Firefox", "icon": "🦊", "icon_ref": "firefox", "argv": ["firefox"]},
        {"id": "vscode", "name": "VS Code", "icon": "💻", "icon_ref": "vscode", "argv": ["code"]},
        {"id": "terminal", "name": "Terminal", "icon": "⌨️", "icon_ref": "utilities-terminal",
         "argv": ["konsole"]},
        {"id": "files", "name": "Files", "icon": "📁", "icon_ref": "system-file-manager",
         "argv": ["dolphin"]},
        {"id": "steam", "name": "Steam", "icon": "🎮", "icon_ref": "steam", "argv": ["steam"]},
        {"id": "discord", "name": "Discord", "icon": "💬", "icon_ref": "discord", "argv": ["discord"]},
        {"id": "spotify", "name": "Spotify", "icon": "🎧", "icon_ref": "spotify", "argv": ["spotify"]},
    ]


def _default_commands():
    if compat.is_windows():
        return [
            {"id": "lock", "name": "Lock screen", "argv": ["rundll32.exe", "user32.dll,LockWorkStation"]},
            {"id": "hello", "name": "Test notification",
             "argv": ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _WIN_HELLO_SCRIPT]},
        ]
    if compat.is_macos():
        return [
            {"id": "lock", "name": "Lock screen", "argv": ["osascript", "-e", _MAC_LOCK_SCRIPT]},
            {"id": "hello", "name": "Test notification", "argv": ["osascript", "-e", _MAC_HELLO_SCRIPT]},
        ]
    return [
        {"id": "lock", "name": "Lock screen", "argv": ["loginctl", "lock-session"]},
        {"id": "hello", "name": "Test notification",
         "argv": ["notify-send", "PhoneDeck", "Hello from your phone"]},
    ]


DEFAULT_CONFIG = {
    "version": migrations.CURRENT_VERSION,
    "layout_rev": 1,
    "server": {"host": "0.0.0.0", "port": 8765},
    "media": {"preferred_player": "spotify"},
    # Allowlists: the phone can only trigger things listed here, by id.
    # Edit these on the PC. The phone can never add to them.
    "apps": _default_apps(),
    "commands": _default_commands(),
    "pages": [{"id": "main", "name": "Main"}],
    "mix_presets": [],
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
    """Durable, collision-free write: fsync the temp file, rename, then fsync the directory."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        compat.restrict_file(fd)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
        if not compat.is_windows():
            dir_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def _backup(path):
    path = Path(path)
    if not path.exists():
        return
    stamp = time.strftime("%Y%m%d-%H%M%S-%f")
    dest = path.with_name(f"{path.name}.bak-{stamp}")
    dest.write_bytes(path.read_bytes())
    compat.restrict_path(dest)
    for old in sorted(path.parent.glob(path.name + ".bak-*"))[:-BACKUPS_KEPT]:
        old.unlink(missing_ok=True)


def _check_entries(cfg, key):
    seen = set()
    for item in cfg[key]:
        entry_id = item.get("id") if isinstance(item, dict) else None
        if not isinstance(entry_id, str) or not ID_RE.match(entry_id):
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
        backup = path.with_name(f"{path.name}.v{version}-backup-{time.strftime('%Y%m%d-%H%M%S-%f')}")
        backup.write_bytes(path.read_bytes())
        compat.restrict_path(backup)
        atomic_write_json(path, cfg)
        log.info("Upgraded %s from version %s to %s (backup: %s): %s",
                 path, version, migrations.CURRENT_VERSION, backup.name, "; ".join(notes))
    return cfg


def validate_config(cfg):
    """Validate and normalise an in-memory config without touching disk. Raises ConfigError.

    Shared by startup and by /api/restore so an imported backup can never put an invalid
    config into the running server.
    """
    if not isinstance(cfg, dict):
        raise ConfigError("Config must be a JSON object")
    version = cfg.get("version", 1)
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise ConfigError('"version" must be a positive whole number')
    if version > migrations.CURRENT_VERSION:
        raise ConfigError(f"Config was written by a newer PhoneDeck (version {version})")
    for k, v in DEFAULT_CONFIG.items():
        cfg.setdefault(k, copy.deepcopy(v))
    for section in ("server", "media"):
        if not isinstance(cfg.get(section), dict):
            raise ConfigError(f'"{section}" must be a JSON object')
    for k, v in DEFAULT_CONFIG["server"].items():
        cfg["server"].setdefault(k, v)
    cfg["media"].setdefault("preferred_player", "")
    _check_entries(cfg, "apps")
    _check_entries(cfg, "commands")
    cfg["mix_presets"] = mixpresets.sanitize(cfg.get("mix_presets"))
    try:
        validate_layout({"pages": cfg["pages"], "buttons": cfg["buttons"]}, cfg)
    except (ValueError, KeyError, TypeError) as e:
        raise ConfigError(str(e))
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
    try:
        return validate_config(cfg)
    except ConfigError as e:
        raise ConfigError(f"{path}: {e}")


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
        if not isinstance(pid, str) or not ID_RE.match(pid) or pid in page_ids:
            raise ValueError("Invalid or duplicate page id")
        if not isinstance(name, str) or not (1 <= len(name.strip()) <= 24):
            raise ValueError("Page names must be 1 to 24 characters")
        match = _clean_page_match(p.get("match"))
        page_ids.add(pid)
        clean_page = {"id": pid, "name": name.strip()}
        if match:
            clean_page["match"] = match
        pages.append(clean_page)

    # Page keys may target a page created in this same layout. Validate actions against
    # the incoming page list, not the previous config still held by the caller.
    action_cfg = {**cfg, "pages": pages}
    buttons, button_ids = [], set()
    for b in buttons_in:
        b = b if isinstance(b, dict) else {}
        bid = b.get("id", "")
        if not isinstance(bid, str) or not ID_RE.match(bid) or bid in button_ids:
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
        icon_ref = _clean_icon_ref(b.get("icon_ref"))
        button_ids.add(bid)
        clean_button = {
            "id": bid, "page": b["page"], "label": label.strip(), "icon": icon, "color": color,
            "action": check_action(b.get("action"), action_cfg), "confirm": bool(b.get("confirm", False)),
        }
        if icon_ref:
            clean_button["icon_ref"] = icon_ref
        buttons.append(clean_button)
    return {"pages": pages, "buttons": buttons}


_VIEW_LOCK = threading.Lock()


def public_view(cfg):
    """What the phone is allowed to see. Command lines (argv) are never sent."""
    # Icon resolution is CPU-heavy on the first call. Serialize it so a startup
    # warm-up and the first phone cannot scan the same themes twice.
    with _VIEW_LOCK:
        return _public_view(cfg)


def _public_view(cfg):
    apps = []
    for a in cfg["apps"]:
        view = {"id": a["id"], "name": a["name"], "icon": a.get("icon", "🚀")}
        if a.get("icon_ref"):
            view["icon_ref"] = a["icon_ref"]
        url = icons.icon_url_for_app(a)
        if url:
            view["icon_url"] = url
        apps.append(view)

    apps_by_id = {a["id"]: a for a in cfg["apps"]}
    buttons = []
    for b in cfg["buttons"]:
        view = dict(b)
        url = icons.button_icon_url(view, apps_by_id)
        if url:
            view["icon_url"] = url
        buttons.append(view)

    return {
        "rev": cfg["layout_rev"],
        "pages": cfg["pages"],
        "buttons": buttons,
        "apps": apps,
        "commands": [{"id": c["id"], "name": c["name"]} for c in cfg["commands"]],
    }


def _parse_argv(argv):
    if isinstance(argv, str):
        try:
            argv = compat.split_command_line(argv)
        except ValueError as e:
            raise ValueError(f"Invalid command string: {e}")
    if not isinstance(argv, list) or not argv:
        raise ValueError("argv must be a non-empty list of strings")
    clean = []
    for a in argv:
        if not isinstance(a, str):
            raise ValueError("All argv arguments must be strings")
        clean.append(a)
    if not clean[0].strip():
        raise ValueError("Executable (first argument) cannot be empty")
    return clean


def validate_app(entry, existing_apps=None, current_id=None):
    if not isinstance(entry, dict):
        raise ValueError("Application entry must be a dictionary")
    raw_id = entry.get("id")
    if not raw_id or not isinstance(raw_id, str) or not ID_RE.match(raw_id):
        raise ValueError('App ID must be 1 to 40 characters using letters, digits, - or _')

    app_id = raw_id
    if existing_apps is not None:
        for a in existing_apps:
            if isinstance(a, dict) and a.get("id") == app_id and app_id != current_id:
                raise ValueError(f'Application with ID "{app_id}" already exists')

    name = entry.get("name")
    if name is None or (isinstance(name, str) and not name.strip()):
        name = app_id
    elif not isinstance(name, str) or len(name.strip()) > 40:
        raise ValueError("App name must be 1 to 40 characters")
    name = " ".join("".join(ch for ch in str(name) if ch.isprintable()).split())
    if not name:
        name = app_id

    icon = entry.get("icon")
    if icon is None or (isinstance(icon, str) and not icon.strip()):
        icon = "🚀"
    elif not isinstance(icon, str) or not (1 <= len(icon.strip()) <= 16):
        raise ValueError("App icon must be 1 to 16 characters")
    else:
        icon = icon.strip()

    icon_ref = _clean_icon_ref(entry.get("icon_ref"))
    argv = _parse_argv(entry.get("argv"))

    clean = {
        "id": app_id,
        "name": name,
        "icon": icon,
        "argv": argv,
    }
    if icon_ref:
        clean["icon_ref"] = icon_ref
    return clean


def validate_command(entry, existing_commands=None, current_id=None):
    if not isinstance(entry, dict):
        raise ValueError("Command entry must be a dictionary")
    raw_id = entry.get("id")
    if not raw_id or not isinstance(raw_id, str) or not ID_RE.match(raw_id):
        raise ValueError('Command ID must be 1 to 40 characters using letters, digits, - or _')

    cmd_id = raw_id
    if existing_commands is not None:
        for c in existing_commands:
            if isinstance(c, dict) and c.get("id") == cmd_id and cmd_id != current_id:
                raise ValueError(f'Command with ID "{cmd_id}" already exists')

    name = entry.get("name")
    if name is None or (isinstance(name, str) and not name.strip()):
        name = cmd_id
    elif not isinstance(name, str) or len(name.strip()) > 40:
        raise ValueError("Command name must be 1 to 40 characters")
    name = " ".join("".join(ch for ch in str(name) if ch.isprintable()).split())
    if not name:
        name = cmd_id

    argv = _parse_argv(entry.get("argv"))

    return {
        "id": cmd_id,
        "name": name,
        "argv": argv,
    }


def add_app(cfg, app_entry):
    existing = cfg.get("apps", [])
    clean = validate_app(app_entry, existing_apps=existing)
    new_apps = list(existing) + [clean]
    new_cfg = {**cfg, "apps": new_apps, "layout_rev": cfg.get("layout_rev", 1) + 1}
    return new_cfg, clean


def _action_targets(action, kind, target_id):
    """Does this action, a macro step or a toggle state point at the given app/command id?"""
    if not isinstance(action, dict):
        return False
    if action.get("type") == kind and action.get("value") == target_id:
        return True
    if action.get("type") == "macro":
        return any(_action_targets(step.get("action") if isinstance(step, dict) else None, kind, target_id)
                   for step in action.get("steps", []))
    if action.get("type") == "toggle":
        return any(_action_targets(state.get("action") if isinstance(state, dict) else None, kind, target_id)
                   for state in action.get("states", []))
    return False


def _rename_action_ref(action, kind, old_id, new_id):
    if not isinstance(action, dict):
        return
    if action.get("type") == kind and action.get("value") == old_id:
        action["value"] = new_id
    if action.get("type") == "macro":
        for step in action.get("steps", []):
            if isinstance(step, dict):
                _rename_action_ref(step.get("action"), kind, old_id, new_id)
    if action.get("type") == "toggle":
        for state in action.get("states", []):
            if isinstance(state, dict):
                _rename_action_ref(state.get("action"), kind, old_id, new_id)


def _drop_action_ref(action, kind, target_id):
    """Remove the deleted entry from macros and toggles. Return False when the whole button must go."""
    if not isinstance(action, dict):
        return True
    if action.get("type") == "macro":
        kept = [step for step in action.get("steps", [])
                if isinstance(step, dict)
                and not _action_targets(step.get("action"), kind, target_id)]
        action["steps"] = kept
        return bool(kept)
    if action.get("type") == "toggle":
        states = action.get("states")
        if not isinstance(states, list) or len(states) != 2:
            return False
        # A toggle with only one working state would be misleading, so drop the whole key.
        for state in states:
            if not isinstance(state, dict) or not _drop_action_ref(state.get("action"), kind, target_id):
                return False
        return True
    return not (action.get("type") == kind and action.get("value") == target_id)


def update_app(cfg, old_id, app_entry):
    apps = list(cfg.get("apps", []))
    idx = next((i for i, a in enumerate(apps) if a.get("id") == old_id), None)
    if idx is None:
        raise KeyError(f"No application has id '{old_id}'")
    clean = validate_app(app_entry, existing_apps=apps, current_id=old_id)
    new_id = clean["id"]
    apps[idx] = clean

    buttons = copy.deepcopy(cfg.get("buttons", []))
    if new_id != old_id:
        for b in buttons:
            _rename_action_ref(b.get("action"), "app", old_id, new_id)

    new_cfg = {**cfg, "apps": apps, "buttons": buttons, "layout_rev": cfg.get("layout_rev", 1) + 1}
    return new_cfg, clean


def delete_app(cfg, app_id):
    apps = list(cfg.get("apps", []))
    idx = next((i for i, a in enumerate(apps) if a.get("id") == app_id), None)
    if idx is None:
        raise KeyError(f"No application has id '{app_id}'")
    deleted = apps.pop(idx)

    buttons = copy.deepcopy(cfg.get("buttons", []))
    buttons = [b for b in buttons if _drop_action_ref(b.get("action"), "app", app_id)]

    new_cfg = {**cfg, "apps": apps, "buttons": buttons, "layout_rev": cfg.get("layout_rev", 1) + 1}
    return new_cfg, deleted


def add_command(cfg, cmd_entry):
    existing = cfg.get("commands", [])
    clean = validate_command(cmd_entry, existing_commands=existing)
    new_cmds = list(existing) + [clean]
    new_cfg = {**cfg, "commands": new_cmds, "layout_rev": cfg.get("layout_rev", 1) + 1}
    return new_cfg, clean


def update_command(cfg, old_id, cmd_entry):
    commands = list(cfg.get("commands", []))
    idx = next((i for i, c in enumerate(commands) if c.get("id") == old_id), None)
    if idx is None:
        raise KeyError(f"No command has id '{old_id}'")
    clean = validate_command(cmd_entry, existing_commands=commands, current_id=old_id)
    new_id = clean["id"]
    commands[idx] = clean

    buttons = copy.deepcopy(cfg.get("buttons", []))
    if new_id != old_id:
        for b in buttons:
            _rename_action_ref(b.get("action"), "command", old_id, new_id)

    new_cfg = {**cfg, "commands": commands, "buttons": buttons, "layout_rev": cfg.get("layout_rev", 1) + 1}
    return new_cfg, clean


def delete_command(cfg, cmd_id):
    commands = list(cfg.get("commands", []))
    idx = next((i for i, c in enumerate(commands) if c.get("id") == cmd_id), None)
    if idx is None:
        raise KeyError(f"No command has id '{cmd_id}'")
    deleted = commands.pop(idx)

    buttons = copy.deepcopy(cfg.get("buttons", []))
    buttons = [b for b in buttons if _drop_action_ref(b.get("action"), "command", cmd_id)]

    new_cfg = {**cfg, "commands": commands, "buttons": buttons, "layout_rev": cfg.get("layout_rev", 1) + 1}
    return new_cfg, deleted
