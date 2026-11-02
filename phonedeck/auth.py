"""Pairing and token authentication.

Flow: run `phonedeck pair` on the PC -> it shows a 6-digit code valid for 5 minutes ->
type it on the phone -> the phone receives a random token and keeps it in the browser.
Only a SHA-256 hash of each token is stored on the PC.
"""
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict
from pathlib import Path

from .config import atomic_write_json


class PairingError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


class Auth:
    CODE_TTL = 300        # seconds a pairing code stays valid
    MAX_BAD_PER_IP = 5    # wrong codes allowed per address per window
    WINDOW = 300
    MAX_BAD_PER_CODE = 5  # after this many wrong guesses the code is thrown away

    def __init__(self, path):
        self.path = Path(path)
        self._code = None
        self._expires = 0.0
        self._wrong = 0
        self._bad = defaultdict(list)
        self.devices = []
        if self.path.exists():
            self.devices = json.loads(self.path.read_text(encoding="utf-8")).get("devices", [])

    @staticmethod
    def _hash(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def _save(self):
        atomic_write_json(self.path, {"devices": self.devices})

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
        self.devices.append({
            "id": secrets.token_hex(4), "name": name or "Phone",
            "hash": self._hash(token), "created": int(now),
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

    def revoke_all(self):
        n = len(self.devices)
        self.devices = []
        self._save()
        return n
