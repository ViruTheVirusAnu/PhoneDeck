"""Test doubles shared by the protocol tests."""
import asyncio
import json

_CLOSED = object()


class FakeSocket:
    """Stands in for a phone's WebSocket. feed() = the phone sends; .sent = what the laptop sent."""

    def __init__(self):
        self.inbox = asyncio.Queue()
        self.sent = []
        self.closed_with = None

    async def receive_text(self):
        from phonedeck.session import Disconnected
        item = await self.inbox.get()
        if item is _CLOSED:
            raise Disconnected()
        return item

    async def send_json(self, data):
        from phonedeck.session import Disconnected
        if self.closed_with is not None:
            raise Disconnected()
        self.sent.append(data)

    async def close(self, code=1000):
        self.closed_with = code
        self.inbox.put_nowait(_CLOSED)

    def feed(self, obj):
        self.inbox.put_nowait(obj if isinstance(obj, str) else json.dumps(obj))

    def hang_up(self):
        self.inbox.put_nowait(_CLOSED)

    def types(self):
        return [m.get("type") for m in self.sent]
