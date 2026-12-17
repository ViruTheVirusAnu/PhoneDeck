"""PhoneDeck server: thin web layer. Protocol logic lives in session.py, state polling in hub.py."""
import asyncio
import ipaddress
import logging
import mimetypes
import os
import socket
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__
from . import actions  # noqa: F401  (importing it binds the built-in action handlers)
from . import activewindow, art, clipboard, config as cfgmod, discovery, fans, icons, media, mixpresets, mixer, outputs, soundboard, system
from . import protocol
from .auth import Auth, PairingError
from .errors import ActionError
from .connections import Connections
from .hub import StateHub
from .registry import REGISTRY
from .session import Disconnected, Services, Session
from .toggles import ToggleStore

log = logging.getLogger("phonedeck")
WEB_DIR = Path(__file__).parent / "web"
mimetypes.add_type("text/javascript", ".js")   # browsers refuse ES modules served with any other type; don't trust system tables

# Docs pages are switched off: less surface to expose on your network.
app = FastAPI(title="PhoneDeck", docs_url=None, redoc_url=None, openapi_url=None)
state = {"cfg": cfgmod.load_config()}
auth = Auth(cfgmod.DEVICES_FILE)
connections = Connections()
toggles = ToggleStore()


def has_page_triggers(cfg):
    """True when at least one deck page has context triggers."""
    pages = cfg.get("pages") if isinstance(cfg, dict) else None
    return any(isinstance(page, dict) and page.get("match") for page in pages or [])


async def poll_active_window():
    """Query the focused window only when a page actually uses triggers.

    Skipping the query otherwise keeps the state hub from spawning helper
    processes for installs that never use context pages.
    """
    if not has_page_triggers(state["cfg"]):
        return None
    return await activewindow.get_active_window()


async def poll_toggles():
    """Shared two-state key state. In memory only; a restart resets it to state 1."""
    return toggles.snapshot(state["cfg"])


async def poll_now_playing():
    """Publish an opaque same-origin art URL; phones never fetch external MPRIS URLs."""
    np = await media.now_playing(state["cfg"])
    raw = np.get("art") if isinstance(np, dict) else ""
    url = art.public_url(raw) if raw else ""
    np["art"] = url
    return np


hub = StateHub({
    "now_playing": poll_now_playing,
    "volume": system.get_volume,
    "system_stats": system.get_system_stats,
    "active_window": poll_active_window,
    "toggles": poll_toggles,
})


async def devices_changed(*_):
    """Tell every connected phone the device list changed. Carries no data: phones re-ask if they care."""
    await connections.broadcast({"type": "devices_changed"})


services = Services(auth=auth, connections=connections, hub=hub, registry=REGISTRY,
                    get_config=lambda: state["cfg"], public_view=cfgmod.public_view,
                    host_name=os.environ.get("PHONEDECK_HOST_NAME") or socket.gethostname(),
                    version=__version__, on_presence=devices_changed, toggles=toggles)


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
    return security_headers(response, request)


def security_headers(response, request):
    """Keep WebSocket and image loading on this laptop: no wildcard outbound destinations."""
    headers = getattr(request, "headers", {}) or {}
    host = headers.get("host", "") if hasattr(headers, "get") else ""
    url = getattr(request, "url", None)
    scheme = "wss" if getattr(url, "scheme", "http") == "https" else "ws"
    ws_source = f"{scheme}://{host}" if host else "'self'"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        f"img-src 'self' data:; connect-src 'self' {ws_source}; font-src 'self'"
    )
    if not getattr(url, "path", "").startswith("/api"):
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


def require_cap(request: Request, cap: str, detail: str):
    device_id = require_token(request)
    if not auth.has_cap(device_id, cap):
        raise HTTPException(status_code=403, detail=detail)
    return device_id


