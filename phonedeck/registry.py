"""The action registry: the single list of things a button or message may trigger.

Each action type says how to validate itself, which device capability it needs, whether it may be
put on a deck button, and (once bound) how to run. Nothing outside this list can ever run.
Later phases (soundboard, Discord, input, macros) add types here; they do not touch the server.
"""
from dataclasses import dataclass
from typing import Awaitable, Callable, Optional

from .errors import ActionError

MEDIA_VALUES = {"play-pause", "next", "previous", "stop"}
VOLUME_VALUES = {"up", "down", "mute"}


@dataclass
class ActionType:
    name: str
    validate: Callable[[dict, dict], dict]       # (action, config) -> clean action, or raises ValueError
    cap: str = "deck"                            # device capability required to run it
    button_ok: bool = True                       # may it be saved on a deck button?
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

    def validate(self, action, cfg, for_button=False):
        """Return a clean copy of the action or raise ValueError. Unknown types are never allowed."""
        if not isinstance(action, dict):
            raise ValueError("Invalid action")
        name = action.get("type")
        action_type = self._types.get(name) if isinstance(name, str) else None
        if action_type is None or (for_button and not action_type.button_ok):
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
        clean_action = REGISTRY.validate(step_action, cfg, for_button=True)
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
REGISTRY.register(ActionType("app", _app_validator))
REGISTRY.register(ActionType("command", _command_validator))
REGISTRY.register(ActionType("sound", _sound_validator))
REGISTRY.register(ActionType("macro", _macro_validator))
