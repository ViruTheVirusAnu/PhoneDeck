"""Regression tests for the security and data-integrity guarantees added in V2.3."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import HTTPException

from phonedeck import clipboard, config as cfgmod, soundboard
from phonedeck.errors import ActionError
from tests.test_server_glue import GlueBase, body_of


class ClipboardApiTests(GlueBase):
    async def _manager_of_clipboard(self):
        token = await self.pair("Phone")
        self.srv.auth.set_cap(self.srv.auth.verify(token), "input", True)
        return token

    async def test_clipboard_needs_the_input_capability(self):
        token = await self.pair("Phone")
        with self.assertRaises(HTTPException) as cm:
            await self.srv.write_clipboard(self.authed(token, {"text": "hello"}))
        self.assertEqual(cm.exception.status_code, 403)
        with self.assertRaises(HTTPException) as cm:
            await self.srv.read_clipboard(self.authed(token))
        self.assertEqual(cm.exception.status_code, 403)

    async def test_write_and_read_use_the_desktop_clipboard(self):
        token = await self._manager_of_clipboard()
        with mock.patch("phonedeck.clipboard.writer_commands", return_value=[["wl-copy"]]), \
                mock.patch("phonedeck.clipboard._call", new_callable=mock.AsyncMock, return_value=b"") as call:
            res = body_of(await self.srv.write_clipboard(self.authed(token, {"text": "hello\u0000there"})))
        self.assertEqual(res, {"ok": True, "length": 10})
        self.assertEqual(call.call_args.args[0], ["wl-copy"])
        self.assertEqual(call.call_args.args[1], b"hellothere")

        with mock.patch("phonedeck.clipboard.reader_commands", return_value=[["wl-paste", "-n"]]), \
                mock.patch("phonedeck.clipboard._call", new_callable=mock.AsyncMock, return_value=b"from pc"):
            res = body_of(await self.srv.read_clipboard(self.authed(token)))
        self.assertEqual(res, {"text": "from pc"})

    async def test_oversized_and_empty_text_are_rejected(self):
        token = await self._manager_of_clipboard()
        for text in ("", "   ", "x" * (clipboard.MAX_CHARS + 1)):
            res = await self.srv.write_clipboard(self.authed(token, {"text": text}))
            self.assertEqual(res.status_code, 400)


class RestoreValidationTests(GlueBase):
    async def test_restore_refuses_a_malformed_config(self):
        token = await self.pair("AdminPhone")
        self.srv.auth.set_cap(self.srv.auth.verify(token), "manage", True)
        bad = {"config": {"version": 2, "apps": [{"id": 7, "argv": ["x"]}]}}
        with self.assertRaises(HTTPException) as cm:
            await self.srv.restore_backup(self.authed(token, bad))
        self.assertEqual(cm.exception.status_code, 400)
        self.assertIn("Invalid backup", str(cm.exception.detail))

    async def test_restore_accepts_a_valid_backup_and_bumps_revision(self):
        token = await self.pair("AdminPhone")
        self.srv.auth.set_cap(self.srv.auth.verify(token), "manage", True)
        before = self.srv.state["cfg"]["layout_rev"]
        good = {"config": {"version": 2, "apps": [], "commands": [], "pages": [{"id": "main", "name": "Main"}], "buttons": []}}
        res = body_of(await self.srv.restore_backup(self.authed(token, good)))
        self.assertTrue(res["ok"])
        self.assertEqual(self.srv.state["cfg"]["layout_rev"], before + 1)


class SoundPathTests(unittest.IsolatedAsyncioTestCase):
    async def test_arbitrary_paths_are_not_sound_ids(self):
        with mock.patch("phonedeck.soundboard.get_sound", return_value=None), \
                mock.patch("phonedeck.soundboard.asyncio.create_subprocess_exec") as spawn:
            with self.assertRaises(ActionError) as cm:
                await soundboard.play_sound("/home/user/.ssh/id_rsa")
        self.assertEqual(cm.exception.code, "not_found")
        spawn.assert_not_called()


class ConfigValidationTests(unittest.TestCase):
    def test_non_string_ids_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = cfgmod.load_config(Path(d) / "config.json")
        cfg["apps"] = [{"id": 7, "argv": ["x"]}]
        with self.assertRaises(cfgmod.ConfigError):
            cfgmod.validate_config(cfg)


if __name__ == "__main__":
    unittest.main()