def require_manage(request: Request):
    return require_cap(request, "manage",
                       "This phone is not allowed to manage applications or commands")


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
    toggles.sync(new_cfg)
    view = cfgmod.public_view(new_cfg)
    await connections.broadcast({"type": "config", "config": view})  # other phones update live
    return {"config": view}


# ---------- Apps and Commands Manager ----------
def app_api_view(app):
    """Manager payload: keep argv, add a displayable icon URL when one exists."""
    view = dict(app)
    url = icons.icon_url_for_app(app)
    if url:
        view["icon_url"] = url
    return view


@app.get("/api/apps")
async def list_apps(request: Request):
    require_manage(request)
    return {"apps": [app_api_view(a) for a in state["cfg"]["apps"]]}


@app.post("/api/apps", status_code=201)
async def create_app(request: Request):
    require_manage(request)
    body = await json_body(request)
    try:
        new_cfg, clean = cfgmod.add_app(state["cfg"], body)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    cfgmod.save_config(new_cfg)
    state["cfg"] = new_cfg
    toggles.sync(new_cfg)
    view = cfgmod.public_view(new_cfg)
    await connections.broadcast({"type": "config", "config": view})
    return {"ok": True, "app": clean, "config": view}


@app.put("/api/apps/{app_id}")
@app.patch("/api/apps/{app_id}")
async def update_app(app_id: str, request: Request):
    require_manage(request)
    body = await json_body(request)
    try:
        new_cfg, clean = cfgmod.update_app(state["cfg"], app_id, body)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"No application has id '{app_id}'")
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    cfgmod.save_config(new_cfg)
    state["cfg"] = new_cfg
    toggles.sync(new_cfg)
    view = cfgmod.public_view(new_cfg)
    await connections.broadcast({"type": "config", "config": view})
    return {"ok": True, "app": clean, "config": view}


@app.delete("/api/apps/{app_id}")
async def delete_app(app_id: str, request: Request):
    require_manage(request)
    try:
        new_cfg, deleted = cfgmod.delete_app(state["cfg"], app_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"No application has id '{app_id}'")
    cfgmod.save_config(new_cfg)
    state["cfg"] = new_cfg
    toggles.sync(new_cfg)
    view = cfgmod.public_view(new_cfg)
    await connections.broadcast({"type": "config", "config": view})
    return {"ok": True, "deleted": app_id, "config": view}


@app.get("/api/apps/discovered")
async def list_discovered_apps(request: Request, refresh: bool = False):
    require_token(request)
    apps = discovery.discover_applications(
        force_refresh=refresh, include_hidden=True, include_unavailable=True)
    for app in apps:
        # icon_raw is the original Icon= value, which is what Add should persist.
        if app.get("icon_raw"):
            app["icon_ref"] = app["icon_raw"]
        url = icons.icon_url_for_app(app)
        if url:
            app["icon_url"] = url
    return {"apps": apps}


@app.post("/api/apps/discovered/{app_id}/launch")
async def launch_discovered_app(app_id: str, request: Request):
    # A discovered .desktop file is not in the deck allowlist. Starting one is an admin action.
    require_manage(request)
    app = discovery.get_discovered_app(app_id)
    if app is None:
        raise HTTPException(status_code=404, detail=f"No discovered application has id '{app_id}'")
    if app.get("available") is False:
        exe = app["argv"][0] if app.get("argv") else "The program"
        return JSONResponse(
            {"error": f"'{exe}' was not found on the laptop. Install it, rescan, or edit the app entry."},
            status_code=409)
    try:
        await system.launch(app["argv"])
    except ActionError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return {"ok": True, "launched": app_id}


@app.get("/api/commands/templates")
async def list_command_templates(request: Request):
    require_token(request)
    return {"templates": discovery.get_command_templates()}


@app.get("/api/commands")
async def list_commands(request: Request):
    require_manage(request)
    return {"commands": state["cfg"]["commands"]}


