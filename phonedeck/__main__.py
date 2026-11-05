"""Start the server:  python -m phonedeck"""
import logging
import os
import socket

import uvicorn

from . import config as cfgmod


def lan_ip():
    """Find the address other devices use to reach this PC. A UDP connect sends no packets."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def main():
    level = os.environ.get("PHONEDECK_LOG_LEVEL", "INFO").upper()
    logging.basicConfig(level=getattr(logging, level, logging.INFO), format="%(levelname)s %(name)s: %(message)s")
    try:
        cfg = cfgmod.load_config()
    except cfgmod.ConfigError as e:
        raise SystemExit(f"PhoneDeck cannot start: {e}")
    host = os.environ.get("PHONEDECK_HOST", cfg["server"]["host"])
    port = int(os.environ.get("PHONEDECK_PORT", cfg["server"]["port"]))
    print(f"PhoneDeck: open http://{lan_ip()}:{port} on your phone (same Wi-Fi)", flush=True)
    from .server import app
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
