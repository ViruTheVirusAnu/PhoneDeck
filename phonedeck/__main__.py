"""Start the server:  python -m phonedeck"""
import ipaddress
import logging
import os
import socket
import threading

from . import config as cfgmod
from . import protocol
from . import __version__
from .lan import DiscoveryResponder, discovery_port_from_env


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


def lan_discovery_allowed(host: str) -> bool:
    """Return False for loopback-only bind hosts: LAN discovery could not reach them."""
    candidate = str(host).strip().strip("[]").lower()
    if candidate == "localhost":
        return False
    try:
        return not ipaddress.ip_address(candidate).is_loopback
    except ValueError:
        return True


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

    responder = None
    discovery_port = discovery_port_from_env()
    if discovery_port and lan_discovery_allowed(host):
        responder = DiscoveryResponder(
            port=discovery_port, service_port=port,
            name=os.environ.get("PHONEDECK_HOST_NAME") or socket.gethostname(),
            protocol=protocol.PROTOCOL_VERSION, version=__version__)
        if not responder.start():
            responder = None

    # The first icon lookup can scan large icon themes. Warm it on a background
    # thread while uvicorn starts so the first phone does not sit on "Connecting…".
    def _warm_icons():
        try:
            cfgmod.public_view(cfg)
        except Exception:
            logging.getLogger("phonedeck").debug("icon warm-up failed", exc_info=True)
    threading.Thread(target=_warm_icons, name="phonedeck-icons", daemon=True).start()
    # PhoneDeck is LAN-only and does not sit behind a reverse proxy. Trusting forwarded
    # headers would let a client spoof a loopback address and reach the local admin API.
    try:
        import uvicorn

        uvicorn.run(app, host=host, port=port, log_level="info", proxy_headers=False,
                    forwarded_allow_ips=[])
    finally:
        if responder is not None:
            responder.stop()


if __name__ == "__main__":
    main()