@app.post("/api/commands", status_code=201)
async def create_command(request: Request):
    require_manage(request)
    body = await json_body(request)
    try:
        new_cfg, clean = cfgmod.add_command(state["cfg"], body)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    cfgmod.save_config(new_cfg)
    state["cfg"] = new_cfg
    toggles.sync(new_cfg)
    view = cfgmod.public_view(new_cfg)
    await connections.broadcast({"type": "config", "config": view})
    return {"ok": True, "command": clean, "config": view}


@app.put("/api/commands/{command_id}")
@app.patch("/api/commands/{command_id}")
async def update_command(command_id: str, request: Request):
    require_manage(request)
    body = await json_body(request)
    try:
        new_cfg, clean = cfgmod.update_command(state["cfg"], command_id, body)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"No command has id '{command_id}'")
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    cfgmod.save_config(new_cfg)
    state["cfg"] = new_cfg
    toggles.sync(new_cfg)
    view = cfgmod.public_view(new_cfg)
    await connections.broadcast({"type": "config", "config": view})
    return {"ok": True, "command": clean, "config": view}


@app.delete("/api/commands/{command_id}")
async def delete_command(command_id: str, request: Request):
    require_manage(request)
    try:
        new_cfg, deleted = cfgmod.delete_command(state["cfg"], command_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"No command has id '{command_id}'")
    cfgmod.save_config(new_cfg)
    state["cfg"] = new_cfg
    toggles.sync(new_cfg)
    view = cfgmod.public_view(new_cfg)
    await connections.broadcast({"type": "config", "config": view})
    return {"ok": True, "deleted": command_id, "config": view}


# ---------- System Telemetry, Soundboard & Backups ----------
@app.get("/api/system/stats")
async def system_stats(request: Request):
    require_token(request)
    return {"stats": await system.get_system_stats()}


FAN_DISABLED = "Fan control is disabled for this phone. Ask on the laptop with: phonedeck allow <id> thermal"


@app.post("/api/fans/mode")
async def set_fan_mode(request: Request):
    """Switch the HP fan between the only two safe modes: automatic or maximum."""
    device_id = require_cap(request, "thermal", FAN_DISABLED)
    body = await json_body(request)
    mode = str(body.get("mode", "")).strip().lower()
    if mode not in ("auto", "max"):
        raise HTTPException(status_code=400, detail="Fan mode must be 'auto' or 'max'")
    try:
        result = await fans.set_mode(mode)
    except ActionError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    log.info("Fan mode %s set from device %s", mode, device_id)
    return {"ok": True, "mode": result.get("mode"), "fan_control": result}


# ---------- audio output devices ----------
OUTPUT_DISABLED = "This phone is not allowed to switch the laptop's audio output"


@app.get("/api/outputs")
async def list_outputs(request: Request):
    require_cap(request, "deck", OUTPUT_DISABLED)
    return await outputs.status()


@app.post("/api/outputs/default")
async def set_default_output(request: Request):
    require_cap(request, "deck", OUTPUT_DISABLED)
    body = await json_body(request)
    try:
        chosen = await outputs.set_default(body.get("id"))
    except ActionError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    log.info("Audio output switched to %s (%s)", chosen.get("name"), chosen.get("id"))
    return {"ok": True, "output": chosen}


# ---------- per-app volume mixer ----------
MIXER_DISABLED = "This phone is not allowed to control app volumes"


def _commit_config(new_cfg):
    """Persist a config change made by an API endpoint and tell every phone."""
    cfgmod.save_config(new_cfg)
    state["cfg"] = new_cfg
    toggles.sync(new_cfg)
    return cfgmod.public_view(new_cfg)


@app.get("/api/mixer")
async def list_mixer(request: Request):
    require_cap(request, "deck", MIXER_DISABLED)
    streams = await mixer.list_streams()
    for stream in streams:
        stream["icon_url"] = (icons.icon_url(stream.get("app"))
                              or icons.icon_url((stream.get("name") or "").lower()))
    return {"available": mixer.available(), "reason": mixer.availability_reason(),
            "tools": mixer.tool_status(), "streams": streams}


