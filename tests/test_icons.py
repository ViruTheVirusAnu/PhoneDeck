"""Tests for the V2.4 icon engine: theme resolution, safe serving and public views."""

import copy
import hashlib
import stat
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck import art  # noqa: E402
from phonedeck import config as cfgmod  # noqa: E402
from phonedeck import icons  # noqa: E402
from tests.test_server_glue import GlueBase, FakeRequest, body_of  # noqa: E402
from fastapi import HTTPException  # noqa: E402


SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48"><rect width="48" height="48"/></svg>'
PNG = b"\x89PNG\r\n\x1a\n" + b"phone-deck-test"


def valid_png(width=16, height=16):
    """A small structurally valid PNG for upload tests (correct CRCs and IEND)."""
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff))

    raw = b"".join(b"\x00" + b"\x20\x60\xa0" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))



class IconEngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.theme_root = root / "icons"
        self.theme = self.theme_root / "TestTheme"
        (self.theme / "scalable" / "apps").mkdir(parents=True)
        (self.theme / "48x48" / "apps").mkdir(parents=True)
        (self.theme / "index.theme").write_text(
            "[Icon Theme]\nName=TestTheme\nDirectories=scalable/apps,48x48/apps;\n", encoding="utf-8")
        (self.theme / "scalable" / "apps" / "testapp.svg").write_text(SVG, encoding="utf-8")
        (self.theme / "scalable" / "apps" / "media-playback-start.svg").write_text(SVG, encoding="utf-8")
        (self.theme / "scalable" / "apps" / "utilities-terminal.svg").write_text(SVG, encoding="utf-8")
        (self.theme / "48x48" / "apps" / "testapp.png").write_bytes(PNG)

        self.pixmaps = root / "pixmaps"
        self.pixmaps.mkdir()
        (self.pixmaps / "legacy.png").write_bytes(PNG)
        self.absolute = root / "custom.png"
        self.absolute.write_bytes(PNG)
        self.not_an_image = root / "notes.txt"
        self.not_an_image.write_text("hello", encoding="utf-8")

        self.patches = [
            mock.patch.object(icons, "get_icon_roots", return_value=[self.theme_root]),
            mock.patch.object(icons, "get_pixmap_roots", return_value=[self.pixmaps]),
            mock.patch.object(icons, "get_current_theme", return_value="TestTheme"),
        ]
        for p in self.patches:
            p.start()
        icons.clear_cache()

    def tearDown(self):
        icons.clear_cache()
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def test_theme_resolution_prefers_scalable_svg(self):
        self.assertEqual(icons.resolve_icon("testapp"), self.theme / "scalable" / "apps" / "testapp.svg")
        self.assertEqual(icons.resolve_icon("testapp.svg"), self.theme / "scalable" / "apps" / "testapp.svg")

    def test_theme_search_does_not_scan_unrelated_installed_themes(self):
        extra = self.theme_root / "HugeUnrelatedTheme"
        (extra / "scalable" / "apps").mkdir(parents=True)
        (extra / "scalable" / "apps" / "only-there.svg").write_text(SVG, encoding="utf-8")
        icons.clear_cache()
        names = icons._theme_names(self.theme_root)
        self.assertEqual(names[0], "TestTheme")
        self.assertNotIn("HugeUnrelatedTheme", names)
        self.assertIsNone(icons.resolve_icon("only-there"))

    def test_pixmap_and_absolute_paths(self):
        self.assertEqual(icons.resolve_icon("legacy"), self.pixmaps / "legacy.png")
        self.assertEqual(icons.resolve_icon(str(self.absolute)), self.absolute)
        self.assertEqual(icons.resolve_icon(self.absolute.as_uri()), self.absolute)

    def test_rejects_traversal_and_unsupported_files(self):
        self.assertIsNone(icons.resolve_icon("../../etc/passwd"))
        self.assertIsNone(icons.resolve_icon("folder/icon"))
        self.assertIsNone(icons.resolve_icon(str(self.not_an_image)))
        self.assertIsNone(icons.resolve_icon("/etc/passwd"))
        self.assertIsNone(icons.resolve_icon(""))
        self.assertIsNone(icons.resolve_icon(None))

    def test_icon_url_registers_an_opaque_id(self):
        url = icons.icon_url("testapp")
        self.assertRegex(url, r"^/api/icons/[0-9a-f]{24}$")
        icon_id = url.rsplit("/", 1)[-1]
        self.assertEqual(icons.get_icon(icon_id)[0], self.theme / "scalable" / "apps" / "testapp.svg")
        self.assertEqual(icons.get_icon(icon_id)[1], "image/svg+xml")
        self.assertIsNone(icons.get_icon("../../etc/passwd"))
        self.assertIsNone(icons.get_icon("0" * 24))

    def test_icon_id_changes_when_the_file_changes(self):
        first = icons.icon_url("testapp")
        path = self.theme / "scalable" / "apps" / "testapp.svg"
        path.write_text(SVG.replace("48", "64"), encoding="utf-8")
        second = icons.icon_url("testapp")
        self.assertNotEqual(first, second)

    def test_app_aliases_and_action_icons(self):
        self.assertTrue(icons.icon_url_for_app({"id": "terminal", "icon": "⌨️"}))
        self.assertTrue(icons.button_icon_url({"icon": "⏯️", "action": {"type": "media", "value": "play-pause"}}))
        # A deliberately custom emoji is preserved instead of being replaced.
        self.assertIsNone(icons.button_icon_url({"icon": "😀", "action": {"type": "media", "value": "play-pause"}}))

    def test_public_view_has_real_icons_and_hides_argv(self):
        cfg = copy.deepcopy(cfgmod.DEFAULT_CONFIG)
        cfg["apps"].append({"id": "custom", "name": "Custom", "icon": "🚀",
                            "icon_ref": str(self.absolute), "argv": ["custom"]})
        cfg["buttons"].append({"id": "b_custom", "page": "main", "label": "Custom", "icon": "🚀",
                               "color": "#4de2ff", "confirm": False,
                               "action": {"type": "app", "value": "custom"}})
        cfg = cfgmod.validate_config(cfg)
        view = cfgmod.public_view(cfg)
        custom = next(a for a in view["apps"] if a["id"] == "custom")
        button = next(b for b in view["buttons"] if b["id"] == "b_custom")
        self.assertTrue(custom["icon_url"].startswith("/api/icons/"))
        self.assertEqual(button["icon_url"], custom["icon_url"])
        self.assertNotIn("argv", str(view))

    def test_validate_icon_ref(self):
        app = cfgmod.validate_app({"id": "x", "argv": ["x"], "icon_ref": " firefox "})
        self.assertEqual(app["icon_ref"], "firefox")
        for bad in ("x" * 513, 42, "bad\nref"):
            with self.assertRaises(ValueError):
                cfgmod.validate_app({"id": "x", "argv": ["x"], "icon_ref": bad})

        cfg = cfgmod.validate_config(copy.deepcopy(cfgmod.DEFAULT_CONFIG))
        layout = {"pages": cfg["pages"], "buttons": [{
            "id": "b_x", "page": "main", "label": "X", "icon": "⭐", "color": "#4de2ff",
            "action": {"type": "media", "value": "play-pause"}, "icon_ref": "media-playback-start"}]}
        self.assertEqual(cfgmod.validate_layout(layout, cfg)["buttons"][0]["icon_ref"], "media-playback-start")


class CustomIconTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_config = cfgmod.CONFIG_FILE
        cfgmod.CONFIG_FILE = Path(self.tmp.name) / "config.json"
        icons.clear_cache()

    def tearDown(self):
        cfgmod.CONFIG_FILE = self.old_config
        icons.clear_cache()
        self.tmp.cleanup()

    def test_save_is_content_addressed_and_served(self):
        data = valid_png(32, 32)
        ref = icons.save_custom_icon(data)
        self.assertRegex(ref, r"^custom:[0-9a-f]{24}$")
        self.assertEqual(icons.save_custom_icon(data), ref)

        path = icons.resolve_icon(ref)
        self.assertIsNotNone(path)
        self.assertEqual(path, Path(self.tmp.name) / "icons" / f"{ref[7:]}.png")
        self.assertEqual(path.read_bytes(), data)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

        url = icons.icon_url(ref)
        self.assertRegex(url, r"^/api/icons/[0-9a-f]{24}$")
        served = icons.get_icon(url.rsplit("/", 1)[-1])
        self.assertEqual(served, (path, "image/png"))

        different = icons.save_custom_icon(valid_png(32, 33))
        self.assertNotEqual(different, ref)

    def test_upload_validation_rejects_broken_or_oversize_pngs(self):
        good = valid_png(8, 8)
        bad_crc = good[:-1] + bytes([good[-1] ^ 0xFF])
        cases = (
            b"", b"not a png", good[:20], good + b"trailing",
            bad_crc, valid_png(1025, 1), valid_png(1, 1025),
            b"x" * (icons.MAX_CUSTOM_ICON_BYTES + 1),
        )
        for data in cases:
            with self.assertRaises(ValueError):
                icons.save_custom_icon(data)

    def test_custom_refs_stay_inside_the_icon_directory(self):
        outside = Path(self.tmp.name) / "outside.png"
        outside.write_bytes(valid_png(4, 4))
        digest = hashlib.sha256(outside.read_bytes()).hexdigest()[:24]
        self.assertIsNone(icons.resolve_icon(f"custom:{digest}"))
        for bad in ("custom:../../etc/passwd", "custom:" + "A" * 24, "custom:" + "a" * 23,
                    "custom:" + "a" * 25, "custom:", 42):
            self.assertIsNone(icons.resolve_icon(bad))

    def test_custom_ref_is_accepted_by_config_and_layout_validation(self):
        ref = icons.save_custom_icon(valid_png(24, 24))
        app = cfgmod.validate_app({"id": "x", "argv": ["x"], "icon_ref": ref})
        self.assertEqual(app["icon_ref"], ref)
        cfg = cfgmod.validate_config(copy.deepcopy(cfgmod.DEFAULT_CONFIG))
        layout = {"pages": cfg["pages"], "buttons": [{
            "id": "b_x", "page": "main", "label": "X", "icon": "⭐", "color": "#4de2ff",
            "action": {"type": "media", "value": "play-pause"}, "icon_ref": ref}]}
        self.assertEqual(cfgmod.validate_layout(layout, cfg)["buttons"][0]["icon_ref"], ref)


