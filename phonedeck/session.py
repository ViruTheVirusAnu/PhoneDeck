"""One phone's WebSocket conversation (protocol v2).

Deliberately free of any web framework: it talks to an abstract socket with three methods
(receive_text, send_json, close), so all of the protocol logic can be tested without a server.

What it does for each connection:
  * authenticates the first message, then sends `ready` (config, heartbeat settings)
  * answers pings, and drops the connection after HEARTBEAT_TIMEOUT seconds of silence
  * runs press / media / volume / launch messages through the action registry, checks the device's
    capability, and answers with an ack (or a legacy error message when the phone sent no `rid`)
  * stops at once when the device is unpaired
"""
import asyncio
import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Callable

from . import protocol as P
from .errors import ActionError

log = logging.getLogger("phonedeck.session")
audit = logging.getLogger("phonedeck.audit")


class Disconnected(Exception):
    """The socket is gone (raised by socket adapters)."""


@dataclass
class Services:
    auth: Any
    connections: Any
    hub: Any
    registry: Any
    get_config: Callable[[], dict]
    public_view: Callable[[dict], dict]
    heartbeat_timeout: float = P.HEARTBEAT_TIMEOUT
    check_interval: float = 1.5     # how often a live connection re-checks it is still paired / alive
    auth_timeout: float = 5.0
    now: Callable[[], float] = time.monotonic
    host_name: str = ""                 # the laptop's name, shown on the phone
    version: str = ""
    on_presence: Any = None            # async callable(device_id): a phone connected or disconnected


