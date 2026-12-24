"""Same-origin album-art delivery for the phone.

Phones only receive an opaque ``/api/art/<id>`` URL.  The laptop resolves the
MPRIS ``mpris:artUrl`` (a local ``file://`` image or a public http/https URL)
when the phone asks for it, validates the bytes, and serves them under the
strict same-origin CSP.  Nothing here accepts a request-supplied path or URL.
"""

from __future__ import annotations

import hashlib
import ipaddress
import logging
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from pathlib import Path
from threading import Lock

from . import compat

log = logging.getLogger("phonedeck.art")

ART_ID_RE = re.compile(r"^[0-9a-f]{24}$")
MAX_ART_BYTES = 5 * 1024 * 1024
MAX_SOURCES = 128
MAX_CACHE_ENTRIES = 16
CACHE_TTL = 600.0
FETCH_TIMEOUT = 4.0
MAX_REDIRECTS = 3
MAX_URL_LENGTH = 2048

_SOURCES: "OrderedDict[str, str]" = OrderedDict()
_CACHE: "OrderedDict[str, tuple[float, bytes, str]]" = OrderedDict()
_LOCK = Lock()


def _clean_url(raw):
    if not isinstance(raw, str):
        return ""
    raw = raw.strip()
    if not raw or len(raw) > MAX_URL_LENGTH:
        return ""
    return raw


def _valid_art_url(raw):
    raw = _clean_url(raw)
    if not raw:
        return False
    try:
        parsed = urllib.parse.urlsplit(raw)
    except ValueError:
        return False
    scheme = parsed.scheme.lower()
    if scheme == "file":
        return parsed.netloc in ("", "localhost") and parsed.path.startswith("/")
    return scheme in ("http", "https") and bool(parsed.netloc)


def public_url(raw):
    """Map an MPRIS art URL to a same-origin opaque URL, or ``""``."""
    raw = _clean_url(raw)
    if not _valid_art_url(raw):
        return ""
    art_id = hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()[:24]
    with _LOCK:
        _SOURCES[art_id] = raw
        _SOURCES.move_to_end(art_id)
        while len(_SOURCES) > MAX_SOURCES:
            _SOURCES.popitem(last=False)
    return f"/api/art/{art_id}"


def _media_type(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


def _read_local(path_text):
    try:
        local = urllib.parse.unquote(path_text)
        if compat.is_windows() and len(local) >= 3 and local[0] == "/" and local[2] == ":":
            local = local[1:]
        path = Path(local)
        info = path.stat()
        if not path.is_file() or not (0 < info.st_size <= MAX_ART_BYTES):
            return None
        data = path.read_bytes()
    except (OSError, ValueError):
        return None
    if len(data) > MAX_ART_BYTES:
        return None
    media = _media_type(data)
    return (data, media) if media else None


def _public_host(host, port):
    if not host:
        return False
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return False
    if not infos:
        return False
    for info in infos:
        address = str(info[4][0]).split("%", 1)[0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return False
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global:
            return False
    return True


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _build_opener():
    return urllib.request.build_opener(_NoRedirect)


def _fetch_remote(raw):
    """Fetch public http(s) art with redirect, size and SSRF guards."""
    url = raw
    opener = _build_opener()
    for hop in range(MAX_REDIRECTS + 1):
        try:
            parsed = urllib.parse.urlsplit(url)
            scheme = parsed.scheme.lower()
            if scheme not in ("http", "https") or not parsed.hostname:
                return None
            port = parsed.port or (443 if scheme == "https" else 80)
            if not _public_host(parsed.hostname, port):
                return None
            request = urllib.request.Request(url, headers={
                "User-Agent": "PhoneDeck/art",
                "Accept": "image/png,image/jpeg,image/webp,image/gif,image/*;q=0.8",
            })
            with opener.open(request, timeout=FETCH_TIMEOUT) as response:
                length = response.headers.get("Content-Length")
                try:
                    if length is not None and int(length) > MAX_ART_BYTES:
                        return None
                except (TypeError, ValueError):
                    pass
                data = response.read(MAX_ART_BYTES + 1)
        except urllib.error.HTTPError as e:
            location = e.headers.get("Location") if e.headers else None
            try:
                e.close()
            except Exception:
                pass
            if e.code in (301, 302, 303, 307, 308) and location and hop < MAX_REDIRECTS:
                url = urllib.parse.urljoin(url, location)
                continue
            return None
        except (OSError, ValueError, urllib.error.URLError):
            return None
        if len(data) > MAX_ART_BYTES:
            return None
        media = _media_type(data)
        return (data, media) if media else None
    return None


def get(art_id):
    """Return ``(bytes, media_type)`` for a registered opaque id, or None."""
    if not isinstance(art_id, str) or not ART_ID_RE.match(art_id):
        return None
    now = time.monotonic()
    with _LOCK:
        cached = _CACHE.get(art_id)
        if cached and cached[0] > now:
            _CACHE.move_to_end(art_id)
            return cached[1], cached[2]
        raw = _SOURCES.get(art_id)
    if raw is None:
        return None
    if raw.lower().startswith("file://"):
        try:
            parsed = urllib.parse.urlsplit(raw)
        except ValueError:
            return None
        if parsed.netloc not in ("", "localhost") or not parsed.path.startswith("/"):
            return None
        result = _read_local(parsed.path)
    else:
        result = _fetch_remote(raw)
    if result is None:
        return None
    data, media = result
    with _LOCK:
        _CACHE[art_id] = (now + CACHE_TTL, data, media)
        _CACHE.move_to_end(art_id)
        while len(_CACHE) > MAX_CACHE_ENTRIES:
            _CACHE.popitem(last=False)
    return data, media


def clear_cache():
    """Drop cached art and registrations (tests and explicit rescans)."""
    with _LOCK:
        _SOURCES.clear()
        _CACHE.clear()
