"""Exercises server.py's route handlers and WebSocket endpoint end to end, without a web server.

Uses the real FastAPI when it is installed, and tiny stand-ins when it is not. Fake `playerctl` and
`wpctl` programs are put first on PATH, so no real player or mixer is touched. Config and device files
go to a temp directory, never to ~/.config.
"""
import asyncio
import importlib
import json
import os
import stat
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    import fastapi  # noqa: F401
except ImportError:                                  # sandbox without FastAPI: install minimal stand-ins
    class HTTPException(Exception):
        def __init__(self, status_code, detail=None):
            super().__init__(detail)
            self.status_code, self.detail = status_code, detail

    class WebSocketDisconnect(Exception):
        pass

    class FastAPI:
        def __init__(self, *a, **k):
            pass

        def _decorator(self, *a, **k):
            return lambda fn: fn
        get = post = put = patch = delete = websocket = middleware = _decorator

        def mount(self, *a, **k):
            pass

    class JSONResponse:
        def __init__(self, content, status_code=200):
            self.status_code, self.body = status_code, json.dumps(content).encode()

    class StaticFiles:
        def __init__(self, *a, **k):
            pass

    mod = types.ModuleType("fastapi")
    mod.FastAPI, mod.HTTPException, mod.Request = FastAPI, HTTPException, type("Request", (), {})
    mod.WebSocket, mod.WebSocketDisconnect = type("WebSocket", (), {}), WebSocketDisconnect
    responses, static = types.ModuleType("fastapi.responses"), types.ModuleType("fastapi.staticfiles")
    responses.JSONResponse, static.StaticFiles = JSONResponse, StaticFiles
    sys.modules.update({"fastapi": mod, "fastapi.responses": responses, "fastapi.staticfiles": static})

from fastapi import HTTPException, WebSocketDisconnect  # noqa: E402

SHIMS = {
    "wpctl": '#!/bin/sh\ncase "$1" in get-volume) echo "Volume: 0.45";; esac\nexit 0\n',
    "playerctl": '#!/bin/sh\ncase "$*" in *metadata*) printf "Playing\\tDaft Punk\\tAround the World\\thttps://x/y.jpg\\tspotify\\n";; esac\nexit 0\n',
}
_CLOSED = object()


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class FakeRequest:
    def __init__(self, body=None, host="192.168.1.5", headers=None, path="/api/x"):
        self.client, self._body = Obj(host=host), body
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}
        self.url = Obj(path=path)

    async def json(self):
        if self._body is None:
            raise ValueError("no body")
        return self._body


class FakeStarletteWS:
    def __init__(self, host="192.168.1.5"):
        self.client, self.inbox, self.sent = Obj(host=host), asyncio.Queue(), []
        self.accepted, self.close_code = False, None

    async def accept(self):
        self.accepted = True

    async def receive_text(self):
        item = await self.inbox.get()
        if item is _CLOSED:
            raise WebSocketDisconnect()
        return item

    async def send_json(self, data):
        if self.close_code is not None:
            raise RuntimeError("closed")
        self.sent.append(data)

    async def close(self, code=1000):
        self.close_code = code
        self.inbox.put_nowait(_CLOSED)

    def feed(self, obj):
        self.inbox.put_nowait(json.dumps(obj))


def body_of(response):
    return response if isinstance(response, dict) else json.loads(response.body)


