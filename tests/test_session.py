"""Protocol v2 session tests. No network and no FastAPI: the session talks to a fake socket."""
import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fakes import FakeSocket                                     # noqa: E402
from phonedeck import levels                                     # noqa: E402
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


def toggle_button(bid, states, confirm=False):
    return {"id": bid, "page": "main", "label": bid, "icon": "x", "color": "#000000",
            "action": {"type": "toggle", "states": states}, "confirm": confirm}


class SessionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.auth = Auth(Path(self.tmp.name) / "devices.json")
        code, _ = self.auth.new_pairing_code()
        self.token = self.auth.pair(code, "Pixel", "10.0.0.2")
        self.device_id = self.auth.verify(self.token)

        self.calls = []
        self.fail_with = None
        self.block = None
        reg = ActionRegistry()

        async def handler(action, cfg):
            if self.fail_with:
                raise self.fail_with
            if self.block is not None:
                await self.block.wait()
            self.calls.append(action)
        reg.register(ActionType("media", _value_in("media", MEDIA_VALUES), handler=handler))
        reg.register(ActionType("volume_set", lambda a, c: {"type": "volume_set", "level": a["level"]},
                                button_ok=False, handler=handler))
        reg.register(ActionType("app", lambda a, c: {"type": "app", "value": a.get("value")}, handler=handler))
        reg.register(ActionType("power", lambda a, c: {"type": "power", "value": a.get("value")},
                                cap="input", handler=handler))     # needs a capability the phone lacks by default
        reg.register(ActionType("macro", lambda a, c: {"type": "macro", "steps": a["steps"]},
                                 handler=handler))
        reg.register(ActionType("toggle", lambda a, c: {"type": "toggle", "states": a["states"]},
                                 handler=handler))
        reg.register(ActionType("widget", lambda a, c: {"type": "widget", "value": a.get("value")},
                                 handler=handler))     # the session must refuse it even if bound

        self.cfg = {"apps": [{"id": "x", "name": "X", "argv": ["x"]}], "commands": [],
                    "buttons": [button("b1"), button("b2", confirm=True),
                                button("b3", "power", "x"), button("b_widget", "widget", "clock")]}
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

    # ---------- party mode audio levels ----------
    @staticmethod
    def _live_levels():
        fake = mock.Mock()
        fake.snapshot.return_value = {"bands": [0.5] * 8, "rms": 0.2, "silent": False,
                                      "available": True, "reason": None}
        return fake

    async def test_levels_stream_starts_and_stops(self):
        sock, task = await self.connect()
        fake = self._live_levels()
        with mock.patch.object(levels, "source", fake):
            await self.say(sock, {"type": "levels", "on": True, "rid": 11}, wait=0.13)
            msgs = [m for m in sock.sent if m["type"] == "levels"]
            self.assertTrue(msgs)
            self.assertEqual(msgs[0]["bands"], [0.5] * 8)
            self.assertIn({"type": "ack", "rid": 11, "ok": True}, sock.sent)
            self.assertEqual(fake.acquire.call_count, 1)

            await self.say(sock, {"type": "levels", "on": False, "rid": 12}, wait=0.08)
            self.assertEqual(fake.release.call_count, 1)
            count = len([m for m in sock.sent if m["type"] == "levels"])
            await asyncio.sleep(0.12)
            self.assertEqual(len([m for m in sock.sent if m["type"] == "levels"]), count)
        sock.hang_up()
        await asyncio.wait_for(task, 1)

    async def test_levels_needs_a_boolean(self):
        sock, _ = await self.connect()
        await self.say(sock, {"type": "levels", "on": "yes", "rid": 13})
        ack = [m for m in sock.sent if m["type"] == "ack" and m.get("rid") == 13][0]
        self.assertEqual((ack["ok"], ack["error"]["code"]), (False, "bad_request"))

    async def test_a_failed_capture_is_reported_once_and_released(self):
        sock, _ = await self.connect()
        fake = mock.Mock()
        fake.snapshot.return_value = {"bands": [0.0] * 8, "rms": 0.0, "silent": True,
                                      "available": False, "reason": "pw-cat is not installed"}
        with mock.patch.object(levels, "source", fake):
            await self.say(sock, {"type": "levels", "on": True}, wait=0.12)
            self.assertEqual(len([m for m in sock.sent if m["type"] == "levels"]), 1)
            self.assertEqual(fake.release.call_count, 1)

    async def test_disconnect_stops_the_levels_capture(self):
        sock, task = await self.connect()
        fake = self._live_levels()
        with mock.patch.object(levels, "source", fake):
            await self.say(sock, {"type": "levels", "on": True}, wait=0.08)
            sock.hang_up()
            await asyncio.wait_for(task, 1)
            self.assertEqual(fake.release.call_count, 1)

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

    async def test_widget_keys_are_display_only(self):
        sock, _ = await self.connect()
        await self.say(sock, {"type": "press", "id": "b_widget", "rid": 20})
        ack = [m for m in sock.sent if m["type"] == "ack" and m.get("rid") == 20][0]
        self.assertEqual((ack["ok"], ack["error"]["code"]), (False, "bad_request"))
        self.assertEqual(self.calls, [])
        self.assertEqual(self.hub.pokes, 0)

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

    async def test_confirm_flag_cannot_be_bypassed_by_a_direct_launch(self):
        self.cfg["buttons"].append(button("b4", "app", "x", confirm=True))
        try:
            sock, _ = await self.connect()
            await self.say(sock, {"type": "launch", "app": "x", "rid": 1})
            self.assertEqual(sock.sent[-1]["error"]["code"], "confirm_required")
            await self.say(sock, {"type": "launch", "app": "x", "confirmed": True, "rid": 2})
            self.assertEqual(sock.sent[-1], {"type": "ack", "rid": 2, "ok": True})
        finally:
            self.cfg["buttons"].pop()

    async def test_a_phone_cannot_open_unlimited_sockets(self):
        self.services.max_sockets = 1
        first, _ = await self.connect()
        second, task = await self.connect()
        await asyncio.wait_for(task, 1)
        self.assertEqual(second.closed_with, 1008)
        self.assertEqual(second.types()[-1], "error")
        self.assertEqual(self.connections.count(self.device_id), 1)
        first.hang_up()

    async def test_long_action_does_not_block_heartbeats(self):
        sock, _ = await self.connect()
        self.block = asyncio.Event()
        await self.say(sock, {"type": "media", "value": "next", "rid": 11})
        await self.say(sock, {"type": "ping", "rid": 12})
        self.assertIn({"type": "pong", "rid": 12}, sock.sent)
        self.assertEqual(self.calls, [])                 # still running, not lost
        self.block.set()
        await asyncio.sleep(0.05)
        self.assertIn({"type": "ack", "rid": 11, "ok": True}, sock.sent)

    async def test_actions_keep_their_order(self):
        sock, _ = await self.connect()
        self.block = asyncio.Event()
        await self.say(sock, {"type": "media", "value": "next", "rid": 21})
        await self.say(sock, {"type": "media", "value": "previous", "rid": 22})
        await asyncio.sleep(0.05)
        self.assertEqual(self.calls, [])
        self.block.set()
        await asyncio.sleep(0.1)
        self.assertEqual([call["value"] for call in self.calls], ["next", "previous"])
        self.assertIn({"type": "ack", "rid": 22, "ok": True}, sock.sent)

    async def test_action_backlog_is_bounded(self):
        sock, _ = await self.connect()
        self.block = asyncio.Event()
        for i in range(Session.MAX_PENDING_ACTIONS):
            sock.feed({"type": "media", "value": "next", "rid": 100 + i})
        await asyncio.sleep(0.1)
        await self.say(sock, {"type": "media", "value": "next", "rid": 200})
        busy = next(m for m in sock.sent if m.get("rid") == 200)
        self.assertEqual(busy["error"]["code"], "busy")
        self.block.set()
        await asyncio.sleep(0.1)
        self.assertEqual(len(self.calls), Session.MAX_PENDING_ACTIONS)

    async def test_toggle_alternates_states_and_is_shared_between_phones(self):
        self.cfg["buttons"].append(toggle_button("b_toggle", [
            {"action": {"type": "media", "value": "next"}},
            {"action": {"type": "media", "value": "previous"}},
        ]))
        first, first_task = await self.connect()
        await self.say(first, {"type": "press", "id": "b_toggle", "rid": 1})
        self.assertEqual(self.calls, [{"type": "media", "value": "previous"}])   # state 2 runs first
        self.assertEqual(self.services.toggles.state("b_toggle"), 1)
        second, second_task = await self.connect()
        await self.say(second, {"type": "press", "id": "b_toggle", "rid": 2})
        self.assertEqual(self.calls[-1], {"type": "media", "value": "next"})     # then state 1
        self.assertEqual(self.services.toggles.state("b_toggle"), 0)
        self.assertEqual(first.sent[-1], {"type": "ack", "rid": 1, "ok": True})
        first.hang_up()
        second.hang_up()
        await asyncio.wait_for(asyncio.gather(first_task, second_task), 1)

    async def test_toggle_state_does_not_change_when_the_action_fails(self):
        self.cfg["buttons"].append(toggle_button("b_toggle", [
            {"action": {"type": "media", "value": "next"}},
            {"action": {"type": "media", "value": "previous"}},
        ]))
        sock, _ = await self.connect()
        self.fail_with = ActionError("No media player is running", "failed")
        await self.say(sock, {"type": "press", "id": "b_toggle", "rid": 1})
        self.assertEqual(sock.sent[-1]["error"]["code"], "failed")
        self.assertEqual(self.services.toggles.state("b_toggle"), 0)
        self.fail_with = None
        await self.say(sock, {"type": "press", "id": "b_toggle", "rid": 2})
        self.assertEqual(self.services.toggles.state("b_toggle"), 1)

    async def test_toggle_respects_confirmation_and_capability_checks(self):
        self.cfg["buttons"].append(toggle_button("b_toggle", [
            {"action": {"type": "media", "value": "next"}},
            {"action": {"type": "power", "value": "x"}},
        ], confirm=True))
        sock, _ = await self.connect()
        await self.say(sock, {"type": "press", "id": "b_toggle", "rid": 1})
        self.assertEqual(sock.sent[-1]["error"]["code"], "confirm_required")
        self.assertEqual(self.services.toggles.state("b_toggle"), 0)
        await self.say(sock, {"type": "press", "id": "b_toggle", "rid": 2, "confirmed": True})
        self.assertEqual(sock.sent[-1]["error"]["code"], "forbidden")
        self.assertEqual(self.services.toggles.state("b_toggle"), 0)
        self.auth.set_cap(self.device_id, "input", True)
        await self.say(sock, {"type": "press", "id": "b_toggle", "rid": 3, "confirmed": True})
        self.assertEqual(sock.sent[-1], {"type": "ack", "rid": 3, "ok": True})
        self.assertEqual(self.services.toggles.state("b_toggle"), 1)

    async def test_macro_steps_cannot_escalate_capabilities(self):
        sock, _ = await self.connect()
        msg = {"type": "macro", "steps": [{"action": {"type": "power", "value": "x"}}], "rid": 1}
        await self.say(sock, msg)
        self.assertEqual(sock.sent[-1]["error"]["code"], "forbidden")
        self.assertEqual(self.calls, [])

        self.auth.set_cap(self.device_id, "input", True)
        await self.say(sock, {**msg, "rid": 2})
        self.assertEqual(sock.sent[-1], {"type": "ack", "rid": 2, "ok": True})


if __name__ == "__main__":
    unittest.main()
