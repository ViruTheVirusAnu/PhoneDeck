"""Pairing and token authentication.

Flow: run `phonedeck pair` on the PC -> it shows a 6-digit code valid for 5 minutes ->
type it on the phone -> the phone receives a random token and keeps it in the browser.
Only a SHA-256 hash of each token is stored on the PC.
"""
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from collections import defaultdict
from pathlib import Path

from . import compat
from .config import atomic_write_json

log = logging.getLogger("phonedeck.auth")


# "deck": buttons, media, volume, apps.  "input": touchpad/keyboard (off by default).
# "manage": see and revoke OTHER phones, rename them, create pairing codes. Off by default, granted only from the laptop.
# "thermal": HP fan Auto/Max through the installed root helper. Off by default, granted only from the laptop.
KNOWN_CAPS = ("deck", "input", "manage", "thermal")
DEFAULT_CAPS = ["deck"]


class PairingError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


class Auth:
    CODE_TTL = 300        # seconds a pairing code stays valid
    MAX_BAD_PER_IP = 5    # wrong codes allowed per address per window (locks out individual IP)
    WINDOW = 300
    MAX_BAD_PER_CODE = 15 # total wrong guesses across network before code is thrown away (mitigates single-IP DoS)

    def __init__(self, path):
        self.path = Path(path)
        self._code = None
        self._expires = 0.0
        self._wrong = 0
        self._bad = defaultdict(list)
        self.devices = []
        self._last_save = 0.0
        if self.path.exists():
            try:
                compat.restrict_path(self.path)   # tighten files written by older versions
                raw = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                log.warning("Ignoring unreadable devices file %s: %s", self.path, e)
                raw = {}
            entries = raw.get("devices", []) if isinstance(raw, dict) else []
            if isinstance(entries, list):
                for d in entries:
                    if (isinstance(d, dict) and isinstance(d.get("id"), str)
                            and isinstance(d.get("hash"), str)):
                        self.devices.append(d)
                    else:
                        log.warning("Skipping malformed device entry in %s", self.path)
            else:
                log.warning('devices.json "devices" is not a list; starting with no paired phones')

    @staticmethod
    def _hash(token):
        return hashlib.sha256(token.encode()).hexdigest()

    @staticmethod
    def _clean_name(name):
        """One cleaning rule for names entered at pairing time and later renames."""
        clean = " ".join("".join(ch for ch in str(name or "") if ch.isprintable()).split())
        if not 1 <= len(clean) <= 40:
            return "Phone"
        return clean

    def _save(self):
        atomic_write_json(self.path, {"devices": self.devices})
        self._last_save = time.monotonic()

    def new_pairing_code(self):
        self._code = f"{secrets.randbelow(10**6):06d}"
        self._expires = time.time() + self.CODE_TTL
        self._wrong = 0
        return self._code, self.CODE_TTL

    def pair(self, code, name, ip):
        now = time.time()
        recent = [t for t in self._bad[ip] if now - t < self.WINDOW]
        self._bad[ip] = recent
        if len(recent) >= self.MAX_BAD_PER_IP:
            raise PairingError("Too many wrong codes. Wait a few minutes and try again.", 429)
        if not self._code or now > self._expires:
            raise PairingError("No active pairing code. Run `phonedeck pair` on the laptop.", 400)
        if not hmac.compare_digest(code.strip(), self._code):
            recent.append(now)
            self._wrong += 1
            if self._wrong >= self.MAX_BAD_PER_CODE:
                self._code = None
            raise PairingError("That code is not right.", 403)
        self._code = None
        token = secrets.token_urlsafe(32)
        existing_ids = {d.get("id") for d in self.devices}
        device_id = secrets.token_hex(8)
        while device_id in existing_ids:
            device_id = secrets.token_hex(8)
        self.devices.append({
            "id": device_id, "name": self._clean_name(name),
            "hash": self._hash(token), "created": int(now), "caps": list(DEFAULT_CAPS),
            "last_seen": int(now), "last_ip": ip,
        })
        self._save()
        return token

    def verify(self, token):
        if not token:
            return None
        h = self._hash(token)
        for d in self.devices:
            if hmac.compare_digest(d["hash"], h):
                return d["id"]
        return None

    def has_device(self, device_id):
        """True while this device is still paired. Live connections use it to notice a revoke."""
        return any(d["id"] == device_id for d in self.devices)

    @classmethod
    def _public(cls, device):
        """The only shape in which a device ever leaves this class. The token hash is never included."""
        return {"id": device["id"], "name": device.get("name", "Phone"), "created": device.get("created"),
                "last_seen": device.get("last_seen"), "last_ip": device.get("last_ip"),
                "caps": sorted(cls._caps(device))}

    def list_devices(self):
        return [self._public(d) for d in self.devices]

    def get_device(self, device_id):
        return next((self._public(d) for d in self.devices if d["id"] == device_id), None)

    def rename(self, device_id, name):
        """Returns False for an unknown device. Raises ValueError for an unusable name."""
        clean = " ".join("".join(ch for ch in str(name) if ch.isprintable()).split())
        if not 1 <= len(clean) <= 40:
            raise ValueError("A device name must be 1 to 40 characters")
        for d in self.devices:
            if d["id"] == device_id:
                d["name"] = clean
                self._save()
                return True
        return False

    def touch(self, device_id, ip=None, force=False):
        """Record that a device was just seen. Saved at most every 30 s unless forced (e.g. on disconnect),
        so a flaky connection cannot make the devices file churn."""
        for d in self.devices:
            if d["id"] == device_id:
                d["last_seen"] = int(time.time())
                if ip:
                    d["last_ip"] = ip
                if force or time.monotonic() - self._last_save >= 30:
                    self._save()
                return

    @staticmethod
    def _caps(device):
        return set(device.get("caps", DEFAULT_CAPS))   # devices paired by V1 have no "caps": deck only

    def has_cap(self, device_id, cap):
        """Checked on every action, so allow/deny takes effect immediately on live connections."""
        return any(d["id"] == device_id and cap in self._caps(d) for d in self.devices)

    def set_cap(self, device_id, cap, enabled):
        """Returns False for an unknown device. Raises ValueError for an unknown capability."""
        if cap not in KNOWN_CAPS:
            raise ValueError(f"Unknown capability '{cap}'. Known: {', '.join(KNOWN_CAPS)}")
        for d in self.devices:
            if d["id"] == device_id:
                caps = self._caps(d)
                caps.add(cap) if enabled else caps.discard(cap)
                d["caps"] = sorted(caps)
                self._save()
                return True
        return False

    def revoke(self, device_id):
        """Unpair one device. Returns False when no device has that id."""
        kept = [d for d in self.devices if d["id"] != device_id]
        if len(kept) == len(self.devices):
            return False
        self.devices = kept
        self._save()
        return True

    def revoke_all(self):
        n = len(self.devices)
        self.devices = []
        self._save()
        return n
