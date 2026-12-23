"""The action registry: the single list of things a button or message may trigger.

Each action type says how to validate itself, which device capability it needs, whether it may be
put on a deck button, and (once bound) how to run. Nothing outside this list can ever run.
Later phases (soundboard, Discord, input, macros) add types here; they do not touch the server.
"""
import re
from dataclasses import dataclass
from typing import Awaitable, Callable, Optional

from .errors import ActionError

MEDIA_VALUES = {"play-pause", "next", "previous", "stop"}
VOLUME_VALUES = {"up", "down", "mute"}
# Display-only live widgets. The first five keys are the original v1/v2 names and stay valid;
# everything after them was added with the expanded widget catalog.
WIDGET_VALUES = {
    "clock", "date", "cpu", "volume", "now_playing",
    # System
    "cpu_gauge", "cpu_activity", "ram_monitor", "gpu_monitor", "temperature_monitor",
    "network_monitor", "disk_monitor", "system_overview",
    # Time and productivity
    "digital_clock", "analog_clock", "world_clock", "date_calendar", "pomodoro_timer",
    "stopwatch", "countdown_timer",
    # Audio and media
    "album_art", "audio_spectrum", "volume_gauge", "media_status", "audio_output",
    # Network and connectivity
    "network_speed", "wifi_status", "connection_quality", "network_traffic",
    # Custom
    "text_display", "image_display", "progress_bar", "counter", "status_indicator",
    "shortcut_info",
}
WIDGET_STYLES = {"ring", "linear", "minimal", "large", "line", "bars", "mirror", "digital", "analog", "compact"}
WIDGET_METRICS = {"auto", "cpu", "ram", "gpu", "temp", "disk", "network", "disk_io", "battery",
                  "down", "up", "total_down", "total_up"}
WIDGET_STATES = {"ok", "warn", "danger", "off"}
WIDGET_IMAGE_RE = re.compile(r"^/api/(?:icons|art)/[0-9a-f]{24}$")
WIDGET_TIMEZONE_RE = re.compile(r"^[A-Za-z0-9_+\-/]{1,64}$")
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
WIDGET_OPTION_KEYS = {"style", "metric", "state", "refresh", "warn", "critical", "duration", "counter",
                      "target", "progress", "accent", "compact", "text", "detail", "timezone", "image"}


@dataclass
class ActionType:
    name: str
    validate: Callable[[dict, dict], dict]       # (action, config) -> clean action, or raises ValueError
    cap: str = "deck"                            # device capability required to run it
    button_ok: bool = True                       # may it be saved on a deck button?
    macro_ok: bool = True                        # may it be used as a multi-action step?
    handler: Optional[Callable[[dict, dict], Awaitable[None]]] = None


class ActionRegistry:
    def __init__(self):
        self._types = {}

    def register(self, action_type):
        if action_type.name in self._types:
            raise ValueError(f"Action type already registered: {action_type.name}")
        self._types[action_type.name] = action_type

    def bind(self, name, handler):
        self._types[name].handler = handler

    def get(self, name):
        return self._types.get(name)

    def names(self):
        return sorted(self._types)

    def validate(self, action, cfg, for_button=False, for_macro=False):
        """Return a clean copy of the action or raise ValueError. Unknown types are never allowed."""
        if not isinstance(action, dict):
            raise ValueError("Invalid action")
        name = action.get("type")
        action_type = self._types.get(name) if isinstance(name, str) else None
        if action_type is None or (for_button and not action_type.button_ok) \
                or (for_macro and not action_type.macro_ok):
            raise ValueError(f"Action is not allowed: {action.get('type')}:{action.get('value')}")
        return action_type.validate(action, cfg)

    async def execute(self, action, cfg):
        try:
            clean = self.validate(action, cfg)
        except ValueError as e:
            raise ActionError(str(e), "bad_request")
        action_type = self._types[clean["type"]]
        if action_type.handler is None:
            raise ActionError("This action is not available on this laptop", "unavailable")
        await action_type.handler(clean, cfg)


def _not_allowed(action):
    return ValueError(f"Action is not allowed: {action.get('type')}:{action.get('value')}")


def _value_in(type_name, allowed):
    def validate(action, cfg):
        value = action.get("value")
        if not isinstance(value, str) or value not in allowed:
            raise _not_allowed(action)
        return {"type": type_name, "value": action["value"]}
    return validate


def _widget_int(raw, key, low, high):
    value = raw.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not float(value).is_integer():
        raise ValueError(f"Widget option {key} must be a whole number")
    value = int(value)
    if not low <= value <= high:
        raise ValueError(f"Widget option {key} must be between {low} and {high}")
    return value


