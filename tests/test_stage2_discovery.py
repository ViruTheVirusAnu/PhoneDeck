"""Comprehensive test suite for V2.3 Stage 2: Application Discovery & User-Created Actions.

Tests:
1. XDG .desktop parsing, field-code stripping, NoDisplay/Hidden filtering, directory precedence.
2. Icon heuristic mapping to emojis.
3. System command templates detection and executable verification.
4. REST endpoints:
   - GET /api/apps/discovered (auth required, returns discovered apps)
   - POST /api/apps/discovered/{app_id}/launch (auth required, launches app, 404 on missing)
   - GET /api/commands/templates (auth required, returns supported templates)
5. Custom apps and commands management:
   - Creation, updating, deletion, least-privilege checks (403 for non-manage).
   - Validation against empty argv, invalid IDs, malformed inputs.
6. Execution security: verified argument lists, zero shell=True.
"""

import asyncio
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.test_server_glue import GlueBase, body_of, FakeRequest
from phonedeck import discovery
from phonedeck.errors import ActionError
from fastapi import HTTPException


class TestDesktopDiscovery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)
        self.user_apps = self.tmp_path / "user_apps"
        self.sys_apps = self.tmp_path / "sys_apps"
        self.user_apps.mkdir()
        self.sys_apps.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_parse_desktop_file_valid_application(self):
        # Create a mock executable
        bin_dir = self.tmp_path / "bin"
        bin_dir.mkdir()
        mock_bin = bin_dir / "mybrowser"
        mock_bin.write_text("#!/bin/sh\nexit 0\n")
        mock_bin.chmod(0o755)

        desktop_file = self.user_apps / "mybrowser.desktop"
        desktop_file.write_text(f"""[Desktop Entry]
Version=1.0
Type=Application
Name=My Custom Browser
Comment=Browse the world
Exec={mock_bin} %u --new-window %F --file=%f --name=100%%
Icon=web-browser
Categories=Network;WebBrowser;
""")

        app = discovery.parse_desktop_file(desktop_file)
        self.assertIsNotNone(app)
        self.assertEqual(app["name"], "My Custom Browser")
        # %u, %F and embedded %f are stripped; %% becomes a literal percent.
        self.assertEqual(app["argv"], [str(mock_bin), "--new-window", "--file=", "--name=100%"])
        self.assertEqual(app["icon"], "🌐")
        self.assertEqual(app["comment"], "Browse the world")
        self.assertIn("WebBrowser", app["categories"])
        self.assertEqual(app["desktop_id"], "mybrowser")
        self.assertTrue(app["available"])
        self.assertFalse(app["hidden"])

    def test_parse_desktop_file_filters_nodisplay_and_hidden(self):
        bin_dir = self.tmp_path / "bin"
        bin_dir.mkdir()
        mock_bin = bin_dir / "app"
        mock_bin.write_text("#!/bin/sh\nexit 0\n")
        mock_bin.chmod(0o755)

        # NoDisplay = true
        f1 = self.user_apps / "f1.desktop"
        f1.write_text(f"[Desktop Entry]\nType=Application\nName=Hidden App\nExec={mock_bin}\nNoDisplay=true\n")
        self.assertIsNone(discovery.parse_desktop_file(f1))

        # Hidden = true
        f2 = self.user_apps / "f2.desktop"
        f2.write_text(f"[Desktop Entry]\nType=Application\nName=Deleted App\nExec={mock_bin}\nHidden=true\n")
        self.assertIsNone(discovery.parse_desktop_file(f2))

        # Type != Application
        f3 = self.user_apps / "f3.desktop"
        f3.write_text(f"[Desktop Entry]\nType=Link\nName=Web Link\nExec={mock_bin}\nURL=https://example.com\n")
        self.assertIsNone(discovery.parse_desktop_file(f3))

        # Executable does not exist
        f4 = self.user_apps / "f4.desktop"
        f4.write_text("[Desktop Entry]\nType=Application\nName=Ghost\nExec=non_existent_executable_12345 %f\n")
        self.assertIsNone(discovery.parse_desktop_file(f4))

    def test_parse_desktop_file_can_reveal_hidden_and_unavailable(self):
        f1 = self.user_apps / "hidden_app.desktop"
        f1.write_text("[Desktop Entry]\nType=Application\nName=Hidden App\nExec=/bin/sh -c true\nNoDisplay=true\n")

        app = discovery.parse_desktop_file(f1, include_hidden=True, require_executable=False)
        self.assertIsNotNone(app)
        self.assertTrue(app["hidden"])
        self.assertTrue(app["available"])
        self.assertEqual(app["argv"], ["/bin/sh", "-c", "true"])

        f2 = self.user_apps / "ghost.desktop"
        f2.write_text("[Desktop Entry]\nType=Application\nName=Ghost\nExec=non_existent_executable_12345\n")
        app = discovery.parse_desktop_file(f2, require_executable=False)
        self.assertIsNotNone(app)
        self.assertFalse(app["available"])
        self.assertFalse(app["hidden"])

    def test_discovery_scans_nested_directories_and_reports_flags(self):
        bin_dir = self.tmp_path / "bin"
        bin_dir.mkdir()
        mock_bin = bin_dir / "nested_app"
        mock_bin.write_text("#!/bin/sh\nexit 0\n")
        mock_bin.chmod(0o755)

        nested = self.user_apps / "kde4"
        nested.mkdir()
        (nested / "editor.desktop").write_text(
            f"[Desktop Entry]\nType=Application\nName=Nested Editor\nExec={mock_bin} %F\n")

        (self.user_apps / "hidden.desktop").write_text(
            f"[Desktop Entry]\nType=Application\nName=Hidden Thing\nExec={mock_bin}\nNoDisplay=true\n")
        (self.user_apps / "missing.desktop").write_text(
            "[Desktop Entry]\nType=Application\nName=Missing Thing\nExec=definitely_missing_98765\n")

        with mock.patch("phonedeck.discovery.get_xdg_application_dirs", return_value=[self.user_apps]):
            apps = discovery.discover_applications(
                force_refresh=True, include_hidden=True, include_unavailable=True)
            by_name = {a["name"]: a for a in apps}
            self.assertEqual(set(by_name), {"Nested Editor", "Hidden Thing", "Missing Thing"})
            self.assertEqual(by_name["Nested Editor"]["desktop_id"], "kde4-editor")
            self.assertEqual(by_name["Nested Editor"]["argv"], [str(mock_bin)])
            self.assertTrue(by_name["Hidden Thing"]["hidden"])
            self.assertFalse(by_name["Missing Thing"]["available"])

            # Defaults keep the original strict behaviour for compatibility.
            strict = discovery.discover_applications()
            self.assertEqual([a["name"] for a in strict], ["Nested Editor"])

            # Hidden/unavailable entries remain resolvable for adding and launching.
            self.assertIsNotNone(discovery.get_discovered_app("missing"))
            self.assertIsNotNone(discovery.get_discovered_app("hidden"))

    def test_directory_precedence_user_overrides_system(self):
        bin_dir = self.tmp_path / "bin"
        bin_dir.mkdir()
        bin_a = bin_dir / "bin_a"
        bin_a.write_text("#!/bin/sh\nexit 0\n")
        bin_a.chmod(0o755)
        bin_b = bin_dir / "bin_b"
        bin_b.write_text("#!/bin/sh\nexit 0\n")
        bin_b.chmod(0o755)

        # Same desktop file ID in both user and system dirs
        (self.sys_apps / "editor.desktop").write_text(f"[Desktop Entry]\nType=Application\nName=System Editor\nExec={bin_a}\n")
        (self.user_apps / "editor.desktop").write_text(f"[Desktop Entry]\nType=Application\nName=User Custom Editor\nExec={bin_b}\n")

        with mock.patch("phonedeck.discovery.get_xdg_application_dirs", return_value=[self.user_apps, self.sys_apps]):
            apps = discovery.discover_applications(force_refresh=True)
            self.assertEqual(len(apps), 1)
            self.assertEqual(apps[0]["name"], "User Custom Editor")
            self.assertEqual(apps[0]["argv"], [str(bin_b)])

    def test_icon_mapping(self):
        self.assertEqual(discovery.map_icon("org.mozilla.firefox", "Network;WebBrowser;", "Firefox"), "🦊")
        self.assertEqual(discovery.map_icon("google-chrome", "Network;WebBrowser;", "Google Chrome"), "🌐")
        self.assertEqual(discovery.map_icon("konsole", "System;TerminalEmulator;", "Konsole"), "⌨️")
        self.assertEqual(discovery.map_icon("code", "Development;IDE;", "Visual Studio Code"), "💻")
        self.assertEqual(discovery.map_icon("com.spotify.Client", "AudioVideo;Audio;", "Spotify"), "🎧")
        self.assertEqual(discovery.map_icon("vlc", "AudioVideo;Player;", "VLC media player"), "🎬")
        self.assertEqual(discovery.map_icon("discord", "Network;InstantMessaging;", "Discord"), "💬")
        self.assertEqual(discovery.map_icon("steam", "Game;", "Steam"), "🎮")
        self.assertEqual(discovery.map_icon("org.gnome.Nautilus", "System;FileManager;", "Files"), "📁")
        self.assertEqual(discovery.map_icon("spectacle", "Utility;", "Spectacle"), "📷")
        self.assertEqual(discovery.map_icon("unknown_tool", "Unknown;", "Random Utility"), "🚀")

    def test_command_templates_filtering(self):
        templates = discovery.get_command_templates()
        self.assertIsInstance(templates, list)
        for t in templates:
            self.assertIn("id", t)
            self.assertIn("name", t)
            self.assertIn("argv", t)
            self.assertIn("icon", t)
            # Executable must exist on the system
            exe = t["argv"][0]
            self.assertIsNotNone(shutil.which(exe), f"Template {t['id']} executable {exe} not found on system")