@app.post("/api/mixer/{stream_id}/volume")
async def set_mixer_volume(stream_id: str, request: Request):
    require_cap(request, "deck", MIXER_DISABLED)
    body = await json_body(request)
    try:
        level = await mixer.set_stream_volume(stream_id, body.get("level"))
    except ActionError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return {"ok": True, "level": level}


@app.post("/api/mixer/{stream_id}/mute")
async def set_mixer_mute(stream_id: str, request: Request):
    require_cap(request, "deck", MIXER_DISABLED)
    body = await json_body(request)
    try:
        muted = await mixer.set_stream_mute(stream_id, body.get("muted"))
    except ActionError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return {"ok": True, "muted": muted}


@app.post("/api/mixer/solo/{stream_id}")
async def solo_mixer_stream(stream_id: str, request: Request):
    require_cap(request, "deck", MIXER_DISABLED)
    try:
        sid = await mixer.solo_stream(stream_id)
    except ActionError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return {"ok": True, "id": sid}


@app.post("/api/mixer/mute-all")
async def mute_all_mixer_streams(request: Request):
    require_cap(request, "deck", MIXER_DISABLED)
    body = await json_body(request)
    try:
        count = await mixer.set_all_muted(body.get("muted"))
    except ActionError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return {"ok": True, "streams": count}


# ---------- mixer scenes (saved per-app mixes) ----------
@app.get("/api/mixer/presets")
async def list_mix_presets(request: Request):
    require_cap(request, "deck", MIXER_DISABLED)
    return {"presets": mixpresets.public(state["cfg"])}


@app.post("/api/mixer/presets", status_code=201)
async def save_mix_preset(request: Request):
    require_manage(request)
    body = await json_body(request)
    streams = await mixer.list_streams(force=True)
    try:
        new_cfg, preset = mixpresets.save(state["cfg"], body.get("name"), streams)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    view = _commit_config(new_cfg)
    await connections.broadcast({"type": "config", "config": view})
    return {"ok": True, "preset": preset, "presets": mixpresets.public(new_cfg)}


@app.post("/api/mixer/presets/{preset_id}/apply")
async def apply_mix_preset(preset_id: str, request: Request):
    require_cap(request, "deck", MIXER_DISABLED)
    preset = mixpresets.find(state["cfg"], preset_id)
    if not preset:
        raise HTTPException(status_code=404, detail="No scene has that id")
    try:
        applied = await mixer.apply_preset(preset)
    except ActionError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return {"ok": True, "applied": applied}


@app.delete("/api/mixer/presets/{preset_id}")
async def delete_mix_preset(preset_id: str, request: Request):
    require_manage(request)
    try:
        new_cfg, _ = mixpresets.delete(state["cfg"], preset_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="No scene has that id")
    view = _commit_config(new_cfg)
    await connections.broadcast({"type": "config", "config": view})
    return {"ok": True, "presets": mixpresets.public(new_cfg)}


@app.get("/api/clipboard")
async def read_clipboard(request: Request):
    """Copy FROM the laptop. Needs the 'input' capability (off by default)."""
    require_cap(request, "input", "Clipboard access is disabled for this phone. Ask on the laptop with: phonedeck allow <id> input")
    return {"text": await clipboard.get_text()}


@app.post("/api/clipboard")
async def write_clipboard(request: Request):
    """Send text TO the laptop clipboard. Needs the 'input' capability (off by default)."""
    require_cap(request, "input", "Clipboard access is disabled for this phone. Ask on the laptop with: phonedeck allow <id> input")
    body = await json_body(request)
    try:
        length = await clipboard.set_text(body.get("text"))
    except ActionError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return {"ok": True, "length": length}


@app.get("/api/sounds")
async def list_sounds(request: Request):
    require_token(request)
    return {"sounds": soundboard.list_sounds()}