def _widget_text(raw, key):
    value = raw.get(key)
    if not isinstance(value, str):
        raise ValueError(f"Widget option {key} must be text")
    value = value.strip()
    if len(value) > 80:
        raise ValueError(f"Widget option {key} can be up to 80 characters")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError(f"Widget option {key} cannot contain control characters")
    return value


def _widget_options(raw):
    """Keep only the small, typed option set the phone's widget renderers understand."""
    if not isinstance(raw, dict):
        raise ValueError("Widget options must be an object")
    unknown = sorted(set(raw) - WIDGET_OPTION_KEYS)
    if unknown:
        raise ValueError(f"Unknown widget option: {unknown[0]}")
    clean = {}
    for key in ("style", "metric", "state"):
        value = raw.get(key)
        if value is None or value == "":
            continue
        if not isinstance(value, str):
            raise ValueError(f"Widget option {key} must be text")
        allowed = {"style": WIDGET_STYLES, "metric": WIDGET_METRICS, "state": WIDGET_STATES}[key]
        if value not in allowed:
            raise ValueError(f"Unsupported widget {key}: {value}")
        clean[key] = value
    for key in ("refresh", "warn", "critical", "duration", "counter", "target", "progress"):
        if raw.get(key) is None:
            continue
        if key == "refresh":
            clean[key] = _widget_int(raw, key, 1, 60)
        elif key in ("warn", "critical"):
            clean[key] = _widget_int(raw, key, 0, 100)
        elif key == "duration":
            clean[key] = _widget_int(raw, key, 1, 86400)
        elif key == "counter":
            clean[key] = _widget_int(raw, key, -1_000_000_000, 1_000_000_000)
        elif key == "target":
            clean[key] = _widget_int(raw, key, 1, 1_000_000_000)
        elif key == "progress":
            clean[key] = _widget_int(raw, key, 0, 100)
    accent = raw.get("accent")
    if accent is not None and accent != "":
        if not isinstance(accent, str) or not HEX_RE.match(accent.strip()):
            raise ValueError("Widget accent must look like #4de2ff")
        clean["accent"] = accent.strip()
    compact = raw.get("compact")
    if compact is not None:
        if not isinstance(compact, bool):
            raise ValueError("Widget option compact must be true or false")
        if compact:
            clean["compact"] = True
    for key in ("text", "detail"):
        if raw.get(key) is not None:
            value = _widget_text(raw, key)
            if value:
                clean[key] = value
    timezone = raw.get("timezone")
    if timezone is not None and timezone != "":
        if not isinstance(timezone, str) or not WIDGET_TIMEZONE_RE.match(timezone.strip()):
            raise ValueError("Widget timezone must be a timezone name such as Europe/Berlin")
        clean["timezone"] = timezone.strip()
    image = raw.get("image")
    if image is not None and image != "":
        if not isinstance(image, str) or not WIDGET_IMAGE_RE.match(image.strip()):
            raise ValueError("Widget image must be an uploaded icon or album-art path")
        clean["image"] = image.strip()
    return clean


def _widget_validator(action, cfg):
    value = action.get("value")
    if not isinstance(value, str) or value not in WIDGET_VALUES:
        raise _not_allowed(action)
    clean = {"type": "widget", "value": value}
    if action.get("options") is not None:
        options = _widget_options(action["options"])
        if options:
            clean["options"] = options
    return clean


def _app_validator(action, cfg):
    value = action.get("value")
    if not isinstance(value, str):
        raise _not_allowed(action)
    if any(entry["id"] == value for entry in cfg.get("apps", [])):
        return {"type": "app", "value": value}
    from . import discovery
    if discovery.get_discovered_app(value) is not None:
        return {"type": "app", "value": value}
    raise _not_allowed(action)


def _command_validator(action, cfg):
    value = action.get("value")
    if not isinstance(value, str):
        raise _not_allowed(action)
    if any(entry["id"] == value for entry in cfg.get("commands", [])):
        return {"type": "command", "value": value}
    from . import discovery
    templates = discovery.get_command_templates()
    if any(t["id"] == value for t in templates):
        return {"type": "command", "value": value}
    raise _not_allowed(action)


def _volume_set(action, cfg):
    level = action.get("level")
    if isinstance(level, bool) or not isinstance(level, (int, float)) or not float(level).is_integer() \
            or not 0 <= level <= 100:
        raise ValueError("Volume must be a whole number from 0 to 100")
    return {"type": "volume_set", "level": int(level)}