class TestDiscoveryAndActionEndpoints(GlueBase):
    async def test_get_discovered_apps_endpoint(self):
        # 1. Unauthenticated request rejected with 401
        with self.assertRaises(HTTPException) as cm:
            await self.srv.list_discovered_apps(FakeRequest())
        self.assertEqual(cm.exception.status_code, 401)

        # 2. Authenticated request succeeds
        token = await self.pair("Pixel")
        fake_apps = [{"id": "demo", "name": "Demo", "hidden": False, "available": True}]
        with mock.patch("phonedeck.discovery.discover_applications", return_value=fake_apps) as scan:
            res = body_of(await self.srv.list_discovered_apps(self.authed(token), refresh=True))
            self.assertEqual(res["apps"], fake_apps)
            scan.assert_called_once_with(
                force_refresh=True, include_hidden=True, include_unavailable=True)

    async def test_launch_discovered_app_endpoint(self):
        # Unauthenticated -> 401
        with self.assertRaises(HTTPException) as cm:
            await self.srv.launch_discovered_app("any_app", FakeRequest())
        self.assertEqual(cm.exception.status_code, 401)

        token = await self.pair("Pixel")

        # Launching an app that is NOT in the deck allowlist is an admin action.
        with self.assertRaises(HTTPException) as cm:
            await self.srv.launch_discovered_app("fake_test_app", self.authed(token))
        self.assertEqual(cm.exception.status_code, 403)
        self.srv.auth.set_cap(self.srv.auth.verify(token), "manage", True)

        # Non-existent app -> 404
        with self.assertRaises(HTTPException) as cm:
            await self.srv.launch_discovered_app("definitely_non_existent_app_999", self.authed(token))
        self.assertEqual(cm.exception.status_code, 404)

        # Valid discovered app launches securely
        fake_app = {"id": "fake_test_app", "name": "Fake App", "argv": ["echo", "hello"]}
        with mock.patch("phonedeck.discovery.get_discovered_app", return_value=fake_app):
            with mock.patch("phonedeck.system.launch", new_callable=mock.AsyncMock) as mock_launch:
                res = body_of(await self.srv.launch_discovered_app("fake_test_app", self.authed(token)))
                self.assertTrue(res["ok"])
                self.assertEqual(res["launched"], "fake_test_app")
                mock_launch.assert_called_once_with(["echo", "hello"])

        # An entry whose executable is gone reports a clear conflict instead of a 500.
        fake_missing = {"id": "ghost_app", "name": "Ghost", "argv": ["definitely_missing_98765"],
                        "available": False}
        with mock.patch("phonedeck.discovery.get_discovered_app", return_value=fake_missing):
            res = await self.srv.launch_discovered_app("ghost_app", self.authed(token))
            self.assertEqual(res.status_code, 409)
            self.assertIn("not found", body_of(res)["error"])

        # A launch failure (for example systemd-run refusing) is a clean 400.
        with mock.patch("phonedeck.discovery.get_discovered_app", return_value=fake_app):
            with mock.patch("phonedeck.system.launch", side_effect=ActionError("could not start")):
                res = await self.srv.launch_discovered_app("fake_test_app", self.authed(token))
                self.assertEqual(res.status_code, 400)
                self.assertEqual(body_of(res)["error"], "could not start")

    async def test_get_command_templates_endpoint(self):
        # Unauthenticated -> 401
        with self.assertRaises(HTTPException) as cm:
            await self.srv.list_command_templates(FakeRequest())
        self.assertEqual(cm.exception.status_code, 401)

        token = await self.pair("Pixel")
        res = body_of(await self.srv.list_command_templates(self.authed(token)))
        self.assertIn("templates", res)
        self.assertIsInstance(res["templates"], list)

    async def test_custom_app_and_command_crud_and_permissions(self):
        norm_token = await self.pair("NormPhone")
        mgr_token = await self.pair("MgrPhone")
        mgr_id = self.srv.auth.verify(mgr_token)
        self.srv.auth.set_cap(mgr_id, "manage", True)

        # 1. Non-manager cannot create app (403)
        with self.assertRaises(HTTPException) as cm:
            await self.srv.create_app(self.authed(norm_token, {"id": "my_app", "name": "My App", "argv": ["echo", "1"]}))
        self.assertEqual(cm.exception.status_code, 403)

        # 2. Manager creates app (201)
        create_res = body_of(await self.srv.create_app(self.authed(mgr_token, {
            "id": "my_app", "name": "My App", "icon": "🚀", "argv": ["echo", "test"]
        })))
        self.assertTrue(create_res["ok"])
        self.assertEqual(create_res["app"]["id"], "my_app")

        # 3. Manager updates app
        update_res = body_of(await self.srv.update_app("my_app", self.authed(mgr_token, {
            "id": "my_app_renamed", "name": "Renamed App", "icon": "🌐", "argv": ["echo", "updated"]
        })))
        self.assertTrue(update_res["ok"])
        self.assertEqual(update_res["app"]["id"], "my_app_renamed")

        # 4. Manager deletes app
        del_res = body_of(await self.srv.delete_app("my_app_renamed", self.authed(mgr_token)))
        self.assertTrue(del_res["ok"])

        # 5. Non-manager cannot create command (403)
        with self.assertRaises(HTTPException) as cm:
            await self.srv.create_command(self.authed(norm_token, {"id": "my_cmd", "name": "My Cmd", "argv": ["echo", "1"]}))
        self.assertEqual(cm.exception.status_code, 403)

        # 6. Manager creates command
        cmd_res = body_of(await self.srv.create_command(self.authed(mgr_token, {
            "id": "lock_cmd", "name": "Lock Screen", "argv": ["loginctl", "lock-session"]
        })))
        self.assertTrue(cmd_res["ok"])
        self.assertEqual(cmd_res["command"]["id"], "lock_cmd")

        # 7. Invalid input validation (empty argv, bad characters in id)
        bad_app_res = await self.srv.create_app(self.authed(mgr_token, {"id": "bad app spaces", "argv": ["echo"]}))
        self.assertEqual(bad_app_res.status_code, 400)

        bad_cmd_res = await self.srv.create_command(self.authed(mgr_token, {"id": "cmd", "argv": []}))
        self.assertEqual(bad_cmd_res.status_code, 400)


if __name__ == "__main__":
    unittest.main()