class Session:
    ACTION_MESSAGES = ("press", "media", "volume", "launch")

    def __init__(self, sock, services):
        self.sock = sock
        self.s = services
        self.device_id = None
        self.last_seen = services.now()
        self._stop = asyncio.Event()

    # ---------- lifecycle ----------
    async def run(self):
        try:
            if not await self._handshake():
                return
            peer = getattr(self.sock, "peer", None)
            self.s.auth.touch(self.device_id, peer)
            self.s.connections.add(self.device_id, self.sock)
            watchdog = asyncio.create_task(self._watchdog())
            try:
                await self.sock.send_json({
                    "type": "ready", "protocol": P.PROTOCOL_VERSION,
                    "config": self.s.public_view(self.s.get_config()),
                    "heartbeat": {"interval": P.HEARTBEAT_INTERVAL, "timeout": self.s.heartbeat_timeout},
                    "host": self.s.host_name, "version": self.s.version,
                    "you": self.s.auth.get_device(self.device_id),
                })
                await self.s.hub.subscribe(self.sock)
                await self._presence()
                await self._read_loop()
            finally:
                watchdog.cancel()
                self.s.hub.unsubscribe(self.sock)
                self.s.connections.remove(self.device_id, self.sock)
                self.s.auth.touch(self.device_id, peer, force=True)
                await self._presence()
        except Disconnected:
            pass

    async def _handshake(self):
        try:
            first = json.loads(await asyncio.wait_for(self.sock.receive_text(), self.s.auth_timeout))
        except (asyncio.TimeoutError, ValueError, Disconnected):
            await self._close(P.CLOSE_POLICY)
            return False
        device_id = None
        if isinstance(first, dict) and first.get("type") == "auth":
            device_id = self.s.auth.verify(str(first.get("token", "")))
        if not device_id:
            await self._send({"type": "auth_failed"})
            await self._close(P.CLOSE_POLICY)
            return False
        self.device_id = device_id
        self.last_seen = self.s.now()
        return True

    async def _read_loop(self):
        while not self._stop.is_set():
            receive = asyncio.ensure_future(self.sock.receive_text())
            stop = asyncio.ensure_future(self._stop.wait())
            done, _ = await asyncio.wait({receive, stop}, return_when=asyncio.FIRST_COMPLETED)
            if receive not in done:
                receive.cancel()
                return
            stop.cancel()
            raw = receive.result()          # raises Disconnected when the phone is gone
            self.last_seen = self.s.now()
            try:
                msg = json.loads(raw)
            except ValueError:
                await self._close(P.CLOSE_BAD_DATA)
                return
            if not isinstance(msg, dict):
                continue
            if not self.s.auth.has_device(self.device_id):   # unpaired: never act on another message
                await self.s.connections.kick(self.sock)
                return
            await self._dispatch(msg)

    async def _watchdog(self):
        """Every check_interval: is this device still paired, and is the phone still talking to us?"""
        while True:
            await asyncio.sleep(self.s.check_interval)
            if not self.s.auth.has_device(self.device_id):
                await self.s.connections.kick(self.sock)
                self._stop.set()
                return
            if self.s.now() - self.last_seen > self.s.heartbeat_timeout:
                log.info("Heartbeat timeout for device %s", self.device_id)
                await self._close(P.CLOSE_HEARTBEAT)
                self._stop.set()
                return

    async def _presence(self):
        """Tell the server a phone connected or left, so open Devices screens can refresh."""
        if self.s.on_presence:
            try:
                await self.s.on_presence(self.device_id)
            except Exception:
                log.exception("Presence callback failed")

    # ---------- messages ----------
    async def _dispatch(self, msg):
        kind = msg.get("type")
        rid = msg.get("rid") if isinstance(msg.get("rid"), (int, str)) else None
        if kind == "ping":
            await self._send({"type": "pong", "rid": rid})
            return
        if kind not in self.ACTION_MESSAGES:
            await self._reply(rid, ActionError("Unknown message", "unknown_type"))
            return
        try:
            await self._run_action(*self._to_action(kind, msg))
            await self._reply(rid)
        except ActionError as e:
            audit.warning("device=%s message=%s refused: %s (%s)", self.device_id, kind, e, e.code)
            await self._reply(rid, e)
        except Exception:
            log.exception("Unexpected error handling %s", kind)
            await self._reply(rid, ActionError("Something went wrong on the laptop", "failed"))

    def _to_action(self, kind, msg):
        cfg = self.s.get_config()
        if kind == "press":
            button = next((b for b in cfg["buttons"] if b["id"] == msg.get("id")), None)
            if button is None:
                raise ActionError("That button no longer exists. Reload the page", "not_found")
            if button.get("confirm") and msg.get("confirmed") is not True:
                raise ActionError("This button needs confirmation", "confirm_required")
            return button["action"], f"button {button['id']}"
        if kind == "media":
            return {"type": "media", "value": msg.get("value")}, "media"
        if kind == "volume":
            if "level" in msg:
                return {"type": "volume_set", "level": msg["level"]}, "volume slider"
            return {"type": "volume", "value": msg.get("value")}, "volume"
        return {"type": "app", "value": msg.get("app")}, "launch"      # kind == "launch"

    async def _run_action(self, action, source):
        cfg = self.s.get_config()
        try:
            clean = self.s.registry.validate(action, cfg)
        except ValueError as e:
            raise ActionError(str(e), "bad_request")
        needed = self.s.registry.get(clean["type"]).cap
        if not self.s.auth.has_cap(self.device_id, needed):
            raise ActionError("This phone is not allowed to do that", "forbidden")
        await self.s.registry.execute(clean, cfg)
        audit.info("device=%s %s -> %s", self.device_id, source, clean)
        self.s.hub.poke()

    # ---------- sending ----------
    async def _reply(self, rid, error=None):
        if rid is not None:
            ack = {"type": "ack", "rid": rid, "ok": error is None}
            if error is not None:
                ack["error"] = {"code": error.code, "message": str(error)}
            await self._send(ack)
        elif error is not None:                      # V1-style message: failures arrive as plain errors
            await self._send({"type": "error", "message": str(error)})

    async def _send(self, data):
        try:
            await self.sock.send_json(data)
        except Disconnected:
            self._stop.set()

    async def _close(self, code):
        try:
            await self.sock.close(code)
        except Exception:
            pass
