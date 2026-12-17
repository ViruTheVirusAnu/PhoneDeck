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
import contextlib
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from . import levels
from . import protocol as P
from .errors import ActionError
from .toggles import ToggleStore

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
    max_sockets: int = 4               # per-phone limit: a burst of tabs cannot exhaust the server
    toggles: ToggleStore = field(default_factory=ToggleStore)  # shared two-state key state


class Session:
    ACTION_MESSAGES = ("press", "media", "volume", "launch", "sound", "macro")
    MAX_PENDING_ACTIONS = 16

    def __init__(self, sock, services):
        self.sock = sock
        self.s = services
        self.device_id = None
        self.last_seen = services.now()
        self._stop = asyncio.Event()
        self._levels_on = False
        self._levels_task = None
        self._action_lock = asyncio.Lock()     # actions keep their order without blocking reads
        self._action_tasks = set()             # long macros must not starve heartbeats

    # ---------- lifecycle ----------
    async def run(self):
        try:
            if not await self._handshake():
                return
            peer = getattr(self.sock, "peer", None)
            self.s.auth.touch(self.device_id, peer)
            if self.s.connections.count(self.device_id) >= self.s.max_sockets:
                await self.sock.send_json({"type": "error", "error": {
                    "code": "too_many_sessions", "message": "Too many open sessions for this phone"}})
                await self.sock.close(P.CLOSE_POLICY)
                return
            self.s.connections.add(self.device_id, self.sock)
            watchdog = asyncio.create_task(self._watchdog())
            try:
                # Icon resolution can be slow on the very first connection (theme scans).
                # Build the view in a worker thread so the event loop keeps serving.
                config_view = await asyncio.to_thread(self.s.public_view, self.s.get_config())
                await self.sock.send_json({
                    "type": "ready", "protocol": P.PROTOCOL_VERSION,
                    "config": config_view,
                    "heartbeat": {"interval": P.HEARTBEAT_INTERVAL, "timeout": self.s.heartbeat_timeout},
                    "host": self.s.host_name, "version": self.s.version,
                    "you": self.s.auth.get_device(self.device_id),
                })
                await self.s.hub.subscribe(self.sock)
                await self._presence()
                await self._read_loop()
            finally:
                watchdog.cancel()
                for task in list(self._action_tasks):
                    task.cancel()
                if self._action_tasks:
                    await asyncio.gather(*self._action_tasks, return_exceptions=True)
                await self._stop_levels()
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
        if kind == "levels":                    # Party mode: turn the audio-level stream on or off
            if not self.s.auth.has_cap(self.device_id, "deck"):
                await self._reply(rid, ActionError("This phone is not allowed to do that", "forbidden"))
                return
            on = msg.get("on")
            if not isinstance(on, bool):
                await self._reply(rid, ActionError("levels needs on:true or on:false", "bad_request"))
                return
            await self._set_levels(on)
            await self._reply(rid)
            return
        if kind not in self.ACTION_MESSAGES:
            await self._reply(rid, ActionError("Unknown message", "unknown_type"))
            return
        if len(self._action_tasks) >= self.MAX_PENDING_ACTIONS:
            await self._reply(rid, ActionError("The laptop is still running earlier actions", "busy"))
            return
        task = asyncio.create_task(self._run_action_message(kind, msg, rid))
        self._action_tasks.add(task)
        task.add_done_callback(self._action_tasks.discard)

    async def _run_action_message(self, kind, msg, rid):
        """Run actions off the read loop. A multi-action delay must not look like a dead phone."""
        async with self._action_lock:
            try:
                action, source, button = self._to_action(kind, msg)
                if button is not None and action.get("type") == "toggle":
                    await self._run_toggle(button, action, source, msg)
                else:
                    await self._run_action(action, source, msg=msg)
                await self._reply(rid)
            except ActionError as e:
                audit.warning("device=%s message=%s refused: %s (%s)", self.device_id, kind, e, e.code)
                await self._reply(rid, e)
            except asyncio.CancelledError:
                raise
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
            return button["action"], f"button {button['id']}", button
        if kind == "media":
            return {"type": "media", "value": msg.get("value")}, "media", None
        if kind == "volume":
            if "level" in msg:
                return {"type": "volume_set", "level": msg["level"]}, "volume slider", None
            return {"type": "volume", "value": msg.get("value")}, "volume", None
        if kind == "sound":
            return {"type": "sound", "value": msg.get("value") or msg.get("sound")}, "sound", None
        if kind == "macro":
            return {"type": "macro", "steps": msg.get("steps", [])}, "macro", None
        if "command" in msg:
            return {"type": "command", "value": msg.get("command")}, "launch command", None
        return {"type": "app", "value": msg.get("app")}, "launch", None      # kind == "launch"

    @staticmethod
    def _action_keys(action):
        """Identifiers a 'confirm before running' button protects (type, value pairs)."""
        if not isinstance(action, dict):
            return set()
        kind = action.get("type")
        if kind in ("app", "command", "sound"):
            return {(kind, action.get("value"))}
        if kind == "macro":
            keys = set()
            for step in action.get("steps", []):
                keys |= Session._action_keys(step.get("action") if isinstance(step, dict) else None)
            return keys
        if kind == "toggle":
            keys = set()
            for state in action.get("states", []):
                keys |= Session._action_keys(state.get("action") if isinstance(state, dict) else None)
            return keys
        return set()

    def _needs_confirmation(self, action, cfg):
        """Apply the confirm flag to every route into an action, not just button presses."""
        keys = self._action_keys(action)
        if not keys:
            return False
        return any(b.get("confirm") and self._action_keys(b.get("action")) & keys
                   for b in cfg.get("buttons", []) if isinstance(b, dict))

    def _caps_needed(self, action, cfg):
        """A macro or toggle needs every capability its individual actions need."""
        if not isinstance(action, dict):
            return set()
        kind = action.get("type")
        entry = self.s.registry.get(kind) if isinstance(kind, str) else None
        caps = {entry.cap} if entry else set()
        if kind in ("app", "command"):
            allowed = {e.get("id") for e in cfg.get("apps" if kind == "app" else "commands", [])}
            if action.get("value") not in allowed:
                caps.add("manage")   # discovered apps/templates are not in the deck allowlist
        if kind == "macro":
            for step in action.get("steps", []):
                caps |= self._caps_needed(step.get("action") if isinstance(step, dict) else None, cfg)
        if kind == "toggle":
            for state in action.get("states", []):
                caps |= self._caps_needed(state.get("action") if isinstance(state, dict) else None, cfg)
        return caps

    async def _run_toggle(self, button, action, source, msg):
        """Run the next state and update the shared state only after it succeeds."""
        cfg = self.s.get_config()
        try:
            clean = self.s.registry.validate(action, cfg)
        except ValueError as e:
            raise ActionError(str(e), "bad_request")
        states = clean.get("states")
        if clean.get("type") != "toggle" or not isinstance(states, list) or len(states) != 2:
            raise ActionError("That button is not a valid toggle", "bad_request")
        if not self.s.auth.has_device(self.device_id):
            raise ActionError("This phone is no longer paired", "revoked")
        async with self.s.toggles.lock:
            new_state = 1 - self.s.toggles.state(button["id"])
            selected = states[new_state]["action"]
            await self._run_action(selected, f"{source} state {new_state + 1}", msg=msg)
            self.s.toggles.set(button["id"], new_state)
            self.s.hub.poke()

    async def _run_action(self, action, source, msg=None):
        cfg = self.s.get_config()
        try:
            clean = self.s.registry.validate(action, cfg)
        except ValueError as e:
            raise ActionError(str(e), "bad_request")
        if clean.get("type") == "widget":
            raise ActionError("Widget keys only show live information", "bad_request")
        if not self.s.auth.has_device(self.device_id):
            raise ActionError("This phone is no longer paired", "revoked")
        if self._needs_confirmation(clean, cfg) and (msg or {}).get("confirmed") is not True:
            raise ActionError("This action needs confirmation", "confirm_required")
        for needed in self._caps_needed(clean, cfg):
            if not self.s.auth.has_cap(self.device_id, needed):
                raise ActionError("This phone is not allowed to do that", "forbidden")
        await self.s.registry.execute(clean, cfg)
        audit.info("device=%s %s -> %s", self.device_id, source, clean)
        self.s.hub.poke()

    # ---------- party mode audio levels ----------
    async def _set_levels(self, on):
        if on == self._levels_on:
            return
        if not on:
            await self._stop_levels()
            return
        self._levels_on = True
        levels.source.acquire()              # ref-counted: one capture for every phone in Party mode
        task = asyncio.create_task(self._levels_loop())
        self._levels_task = task
        task.add_done_callback(self._levels_done)

    async def _stop_levels(self):
        """Turn the stream off. Safe to call more than once (disconnect cleanup uses it too)."""
        self._levels_on = False
        task, self._levels_task = self._levels_task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            levels.source.release()          # the done callback saw _levels_task already cleared

    def _levels_done(self, task):
        """The loop ended on its own (capture failed): release our share of the capture."""
        if self._levels_task is not task:
            return
        self._levels_task = None
        self._levels_on = False
        levels.source.release()

    async def _levels_loop(self):
        while self._levels_on:
            snap = levels.source.snapshot()
            await self._send({"type": "levels", **snap})
            if snap.get("reason"):           # tell the phone why once, then stop the stream
                return
            await asyncio.sleep(levels.INTERVAL)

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
