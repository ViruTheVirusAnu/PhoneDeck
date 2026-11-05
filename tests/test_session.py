"""Protocol v2 session tests. No network and no FastAPI: the session talks to a fake socket."""
import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fakes import FakeSocket                                     # noqa: E402
from phonedeck.auth import Auth                                  # noqa: E402
from phonedeck.connections import Connections                    # noqa: E402
from phonedeck.errors import ActionError                         # noqa: E402
from phonedeck.registry import MEDIA_VALUES, ActionRegistry, ActionType, _value_in  # noqa: E402
from phonedeck.session import Services, Session                 # noqa: E402


class FakeHub:
    def __init__(self):
        self.subscribed, self.unsubscribed, self.pokes = [], [], 0

    async def subscribe(self, client, topics=None):
        self.subscribed.append(client)

    def unsubscribe(self, client):
        self.unsubscribed.append(client)

    def poke(self):
        self.pokes += 1


def button(bid, action_type="media", value="play-pause", confirm=False):
    return {"id": bid, "page": "main", "label": bid, "icon": "x", "color": "#000000",
            "action": {"type": action_type, "value": value}, "confirm": confirm}


class SessionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.auth = Auth(Path(self.tmp.name) / "devices.json")
        code, _ = self.auth.new_pairing_code()
        self.token = self.auth.pair(code, "Pixel", "10.0.0.2")
        self.device_id = self.auth.verify(self.token)

        self.calls = []
        self.fail_with = None
        reg = ActionRegistry()

        async def handler(action, cfg):
            if self.fail_with:
                raise self.fail_with
            self.calls.append(action)
        reg.register(ActionType("media", _value_in("media", MEDIA_VALUES), handler=handler))
        reg.register(ActionType("volume_set", lambda a, c: {"type": "volume_set", "level": a["level"]},
                                button_ok=False, handler=handler))
        reg.register(ActionType("app", lambda a, c: {"type": "app", "value": a.get("value")}, handler=handler))
        reg.register(ActionType("power", lambda a, c: {"type": "power", "value": a.get("value")},
                                cap="input", handler=handler))     # needs a capability the phone lacks by default

        self.cfg = {"buttons": [button("b1"), button("b2", confirm=True),
                                button("b3", "power", "x")]}
        self.hub = FakeHub()
        self.connections = Connections()
        self.services = Services(
            auth=self.auth, connections=self.connections, hub=self.hub, registry=reg,
            get_config=lambda: self.cfg, public_view=lambda cfg: {"rev": 7},
            heartbeat_timeout=0.3, check_interval=0.04, auth_timeout=0.2)
        self.tasks = []

    async def asyncTearDown(self):
        for t in self.tasks:
            t.cancel()
        self.tmp.cleanup()

    # ---------- helpers ----------
    async def connect(self, token="good", wait=True):
        sock = FakeSocket()
        session = Session(sock, self.services)
        task = asyncio.create_task(session.run())
        self.tasks.append(task)
        if token is not None:
            sock.feed({"type": "auth", "token": self.token if token == "good" else token})
        if wait:
            await asyncio.sleep(0.03)
        return sock, task

    async def say(self, sock, msg, wait=0.03):
        sock.feed(msg)
        await asyncio.sleep(wait)

    # ---------- handshake ----------
    async def test_good_token_gets_ready_and_is_subscribed(self):
        sock, task = await self.connect()
        ready = sock.sent[0]
        self.assertEqual((ready["type"], ready["protocol"], ready["config"]), ("ready", 2, {"rev": 7}))
        self.assertEqual(ready["heartbeat"]["timeout"], 0.3)
        self.assertEqual(self.hub.subscribed, [sock])
        self.assertEqual(self.connections.count(self.device_id), 1)
        sock.hang_up()
        await asyncio.wait_for(task, 1)
        self.assertEqual(self.hub.unsubscribed, [sock])                  # cleaned up on disconnect
        self.assertEqual(self.connections.count(), 0)

    async def test_bad_token_is_rejected(self):
        sock, task = await self.connect(token="wrong")
        self.assertEqual(sock.types(), ["auth_failed"])
        self.assertEqual(sock.closed_with, 1008)
        await asyncio.wait_for(task, 1)

    async def test_silence_during_handshake_times_out(self):
        sock, task = await self.connect(token=None, wait=False)
        await asyncio.wait_for(task, 1)
        self.assertEqual((sock.sent, sock.closed_with), ([], 1008))

    async def test_first_message_must_be_auth(self):
        sock, task = await self.connect(token=None, wait=False)
        sock.feed({"type": "press", "id": "b1"})
        await asyncio.wait_for(task, 1)
        self.assertEqual(sock.types(), ["auth_failed"])
        self.assertEqual(self.calls, [])

    # ---------- heartbeat ----------
    async def test_ping_is_answered_with_the_same_rid(self):
        sock, _ = await self.connect()
        await self.say(sock, {"type": "ping", "rid": 41})
        self.assertIn({"type": "pong", "rid": 41}, sock.sent)

    async def test_silent_phone_is_dropped_after_the_timeout(self):
        sock, task = await self.connect()
        await asyncio.wait_for(task, 1.5)
        self.assertEqual(sock.closed_with, 4002)
        self.assertEqual(self.connections.count(), 0)

    async def test_pings_keep_the_connection_alive(self):
        sock, task = await self.connect()
        for _ in range(8):                                               # 0.8 s total, timeout is 0.3 s
            await self.say(sock, {"type": "ping"}, wait=0.1)
        self.assertIsNone(sock.closed_with)
        self.assertFalse(task.done())
        await asyncio.wait_for(task, 1.5)                                # then silence ends it
        self.assertEqual(sock.closed_with, 4002)

    # ---------- actions and acks ----------
    async def test_press_runs_the_action_and_acks(self):
        sock, _ = await self.connect()
        await self.say(sock, {"type": "press", "id": "b1", "rid": 1})
        self.assertEqual(self.calls, [{"type": "media", "value": "play-pause"}])
        self.assertIn({"type": "ack", "rid": 1, "ok": True}, sock.sent)
        self.assertEqual(self.hub.pokes, 1)                              # state refreshes right after an action

    async def test_message_without_rid_works_and_stays_silent(self):
        sock, _ = await self.connect()
        await self.say(sock, {"type": "press", "id": "b1"})
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(sock.types(), ["ready"])                        # V1-style: no ack

    async def test_unknown_button(self):
        sock, _ = await self.connect()
        await self.say(sock, {"type": "press", "id": "ghost", "rid": 2})
        ack = [m for m in sock.sent if m["type"] == "ack"][0]
        self.assertEqual((ack["ok"], ack["error"]["code"]), (False, "not_found"))
        self.assertEqual(self.calls, [])

    async def test_v1_style_failure_arrives_as_a_plain_error(self):
        sock, _ = await self.connect()
        await self.say(sock, {"type": "press", "id": "ghost"})
        self.assertEqual([m["type"] for m in sock.sent], ["ready", "error"])

    async def test_confirmation_is_enforced_by_the_laptop(self):
        sock, _ = await self.connect()
        await self.say(sock, {"type": "press", "id": "b2", "rid": 3})
        self.assertEqual(self.calls, [])
        self.assertEqual(sock.sent[-1]["error"]["code"], "confirm_required")
        await self.say(sock, {"type": "press", "id": "b2", "rid": 4, "confirmed": "yes"})   # must be exactly True
        self.assertEqual(self.calls, [])
        await self.say(sock, {"type": "press", "id": "b2", "rid": 5, "confirmed": True})
        self.assertEqual(len(self.calls), 1)

    async def test_capability_is_checked_on_every_action_and_changes_apply_live(self):
        sock, _ = await self.connect()
        await self.say(sock, {"type": "press", "id": "b3", "rid": 1})
        self.assertEqual(sock.sent[-1]["error"]["code"], "forbidden")
        self.auth.set_cap(self.device_id, "input", True)                 # laptop-side allow, connection stays open
        await self.say(sock, {"type": "press", "id": "b3", "rid": 2})
        self.assertEqual(sock.sent[-1], {"type": "ack", "rid": 2, "ok": True})
        self.auth.set_cap(self.device_id, "input", False)                # and deny cuts it off again
        await self.say(sock, {"type": "press", "id": "b3", "rid": 3})
        self.assertEqual(sock.sent[-1]["error"]["code"], "forbidden")
        self.assertEqual(len(self.calls), 1)

    async def test_handler_failures_become_coded_acks_and_the_session_survives(self):
        sock, _ = await self.connect()
        self.fail_with = ActionError("No media player is running", "failed")
        await self.say(sock, {"type": "press", "id": "b1", "rid": 1})
        self.assertEqual(sock.sent[-1]["error"], {"code": "failed", "message": "No media player is running"})
        self.fail_with = RuntimeError("internal detail that must not leak")
        await self.say(sock, {"type": "press", "id": "b1", "rid": 2})
        self.assertEqual(sock.sent[-1]["error"]["message"], "Something went wrong on the laptop")
        self.fail_with = None
        await self.say(sock, {"type": "press", "id": "b1", "rid": 3})
        self.assertEqual(sock.sent[-1], {"type": "ack", "rid": 3, "ok": True})

    async def test_direct_messages_are_validated(self):
        sock, _ = await self.connect()
        await self.say(sock, {"type": "media", "value": "next", "rid": 1})
        await self.say(sock, {"type": "media", "value": "next; reboot", "rid": 2})
        self.assertEqual(sock.sent[-1]["error"]["code"], "bad_request")
        await self.say(sock, {"type": "volume", "level": 42, "rid": 3})
        self.assertEqual(self.calls[-1], {"type": "volume_set", "level": 42})
        await self.say(sock, {"type": "launch", "app": "x", "rid": 4})
        self.assertEqual(self.calls[-1], {"type": "app", "value": "x"})
        self.assertEqual(len(self.calls), 3)

    async def test_unknown_message_types_are_refused(self):
        sock, _ = await self.connect()
        await self.say(sock, {"type": "format_disk", "rid": 9})
        self.assertEqual(sock.sent[-1]["error"]["code"], "unknown_type")

    async def test_garbage_does_not_crash_the_session(self):
        sock, task = await self.connect()
        await self.say(sock, "[1, 2, 3]")                                # valid JSON, not an object
        await self.say(sock, {"type": "ping", "rid": {"nested": True}})  # rid of a bad type is ignored
        self.assertFalse(task.done())
        self.assertEqual(sock.sent[-1], {"type": "pong", "rid": None})
        await self.say(sock, "this is not json")
        await asyncio.wait_for(task, 1)
        self.assertEqual(sock.closed_with, 1003)

    # ---------- host info, presence, last seen ----------
    async def test_ready_tells_the_phone_the_laptop_name_version_and_who_it_is(self):
        self.services.host_name, self.services.version = "cachy-laptop", "2.0.0"
        sock, _ = await self.connect()
        ready = sock.sent[0]
        self.assertEqual((ready["host"], ready["version"]), ("cachy-laptop", "2.0.0"))
        self.assertEqual(ready["you"]["id"], self.device_id)
        self.assertEqual(ready["you"]["name"], "Pixel")
        self.assertNotIn("hash", json.dumps(ready))

    async def test_presence_is_announced_on_connect_and_on_disconnect(self):
        seen = []

        async def presence(device_id):
            seen.append((device_id, self.connections.count(self.device_id)))   # how many connections at that moment
        self.services.on_presence = presence
        sock, task = await self.connect()
        self.assertEqual(seen, [(self.device_id, 1)])
        sock.hang_up()
        await asyncio.wait_for(task, 1)
        self.assertEqual(seen[-1], (self.device_id, 0))

    async def test_a_failing_presence_callback_does_not_break_the_session(self):
        async def broken(device_id):
            raise RuntimeError("boom")
        self.services.on_presence = broken
        sock, task = await self.connect()
        await self.say(sock, {"type": "ping", "rid": 1})
        self.assertIn({"type": "pong", "rid": 1}, sock.sent)
        sock.hang_up()
        await asyncio.wait_for(task, 1)

    async def test_last_seen_is_recorded_when_a_phone_connects_and_leaves(self):
        before = self.auth.get_device(self.device_id)["last_seen"]
        sock, task = await self.connect()
        sock.hang_up()
        await asyncio.wait_for(task, 1)
        self.assertGreaterEqual(self.auth.get_device(self.device_id)["last_seen"], before)

    # ---------- revocation while connected ----------
    async def test_revoked_device_is_cut_off_and_told_why(self):
        sock, task = await self.connect()
        self.auth.revoke(self.device_id)
        await asyncio.wait_for(task, 1)
        self.assertEqual(sock.closed_with, 4001)
        self.assertIn({"type": "revoked"}, sock.sent)

    async def test_a_message_sent_right_after_revocation_is_not_executed(self):
        sock, task = await self.connect()
        self.auth.revoke(self.device_id)
        sock.feed({"type": "press", "id": "b1", "rid": 1})               # arrives before the watchdog's next tick
        await asyncio.wait_for(task, 1)
        self.assertEqual(self.calls, [])
        self.assertEqual(sock.closed_with, 4001)

    async def test_revoking_through_the_connection_registry_ends_every_session(self):
        a, task_a = await self.connect()
        b, task_b = await self.connect()
        self.auth.revoke(self.device_id)
        await self.connections.close_device(self.device_id)
        await asyncio.wait_for(asyncio.gather(task_a, task_b), 1)
        self.assertEqual((a.closed_with, b.closed_with), (4001, 4001))

    async def test_other_devices_are_not_affected(self):
        code, _ = self.auth.new_pairing_code()
        other_token = self.auth.pair(code, "Tablet", "10.0.0.3")
        mine, _ = await self.connect()
        other = FakeSocket()
        self.tasks.append(asyncio.create_task(Session(other, self.services).run()))
        other.feed({"type": "auth", "token": other_token})
        await asyncio.sleep(0.03)
        self.auth.revoke(self.device_id)
        for _ in range(3):
            await self.say(other, {"type": "ping"}, wait=0.1)            # tablet keeps pinging
        self.assertEqual(mine.closed_with, 4001)
        self.assertIsNone(other.closed_with)


if __name__ == "__main__":
    unittest.main()
