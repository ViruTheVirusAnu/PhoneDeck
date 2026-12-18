"""Small helper for the laptop side:  phonedeck pair | url | devices | allow | deny | revoke | revoke-all | doctor"""
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config as cfgmod
from . import qr
from .__main__ import lan_ip
from .pairing import pairing_uri


def _port():
    try:
        return int(cfgmod.load_config()["server"]["port"])
    except Exception:
        return 8765


def _call(method, path, body=None):
    data = json.dumps(body if body is not None else {}).encode() if method == "POST" else None
    req = urllib.request.Request(
        f"http://127.0.0.1:{_port()}{path}", data=data, method=method,
        headers={"X-PhoneDeck-CLI": "1", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=4) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise SystemExit("No paired device has that id. Run:  phonedeck devices")
        if e.code == 400:
            raise SystemExit(json.load(e).get("detail", "PhoneDeck rejected that request"))
        raise SystemExit(f"PhoneDeck refused the request (HTTP {e.code})")
    except (urllib.error.URLError, OSError):
        raise SystemExit("Could not reach PhoneDeck. Is it running?  systemctl --user status phonedeck")


def _resolve_device(args):
    """`allow <id> <cap>` or, with one paired phone, `allow <cap>`."""
    if len(args) >= 2:
        return args[0], args[1]
    cap = args[0] if args else ""
    devices = _call("GET", "/api/local/devices")["devices"]
    if len(devices) == 1:
        return devices[0]["id"], cap
    if not devices:
        raise SystemExit("No phones are paired. Run:  phonedeck pair")
    print("More than one phone is paired. Specify the id:\n")
    for d in devices:
        print(f"  {d['id']}  {d['name']}  can: {', '.join(d.get('caps', ['deck']))}")
    raise SystemExit(2)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "pair":
        data = _call("POST", "/api/local/pairing-code")
        host, port = lan_ip(), _port()
        print(qr.render_terminal(pairing_uri(host, port, data["code"])))
        print("  Scan this QR with the PhoneDeck Android app, or enter the code by hand.")
        print(f"\n  Pairing code:  {data['code']}\n")
        print(f"  On your phone open  http://{host}:{port}  and enter the code.")
        print(f"  It works once and expires in {data['expires_in'] // 60} minutes.\n")
    elif cmd == "url":
        print(f"http://{lan_ip()}:{_port()}")
    elif cmd == "devices":
        devices = _call("GET", "/api/local/devices")["devices"]
        if not devices:
            print("No phones are paired. Run:  phonedeck pair")
        for d in devices:
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(d["created"])) if d.get("created") else "unknown"
            print(f"{d['id']}  {d['name']}  (paired {when})  can: {', '.join(d.get('caps', ['deck']))}")
    elif cmd in ("allow", "deny"):
        device_id, cap = _resolve_device(sys.argv[2:])
        if cap not in ("manage", "input", "thermal"):
            raise SystemExit("Capability must be 'manage', 'input' or 'thermal'. Usage:  phonedeck allow <id> <cap>")
        _call("POST", "/api/local/devices/" + urllib.parse.quote(device_id, safe="") + "/caps",
              {"cap": cap, "enabled": cmd == "allow"})
        print(f"Device {device_id}: {cap} {'allowed' if cmd == 'allow' else 'denied'}. "
              "Takes effect immediately on the live phone.")
    elif cmd == "doctor":
        from . import doctor
        sys.exit(doctor.main())
    elif cmd == "revoke" and len(sys.argv) > 2:
        _call("POST", "/api/local/revoke/" + urllib.parse.quote(sys.argv[2], safe=""))
        print(f"Unpaired device {sys.argv[2]}.")
    elif cmd == "revoke-all":
        print(f"Unpaired {_call('POST', '/api/local/revoke-all')['revoked']} device(s).")
    else:
        print("Usage: phonedeck pair | url | devices | allow <id> <cap> | allow <cap> (one phone) | "
              "deny <id> <cap> | revoke <id> | revoke-all | doctor")
        sys.exit(1 if cmd else 0)


if __name__ == "__main__":
    main()
