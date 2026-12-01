"""Tests for the best-effort active-window adapters used by context pages."""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck import activewindow  # noqa: E402


class ParseTests(unittest.TestCase):
    def test_hyprctl(self):
        result = activewindow.parse_hyprctl(
            '{"class": "code", "initialClass": "code", "title": "server.py — Code"}')
        self.assertEqual(result, {"app": "code", "class": "code", "title": "server.py — Code"})
        self.assertIsNone(activewindow.parse_hyprctl("not json"))

    def test_sway_focused_node_is_found_recursively(self):
        tree = '{"focused": false, "nodes": [{"focused": true, "app_id": "firefox", ' \
               '"name": "Docs", "window_properties": {"class": "firefox"}}]}'
        self.assertEqual(activewindow.parse_sway_tree(tree),
                         {"app": "firefox", "class": "firefox", "title": "Docs"})

    def test_xprop(self):
        text = 'WM_CLASS(STRING) = "code", "Code"\n_NET_WM_NAME(UTF8_STRING) = "deck.js"'
        self.assertEqual(activewindow.parse_xprop(text),
                         {"app": "Code", "class": "Code", "title": "deck.js"})

    def test_empty_results_are_not_broadcast(self):
        self.assertIsNone(activewindow.parse_hyprctl('{"class": "", "title": ""}'))


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_kdotool_is_preferred(self):
        calls = []

        async def fake_run(args, timeout=3.0):
            calls.append(args)
            if args[-1] == "getwindowclassname":
                return 0, "code\n", ""
            return 0, "deck.js - PhoneDeck\n", ""

        with mock.patch.object(activewindow.shutil, "which",
                               side_effect=lambda name: "/usr/bin/kdotool" if name == "kdotool" else None), \
             mock.patch.object(activewindow, "run", fake_run):
            result = await activewindow.get_active_window()
        self.assertEqual(result["app"], "code")
        self.assertEqual(result["title"], "deck.js - PhoneDeck")
        self.assertEqual(calls[0], ["kdotool", "getactivewindow", "getwindowclassname"])

    async def test_kwin_dbus_query_is_never_used(self):
        """`queryWindowInfo` is interactive: KWin turns the pointer into a targeting
        reticule and waits for a click. Polling it hijacked the desktop mouse
        (2.4.1 regression fix), so the module must never call it."""
        self.assertFalse(hasattr(activewindow, "_kwin_dbus"))
        self.assertFalse(hasattr(activewindow, "parse_kwin_info"))

        calls = []

        async def fake_run(args, timeout=3.0):
            calls.append(args)
            return 0, "({'resourceClass': <'konsole'>, 'caption': <'Terminal'>})", ""

        old_display = os.environ.pop("DISPLAY", None)
        try:
            with mock.patch.object(activewindow.shutil, "which",
                                   side_effect=lambda name: "/usr/bin/gdbus" if name == "gdbus" else None), \
                 mock.patch.object(activewindow, "run", fake_run):
                self.assertIsNone(await activewindow.get_active_window())
        finally:
            if old_display is not None:
                os.environ["DISPLAY"] = old_display
        self.assertEqual(calls, [], "gdbus/qdbus must not be invoked for active-window detection")

    async def test_interactive_method_guard(self):
        with self.assertRaises(ValueError):
            await activewindow._command(
                ["gdbus", "call", "--method", "org.kde.KWin.queryWindowInfo"])

    async def test_no_adapter_returns_none(self):
        old_display = os.environ.pop("DISPLAY", None)
        try:
            with mock.patch.object(activewindow.shutil, "which", return_value=None):
                self.assertIsNone(await activewindow.get_active_window())
        finally:
            if old_display is not None:
                os.environ["DISPLAY"] = old_display