def _sound_validator(action, cfg):
    value = action.get("value")
    if not isinstance(value, str) or not value.strip():
        raise _not_allowed(action)
    return {"type": "sound", "value": value.strip()}


def _page_validator(action, cfg):
    """A key that switches the phone to another page. The laptop never runs anything."""
    value = action.get("value")
    pages = cfg.get("pages")
    if not isinstance(value, str) or not isinstance(pages, list):
        raise _not_allowed(action)
    if not any(isinstance(page, dict) and page.get("id") == value for page in pages):
        raise _not_allowed(action)
    return {"type": "page", "value": value}


def _page_back(_action, _cfg):
    """Return to the page the phone was on before the last page key."""
    return {"type": "page_back"}


def _toggle_style(state, clean):
    label = state.get("label")
    if label is not None:
        if not isinstance(label, str) or len(label.strip()) > 24:
            raise ValueError("Toggle state labels can be up to 24 characters")
        if label.strip():
            clean["label"] = label.strip()
    icon = state.get("icon")
    if icon is not None:
        if not isinstance(icon, str):
            raise ValueError("Toggle state icons must be text")
        icon = icon.strip()
        if icon:
            if len(icon) > 16:
                raise ValueError("Toggle state icons can be up to 16 characters")
            clean["icon"] = icon
    color = state.get("color")
    if color is not None:
        if not isinstance(color, str):
            raise ValueError("Toggle state colors must look like #4de2ff")
        color = color.strip()
        if color:
            if not HEX_RE.match(color):
                raise ValueError("Toggle state colors must look like #4de2ff")
            clean["color"] = color


def _toggle_validator(action, cfg):
    """A two-state key: the first press runs state 2, the next runs state 1."""
    raw_states = action.get("states")
    if not isinstance(raw_states, list) or len(raw_states) != 2:
        raise ValueError("Toggle must have exactly two states")
    clean_states = []
    for state in raw_states:
        if not isinstance(state, dict):
            raise ValueError("Each toggle state must be a dictionary")
        inner = state.get("action")
        if not isinstance(inner, dict):
            raise ValueError("Each toggle state needs an action")
        # for_macro keeps page/toggle button logic out of a state while still allowing
        # regular actions and macros. The caller runs the chosen state on the laptop.
        clean_action = REGISTRY.validate(inner, cfg, for_button=True, for_macro=True)
        clean_state = {"action": clean_action}
        _toggle_style(state, clean_state)
        clean_states.append(clean_state)
    return {"type": "toggle", "states": clean_states}


def _macro_validator(action, cfg):
    raw_steps = action.get("steps")
    if not isinstance(raw_steps, list) or not raw_steps or len(raw_steps) > 10:
        raise ValueError("Macro must contain between 1 and 10 steps")
    clean_steps = []
    for step in raw_steps:
        if not isinstance(step, dict):
            raise ValueError("Each macro step must be a dictionary")
        step_action = step.get("action") if "action" in step else step
        if not isinstance(step_action, dict):
            raise ValueError("Each macro step must be an action")
        if step_action.get("type") == "macro":
            raise ValueError("Nested macros are not allowed")
        # A macro can be saved on a button, so its steps must obey the same button rules.
        # for_macro additionally keeps out actions that only make sense as button logic.
        clean_action = REGISTRY.validate(step_action, cfg, for_button=True, for_macro=True)
        try:
            delay = max(0, min(5000, int(step.get("delay", 0))))
        except (TypeError, ValueError):
            delay = 0
        clean_steps.append({"action": clean_action, "delay": delay})
    return {"type": "macro", "steps": clean_steps}


REGISTRY = ActionRegistry()
REGISTRY.register(ActionType("media", _value_in("media", MEDIA_VALUES)))
REGISTRY.register(ActionType("volume", _value_in("volume", VOLUME_VALUES)))
REGISTRY.register(ActionType("volume_set", _volume_set, button_ok=False))  # slider only
# Display-only keys: the phone paints live data and never sends them to the laptop.
REGISTRY.register(ActionType("widget", _widget_validator, macro_ok=False))
REGISTRY.register(ActionType("app", _app_validator))
REGISTRY.register(ActionType("command", _command_validator))
REGISTRY.register(ActionType("sound", _sound_validator))
REGISTRY.register(ActionType("page", _page_validator, macro_ok=False))
REGISTRY.register(ActionType("page_back", _page_back, macro_ok=False))
REGISTRY.register(ActionType("toggle", _toggle_validator, macro_ok=False))
REGISTRY.register(ActionType("macro", _macro_validator))