class GlueBase(unittest.IsolatedAsyncioTestCase):
    """Shared plumbing: temp config, fake players, helpers. Holds no tests itself."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmp.name)
        shim_dir = tmp / "bin"
        shim_dir.mkdir()
        for name, text in SHIMS.items():
            (shim_dir / name).write_text(text)
            (shim_dir / name).chmod(0o755 | stat.S_IXUSR)
        cls.old_path = os.environ["PATH"]
        os.environ["PATH"] = f"{shim_dir}:{cls.old_path}"
        from phonedeck import config as cfgmod
        cls.old_files = (cfgmod.CONFIG_FILE, cfgmod.DEVICES_FILE)
        cfgmod.CONFIG_FILE, cfgmod.DEVICES_FILE = tmp / "config.json", tmp / "devices.json"
        sys.modules.pop("phonedeck.server", None)
        cls.server = importlib.import_module("phonedeck.server")
        cls.cfgmod = cfgmod

    @classmethod
    def tearDownClass(cls):
        os.environ["PATH"] = cls.old_path
        cls.cfgmod.CONFIG_FILE, cls.cfgmod.DEVICES_FILE = cls.old_files
        cls.tmp.cleanup()

    async def asyncSetUp(self):
        self.srv = self.server
        self.srv.auth.revoke_all()
        self.tasks = []

    async def asyncTearDown(self):
        for t in self.tasks:
            t.cancel()
        self.srv.hub._clients.clear()
        if self.srv.hub._task:
            self.srv.hub._task.cancel()

    # ---------- helpers ----------
    LOCAL = {"X-PhoneDeck-CLI": "1"}

    async def pair(self, name="Pixel"):
        code = body_of(await self.srv.local_pairing_code(FakeRequest(host="127.0.0.1", headers=self.LOCAL)))["code"]
        return body_of(await self.srv.pair(FakeRequest({"code": code, "name": name})))["token"]

    async def connect(self, token):
        ws = FakeStarletteWS()
        self.tasks.append(asyncio.create_task(self.srv.ws_endpoint(ws)))
        ws.feed({"type": "auth", "token": token})
        await asyncio.sleep(0.1)
        return ws

    def authed(self, token, body=None):
        return FakeRequest(body, headers={"Authorization": f"Bearer {token}"})


class ServerGlueTests(GlueBase):
    # ---------- REST ----------
    async def test_javascript_modules_are_served_with_a_type_browsers_accept(self):
        import mimetypes
        self.assertEqual(mimetypes.guess_type("main.js")[0], "text/javascript")
        self.assertTrue((self.srv.WEB_DIR / "js" / "main.js").is_file())     # the dashboard entry point ships with the server

    async def test_health(self):
        self.assertEqual(await self.srv.health(), {"ok": True, "protocol": 2})

    async def test_pairing_and_its_failures(self):
        self.assertTrue(await self.pair())
        refused = await self.srv.pair(FakeRequest({"code": "000000", "name": "x"}))
        self.assertEqual(refused.status_code, 400)                      # no active code: the earlier one was used up

    async def test_local_endpoints_refuse_remote_callers_and_requests_without_the_cli_header(self):
        for request in (FakeRequest(host="192.168.1.5", headers=self.LOCAL), FakeRequest(host="127.0.0.1")):
            with self.assertRaises(HTTPException) as cm:
                await self.srv.local_devices(request)
            self.assertEqual(cm.exception.status_code, 403)

    async def test_guard_rules(self):
        self.assertTrue(all(self.srv.is_lan(h) for h in ("192.168.1.9", "10.0.0.2", "127.0.0.1", "::1", "::ffff:192.168.1.9")))
        self.assertFalse(any(self.srv.is_lan(h) for h in ("8.8.8.8", "2001:4860:4860::8888", "garbage", "")))

    async def test_guard_security_headers(self):
        class DummyRequest:
            client = type("Client", (), {"host": "192.168.1.5"})()
            url = type("URL", (), {"path": "/index.html"})()
        class DummyResponse:
            def __init__(self):
                self.headers = {}
        async def dummy_call_next(req):
            return DummyResponse()

        resp = await self.srv.guard(DummyRequest(), dummy_call_next)
        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(resp.headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(resp.headers.get("Referrer-Policy"), "no-referrer")
        self.assertIn("default-src 'self'", resp.headers.get("Content-Security-Policy", ""))

    async def test_layout_requires_a_token(self):
        with self.assertRaises(HTTPException) as cm:
            await self.srv.put_layout(FakeRequest({}))
        self.assertEqual(cm.exception.status_code, 401)

    async def test_layout_revisions_and_live_updates_to_other_phones(self):
        token_a, token_b = await self.pair("A"), await self.pair("B")
        ws_b = await self.connect(token_b)
        cfg = self.srv.state["cfg"]
        layout = {"pages": cfg["pages"], "buttons": cfg["buttons"][:3], "rev": cfg["layout_rev"]}

        ok = await self.srv.put_layout(self.authed(token_a, layout))
        self.assertEqual(body_of(ok)["config"]["rev"], layout["rev"] + 1)
        self.assertEqual(len(body_of(ok)["config"]["buttons"]), 3)
        pushed = [m for m in ws_b.sent if m["type"] == "config"]
        self.assertEqual(len(pushed), 1)                                # phone B was told, without asking
        self.assertEqual(pushed[0]["config"]["rev"], layout["rev"] + 1)

        stale = await self.srv.put_layout(self.authed(token_a, layout))   # same old rev again: someone else edited
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(body_of(stale)["config"]["rev"], layout["rev"] + 1)

        bad = dict(layout, rev=layout["rev"] + 1, buttons=[{**cfg["buttons"][0], "action": {"type": "shell", "value": "x"}}])
        self.assertEqual((await self.srv.put_layout(self.authed(token_a, bad))).status_code, 400)

        saved = json.loads(Path(self.cfgmod.CONFIG_FILE).read_text())
        self.assertEqual((saved["layout_rev"], len(saved["buttons"])), (layout["rev"] + 1, 3))
        self.assertTrue(list(Path(self.cfgmod.CONFIG_FILE).parent.glob("config.json.bak-*")))   # backup was made

    # ---------- WebSocket, end to end ----------
    async def test_full_websocket_conversation(self):
        token = await self.pair()
        ws = await self.connect(token)
        self.assertTrue(ws.accepted)
        ready = ws.sent[0]
        self.assertEqual((ready["type"], ready["protocol"]), ("ready", 2))
        states = {k: v for m in ws.sent if m["type"] == "state" for k, v in m.items()}
        self.assertEqual(states["now_playing"]["title"], "Around the World")     # via the fake playerctl
        self.assertEqual(states["volume"], {"level": 45, "muted": False})        # via the fake wpctl

        button_id = self.srv.state["cfg"]["buttons"][0]["id"]
        ws.feed({"type": "press", "id": button_id, "rid": 1})
        ws.feed({"type": "volume", "level": 30, "rid": 2})
        ws.feed({"type": "volume", "level": 300, "rid": 3})
        ws.feed({"type": "ping", "rid": 4})
        await asyncio.sleep(0.15)
        acks = {m["rid"]: m for m in ws.sent if m["type"] == "ack"}
        self.assertTrue(acks[1]["ok"] and acks[2]["ok"])
        self.assertEqual(acks[3]["error"]["code"], "bad_request")
        self.assertIn({"type": "pong", "rid": 4}, ws.sent)

    async def test_unpairing_cuts_the_connection_and_the_old_token_is_dead(self):
        token = await self.pair()
        ws = await self.connect(token)
        self.assertEqual(body_of(await self.srv.unpair_me(self.authed(token))), {"revoked": True})
        await asyncio.sleep(0.1)
        self.assertEqual(ws.close_code, 4001)
        self.assertIn({"type": "revoked"}, ws.sent)
        again = await self.connect(token)
        self.assertEqual([m["type"] for m in again.sent], ["auth_failed"])

    async def test_laptop_side_revoke_and_capability_commands(self):
        token = await self.pair()
        ws = await self.connect(token)
        device = body_of(await self.srv.local_devices(FakeRequest(host="127.0.0.1", headers=self.LOCAL)))["devices"][0]
        self.assertEqual(device["caps"], ["deck"])
        local = lambda body=None: FakeRequest(body, host="127.0.0.1", headers=self.LOCAL)   # noqa: E731
        await self.srv.local_set_cap(device["id"], local({"cap": "input", "enabled": True}))
        self.assertTrue(self.srv.auth.has_cap(device["id"], "input"))
        with self.assertRaises(HTTPException) as cm:
            await self.srv.local_set_cap(device["id"], local({"cap": "root", "enabled": True}))
        self.assertEqual(cm.exception.status_code, 400)
        with self.assertRaises(HTTPException) as cm:
            await self.srv.local_revoke("nope", local())
        self.assertEqual(cm.exception.status_code, 404)
        await self.srv.local_revoke(device["id"], local())
        await asyncio.sleep(0.1)
        self.assertEqual(ws.close_code, 4001)

    async def test_revoke_all_closes_every_connection(self):
        sockets = [await self.connect(await self.pair(f"P{i}")) for i in range(2)]
        result = await self.srv.local_revoke_all(FakeRequest(host="127.0.0.1", headers=self.LOCAL))
        self.assertEqual(body_of(result)["revoked"], 2)
        await asyncio.sleep(0.1)
        self.assertEqual([s.close_code for s in sockets], [4001, 4001])

    async def test_websocket_from_outside_the_lan_is_refused_before_accept(self):
        ws = FakeStarletteWS(host="8.8.8.8")
        await self.srv.ws_endpoint(ws)
        self.assertEqual((ws.accepted, ws.close_code), (False, 1008))


class DeviceEndpointTests(GlueBase):
    """Phone-facing device management: least privilege, revocation of other phones, pairing from a phone."""
    async def two_phones(self):
        token_a, token_b = await self.pair("Phone A"), await self.pair("Phone B")
        return token_a, token_b, self.srv.auth.verify(token_a), self.srv.auth.verify(token_b)

    def allow_manage(self, device_id):
        self.srv.auth.set_cap(device_id, "manage", True)

    async def test_ready_message_identifies_the_laptop_and_the_phone(self):
        token = await self.pair("Pixel")
        ws = await self.connect(token)
        ready = ws.sent[0]
        self.assertTrue(ready["host"])
        self.assertEqual(ready["version"], self.srv.__version__)
        self.assertEqual(ready["you"]["name"], "Pixel")
        self.assertNotIn(token, json.dumps(ready))

    async def test_a_phone_without_manage_sees_only_itself(self):
        token_a, _, id_a, _ = await self.two_phones()
        listing = body_of(await self.srv.list_devices(self.authed(token_a)))
        self.assertEqual([d["id"] for d in listing["devices"]], [id_a])
        self.assertEqual((listing["you"], listing["can_manage"]), (id_a, False))
        self.assertNotIn("hash", json.dumps(listing))

    async def test_a_manager_sees_everyone_with_online_status(self):
        token_a, token_b, id_a, id_b = await self.two_phones()
        self.allow_manage(id_a)
        await self.connect(token_a)
        listing = body_of(await self.srv.list_devices(self.authed(token_a)))
        online = {d["id"]: d["online"] for d in listing["devices"]}
        self.assertEqual(online, {id_a: True, id_b: False})
        self.assertTrue(listing["can_manage"])

    async def test_renaming_rules(self):
        token_a, token_b, id_a, id_b = await self.two_phones()
        await self.srv.rename_device(id_a, self.authed(token_a, {"name": "  My   phone "}))
        self.assertEqual(self.srv.auth.get_device(id_a)["name"], "My phone")          # self: always allowed
        with self.assertRaises(HTTPException) as cm:
            await self.srv.rename_device(id_b, self.authed(token_a, {"name": "Hacked"}))
        self.assertEqual(cm.exception.status_code, 403)                                # other phone: needs manage
        self.allow_manage(id_a)
        await self.srv.rename_device(id_b, self.authed(token_a, {"name": "Tablet"}))
        self.assertEqual(self.srv.auth.get_device(id_b)["name"], "Tablet")
        self.assertEqual((await self.srv.rename_device(id_a, self.authed(token_a, {"name": ""}))).status_code, 400)
        with self.assertRaises(HTTPException) as cm:
            await self.srv.rename_device("nope", self.authed(token_a, {"name": "X"}))
        self.assertEqual(cm.exception.status_code, 404)

    async def test_revoking_another_phone_needs_manage_then_cuts_it_off_at_once(self):
        token_a, token_b, id_a, id_b = await self.two_phones()
        ws_b = await self.connect(token_b)
        with self.assertRaises(HTTPException) as cm:
            await self.srv.revoke_device(id_b, self.authed(token_a))
        self.assertEqual(cm.exception.status_code, 403)
        self.assertIsNone(ws_b.close_code)                                             # untouched
        self.allow_manage(id_a)
        self.assertEqual(body_of(await self.srv.revoke_device(id_b, self.authed(token_a))), {"revoked": True})
        await asyncio.sleep(0.1)
        self.assertEqual(ws_b.close_code, 4001)                                        # live session ended
        self.assertIn({"type": "revoked"}, ws_b.sent)
        self.assertIsNone(self.srv.auth.verify(token_b))                               # token is dead
        with self.assertRaises(HTTPException) as cm:
            await self.srv.list_devices(self.authed(token_b))                          # future requests fail
        self.assertEqual(cm.exception.status_code, 401)
        self.assertTrue(self.srv.auth.verify(token_a))                                 # the manager is unaffected
        with self.assertRaises(HTTPException) as cm:
            await self.srv.revoke_device(id_b, self.authed(token_a))                   # already gone
        self.assertEqual(cm.exception.status_code, 404)

    async def test_a_phone_can_always_revoke_itself(self):
        token_a, _, id_a, _ = await self.two_phones()
        ws_a = await self.connect(token_a)
        await self.srv.revoke_device(id_a, self.authed(token_a))
        await asyncio.sleep(0.1)
        self.assertEqual(ws_a.close_code, 4001)

    async def test_pairing_codes_from_a_phone_need_manage_and_really_pair_a_new_phone(self):
        token_a, _, id_a, _ = await self.two_phones()
        with self.assertRaises(HTTPException) as cm:
            await self.srv.phone_pairing_code(self.authed(token_a))
        self.assertEqual(cm.exception.status_code, 403)
        self.allow_manage(id_a)
        ws_a = await self.connect(token_a)
        made = body_of(await self.srv.phone_pairing_code(self.authed(token_a)))
        self.assertEqual((len(made["code"]), made["expires_in"]), (6, 300))
        new_token = body_of(await self.srv.pair(FakeRequest({"code": made["code"], "name": "New phone"})))["token"]
        self.assertTrue(self.srv.auth.verify(new_token))
        await asyncio.sleep(0.05)
        self.assertIn({"type": "devices_changed"}, ws_a.sent)                          # the manager's screen can refresh
        names = [d["name"] for d in body_of(await self.srv.list_devices(self.authed(token_a)))["devices"]]
        self.assertIn("New phone", names)
        again = await self.srv.pair(FakeRequest({"code": made["code"], "name": "Replay"}))
        self.assertEqual(again.status_code, 400)                                       # a code works once

    async def test_connecting_and_leaving_are_announced_to_other_phones(self):
        token_a, token_b, _, _ = await self.two_phones()
        ws_a = await self.connect(token_a)
        count = lambda: len([m for m in ws_a.sent if m["type"] == "devices_changed"])   # noqa: E731
        before = count()
        ws_b = await self.connect(token_b)
        await asyncio.sleep(0.05)
        self.assertGreater(count(), before)
        before = count()
        ws_b.inbox.put_nowait(_CLOSED)                                                  # phone B leaves
        await asyncio.sleep(0.1)
        self.assertGreater(count(), before)

    async def test_capability_changes_and_laptop_revocations_are_announced(self):
        token_a, _, id_a, _ = await self.two_phones()
        ws_a = await self.connect(token_a)
        local = lambda body=None: FakeRequest(body, host="127.0.0.1", headers=self.LOCAL)   # noqa: E731
        before = len([m for m in ws_a.sent if m["type"] == "devices_changed"])
        await self.srv.local_set_cap(id_a, local({"cap": "manage", "enabled": True}))
        await asyncio.sleep(0.05)
        self.assertGreater(len([m for m in ws_a.sent if m["type"] == "devices_changed"]), before)
        self.assertTrue(body_of(await self.srv.list_devices(self.authed(token_a)))["can_manage"])   # takes effect live

    async def test_last_seen_reaches_the_disk_when_a_phone_disconnects(self):
        token = await self.pair("Pixel")
        ws = await self.connect(token)
        ws.inbox.put_nowait(_CLOSED)
        await asyncio.sleep(0.1)
        on_disk = json.loads(Path(self.cfgmod.DEVICES_FILE).read_text())["devices"]
        self.assertTrue(all(d.get("last_seen") for d in on_disk))
        self.assertTrue(any(d.get("last_ip") == "192.168.1.5" for d in on_disk))      # the fake socket's address


if __name__ == "__main__":
    unittest.main()
