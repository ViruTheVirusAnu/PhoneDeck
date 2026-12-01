"""Tests for the V2.4 icon engine: theme resolution, safe serving and public views."""

import copy
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck import config as cfgmod  # noqa: E402
from phonedeck import icons  # noqa: E402
from tests.test_server_glue import GlueBase  # noqa: E402
from fastapi import HTTPException  # noqa: E402


SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48"><rect width="48" height="48"/></svg>'
PNG = b"\x89PNG\r\n\x1a\n" + b"phone-deck-test"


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
