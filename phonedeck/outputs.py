"""Output-device switching through WirePlumber's ``wpctl``.

The phone may only choose a sink that ``wpctl status`` reports right now.  The
id is checked against that live list before ``wpctl set-default`` runs, so a
caller can never address an arbitrary PipeWire node.
"""
from __future__ import annotations

import re
import shutil

from . import compat
from .errors import ActionError
from .system import run

STATUS_TIMEOUT = 4.0
ID_RE = re.compile(r"[0-9]{1,9}\Z")
LINE_RE = re.compile(r"^[│├└─\s]*(?P<default>\*)?\s*(?P<id>[0-9]{1,9})\.\s+(?P<name>.+?)\s*$")
SECTION_RE = re.compile(r"^[│├└─\s]*(?P<name>[A-Za-z][A-Za-z0-9 /_-]*):\s*$")
_VOLUME_SUFFIX = re.compile(r"(?:\s*\[[^\]]*\])+\s*$")


def parse_status(text):
    """Return the sinks in ``wpctl status`` output, in the order shown."""
    outputs = []
    in_sinks = False
    for raw in (text or "").splitlines():
        stripped = raw.strip()
        if not stripped:
            continue
        if not in_sinks:
            section = SECTION_RE.match(raw)
            if section and section.group("name").strip() == "Sinks":
                in_sinks = True
            continue

        line = LINE_RE.match(raw)
        if line:
            name = _VOLUME_SUFFIX.sub("", line.group("name")).strip()
            if not name:
                continue
            outputs.append({
                "id": line.group("id"),
                "name": name,
                "default": bool(line.group("default")),
            })
            continue

        # A new section at the same level ends the Sinks block.  A bare tree
        # line or an unexpected detail line does not.
        section = SECTION_RE.match(raw)
        if section and section.group("name").strip() not in ("Sinks",):
            break
    return outputs[:20]


def tool_status():
    if not compat.is_linux():
        return {"wpctl": False}
    return {"wpctl": bool(shutil.which("wpctl"))}


def available():
    if not compat.is_linux():
        return False
    return tool_status()["wpctl"]


def availability_reason():
    if not compat.is_linux():
        return ("Output switching requires WirePlumber (wpctl) and is only available on Linux "
                f"(this host is {compat.platform_name()})")
    if not available():
        return "wpctl is not installed (package: wireplumber)"
    return None


async def list_outputs():
    """Return the live output devices, or [] when wpctl cannot report them."""
    if not compat.is_linux() or not shutil.which("wpctl"):
        return []
    try:
        rc, out, _ = await run(["wpctl", "status"], timeout=STATUS_TIMEOUT)
    except ActionError:
        return []
    if rc != 0:
        return []
    return parse_status(out)


async def status():
    outputs = await list_outputs()
    default = next((o["id"] for o in outputs if o["default"]), None)
    return {
        "available": available(),
        "reason": availability_reason(),
        "tools": tool_status(),
        "outputs": outputs,
        "default": default,
    }


def _output_id(value):
    if isinstance(value, bool):
        raise ActionError("Choose an output device", "bad_request")
    text = str(value) if isinstance(value, (str, int)) else ""
    if not ID_RE.match(text):
        raise ActionError("Choose an output device", "bad_request")
    return text


async def _wpctl(args):
    if not compat.is_linux():
        raise ActionError(availability_reason(), "unavailable")
    rc, _, err = await run(["wpctl", *args])
    if rc != 0:
        raise ActionError((err.strip() or "wpctl could not change the output device")[:120])


async def set_default(output_id):
    """Switch the default sink, accepting only a currently listed output id."""
    oid = _output_id(output_id)
    if not compat.is_linux():
        raise ActionError(availability_reason(), "unavailable")
    target = next((o for o in await list_outputs() if o["id"] == oid), None)
    if not target:
        raise ActionError("That output device is no longer available", "not_found")
    await _wpctl(["set-default", oid])
    return target
