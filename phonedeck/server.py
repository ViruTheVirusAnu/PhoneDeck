"""PhoneDeck server: REST for pairing and layout, one WebSocket for live control."""
import asyncio
import ipaddress
import json
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import actions, config as cfgmod, media, system
from .auth import Auth, PairingError

log = logging.getLogger("phonedeck")
WEB_DIR = Path(__file__).parent / "web"

# Docs pages are switched off: less surface to expose on your network.
app = FastAPI(title="PhoneDeck", docs_url=None, redoc_url=None, openapi_url=None)
auth = Auth(cfgmod.DEVICES_FILE)
state = {"cfg": cfgmod.load_config()}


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
    if not auth.verify(token):
        raise HTTPException(status_code=401, detail="Not paired")


def require_local(request: Request):
    """Pairing-code and revoke endpoints: only from this laptop, only from the CLI."""
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1") or request.headers.get("x-phonedeck-cli") != "1":
        raise HTTPException(status_code=403, detail="Run this from the laptop with the phonedeck command")


# ---------- REST ----------
@app.post("/api/pair")
async def pair(request: Request):
    body = await json_body(request)
    try:
        token = auth.pair(str(body.get("code", "")), str(body.get("name", "Phone"))[:40], request.client.host)
    except PairingError as e:
        return JSONResponse({"error": str(e)}, status_code=e.status)
    return {"token": token}


@app.put("/api/layout")
async def put_layout(request: Request):
    require_token(request)
    body = await json_body(request)
    try:
        clean = cfgmod.validate_layout(body, state["cfg"])
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    new_cfg = {**state["cfg"], **clean}
    cfgmod.save_config(new_cfg)  # backs up the previous file first
    state["cfg"] = new_cfg
    return {"config": cfgmod.public_view(new_cfg)}


@app.post("/api/local/pairing-code")
async def local_pairing_code(request: Request):
    require_local(request)
    code, ttl = auth.new_pairing_code()
    return {"code": code, "expires_in": ttl}


@app.post("/api/local/revoke-all")
async def local_revoke_all(request: Request):
    require_local(request)
    return {"revoked": auth.revoke_all()}


# ---------- WebSocket ----------
async def snapshot():
    cfg = state["cfg"]

    async def safe(coro):
        try:
            return await coro
        except system.ActionError:
            return None

    now_playing, volume = await asyncio.gather(safe(media.now_playing(cfg)), safe(system.get_volume()))
    return {"type": "state", "now_playing": now_playing, "volume": volume}


async def push_loop(ws: WebSocket, poke: asyncio.Event):
    last = None
    while True:
        snap = await snapshot()
        if snap != last:
            await ws.send_json(snap)
            last = snap
        try:
            await asyncio.wait_for(poke.wait(), timeout=1.5)
            await asyncio.sleep(0.15)  # let the player/mixer settle after an action
        except asyncio.TimeoutError:
            pass
        poke.clear()


async def handle(ws: WebSocket, msg: dict, poke: asyncio.Event):
    cfg = state["cfg"]
    try:
        kind = msg.get("type")
        if kind == "press":
            button = next((b for b in cfg["buttons"] if b["id"] == msg.get("id")), None)
            if not button:
                raise system.ActionError("That button no longer exists. Reload the page")
            if button.get("confirm") and msg.get("confirmed") is not True:
                raise system.ActionError("This button needs confirmation")
            await actions.execute(button["action"], cfg)
        elif kind == "media":
            await actions.execute({"type": "media", "value": msg.get("value")}, cfg)
        elif kind == "volume":
            if "level" in msg:
                await system.set_volume(msg["level"])
            else:
                await actions.execute({"type": "volume", "value": msg.get("value")}, cfg)
        elif kind == "launch":
            await actions.execute({"type": "app", "value": msg.get("app")}, cfg)
        else:
            raise system.ActionError("Unknown message")
        poke.set()
    except system.ActionError as e:
        await ws.send_json({"type": "error", "message": str(e)})
    except Exception:
        log.exception("Unexpected error handling %s", msg)
        await ws.send_json({"type": "error", "message": "Something went wrong on the laptop"})


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    if not is_lan(ws.client.host if ws.client else ""):
        await ws.close(code=1008)
        return
    await ws.accept()
    # Token travels in the first message, never in the URL, so it stays out of logs.
    try:
        first = json.loads(await asyncio.wait_for(ws.receive_text(), timeout=5))
    except (asyncio.TimeoutError, ValueError, WebSocketDisconnect):
        await ws.close(code=1008)
        return
    if not isinstance(first, dict) or first.get("type") != "auth" or not auth.verify(str(first.get("token", ""))):
        await ws.send_json({"type": "auth_failed"})
        await ws.close(code=1008)
        return

    await ws.send_json({"type": "ready", "config": cfgmod.public_view(state["cfg"])})
    poke = asyncio.Event()
    pusher = asyncio.create_task(push_loop(ws, poke))
    try:
        while True:
            msg = json.loads(await ws.receive_text())
            if isinstance(msg, dict):
                await handle(ws, msg, poke)
    except (WebSocketDisconnect, ValueError):
        pass
    finally:
        pusher.cancel()


# Static dashboard last, so it never shadows the routes above.
app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
