"""PhoneDeck server: thin web layer. Protocol logic lives in session.py, state polling in hub.py."""
import asyncio
import ipaddress
import logging
import mimetypes
import socket
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from . import actions  # noqa: F401  (importing it binds the built-in action handlers)
from . import config as cfgmod, media, system
from . import protocol
from .auth import Auth, PairingError
from .connections import Connections
from .hub import StateHub
from .registry import REGISTRY
from .session import Disconnected, Services, Session

log = logging.getLogger("phonedeck")
WEB_DIR = Path(__file__).parent / "web"
mimetypes.add_type("text/javascript", ".js")   # browsers refuse ES modules served with any other type; don't trust system tables

# Docs pages are switched off: less surface to expose on your network.
app = FastAPI(title="PhoneDeck", docs_url=None, redoc_url=None, openapi_url=None)
state = {"cfg": cfgmod.load_config()}
auth = Auth(cfgmod.DEVICES_FILE)
connections = Connections()
hub = StateHub({
    "now_playing": lambda: media.now_playing(state["cfg"]),
    "volume": system.get_volume,
})


async def devices_changed(*_):
    """Tell every connected phone the device list changed. Carries no data: phones re-ask if they care."""
    await connections.broadcast({"type": "devices_changed"})


services = Services(auth=auth, connections=connections, hub=hub, registry=REGISTRY,
                    get_config=lambda: state["cfg"], public_view=cfgmod.public_view,
                    host_name=socket.gethostname(), version=__version__, on_presence=devices_changed)


