"""State hub tests: one shared poller, only changes are sent, dead clients and failing sources are survivable."""
import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck.errors import ActionError  # noqa: E402
from phonedeck.hub import StateHub        # noqa: E402


class Client:
    def __init__(self, broken=False):
        self.got, self.broken = [], broken

    async def send_json(self, data):
        if self.broken:
            raise RuntimeError("gone")
        self.got.append(data)


def counter_source():
    state = {"n": 0}

    async def source():
        state["n"] += 1
        return state["n"]
    source.state = state
    return source


class HubTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.hubs = []

    async def asyncTearDown(self):
        for hub in self.hubs:
            hub._clients.clear()
            if hub._task:
                hub._task.cancel()

    def make(self, sources, interval=0.04, settle=0.005):
        hub = StateHub(sources, interval=interval, settle=settle)
        self.hubs.append(hub)
        return hub

    async def test_all_clients_share_one_poller(self):
        counter = counter_source()
        hub = self.make({"a": counter})
        clients = [Client(), Client(), Client()]
        for c in clients:
            await hub.subscribe(c)
        await asyncio.sleep(0.2)
        sequences = [[m["a"] for m in c.got] for c in clients]
        self.assertGreaterEqual(len(sequences[0]), 3)
        self.assertEqual(sequences[0], sequences[1])
        self.assertEqual(sequences[1], sequences[2])          # identical values: one poll served everybody
        # The source ran once per cycle, not once per phone. A poll can be in flight when the sleep ends,
        # so allow the counter to be one ahead of the last delivered message.
        self.assertIn(counter.state["n"] - len(sequences[0]), (0, 1))

    async def test_only_changed_topics_are_sent(self):
        async def constant():
            return "same"
        changing = counter_source()
        hub = self.make({"a": constant, "b": changing})
        c = Client()
        await hub.subscribe(c)
        await asyncio.sleep(0.15)
        self.assertEqual(c.got[0], {"type": "state", "a": "same", "b": 1})   # first message: everything
        self.assertTrue(all(set(m) == {"type", "b"} for m in c.got[1:]))      # then only what changed

    async def test_topic_filter_and_unwanted_topics_are_not_polled(self):
        a, b = counter_source(), counter_source()
        hub = self.make({"a": a, "b": b})
        c = Client()
        await hub.subscribe(c, topics=["a"])
        await asyncio.sleep(0.1)
        self.assertTrue(a.state["n"] > 0)
        self.assertEqual(b.state["n"], 0)
        self.assertTrue(all("b" not in m for m in c.got))

    async def test_late_subscriber_gets_cached_state_immediately(self):
        async def constant():
            return "x"
        hub = self.make({"a": constant}, interval=5)
        first = Client()
        await hub.subscribe(first)
        await asyncio.sleep(0.05)
        late = Client()
        await hub.subscribe(late)
        self.assertEqual(late.got, [{"type": "state", "a": "x"}])

    async def test_poke_refreshes_before_the_timer(self):
        counter = counter_source()
        hub = self.make({"a": counter}, interval=5, settle=0.01)
        c = Client()
        await hub.subscribe(c)
        await asyncio.sleep(0.05)
        self.assertEqual(len(c.got), 1)
        hub.poke()
        await asyncio.sleep(0.1)
        self.assertEqual(len(c.got), 2)

    async def test_loop_stops_without_clients_and_restarts(self):
        counter = counter_source()
        hub = self.make({"a": counter})
        c = Client()
        await hub.subscribe(c)
        await asyncio.sleep(0.05)
        hub.unsubscribe(c)
        await asyncio.sleep(0.1)
        self.assertTrue(hub._task.done())
        calls = counter.state["n"]
        await asyncio.sleep(0.1)
        self.assertEqual(counter.state["n"], calls)           # nothing polls while nobody is connected
        again = Client()
        await hub.subscribe(again)
        await asyncio.sleep(0.05)
        self.assertEqual(again.got[0]["type"], "state")

    async def test_failing_sources_do_not_stop_the_hub(self):
        async def explodes():
            raise RuntimeError("boom")

        async def unavailable():
            raise ActionError("no player")
        good = counter_source()
        hub = self.make({"bad": explodes, "none": unavailable, "good": good})
        c = Client()
        await hub.subscribe(c)
        await asyncio.sleep(0.12)
        self.assertEqual(c.got[0]["bad"], None)
        self.assertEqual(c.got[0]["none"], None)
        self.assertTrue(len([m for m in c.got if "good" in m]) >= 2)

    async def test_a_dead_client_is_dropped_and_others_keep_working(self):
        hub = self.make({"a": counter_source()})
        dead, alive = Client(broken=True), Client()
        await hub.subscribe(dead)
        await hub.subscribe(alive)
        await asyncio.sleep(0.15)
        self.assertNotIn(dead, hub._clients)
        self.assertTrue(len(alive.got) >= 2)


if __name__ == "__main__":
    unittest.main()
