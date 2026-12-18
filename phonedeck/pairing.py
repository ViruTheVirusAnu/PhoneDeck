"""Build the QR pairing payload shared by the CLI and the Android scanner."""

from __future__ import annotations

import re
import urllib.parse

_HOST_RE = re.compile(r"^[A-Za-z0-9._:%-]+$")
_CODE_RE = re.compile(r"^[0-9]{6}$")


def pairing_uri(host: str, port: int, code: str) -> str:
    """Return ``phonedeck://pair`` with a validated host, port and one-time code."""
    if not isinstance(host, str) or not host or len(host) > 253:
        raise ValueError("host must be a non-empty string of at most 253 characters")
    if not _HOST_RE.fullmatch(host):
        raise ValueError("host contains characters that are not allowed")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("port must be an integer between 1 and 65535")
    if not isinstance(code, str) or not _CODE_RE.fullmatch(code):
        raise ValueError("code must be exactly six ASCII digits")
    query = urllib.parse.urlencode([("v", 1), ("host", host), ("port", port), ("code", code)])
    return f"phonedeck://pair?{query}"
