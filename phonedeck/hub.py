"""One shared state poller for every connected phone.

V1 started its own polling loop per phone. The hub polls each topic once per cycle, only for topics
somebody subscribed to, and sends only what changed. Later phases add topics (monitor, discord, sound).
"""
import asyncio
import logging

from .errors import ActionError

log = logging.getLogger("phonedeck.hub")
_MISSING = object()


class StateHub:
    def __init__(self, sources, interval=1.5, settle=0.15):
        self.sources = sources      # {"topic": async callable returning a JSON-able value}
        self.interval = interval    # seconds between polls
        self.settle = settle        # pause after poke() so players/mixers can settle
        self._clients = {}          # client -> set of topics
        self._last = {}
        self._poke = None           # created when the polling task starts, so it belongs to the running loop
        self._task = None

    async def subscribe(self, client, topics=None):
        wanted = set(topics) if topics is not None else set(self.sources)
        self._clients[client] = wanted & set(self.sources)
        initial = {t: self._last[t] for t in self._clients[client] if t in self._last}
        if initial:
            await self._send(client, {"type": "state", **initial})
        if self._task is None or self._task.done():
            self._poke = asyncio.Event()
            self._task = asyncio.create_task(self._run())

    def unsubscribe(self, client):
        self._clients.pop(client, None)

    def poke(self):
        """Something just happened (a button press): refresh soon instead of waiting for the timer."""
        if self._poke is not None:
            self._poke.set()

    async def _run(self):
        try:
            while self._clients:
                await self._refresh()
                try:
                    await asyncio.wait_for(self._poke.wait(), self.interval)
                except asyncio.TimeoutError:
                    pass
                self._poke.clear()          # consume this poke; one arriving during settle stays pending
                await asyncio.sleep(self.settle)
        finally:
            if not self._clients:
                self._last = {}

    async def _refresh(self):
        topics = sorted(set().union(*self._clients.values())) if self._clients else []
        values = await asyncio.gather(*(self._read(t) for t in topics))
        changed = {}
        for topic, value in zip(topics, values):
            if self._last.get(topic, _MISSING) != value:
                self._last[topic] = value
                changed[topic] = value
        if not changed:
            return
        for client, wanted in list(self._clients.items()):
            payload = {t: v for t, v in changed.items() if t in wanted}
            if payload:
                await self._send(client, {"type": "state", **payload})

    async def _read(self, topic):
        try:
            return await self.sources[topic]()
        except ActionError:
            return None
        except Exception:
            log.exception("State source %s failed", topic)
            return None

    async def _send(self, client, message):
        try:
            await client.send_json(message)
        except Exception:
            self._clients.pop(client, None)  # a dead connection must not stop the others
