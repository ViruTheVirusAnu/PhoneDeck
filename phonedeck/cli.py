"""Small helper for the laptop side:  phonedeck pair | url | revoke-all"""
import json
import sys
import urllib.error
import urllib.request

from . import config as cfgmod
from .__main__ import lan_ip


def _port():
    try:
        return int(cfgmod.load_config()["server"]["port"])
    except Exception:
        return 8765


def _post(path):
    req = urllib.request.Request(
        f"http://127.0.0.1:{_port()}{path}", data=b"{}", method="POST",
        headers={"X-PhoneDeck-CLI": "1", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=4) as r:
            return json.load(r)
    except (urllib.error.URLError, OSError):
        raise SystemExit("Could not reach PhoneDeck. Is it running?  systemctl --user status phonedeck")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "pair":
        data = _post("/api/local/pairing-code")
        print(f"\n  Pairing code:  {data['code']}\n")
        print(f"  On your phone open  http://{lan_ip()}:{_port()}  and enter the code.")
        print(f"  It works once and expires in {data['expires_in'] // 60} minutes.\n")
    elif cmd == "url":
        print(f"http://{lan_ip()}:{_port()}")
    elif cmd == "revoke-all":
        print(f"Unpaired {_post('/api/local/revoke-all')['revoked']} device(s).")
    else:
        print("Usage: phonedeck pair | url | revoke-all")
        sys.exit(1 if cmd else 0)


if __name__ == "__main__":
    main()