class ServerIconEndpointTests(GlueBase):
    async def test_icon_endpoint_serves_only_registered_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "icon.png"
            path.write_bytes(PNG)
            url = icons.icon_url(str(path))
            icon_id = url.rsplit("/", 1)[-1]
            response = await self.srv.get_icon_file(icon_id)
            self.assertEqual(Path(response.path), path)
            self.assertEqual(response.media_type, "image/png")
            self.assertEqual(response.headers["Cache-Control"],
                             "public, max-age=86400, immutable")
            with self.assertRaises(HTTPException) as cm:
                await self.srv.get_icon_file("0" * 24)
            self.assertEqual(cm.exception.status_code, 404)

    async def test_upload_icon_requires_a_token_and_validates_png(self):
        data = valid_png(24, 24)
        with self.assertRaises(HTTPException) as cm:
            await self.srv.upload_icon(FakeRequest(data))
        self.assertEqual(cm.exception.status_code, 401)

        token = await self.pair()
        result = await self.srv.upload_icon(FakeRequest(data, headers={"Authorization": f"Bearer {token}"}))
        self.assertRegex(result["ref"], r"^custom:[0-9a-f]{24}$")
        self.assertRegex(result["url"], r"^/api/icons/[0-9a-f]{24}$")
        served = await self.srv.get_icon_file(result["url"].rsplit("/", 1)[-1])
        self.assertEqual(Path(served.path).read_bytes(), data)
        self.assertEqual(served.media_type, "image/png")

        bad = await self.srv.upload_icon(FakeRequest(b"not a png",
                                                     headers={"Authorization": f"Bearer {token}"}))
        self.assertEqual(bad.status_code, 400)
        self.assertIn("PNG", body_of(bad)["error"])

        huge = await self.srv.upload_icon(FakeRequest(
            b"x" * (icons.MAX_CUSTOM_ICON_BYTES + 1),
            headers={"Authorization": f"Bearer {token}"}))
        self.assertEqual(huge.status_code, 413)

        declared = await self.srv.upload_icon(FakeRequest(
            data, headers={"Authorization": f"Bearer {token}",
                           "Content-Length": str(icons.MAX_CUSTOM_ICON_BYTES + 1)}))
        self.assertEqual(declared.status_code, 413)

    async def test_art_endpoint_serves_registered_local_art(self):
        art.clear_cache()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cover.png"
            path.write_bytes(valid_png(16, 16))
            url = art.public_url(path.as_uri())
            art_id = url.rsplit("/", 1)[-1]
            response = await self.srv.get_art_file(art_id)
            self.assertEqual(bytes(response.body), valid_png(16, 16))
            self.assertEqual(response.media_type, "image/png")
            self.assertIn("max-age=600", response.headers["Cache-Control"])
            with self.assertRaises(HTTPException) as cm:
                await self.srv.get_art_file("0" * 24)
            self.assertEqual(cm.exception.status_code, 404)
            with self.assertRaises(HTTPException):
                await self.srv.get_art_file("../../etc/passwd")
        art.clear_cache()

    async def test_now_playing_exposes_only_an_opaque_art_url(self):
        np = await self.srv.poll_now_playing()
        self.assertEqual(np["title"], "Around the World")
        self.assertRegex(np["art"], r"^/api/art/[0-9a-f]{24}$")
        self.assertNotIn("x/y.jpg", np["art"])

    async def test_custom_icon_round_trips_through_layout_and_public_view(self):
        token = await self.pair()
        ref = icons.save_custom_icon(valid_png(20, 20))
        original = self.srv.state["cfg"]
        try:
            cfg = self.srv.state["cfg"]
            layout = {"pages": cfg["pages"], "buttons": [{
                "id": "b_upload", "page": cfg["pages"][0]["id"], "label": "Uploaded", "icon": "⭐",
                "color": "#4de2ff", "action": {"type": "media", "value": "play-pause"},
                "icon_ref": ref}], "rev": cfg["layout_rev"]}
            response = await self.srv.put_layout(self.authed(token, layout))
            button = body_of(response)["config"]["buttons"][0]
            self.assertEqual(button["icon_ref"], ref)
            self.assertRegex(button["icon_url"], r"^/api/icons/[0-9a-f]{24}$")
            served = await self.srv.get_icon_file(button["icon_url"].rsplit("/", 1)[-1])
            self.assertEqual(Path(served.path).read_bytes(), valid_png(20, 20))
        finally:
            self.srv.state["cfg"] = original