@app.post("/api/sounds/{sound_id}/play")
async def play_sound_endpoint(sound_id: str, request: Request):
    require_token(request)
    await soundboard.play_sound(sound_id)
    return {"ok": True, "played": sound_id}


@app.get("/api/backup")
async def export_backup(request: Request):
    require_manage(request)
    return {
        "version": state["cfg"].get("version", 2),
        "exported_at": int(time.time()),
        "config": state["cfg"],
    }


@app.post("/api/restore")
async def restore_backup(request: Request):
    require_manage(request)
    body = await json_body(request)
    incoming_cfg = body.get("config") if (isinstance(body, dict) and "config" in body) else body
    if not isinstance(incoming_cfg, dict):
        raise HTTPException(status_code=400, detail="Invalid backup file payload")
    try:
        # Never let an imported file put an invalid config into the running server.
        migrated = cfgmod.validate_config(cfgmod.migrations.migrate(incoming_cfg)[0])
    except (cfgmod.ConfigError, ValueError, TypeError, KeyError) as e:
        raise HTTPException(status_code=400, detail=f"Invalid backup: {e}")
    migrated["layout_rev"] = state["cfg"].get("layout_rev", 1) + 1
    cfgmod.save_config(migrated)
    state["cfg"] = migrated
    toggles.sync(migrated)
    view = cfgmod.public_view(migrated)
    await connections.broadcast({"type": "config", "config": view})
    return {"ok": True, "config": view}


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


MAX_TOTAL_SOCKETS = 32


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    if not is_lan(ws.client.host if ws.client else ""):
        await ws.close(code=protocol.CLOSE_POLICY)
        return
    if services.connections.count() >= MAX_TOTAL_SOCKETS:
        await ws.close(code=protocol.CLOSE_POLICY)      # a connection storm must not exhaust the laptop
        return
    await ws.accept()
    await Session(StarletteSocket(ws), services).run()


@app.post("/api/icons", status_code=201)
async def upload_icon(request: Request):
    """Store a phone-cropped PNG icon and return its opaque custom reference."""
    require_token(request)
    limit = icons.MAX_CUSTOM_ICON_BYTES
    declared = request.headers.get("content-length")
    if declared:
        try:
            if int(declared) > limit:
                return JSONResponse({"error": f"Icon image must be {limit // 1024} KB or smaller"},
                                    status_code=413)
        except ValueError:
            pass
    try:
        body = await request.body()
    except Exception:
        return JSONResponse({"error": "Could not read the icon image"}, status_code=400)
    if len(body) > limit:
        return JSONResponse({"error": f"Icon image must be {limit // 1024} KB or smaller"},
                            status_code=413)
    try:
        ref = icons.save_custom_icon(body)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    url = icons.icon_url(ref)
    if not url:
        raise HTTPException(status_code=500, detail="Could not store the uploaded icon")
    return {"ref": ref, "url": url}


@app.get("/api/art/{art_id}")
async def get_art_file(art_id: str):
    """Serve bounded, signature-checked album art by opaque id (same-origin CSP safe)."""
    found = art.get(art_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Art not found")
    data, media_type = found
    return Response(content=data, media_type=media_type,
                    headers={"Cache-Control": "public, max-age=600, immutable",
                             "ETag": f'"{art_id}"'})


@app.get("/api/icons/{icon_id}")
async def get_icon_file(icon_id: str):
    """Serve a resolved icon by opaque id.

    Phones load these with <img src>, which cannot attach the bearer token; the
    id is unguessable, only previously resolved files are served, and the LAN
    guard still rejects non-private clients.
    """
    found = icons.get_icon(icon_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Icon not found")
    path, media_type = found
    return FileResponse(path, media_type=media_type,
                        headers={"Cache-Control": "public, max-age=86400, immutable",
                                 "ETag": f'"{icon_id}"'})


# Static dashboard last, so it never shadows the routes above.
app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
