"""Device management and revocation tests. No network, no FastAPI needed.
Run:  python3 -m unittest discover -s tests -v
"""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck.auth import Auth                              # noqa: E402
from phonedeck.connections import REVOKED_CODE, Connections  # noqa: E402


def pair_one(auth, name, ip="10.0.0.2"):
    code, _ = auth.new_pairing_code()
    return auth.pair(code, name, ip)


class FakeSocket:
    """Stands in for a WebSocket: records what the server sends and how it closes."""
    def __init__(self, broken=False):
        self.sent, self.closed_with, self.broken = [], None, broken

    async def send_json(self, data):
        if self.broken:
            raise RuntimeError("already closed")
        self.sent.append(data)

    async def close(self, code=1000):
        if self.broken:
            raise RuntimeError("already closed")
        self.closed_with = code


class DeviceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "devices.json"
        self.auth = Auth(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_list_devices_never_exposes_the_token_hash(self):
        token = pair_one(self.auth, "Pixel")
        listing = self.auth.list_devices()
        self.assertEqual(len(listing), 1)
        self.assertEqual(set(listing[0]), {"id", "name", "created", "last_seen", "last_ip", "caps"})
        self.assertNotIn("hash", json.dumps(listing))
        self.assertNotIn(token, json.dumps(listing))

    def test_revoke_one_device_leaves_the_others_working(self):
        t1, t2 = pair_one(self.auth, "Phone A"), pair_one(self.auth, "Phone B")
        id1, id2 = self.auth.verify(t1), self.auth.verify(t2)
        self.assertTrue(self.auth.revoke(id1))
        self.assertIsNone(self.auth.verify(t1))
        self.assertFalse(self.auth.has_device(id1))
        self.assertEqual(self.auth.verify(t2), id2)
        self.assertTrue(self.auth.has_device(id2))

    def test_revoke_unknown_id_returns_false_and_changes_nothing(self):
        token = pair_one(self.auth, "Pixel")
        self.assertFalse(self.auth.revoke("nope"))
        self.assertTrue(self.auth.verify(token))

    def test_revoke_survives_a_restart(self):
        t1, t2 = pair_one(self.auth, "A"), pair_one(self.auth, "B")
        self.auth.revoke(self.auth.verify(t1))
        reloaded = Auth(self.path)
        self.assertIsNone(reloaded.verify(t1))
        self.assertTrue(reloaded.verify(t2))

    def test_devices_file_from_v1_still_works(self):
        """A devices.json written by V1 (id, name, hash, created) keeps working unchanged."""
        token = "a-token-paired-before-this-feature"
        self.path.write_text(json.dumps({"devices": [{
            "id": "abcd1234", "name": "Android phone",
            "hash": hashlib.sha256(token.encode()).hexdigest(), "created": 1700000000}]}))
        old = Auth(self.path)
        self.assertEqual(old.verify(token), "abcd1234")
        self.assertEqual(old.list_devices()[0]["name"], "Android phone")
        self.assertTrue(old.revoke("abcd1234"))
        self.assertIsNone(old.verify(token))

    def test_revoke_all_still_works(self):
        t1, t2 = pair_one(self.auth, "A"), pair_one(self.auth, "B")
        self.assertEqual(self.auth.revoke_all(), 2)
        self.assertIsNone(self.auth.verify(t1))
        self.assertIsNone(self.auth.verify(t2))


class ConnectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_revoking_a_device_closes_only_its_sockets(self):
        conns = Connections()
        a1, a2, b1 = FakeSocket(), FakeSocket(), FakeSocket()
        conns.add("A", a1); conns.add("A", a2); conns.add("B", b1)
        self.assertEqual(await conns.close_device("A"), 2)
        for ws in (a1, a2):
            self.assertEqual(ws.sent, [{"type": "revoked"}])
            self.assertEqual(ws.closed_with, REVOKED_CODE)
        self.assertEqual(b1.sent, [])
        self.assertIsNone(b1.closed_with)

    async def test_close_all(self):
        conns = Connections()
        sockets = [FakeSocket(), FakeSocket(), FakeSocket()]
        conns.add("A", sockets[0]); conns.add("B", sockets[1]); conns.add("B", sockets[2])
        self.assertEqual(await conns.close_all(), 3)
        self.assertTrue(all(ws.closed_with == REVOKED_CODE for ws in sockets))

    async def test_unknown_device_is_a_no_op(self):
        self.assertEqual(await Connections().close_device("ghost"), 0)

    async def test_a_broken_socket_does_not_stop_the_others(self):
        conns = Connections()
        broken, healthy = FakeSocket(broken=True), FakeSocket()
        conns.add("A", broken); conns.add("A", healthy)
        await conns.close_device("A")  # must not raise
        self.assertEqual(healthy.closed_with, REVOKED_CODE)

    async def test_add_remove_and_count(self):
        conns = Connections()
        ws = FakeSocket()
        conns.add("A", ws)
        self.assertEqual((conns.count("A"), conns.count()), (1, 1))
        conns.remove("A", ws)
        conns.remove("A", ws)  # removing twice is harmless
        self.assertEqual(conns.count(), 0)


if __name__ == "__main__":
    unittest.main()
