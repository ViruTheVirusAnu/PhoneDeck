"""Binds the built-in action types to their real effects on the desktop."""
import asyncio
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
    app_id = action["value"]
    entry = next((item for item in cfg.get("apps", []) if item["id"] == app_id), None)
    if entry is not None:
        await system.launch(entry["argv"])
        return
    from . import discovery
    disc = discovery.get_discovered_app(app_id)
    if disc is not None:
        await system.launch(disc["argv"])
        return
    raise ActionError(f"Application '{app_id}' not found", "not_found")


async def _command(action, cfg):
    cmd_id = action["value"]
    entry = next((item for item in cfg.get("commands", []) if item["id"] == cmd_id), None)
    if entry is not None:
        await system.launch(entry["argv"])
        return
    from . import discovery
    templates = discovery.get_command_templates()
    tmpl = next((t for t in templates if t["id"] == cmd_id), None)
    if tmpl is not None:
        await system.launch(tmpl["argv"])
        return
    raise ActionError(f"Command '{cmd_id}' not found", "not_found")


async def _sound(action, cfg):
    from . import soundboard
    await soundboard.play_sound(action["value"])


async def _macro(action, cfg):
    steps = action.get("steps", [])
    for step in steps:
        act = step.get("action") or step
        delay = step.get("delay", 0)
        if delay > 0:
            await asyncio.sleep(min(5.0, delay / 1000.0))
        await REGISTRY.execute(act, cfg)


for _name, _handler in (("media", _media), ("volume", _volume), ("volume_set", _volume_set),
                        ("app", _app), ("command", _command), ("sound", _sound), ("macro", _macro)):
    REGISTRY.bind(_name, _handler)


async def execute(action, cfg):
    await REGISTRY.execute(action, cfg)
