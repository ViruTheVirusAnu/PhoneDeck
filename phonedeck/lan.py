"""LAN-only UDP discovery for finding a running PhoneDeck laptop.

The responder advertises only a display name, the HTTP port and protocol/version
numbers.  It never includes pairing codes, tokens, device lists or configuration.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import os
import socket
import threading
from collections.abc import Mapping

log = logging.getLogger("phonedeck.lan")

DISCOVERY_PORT = 8766
MAX_PACKET = 512
MAX_NAME = 64
PROBE = b'{"phonedeck":"discover","v":1}'


def clean_name(raw: str) -> str:
    """Return a printable ASCII, whitespace-collapsed display name of at most 64 chars.

    The Android companion applies the same 32..126 filtering; keep both sides aligned.
    """
    text = "" if raw is None else str(raw)
    text = "".join(ch if 32 <= ord(ch) <= 126 else " " for ch in text)
    text = " ".join(text.split())
    text = text[:MAX_NAME].strip()
    return text or "PhoneDeck"


def is_lan_peer(host: str) -> bool:
    """Private, loopback and link-local peers only, mirroring the HTTP guard."""
    if not host:
        return False
    candidate = host.split("%", 1)[0] if ":" in host else host
    try:
        ip = ipaddress.ip_address(candidate)
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_private or ip.is_loopback or ip.is_link_local


def build_response(name: str, port: int, protocol: int, version: str) -> bytes:
    body = {
        "phonedeck": "phone",
        "v": 1,
        "name": clean_name(name),
        "port": int(port),
        "protocol": int(protocol),
        "version": str(version),
    }
    return json.dumps(body, separators=(",", ":")).encode("utf-8")


def _no_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    body: dict[str, object] = {}
    for key, value in pairs:
        if key in body:
            raise ValueError("duplicate JSON key")
        body[key] = value
    return body


def handle_probe(data: bytes, peer: str, *, name: str, port: int,
                 protocol: int, version: str) -> bytes | None:
    """Validate one UDP probe and return a unicast reply, or ``None`` to ignore it."""
    if not isinstance(data, (bytes, bytearray)) or len(data) > MAX_PACKET:
        return None
    if not is_lan_peer(peer):
        return None
    try:
        body = json.loads(bytes(data).decode("utf-8"), object_pairs_hook=_no_duplicate_keys)
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(body, dict) or set(body) != {"phonedeck", "v"}:
        return None
    if body.get("phonedeck") != "discover":
        return None
    if type(body.get("v")) is not int or body["v"] != 1:
        return None
    return build_response(name, port, protocol, version)


def discovery_port_from_env(environ: Mapping[str, str] | None = None) -> int:
    """Read ``PHONEDECK_DISCOVERY_PORT``: missing means 8766, 0 disables, bad means disabled."""
    source = os.environ if environ is None else environ
    raw = source.get("PHONEDECK_DISCOVERY_PORT")
    if raw is None:
        return DISCOVERY_PORT
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        log.warning("Ignoring invalid PHONEDECK_DISCOVERY_PORT=%r; LAN discovery disabled", raw)
        return 0
    if value == 0:
        return 0
    if 1 <= value <= 65535:
        return value
    log.warning("Ignoring out-of-range PHONEDECK_DISCOVERY_PORT=%r; LAN discovery disabled", raw)
    return 0


class DiscoveryResponder:
    """A small daemon-thread UDP responder.  Binding failure never stops the server."""

    def __init__(self, port: int, service_port: int, name: str, protocol: int,
                 version: str, bind_host: str = "0.0.0.0"):
        self.port = int(port)
        self.service_port = int(service_port)
        self.name = clean_name(name)
        self.protocol = int(protocol)
        self.version = str(version)
        self.bind_host = bind_host
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def start(self) -> bool:
        if self._thread is not None and self._thread.is_alive():
            return True
        self._stop.clear()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.bind((self.bind_host, self.port))
            sock.settimeout(0.5)
        except OSError as exc:
            log.warning("LAN discovery could not bind %s:%s: %s", self.bind_host, self.port, exc)
            try:
                sock.close()
            except OSError:
                pass
            return False
        self._sock = sock
        self.port = sock.getsockname()[1]
        self._thread = threading.Thread(target=self._run, name="phonedeck-discovery", daemon=True)
        self._thread.start()
        return True

    def _run(self) -> None:
        sock = self._sock
        if sock is None:
            return
        while not self._stop.is_set():
            try:
                data, addr = sock.recvfrom(MAX_PACKET + 1)
            except socket.timeout:
                continue
            except OSError:
                break
            if len(data) > MAX_PACKET:
                continue
            reply = handle_probe(data, addr[0], name=self.name, port=self.service_port,
                                 protocol=self.protocol, version=self.version)
            if reply is not None:
                try:
                    sock.sendto(reply, addr)
                except OSError:
                    break

    def stop(self) -> None:
        self._stop.set()
        sock = self._sock
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.0)
        self._thread = None
        self._sock = None