# ---------- network guard ----------
def is_lan(host):
    """Only private-network, loopback and link-local clients are served."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_private or ip.is_loopback or ip.is_link_local


@app.middleware("http")
async def guard(request: Request, call_next):
    if not is_lan(request.client.host if request.client else ""):
        return JSONResponse({"error": "Local network only"}, status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: https:; connect-src 'self' ws: wss:; font-src 'self'"
    )
    if not request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-cache"
    return response


# ---------- helpers ----------
async def json_body(request: Request):
    try:
        body = await request.json()
    except Exception:
        return {}
    return body if isinstance(body, dict) else {}


def require_token(request: Request):
    header = request.headers.get("authorization", "")
    token = header[7:] if header.lower().startswith("bearer ") else ""
    device_id = auth.verify(token)
    if not device_id:
        raise HTTPException(status_code=401, detail="Not paired")
    return device_id


def require_local(request: Request):
    """Pairing-code, device and revoke endpoints: only from this laptop, only from the CLI."""
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1") or request.headers.get("x-phonedeck-cli") != "1":
        raise HTTPException(status_code=403, detail="Run this from the laptop with the phonedeck command")


# ---------- REST ----------
@app.get("/api/health")
async def health():
    return {"ok": True, "protocol": protocol.PROTOCOL_VERSION}


@app.post("/api/pair")
async def pair(request: Request):
    body = await json_body(request)
    ip = request.client.host
    try:
        token = auth.pair(str(body.get("code", "")), str(body.get("name", "Phone"))[:40], ip)
    except PairingError as e:
        log.warning("Pairing refused for %s: %s", ip, e)
        return JSONResponse({"error": str(e)}, status_code=e.status)
    log.info("Paired a new device from %s", ip)
    await devices_changed()
    return {"token": token}


@app.put("/api/layout")
async def put_layout(request: Request):
    require_token(request)
    body = await json_body(request)
    cfg = state["cfg"]
    if "rev" in body and body["rev"] != cfg["layout_rev"]:
        return JSONResponse({"error": "The deck was changed on another phone. It has been reloaded.",
                             "config": cfgmod.public_view(cfg)}, status_code=409)
    try:
        clean = cfgmod.validate_layout(body, cfg)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    new_cfg = {**cfg, **clean, "layout_rev": cfg["layout_rev"] + 1}
    cfgmod.save_config(new_cfg)  # backs up the previous file first
    state["cfg"] = new_cfg
    view = cfgmod.public_view(new_cfg)
    await connections.broadcast({"type": "config", "config": view})  # other phones update live
    return {"config": view}


@app.delete("/api/devices/me")
async def unpair_me(request: Request):
    """The phone's own Unpair button: revoke this phone's token and cut its connections."""
    device_id = require_token(request)
    auth.revoke(device_id)
    await connections.close_device(device_id)
    log.info("Device %s unpaired itself", device_id)
    await devices_changed()
    return {"revoked": True}


def authorize_target(me, target_id):
    """A phone may act on itself. Acting on any other phone needs the 'manage' capability."""
    if target_id != me and not auth.has_cap(me, "manage"):
        raise HTTPException(status_code=403, detail="This phone is not allowed to manage other devices")


@app.get("/api/devices")
async def list_devices(request: Request):
    """Without 'manage' a phone only ever sees itself. Tokens and hashes are never included."""
    me = require_token(request)
    can_manage = auth.has_cap(me, "manage")
    visible = auth.list_devices() if can_manage else [auth.get_device(me)]
    return {"you": me, "can_manage": can_manage,
            "devices": [{**d, "online": connections.count(d["id"]) > 0} for d in visible]}


@app.patch("/api/devices/{device_id}")
async def rename_device(device_id: str, request: Request):
    me = require_token(request)
    authorize_target(me, device_id)
    body = await json_body(request)
    try:
        found = auth.rename(device_id, body.get("name", ""))
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    if not found:
        raise HTTPException(status_code=404, detail="No paired device has that id")
    await devices_changed()
    return {"ok": True}


@app.delete("/api/devices/{device_id}")
async def revoke_device(device_id: str, request: Request):
    me = require_token(request)
    authorize_target(me, device_id)
    if not auth.revoke(device_id):
        raise HTTPException(status_code=404, detail="No paired device has that id")
    await connections.close_device(device_id)        # its open connections end immediately
    log.info("Device %s revoked by device %s", device_id, me)
    await devices_changed()
    return {"revoked": True}


@app.post("/api/devices/pairing-code")
async def phone_pairing_code(request: Request):
    me = require_token(request)
    if not auth.has_cap(me, "manage"):
        raise HTTPException(status_code=403, detail="This phone is not allowed to create pairing codes")
    code, ttl = auth.new_pairing_code()
    log.info("Pairing code created from device %s", me)
    return {"code": code, "expires_in": ttl}


@app.post("/api/local/pairing-code")
async def local_pairing_code(request: Request):
    require_local(request)
    code, ttl = auth.new_pairing_code()
    return {"code": code, "expires_in": ttl}


@app.get("/api/local/devices")
async def local_devices(request: Request):
    require_local(request)
    return {"devices": auth.list_devices()}


@app.post("/api/local/devices/{device_id}/caps")
async def local_set_cap(device_id: str, request: Request):
    require_local(request)
    body = await json_body(request)
    try:
        found = auth.set_cap(device_id, str(body.get("cap", "")), bool(body.get("enabled")))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not found:
        raise HTTPException(status_code=404, detail="No paired device has that id")
    log.info("Capability %s %s for device %s", body.get("cap"), "enabled" if body.get("enabled") else "disabled", device_id)
    await devices_changed()
    return {"ok": True}


@app.post("/api/local/revoke/{device_id}")
async def local_revoke(device_id: str, request: Request):
    require_local(request)
    if not auth.revoke(device_id):
        raise HTTPException(status_code=404, detail="No paired device has that id")
    await connections.close_device(device_id)
    log.info("Device %s revoked from the laptop", device_id)
    await devices_changed()
    return {"revoked": True}


@app.post("/api/local/revoke-all")
async def local_revoke_all(request: Request):
    require_local(request)
    count = auth.revoke_all()
    await connections.close_all()
    log.info("All %s device(s) revoked from the laptop", count)
    await devices_changed()
    return {"revoked": count}


# ---------- WebSocket ----------
class StarletteSocket:
    """Gives session.py the three-method socket it expects, on top of Starlette's WebSocket."""

    def __init__(self, ws: WebSocket):
        self._ws = ws
        self.peer = ws.client.host if ws.client else None   # the phone's address, shown as "last seen from"
        self._send_lock = asyncio.Lock()  # the hub and the session may send at the same moment

    async def receive_text(self):
        try:
            return await self._ws.receive_text()
        except (WebSocketDisconnect, RuntimeError):
            raise Disconnected()

    async def send_json(self, data):
        try:
            async with self._send_lock:
                await self._ws.send_json(data)
        except Exception:
            raise Disconnected()

    async def close(self, code=1000):
        try:
            await self._ws.close(code=code)
        except Exception:
            pass


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    if not is_lan(ws.client.host if ws.client else ""):
        await ws.close(code=protocol.CLOSE_POLICY)
        return
    await ws.accept()
    await Session(StarletteSocket(ws), services).run()


# Static dashboard last, so it never shadows the routes above.
app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
