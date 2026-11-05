"""Binds the built-in action types to their real effects on the desktop."""
from . import media, system
from .errors import ActionError
from .registry import REGISTRY

__all__ = ["execute", "ActionError"]


async def _media(action, cfg):
    await media.control(cfg, action["value"])


async def _volume(action, cfg):
    await system.volume_action(action["value"])


async def _volume_set(action, cfg):
    await system.set_volume(action["level"])


def _entry(cfg, key, entry_id):
    return next(item for item in cfg[key] if item["id"] == entry_id)


async def _app(action, cfg):
    await system.launch(_entry(cfg, "apps", action["value"])["argv"])


async def _command(action, cfg):
    await system.launch(_entry(cfg, "commands", action["value"])["argv"])


for _name, _handler in (("media", _media), ("volume", _volume), ("volume_set", _volume_set),
                        ("app", _app), ("command", _command)):
    REGISTRY.bind(_name, _handler)


async def execute(action, cfg):
    await REGISTRY.execute(action, cfg)
