"""Tests for opaque album-art delivery: URL mapping, local/remote guards, cache and redirects."""

import socket
import struct
import sys
import tempfile
import unittest
import urllib.error
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck import art  # noqa: E402


def make_png(width=8, height=8, colour=(40, 120, 200)):
    """A small, structurally valid PNG that the magic-byte check accepts."""
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff))

    raw = b"".join(b"\x00" + bytes(colour) * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))


class FakeResponse:
    def __init__(self, data, headers=None):
        self.data, self.headers = data, headers or {}

    def read(self, size=-1):
        return self.data if size < 0 else self.data[:size]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeOpener:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def open(self, request, timeout=None):
        self.calls.append((request, timeout))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class ArtTests(unittest.TestCase):
    def setUp(self):
        art.clear_cache()
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cover = self.root / "cover.png"
        self.cover.write_bytes(make_png(12, 12))

    def tearDown(self):
        art.clear_cache()
        self.tmp.cleanup()

    def test_public_url_maps_only_safe_sources(self):
        file_url = art.public_url(self.cover.as_uri())
        self.assertRegex(file_url, r"^/api/art/[0-9a-f]{24}$")
        self.assertEqual(art.public_url(self.cover.as_uri()), file_url)
        self.assertEqual(art.get(file_url.rsplit("/", 1)[-1]), (make_png(12, 12), "image/png"))

        for raw in ("https://example.com/cover.png", "http://example.com/a.jpg"):
            self.assertRegex(art.public_url(raw), r"^/api/art/[0-9a-f]{24}$")

        for raw in (None, 42, "", "javascript:alert(1)", "data:image/png;base64,AAAA",
                    "ftp://example.com/x.png", "file://remotehost/a.png", "file:relative.png",
                    "http:///missing-host", "https://example.com/" + "x" * 2048):
            self.assertEqual(art.public_url(raw), "", raw)
        self.assertIsNone(art.get("not-an-id"))
        self.assertIsNone(art.get("0" * 24))

    def test_local_art_rejects_directories_non_images_and_oversize_files(self):
        text = self.root / "notes.txt"
        text.write_text("hello", encoding="utf-8")
        text_id = art.public_url(text.as_uri()).rsplit("/", 1)[-1]
        self.assertIsNone(art.get(text_id))

        directory_id = art.public_url(self.root.as_uri()).rsplit("/", 1)[-1]
        self.assertIsNone(art.get(directory_id))

        with mock.patch.object(art, "MAX_ART_BYTES", 8):
            big_id = art.public_url(self.cover.as_uri()).rsplit("/", 1)[-1]
            self.assertIsNone(art.get(big_id))

    def test_public_host_guard_rejects_private_loopback_and_mixed_answers(self):
        def resolve(*ips):
            return lambda host, port, type=0: [
                (socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))
                for ip in ips
            ]

        with mock.patch.object(art.socket, "getaddrinfo", resolve("93.184.216.34")):
            self.assertTrue(art._public_host("example.com", 80))
        for address in ("127.0.0.1", "10.1.2.3", "192.168.0.10", "169.254.1.1", "::1",
                        "::ffff:127.0.0.1", "0.0.0.0", "100.64.0.1"):
            with mock.patch.object(art.socket, "getaddrinfo", resolve(address)):
                self.assertFalse(art._public_host("example.com", 80), address)
        with mock.patch.object(art.socket, "getaddrinfo", resolve("93.184.216.34", "127.0.0.1")):
            self.assertFalse(art._public_host("example.com", 80))
        with mock.patch.object(art.socket, "getaddrinfo", side_effect=OSError("no dns")):
            self.assertFalse(art._public_host("example.com", 80))
        with mock.patch.object(art.socket, "getaddrinfo", resolve("not-an-ip")):
            self.assertFalse(art._public_host("example.com", 80))
        self.assertFalse(art._public_host("", 80))

    def test_remote_fetch_validates_size_signature_and_timeout(self):
        opener = FakeOpener([FakeResponse(make_png(4, 4))])
        with mock.patch.object(art, "_build_opener", return_value=opener), \
                mock.patch.object(art, "_public_host", return_value=True):
            art_id = art.public_url("https://example.com/cover.png").rsplit("/", 1)[-1]
            self.assertEqual(art.get(art_id), (make_png(4, 4), "image/png"))
        self.assertEqual(opener.calls[0][1], art.FETCH_TIMEOUT)
        request = opener.calls[0][0]
        self.assertEqual(request.get_header("User-agent"), "PhoneDeck/art")

        opener = FakeOpener([FakeResponse(b"not an image")])
        with mock.patch.object(art, "_build_opener", return_value=opener), \
                mock.patch.object(art, "_public_host", return_value=True):
            art_id = art.public_url("https://example.com/text").rsplit("/", 1)[-1]
            self.assertIsNone(art.get(art_id))

        with mock.patch.object(art, "MAX_ART_BYTES", 16):
            opener = FakeOpener([FakeResponse(b"\x89PNG\r\n\x1a\n" + b"x" * 32)])
            with mock.patch.object(art, "_build_opener", return_value=opener), \
                    mock.patch.object(art, "_public_host", return_value=True):
                art_id = art.public_url("https://example.com/big.png").rsplit("/", 1)[-1]
                self.assertIsNone(art.get(art_id))

        opener = FakeOpener([FakeResponse(make_png(2, 2), {"Content-Length": "999999"})])
        with mock.patch.object(art, "MAX_ART_BYTES", 16), \
                mock.patch.object(art, "_build_opener", return_value=opener), \
                mock.patch.object(art, "_public_host", return_value=True):
            art_id = art.public_url("https://example.com/declared.png").rsplit("/", 1)[-1]
            self.assertIsNone(art.get(art_id))

        opener = FakeOpener([urllib.error.URLError("timed out")])
        with mock.patch.object(art, "_build_opener", return_value=opener), \
                mock.patch.object(art, "_public_host", return_value=True):
            art_id = art.public_url("https://example.com/slow.png").rsplit("/", 1)[-1]
            self.assertIsNone(art.get(art_id))

    def test_remote_redirects_are_rechecked_and_bounded(self):
        redirect = urllib.error.HTTPError(
            "https://public.example/start", 302, "Found",
            {"Location": "http://127.0.0.1/private.png"}, None)
        opener = FakeOpener([redirect])
        guarded = []
        def guard(host, port):
            guarded.append(host)
            return host == "public.example"
        with mock.patch.object(art, "_build_opener", return_value=opener), \
                mock.patch.object(art, "_public_host", side_effect=guard):
            art_id = art.public_url("https://public.example/start").rsplit("/", 1)[-1]
            self.assertIsNone(art.get(art_id))
        self.assertEqual(guarded, ["public.example", "127.0.0.1"])
        self.assertEqual(len(opener.calls), 1)

        loop = urllib.error.HTTPError(
            "https://public.example/start", 302, "Found",
            {"Location": "https://public.example/next.png"}, None)
        opener = FakeOpener([loop for _ in range(art.MAX_REDIRECTS + 1)])
        with mock.patch.object(art, "_build_opener", return_value=opener), \
                mock.patch.object(art, "_public_host", return_value=True):
            art_id = art.public_url("https://public.example/start").rsplit("/", 1)[-1]
            self.assertIsNone(art.get(art_id))
        self.assertEqual(len(opener.calls), art.MAX_REDIRECTS + 1)

    def test_cache_avoids_repeated_reads_and_expires(self):
        clock = {"now": 100.0}
        art_id = art.public_url(self.cover.as_uri()).rsplit("/", 1)[-1]
        with mock.patch.object(art.time, "monotonic", side_effect=lambda: clock["now"]), \
                mock.patch.object(art, "_read_local", wraps=art._read_local) as reader:
            self.assertIsNotNone(art.get(art_id))
            self.assertIsNotNone(art.get(art_id))
            self.assertEqual(reader.call_count, 1)
            clock["now"] += art.CACHE_TTL + 1
            self.assertIsNotNone(art.get(art_id))
            self.assertEqual(reader.call_count, 2)
        art.clear_cache()
        self.assertIsNone(art.get(art_id))


if __name__ == "__main__":
    unittest.main()
