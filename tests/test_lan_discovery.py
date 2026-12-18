import json
import socket
import unittest

from phonedeck import lan


class DiscoveryProtocolTests(unittest.TestCase):
    def test_valid_probe_returns_secret_free_identity(self):
        probe = b'{"phonedeck":"discover","v":1}'
        out = lan.handle_probe(probe, "192.168.1.50", name="Studio-PC", port=8765,
                               protocol=2, version="2.8.0")
        self.assertIsNotNone(out)
        body = json.loads(out)
        self.assertEqual(body, {"phonedeck": "phone", "v": 1, "name": "Studio-PC",
                                "port": 8765, "protocol": 2, "version": "2.8.0"})
        self.assertNotIn("code", body)
        self.assertNotIn("token", body)

    def test_rejects_bad_packets_and_non_lan_peers(self):
        good = {"phonedeck": "discover", "v": 1}
        for raw in (b"", b"not json", b"{}", b'{"phonedeck":"discover","v":2}',
                    b'{"phonedeck":"other","v":1}', b"x" * 513, b'{"phonedeck":"discover","v":1,"x":1}',
                    b'{"phonedeck":"discover","v":1,"v":1}',
                    b'{"phonedeck":"discover","phonedeck":"discover","v":1}'):
            self.assertIsNone(lan.handle_probe(raw, "192.168.1.50", name="PC", port=8765,
                                               protocol=2, version="2.8.0"))
        for peer in ("8.8.8.8", "not-an-ip", ""):
            self.assertIsNone(lan.handle_probe(json.dumps(good).encode(), peer, name="PC",
                                               port=8765, protocol=2, version="2.8.0"))

    def test_clean_name_and_lan_peer_checks(self):
        self.assertEqual(lan.clean_name("  Studio\x00 PC\n"), "Studio PC")
        self.assertEqual(lan.clean_name("Café PC"), "Caf PC")
        self.assertEqual(lan.clean_name("日本語"), "PhoneDeck")
        self.assertEqual(lan.clean_name(""), "PhoneDeck")
        self.assertLessEqual(len(lan.clean_name("x" * 200)), 64)
        self.assertTrue(lan.is_lan_peer("192.168.1.2"))
        self.assertTrue(lan.is_lan_peer("127.0.0.1"))
        self.assertTrue(lan.is_lan_peer("fe80::1"))
        self.assertTrue(lan.is_lan_peer("::ffff:10.0.0.5"))
        self.assertFalse(lan.is_lan_peer("8.8.8.8"))
        self.assertFalse(lan.is_lan_peer("bad"))


class DiscoveryResponderTests(unittest.TestCase):
    def test_loopback_round_trip_and_stop(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))
        responder = lan.DiscoveryResponder(0, 8765, "Studio-PC", 2, "2.8.0", bind_host="127.0.0.1")
        self.assertTrue(responder.start())
        self.assertGreater(responder.port, 0)
        sock.settimeout(2)
        sock.sendto(b'{"phonedeck":"discover","v":1}', ("127.0.0.1", responder.port))
        data, _ = sock.recvfrom(512)
        self.assertEqual(json.loads(data)["port"], 8765)
        sock.sendto(b"bad", ("127.0.0.1", responder.port))
        sock.settimeout(0.2)
        with self.assertRaises(socket.timeout):
            sock.recvfrom(512)
        responder.stop()
        responder.stop()                      # idempotent
        sock.close()

    def test_busy_port_returns_false_without_raising(self):
        holder = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        holder.bind(("127.0.0.1", 0))
        port = holder.getsockname()[1]
        responder = lan.DiscoveryResponder(port, 8765, "PC", 2, "2.8.0", bind_host="127.0.0.1")
        self.assertFalse(responder.start())
        holder.close()

    def test_env_parsing(self):
        self.assertEqual(lan.discovery_port_from_env({}), 8766)
        self.assertEqual(lan.discovery_port_from_env({"PHONEDECK_DISCOVERY_PORT": "0"}), 0)
        self.assertEqual(lan.discovery_port_from_env({"PHONEDECK_DISCOVERY_PORT": "9000"}), 9000)
        for bad in ("-1", "70000", "abc"):
            self.assertEqual(lan.discovery_port_from_env({"PHONEDECK_DISCOVERY_PORT": bad}), 0)


class StartupLanDiscoveryTests(unittest.TestCase):
    def test_loopback_bind_hosts_skip_discovery(self):
        from phonedeck.__main__ import lan_discovery_allowed
        for host in ("127.0.0.1", "127.0.0.2", "::1", "[::1]", "0:0:0:0:0:0:0:1",
                     "localhost", "LOCALHOST"):
            self.assertFalse(lan_discovery_allowed(host))
        for host in ("0.0.0.0", "::", "192.168.1.10", "localhost.example"):
            self.assertTrue(lan_discovery_allowed(host))


if __name__ == "__main__":
    unittest.main()
