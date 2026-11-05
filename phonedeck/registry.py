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


def _id_in_config(type_name, key):
    def validate(action, cfg):
        value = action.get("value")
        if not isinstance(value, str) or not any(entry["id"] == value for entry in cfg[key]):
            raise _not_allowed(action)
        return {"type": type_name, "value": action["value"]}
    return validate


def _volume_set(action, cfg):
    level = action.get("level")
    if isinstance(level, bool) or not isinstance(level, (int, float)) or not float(level).is_integer() \
            or not 0 <= level <= 100:
        raise ValueError("Volume must be a whole number from 0 to 100")
    return {"type": "volume_set", "level": int(level)}


REGISTRY = ActionRegistry()
REGISTRY.register(ActionType("media", _value_in("media", MEDIA_VALUES)))
REGISTRY.register(ActionType("volume", _value_in("volume", VOLUME_VALUES)))
REGISTRY.register(ActionType("volume_set", _volume_set, button_ok=False))  # slider only
REGISTRY.register(ActionType("app", _id_in_config("app", "apps")))
REGISTRY.register(ActionType("command", _id_in_config("command", "commands")))
