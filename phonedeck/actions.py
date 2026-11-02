"""Turns an allowlisted action into a real desktop effect."""
from . import media, system
from .config import check_action
from .system import ActionError

__all__ = ["execute", "ActionError"]


async def execute(action, cfg):
    try:
        action = check_action(action, cfg)
    except ValueError as e:
        raise ActionError(str(e))
    t, v = action["type"], action["value"]
    if t == "media":
        await media.control(cfg, v)
    elif t == "volume":
        await system.volume_action(v)
    elif t == "app":
        await system.launch(next(a for a in cfg["apps"] if a["id"] == v)["argv"])
    elif t == "command":
        await system.launch(next(c for c in cfg["commands"] if c["id"] == v)["argv"])
