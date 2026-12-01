"""Tracks open WebSocket connections per paired device so a revoked device can be cut off at once."""

import asyncio

from .protocol import CLOSE_REVOKED as REVOKED_CODE  # WebSocket close code 4001: "device revoked"


class Connections:
    def __init__(self):
        self._by_device = {}

    def add(self, device_id, ws):
        self._by_device.setdefault(device_id, set()).add(ws)

    def remove(self, device_id, ws):
        sockets = self._by_device.get(device_id)
        if sockets:
            sockets.discard(ws)
            if not sockets:
                del self._by_device[device_id]

    def count(self, device_id=None):
        if device_id is not None:
            return len(self._by_device.get(device_id, ()))
        return sum(len(s) for s in self._by_device.values())

    @staticmethod
    async def kick(ws):
        """Tell one connection it was revoked, then close it. Never raises: it may already be gone."""
        try:
            await ws.send_json({"type": "revoked"})
        except Exception:
            pass
        try:
            await ws.close(code=REVOKED_CODE)
        except Exception:
            pass

    @staticmethod
    async def _send(ws, message):
        try:
            await asyncio.wait_for(ws.send_json(message), 2.0)
        except Exception:
            pass

    async def broadcast(self, message):
        """Send one message to every connected phone in parallel; a slow phone cannot block the rest."""
        clients = [ws for sockets in list(self._by_device.values()) for ws in list(sockets)]
        if clients:
            await asyncio.gather(*(self._send(ws, message) for ws in clients))

    async def close_device(self, device_id):
        sockets = list(self._by_device.get(device_id, ()))
        for ws in sockets:
            await self.kick(ws)
        return len(sockets)

    async def close_all(self):
        closed = 0
        for device_id in list(self._by_device):
            closed += await self.close_device(device_id)
        return closed
