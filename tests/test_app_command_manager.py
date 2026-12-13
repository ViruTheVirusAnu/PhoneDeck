"""Automated tests for PhoneDeck V2.2 App & Command Manager.

Tests:
- Listing apps and commands.
- Adding valid entries.
- Editing existing entries.
- Deleting entries.
- Duplicate ID rejection.
- Invalid input rejection.
- Unauthorized access (401).
- Missing manage capability (403).
- Configuration persistence.
- Atomic configuration writes and backups.
- Existing functionality remaining unaffected.
"""
import asyncio
import copy
import json
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.test_server_glue import GlueBase, body_of, FakeRequest  # noqa: E402
from phonedeck import config as cfgmod  # noqa: E402
from fastapi import HTTPException  # noqa: E402


class ConfigAppCommandUnitTests(unittest.TestCase):
    """Direct unit tests for config.py validation and mutation helpers."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "config.json"
        self.cfg = cfgmod.load_config(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_validate_app_valid(self):
        app = cfgmod.validate_app({"id": "gimp", "name": "GIMP", "icon": "🎨", "argv": ["gimp", "-s"]})
        self.assertEqual(app["id"], "gimp")
        self.assertEqual(app["name"], "GIMP")
        self.assertEqual(app["icon"], "🎨")
        self.assertEqual(app["argv"], ["gimp", "-s"])

    def test_validate_app_string_argv_parsed(self):
        app = cfgmod.validate_app({"id": "calc", "argv": "gnome-calculator --new-window"})
        self.assertEqual(app["argv"], ["gnome-calculator", "--new-window"])
        self.assertEqual(app["name"], "calc")
        self.assertEqual(app["icon"], "🚀")

    def test_validate_app_invalid_ids(self):
        for bad_id in ["", "app with space", "app/slash", "app;reboot", "a" * 41]:
            with self.assertRaises(ValueError):
                cfgmod.validate_app({"id": bad_id, "argv": ["app"]})

    def test_validate_app_duplicate_id(self):
        existing = [{"id": "firefox", "name": "Firefox", "argv": ["firefox"]}]
        with self.assertRaises(ValueError) as cm:
            cfgmod.validate_app({"id": "firefox", "argv": ["firefox"]}, existing_apps=existing)
        self.assertIn("already exists", str(cm.exception))

        # Editing the same app id is allowed
        clean = cfgmod.validate_app({"id": "firefox", "argv": ["firefox"]}, existing_apps=existing, current_id="firefox")
        self.assertEqual(clean["id"], "firefox")

    def test_validate_app_invalid_argv(self):
        for bad_argv in [[], [""], ["   "], "   ", None, 123, ["good", 123]]:
            with self.assertRaises(ValueError):
                cfgmod.validate_app({"id": "test", "argv": bad_argv})

    def test_validate_command_valid_and_invalid(self):
        cmd = cfgmod.validate_command({"id": "reboot", "name": "Reboot", "argv": ["systemctl", "reboot"]})
        self.assertEqual(cmd["id"], "reboot")
        self.assertEqual(cmd["argv"], ["systemctl", "reboot"])

        # Duplicate rejection
        existing = [{"id": "reboot", "name": "Reboot", "argv": ["reboot"]}]
        with self.assertRaises(ValueError):
            cfgmod.validate_command({"id": "reboot", "argv": ["reboot"]}, existing_commands=existing)

        # Allow same ID when editing
        clean = cfgmod.validate_command({"id": "reboot", "argv": ["reboot"]}, existing_commands=existing, current_id="reboot")
        self.assertEqual(clean["id"], "reboot")

        # Invalid argv
        with self.assertRaises(ValueError):
            cfgmod.validate_command({"id": "reboot", "argv": []})

    def test_add_update_delete_app_and_button_migration(self):
        # Initial config has button pointing to firefox
        self.assertTrue(any(b["action"].get("value") == "firefox" for b in self.cfg["buttons"]))

        # Add app
        new_cfg, clean_app = cfgmod.add_app(self.cfg, {"id": "inkscape", "name": "Inkscape", "argv": ["inkscape"]})
        self.assertEqual(clean_app["id"], "inkscape")
        self.assertEqual(new_cfg["layout_rev"], self.cfg["layout_rev"] + 1)
        self.assertTrue(any(a["id"] == "inkscape" for a in new_cfg["apps"]))

        # Update app and rename ID from firefox to firefox-nightly
        updated_cfg, clean_updated = cfgmod.update_app(
            new_cfg, "firefox", {"id": "firefox-nightly", "name": "Firefox Nightly", "argv": ["firefox-nightly"]})
        self.assertEqual(clean_updated["id"], "firefox-nightly")
        self.assertFalse(any(a["id"] == "firefox" for a in updated_cfg["apps"]))
        self.assertTrue(any(a["id"] == "firefox-nightly" for a in updated_cfg["apps"]))
        # Button pointing to old ID is migrated!
        self.assertTrue(any(b["action"].get("value") == "firefox-nightly" for b in updated_cfg["buttons"]))
        self.assertFalse(any(b["action"].get("value") == "firefox" for b in updated_cfg["buttons"]))

        # Delete app cleans up referencing buttons
        deleted_cfg, deleted_app = cfgmod.delete_app(updated_cfg, "firefox-nightly")
        self.assertEqual(deleted_app["id"], "firefox-nightly")
        self.assertFalse(any(a["id"] == "firefox-nightly" for a in deleted_cfg["apps"]))
        # Buttons cleaned up
        self.assertFalse(any(b["action"].get("value") == "firefox-nightly" for b in deleted_cfg["buttons"]))
        # Layout validation still completely passes
        validated = cfgmod.validate_layout({"pages": deleted_cfg["pages"], "buttons": deleted_cfg["buttons"]}, deleted_cfg)
        self.assertEqual(len(validated["buttons"]), len(deleted_cfg["buttons"]))

    def test_add_update_delete_command_and_button_migration(self):
        # Initial config has button pointing to lock command
        self.assertTrue(any(b["action"].get("value") == "lock" for b in self.cfg["buttons"]))

        # Add command
        new_cfg, clean_cmd = cfgmod.add_command(self.cfg, {"id": "mute_all", "name": "Mute All", "argv": ["pamixer", "-m"]})
        self.assertEqual(clean_cmd["id"], "mute_all")
        self.assertTrue(any(c["id"] == "mute_all" for c in new_cfg["commands"]))

        # Update command and rename ID from lock to lock-desktop
        updated_cfg, _ = cfgmod.update_command(
            new_cfg, "lock", {"id": "lock-desktop", "name": "Lock Screen", "argv": ["loginctl", "lock-session"]})
        self.assertTrue(any(b["action"].get("value") == "lock-desktop" for b in updated_cfg["buttons"]))
        self.assertFalse(any(b["action"].get("value") == "lock" for b in updated_cfg["buttons"]))

        # Delete command cleans up referencing buttons
        deleted_cfg, _ = cfgmod.delete_command(updated_cfg, "lock-desktop")
        self.assertFalse(any(c["id"] == "lock-desktop" for c in deleted_cfg["commands"]))
        self.assertFalse(any(b["action"].get("value") == "lock-desktop" for b in deleted_cfg["buttons"]))

    def test_app_and_command_changes_reach_into_macro_steps(self):
        cfg = copy.deepcopy(self.cfg)
        cfg["buttons"].append({
            "id": "b_combo", "page": "main", "label": "Combo", "icon": "⭐", "color": "#000000",
            "action": {"type": "macro", "steps": [
                {"action": {"type": "media", "value": "play-pause"}, "delay": 0},
                {"action": {"type": "app", "value": "firefox"}, "delay": 100},
                {"action": {"type": "command", "value": "lock"}, "delay": 0},
            ]},
            "confirm": False,
        })
        renamed, _ = cfgmod.update_app(
            cfg, "firefox", {"id": "firefox-nightly", "name": "Firefox Nightly", "argv": ["firefox-nightly"]})
        combo = next(b for b in renamed["buttons"] if b["id"] == "b_combo")
        self.assertEqual([s["action"] for s in combo["action"]["steps"]], [
            {"type": "media", "value": "play-pause"},
            {"type": "app", "value": "firefox-nightly"},
            {"type": "command", "value": "lock"},
        ])

        # Deleting the app drops only that step; the rest of the sequence stays usable.
        deleted, _ = cfgmod.delete_app(renamed, "firefox-nightly")
        combo = next(b for b in deleted["buttons"] if b["id"] == "b_combo")
        self.assertEqual([s["action"] for s in combo["action"]["steps"]], [
            {"type": "media", "value": "play-pause"},
            {"type": "command", "value": "lock"},
        ])

        gone, _ = cfgmod.delete_command(deleted, "lock")
        combo = next(b for b in gone["buttons"] if b["id"] == "b_combo")
        self.assertEqual([s["action"] for s in combo["action"]["steps"]],
                         [{"type": "media", "value": "play-pause"}])
        cfgmod.validate_layout({"pages": gone["pages"], "buttons": gone["buttons"]}, gone)

        # A macro whose only step points at a deleted entry is removed with it.
        only = copy.deepcopy(cfg)
        only["buttons"].append({
            "id": "b_only", "page": "main", "label": "Only", "icon": "⭐", "color": "#000000",
            "action": {"type": "macro", "steps": [{"action": {"type": "app", "value": "firefox"}, "delay": 0}]},
            "confirm": False,
        })
        without, _ = cfgmod.delete_app(only, "firefox")
        self.assertFalse(any(b["id"] == "b_only" for b in without["buttons"]))

    def test_app_and_command_changes_reach_into_toggle_states(self):
        cfg = copy.deepcopy(self.cfg)
        cfg["buttons"].append({
            "id": "b_toggle", "page": "main", "label": "Toggle", "icon": "🔁", "color": "#000000",
            "action": {"type": "toggle", "states": [
                {"action": {"type": "app", "value": "firefox"}, "label": "Browser"},
                {"action": {"type": "macro", "steps": [
                    {"action": {"type": "command", "value": "lock"}, "delay": 0},
                    {"action": {"type": "media", "value": "next"}, "delay": 0},
                ]}},
            ]},
            "confirm": False,
        })

        renamed, _ = cfgmod.update_app(
            cfg, "firefox", {"id": "firefox-nightly", "name": "Firefox Nightly", "argv": ["firefox-nightly"]})
        toggle = next(b for b in renamed["buttons"] if b["id"] == "b_toggle")
        self.assertEqual(toggle["action"]["states"][0]["action"],
                         {"type": "app", "value": "firefox-nightly"})

        renamed, _ = cfgmod.update_command(
            renamed, "lock", {"id": "lock-desktop", "name": "Lock", "argv": ["loginctl", "lock-session"]})
        toggle = next(b for b in renamed["buttons"] if b["id"] == "b_toggle")
        self.assertEqual(toggle["action"]["states"][1]["action"]["steps"][0]["action"],
                         {"type": "command", "value": "lock-desktop"})

        # A deleted direct target leaves only one usable state, so the whole toggle is removed.
        gone, _ = cfgmod.delete_app(renamed, "firefox-nightly")
        self.assertFalse(any(b["id"] == "b_toggle" for b in gone["buttons"]))
        cfgmod.validate_layout({"pages": gone["pages"], "buttons": gone["buttons"]}, gone)

        # A deleted step inside a macro state prunes that step and keeps the toggle.
        gone, _ = cfgmod.delete_command(renamed, "lock-desktop")
        toggle = next(b for b in gone["buttons"] if b["id"] == "b_toggle")
        self.assertEqual(toggle["action"]["states"][1]["action"]["steps"], [
            {"action": {"type": "media", "value": "next"}, "delay": 0},
        ])
        cfgmod.validate_layout({"pages": gone["pages"], "buttons": gone["buttons"]}, gone)


class AppCommandApiTests(GlueBase):
    """End-to-end API tests for App & Command Manager endpoints."""

    async def test_unauthorized_access_rejected_with_401(self):
        # No token
        endpoints = [
            ("get", self.srv.list_apps, [FakeRequest()]),
            ("post", self.srv.create_app, [FakeRequest({"id": "test", "argv": ["test"]})]),
            ("put", self.srv.update_app, ["test", FakeRequest({"id": "test", "argv": ["test"]})]),
            ("delete", self.srv.delete_app, ["test", FakeRequest()]),
            ("get", self.srv.list_commands, [FakeRequest()]),
            ("post", self.srv.create_command, [FakeRequest({"id": "test", "argv": ["test"]})]),
            ("put", self.srv.update_command, ["test", FakeRequest({"id": "test", "argv": ["test"]})]),
            ("delete", self.srv.delete_command, ["test", FakeRequest()]),
        ]
        for name, fn, args in endpoints:
            with self.subTest(endpoint=name):
                with self.assertRaises(HTTPException) as cm:
                    await fn(*args)
                self.assertEqual(cm.exception.status_code, 401)

        # Invalid token
        bad_req = FakeRequest(headers={"Authorization": "Bearer not-a-real-token"})
        with self.assertRaises(HTTPException) as cm:
            await self.srv.list_apps(bad_req)
        self.assertEqual(cm.exception.status_code, 401)

    async def test_missing_manage_capability_rejected_with_403(self):
        # Paired device has only default ["deck"] capability
        deck_token = await self.pair("DeckPhone")
        endpoints = [
            ("get", self.srv.list_apps, [self.authed(deck_token)]),
            ("post", self.srv.create_app, [self.authed(deck_token, {"id": "test", "argv": ["test"]})]),
            ("put", self.srv.update_app, ["test", self.authed(deck_token, {"id": "test", "argv": ["test"]})]),
            ("delete", self.srv.delete_app, ["test", self.authed(deck_token)]),
            ("get", self.srv.list_commands, [self.authed(deck_token)]),
            ("post", self.srv.create_command, [self.authed(deck_token, {"id": "test", "argv": ["test"]})]),
            ("put", self.srv.update_command, ["test", self.authed(deck_token, {"id": "test", "argv": ["test"]})]),
            ("delete", self.srv.delete_command, ["test", self.authed(deck_token)]),
        ]
        for name, fn, args in endpoints:
            with self.subTest(endpoint=name):
                with self.assertRaises(HTTPException) as cm:
                    await fn(*args)
                self.assertEqual(cm.exception.status_code, 403)
                self.assertIn("manage applications or commands", cm.exception.detail)

    async def test_apps_full_lifecycle_with_manage_capability(self):
        token = await self.pair("AdminPhone")
        dev_id = self.srv.auth.verify(token)
        self.srv.auth.set_cap(dev_id, "manage", True)

        # 1. List apps
        res = body_of(await self.srv.list_apps(self.authed(token)))
        self.assertIn("apps", res)
        initial_count = len(res["apps"])
        # Verified argv is included for managers
        self.assertIn("argv", res["apps"][0])

        # 2. Add valid app
        create_res = body_of(await self.srv.create_app(self.authed(token, {
            "id": "obs",
            "name": "OBS Studio",
            "icon": "🎥",
            "argv": ["obs", "--startrecording"],
        })))
        self.assertTrue(create_res["ok"])
        self.assertEqual(create_res["app"]["id"], "obs")
        self.assertEqual(create_res["app"]["name"], "OBS Studio")
        self.assertEqual(create_res["app"]["icon"], "🎥")
        self.assertEqual(create_res["app"]["argv"], ["obs", "--startrecording"])

        # Check listed
        listed = body_of(await self.srv.list_apps(self.authed(token)))["apps"]
        self.assertEqual(len(listed), initial_count + 1)
        self.assertTrue(any(a["id"] == "obs" for a in listed))

        # 3. Edit app
        update_res = body_of(await self.srv.update_app("obs", self.authed(token, {
            "id": "obs",
            "name": "OBS Studio Updated",
            "icon": "🎬",
            "argv": ["obs"],
        })))
        self.assertTrue(update_res["ok"])
        self.assertEqual(update_res["app"]["name"], "OBS Studio Updated")
        self.assertEqual(update_res["app"]["icon"], "🎬")

        # 4. Edit app with ID rename
        rename_res = body_of(await self.srv.update_app("obs", self.authed(token, {
            "id": "obs-studio",
            "name": "OBS Studio Updated",
            "icon": "🎬",
            "argv": ["obs"],
        })))
        self.assertTrue(rename_res["ok"])
        self.assertEqual(rename_res["app"]["id"], "obs-studio")

        # 5. Delete app
        del_res = body_of(await self.srv.delete_app("obs-studio", self.authed(token)))
        self.assertTrue(del_res["ok"])
        self.assertEqual(del_res["deleted"], "obs-studio")

        # Check no longer listed
        listed_after = body_of(await self.srv.list_apps(self.authed(token)))["apps"]
        self.assertEqual(len(listed_after), initial_count)
        self.assertFalse(any(a["id"] == "obs-studio" for a in listed_after))

    async def test_commands_full_lifecycle_with_manage_capability(self):
        token = await self.pair("AdminPhone")
        dev_id = self.srv.auth.verify(token)
        self.srv.auth.set_cap(dev_id, "manage", True)

        # 1. List commands
        res = body_of(await self.srv.list_commands(self.authed(token)))
        self.assertIn("commands", res)
        initial_count = len(res["commands"])
        self.assertIn("argv", res["commands"][0])

        # 2. Add valid command
        create_res = body_of(await self.srv.create_command(self.authed(token, {
            "id": "snapshot",
            "name": "Take Screenshot",
            "argv": ["spectacle", "-b"],
        })))
        self.assertTrue(create_res["ok"])
        self.assertEqual(create_res["command"]["id"], "snapshot")
        self.assertEqual(create_res["command"]["argv"], ["spectacle", "-b"])

        # Check listed
        listed = body_of(await self.srv.list_commands(self.authed(token)))["commands"]
        self.assertEqual(len(listed), initial_count + 1)
        self.assertTrue(any(c["id"] == "snapshot" for c in listed))

        # 3. Edit command
        update_res = body_of(await self.srv.update_command("snapshot", self.authed(token, {
            "id": "snapshot-fullscreen",
            "name": "Full Screenshot",
            "argv": ["spectacle", "-f"],
        })))
        self.assertTrue(update_res["ok"])
        self.assertEqual(update_res["command"]["id"], "snapshot-fullscreen")

        # 4. Delete command
        del_res = body_of(await self.srv.delete_command("snapshot-fullscreen", self.authed(token)))
        self.assertTrue(del_res["ok"])
        self.assertEqual(del_res["deleted"], "snapshot-fullscreen")

        # Check no longer listed
        listed_after = body_of(await self.srv.list_commands(self.authed(token)))["commands"]
        self.assertEqual(len(listed_after), initial_count)

    async def test_duplicate_id_and_invalid_inputs_rejected(self):
        token = await self.pair("AdminPhone")
        dev_id = self.srv.auth.verify(token)
        self.srv.auth.set_cap(dev_id, "manage", True)

        # Duplicate app id
        dup_app = await self.srv.create_app(self.authed(token, {
            "id": "firefox", "name": "Another Firefox", "argv": ["firefox"]
        }))
        self.assertEqual(dup_app.status_code, 400)
        self.assertIn("already exists", body_of(dup_app)["error"])

        # Duplicate command id
        dup_cmd = await self.srv.create_command(self.authed(token, {
            "id": "lock", "name": "Another Lock", "argv": ["lock"]
        }))
        self.assertEqual(dup_cmd.status_code, 400)
        self.assertIn("already exists", body_of(dup_cmd)["error"])

        # Renaming to existing other app ID rejected
        dup_rename = await self.srv.update_app("vscode", self.authed(token, {
            "id": "firefox", "name": "Rename to existing", "argv": ["vscode"]
        }))
        self.assertEqual(dup_rename.status_code, 400)
        self.assertIn("already exists", body_of(dup_rename)["error"])

        # Invalid app ID
        bad_id = await self.srv.create_app(self.authed(token, {
            "id": "bad id with space", "name": "Bad", "argv": ["test"]
        }))
        self.assertEqual(bad_id.status_code, 400)

        # Empty argv
        empty_argv = await self.srv.create_app(self.authed(token, {
            "id": "good_id", "name": "Bad", "argv": []
        }))
        self.assertEqual(empty_argv.status_code, 400)

        # 404 on nonexistent edit/delete
        with self.assertRaises(HTTPException) as cm:
            await self.srv.update_app("does_not_exist", self.authed(token, {"id": "x", "argv": ["x"]}))
        self.assertEqual(cm.exception.status_code, 404)

        with self.assertRaises(HTTPException) as cm:
            await self.srv.delete_app("does_not_exist", self.authed(token))
        self.assertEqual(cm.exception.status_code, 404)

        with self.assertRaises(HTTPException) as cm:
            await self.srv.update_command("does_not_exist", self.authed(token, {"id": "x", "argv": ["x"]}))
        self.assertEqual(cm.exception.status_code, 404)

        with self.assertRaises(HTTPException) as cm:
            await self.srv.delete_command("does_not_exist", self.authed(token))
        self.assertEqual(cm.exception.status_code, 404)

    async def test_websocket_launch_command_direct_execution(self):
        token = await self.pair("Phone")
        ws = await self.connect(token)
        ws.sent.clear()

        ws.feed({"type": "launch", "command": "lock", "rid": 99})
        await asyncio.sleep(0.1)

        ack = next((m for m in ws.sent if m.get("type") == "ack" and m.get("rid") == 99), None)
        self.assertIsNotNone(ack)
        self.assertTrue(ack.get("ok"))

    async def test_configuration_persists_to_disk_atomically(self):
        token = await self.pair("AdminPhone")
        dev_id = self.srv.auth.verify(token)
        self.srv.auth.set_cap(dev_id, "manage", True)

        await self.srv.create_app(self.authed(token, {
            "id": "disktest", "name": "Disk Test", "argv": ["echo", "test"]
        }))

        # Read directly from disk
        disk_cfg = json.loads(self.cfgmod.CONFIG_FILE.read_text(encoding="utf-8"))
        self.assertTrue(any(a["id"] == "disktest" for a in disk_cfg["apps"]))

        # Verify permissions 0o600
        mode = stat.S_IMODE(self.cfgmod.CONFIG_FILE.stat().st_mode)
        self.assertEqual(mode, 0o600)

        # Verify backup was created
        backups = list(self.cfgmod.CONFIG_FILE.parent.glob("config.json.bak-*"))
        self.assertGreaterEqual(len(backups), 1)

    async def test_live_websocket_broadcast_on_mutation(self):
        token = await self.pair("AdminPhone")
        dev_id = self.srv.auth.verify(token)
        self.srv.auth.set_cap(dev_id, "manage", True)

        ws = await self.connect(token)
        # Flush ready and state messages
        ws.sent.clear()

        # Add app
        await self.srv.create_app(self.authed(token, {
            "id": "ws_app", "name": "WS App", "argv": ["app"]
        }))

        # Verify broadcast
        config_msgs = [m for m in ws.sent if m.get("type") == "config"]
        self.assertTrue(config_msgs)
        view = config_msgs[-1]["config"]
        self.assertTrue(any(a["id"] == "ws_app" for a in view["apps"]))
        # Command lines are never sent in public view
        self.assertNotIn("argv", json.dumps(view))


if __name__ == "__main__":
    unittest.main()
