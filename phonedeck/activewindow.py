"""Best-effort active-window detection for context-aware pages.

There is no single portable API across Wayland compositors, so this module tries
the small set of read-only tools that are commonly available.  It never uses a
shell, never changes window state, and returns ``None`` when it cannot tell.

WARNING: never call ``org.kde.KWin.queryWindowInfo`` over D-Bus. Despite its
name it does *not* report the focused window: KWin starts an interactive window
selection, turns the pointer into a targeting reticule and waits for a click.
Because the state hub polls every 1.5 s while a phone is connected, doing that
left the desktop mouse cursor stuck in selection mode (regression fixed in
2.4.1).  On KDE Wayland only the optional ``kdotool`` helper is used, and it is
never installed or invoked automatically.

The result is intentionally small (app/class/title, bounded lengths) because it is
broadcast to paired phones over the local WebSocket.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil

from .system import ActionError, run

log = logging.getLogger("phonedeck.activewindow")

TIMEOUT = 1.0
MAX_FIELD = 180

# KWin D-Bus methods that must never be polled: they hand control of the pointer
# to the compositor and wait for a click (see the module docstring).  This guard
# exists so the regression cannot come back through a future adapter.
_FORBIDDEN_METHODS = ("queryWindowInfo", "killWindow")


def _clean(value, limit=MAX_FIELD):
    if not isinstance(value, str):
        return ""
    return " ".join(value.replace("\x00", " ").split())[:limit]


def _result(app="", window_class="", title=""):
    app, window_class, title = _clean(app), _clean(window_class), _clean(title)
    if not (app or window_class or title):
        return None
    return {"app": app or window_class, "class": window_class, "title": title}


def parse_hyprctl(text):
    """Parse `hyprctl activewindow -j`."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    return _result(data.get("initialClass") or data.get("class", ""),
                   data.get("class", ""), data.get("title", ""))


def _find_focused(node):
    if not isinstance(node, dict):
        return None
    if node.get("focused"):
        return node
    for key in ("nodes", "floating_nodes"):
        for child in node.get(key) or []:
            found = _find_focused(child)
            if found:
                return found
    return None


def parse_sway_tree(text):
    """Parse the focused node from `swaymsg -t get_tree`."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    focused = _find_focused(data)
    if not focused:
        return None
    app_id = focused.get("app_id") or ""
    window_class = focused.get("window_properties", {}).get("class", "")
    title = focused.get("name", "")
    return _result(app_id, window_class, title)


def parse_xprop(text):
    """Parse WM_CLASS and _NET_WM_NAME from xprop output."""
    if not isinstance(text, str):
        return None
    window_class = ""
    title = ""
    m = re.search(r'WM_CLASS\(STRING\)\s*=\s*"([^"]*)"\s*,\s*"([^"]*)"', text)
    if m:
        window_class = m.group(2) or m.group(1)
    m = re.search(r'_NET_WM_NAME\(UTF8_STRING\)\s*=\s*"([^"]*)"', text)
    if m:
        title = m.group(1)
    return _result(window_class, window_class, title)


async def _command(args):
    if any(method in str(part) for part in args for method in _FORBIDDEN_METHODS):
        log.warning("blocked interactive KWin D-Bus call: %s", args)
        raise ValueError("refusing to call an interactive KWin D-Bus method")
    try:
        rc, out, _ = await run(args, timeout=TIMEOUT)
    except (ActionError, OSError):
        return ""
    return out.strip() if rc == 0 else ""


async def _kdotool():
    if not shutil.which("kdotool"):
        return None
    window_class = await _command(["kdotool", "getactivewindow", "getwindowclassname"])
    title = await _command(["kdotool", "getactivewindow", "getwindowname"])
    return _result(window_class, window_class, title)


async def _hyprland():
    if not shutil.which("hyprctl"):
        return None
    return parse_hyprctl(await _command(["hyprctl", "activewindow", "-j"]))


async def _sway():
    if not shutil.which("swaymsg"):
        return None
    return parse_sway_tree(await _command(["swaymsg", "-t", "get_tree"]))


async def _x11():
    if not os.environ.get("DISPLAY"):
        return None
    if shutil.which("xdotool"):
        window_class = await _command(["xdotool", "getactivewindow", "getwindowclassname"])
        title = await _command(["xdotool", "getactivewindow", "getwindowname"])
        result = _result(window_class, window_class, title)
        if result:
            return result
    if not shutil.which("xprop"):
        return None
    root = await _command(["xprop", "-root", "_NET_ACTIVE_WINDOW"])
    m = re.search(r"window id # (0x[0-9a-fA-F]+)", root)
    if not m:
        return None
    return parse_xprop(await _command(["xprop", "-id", m.group(1), "WM_CLASS", "_NET_WM_NAME"]))


async def get_active_window():
    """Return {'app','class','title'} for the focused window, or None.

    KDE Wayland is tried first (``kdotool`` only, never KWin's interactive
    D-Bus query), followed by Hyprland, Sway and X11.  A missing adapter is not
    an error: manual deck pages remain fully usable.
    """
    for adapter in (_kdotool, _hyprland, _sway, _x11):
        try:
            result = await adapter()
        except Exception:
            result = None
        if result:
            return result
    return None
