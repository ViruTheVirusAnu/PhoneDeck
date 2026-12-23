"""Tests for context-page triggers (the V2.4 profile layer)."""

import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck import config as cfgmod  # noqa: E402


class PageTriggerTests(unittest.TestCase):
    def setUp(self):
        self.cfg = cfgmod.validate_config(copy.deepcopy(cfgmod.DEFAULT_CONFIG))

    def test_triggers_are_cleaned_and_deduplicated(self):
        layout = {
            "pages": [{"id": "main", "name": "Main", "match": [" code ", "CODe", "konsole"]}],
            "buttons": [],
        }
        clean = cfgmod.validate_layout(layout, self.cfg)
        self.assertEqual(clean["pages"][0]["match"], ["code", "konsole"])

    def test_comma_separated_string_is_accepted(self):
        layout = {
            "pages": [{"id": "main", "name": "Main", "match": "firefox, spotify"}],
            "buttons": [],
        }
        self.assertEqual(cfgmod.validate_layout(layout, self.cfg)["pages"][0]["match"],
                         ["firefox", "spotify"])

    def test_empty_triggers_are_omitted(self):
        layout = {"pages": [{"id": "main", "name": "Main", "match": ["", "  "]}], "buttons": []}
        self.assertNotIn("match", cfgmod.validate_layout(layout, self.cfg)["pages"][0])

    def test_bad_trigger_lists_are_rejected(self):
        for bad in (["x"] * 9, [42], ["bad\napp"], ["x" * 65]):
            layout = {"pages": [{"id": "main", "name": "Main", "match": bad}], "buttons": []}
            with self.assertRaises(ValueError):
                cfgmod.validate_layout(layout, self.cfg)

    def test_public_view_carries_triggers(self):
        self.cfg["pages"][0]["match"] = ["code", "konsole"]
        view = cfgmod.public_view(self.cfg)
        self.assertEqual(view["pages"][0]["match"], ["code", "konsole"])

    def test_page_keys_validate_against_the_incoming_page_list(self):
        layout = {
            "pages": [{"id": "main", "name": "Main"}, {"id": "more", "name": "More"}],
            "buttons": [
                {"id": "b_more", "page": "main", "label": "More", "icon": "📂", "color": "#4de2ff",
                 "action": {"type": "page", "value": "more"}},
                {"id": "b_back", "page": "more", "label": "Back", "icon": "↩️", "color": "#4de2ff",
                 "action": {"type": "page_back"}},
            ],
        }
        clean = cfgmod.validate_layout(layout, self.cfg)       # self.cfg still has only "main"
        self.assertEqual(clean["buttons"][0]["action"], {"type": "page", "value": "more"})
        self.assertEqual(clean["buttons"][1]["action"], {"type": "page_back"})

        layout["buttons"][0]["action"]["value"] = "ghost"
        with self.assertRaises(ValueError):
            cfgmod.validate_layout(layout, self.cfg)

    def test_widget_keys_are_validated_inside_a_layout(self):
        layout = {
            "pages": [{"id": "main", "name": "Main"}],
            "buttons": [
                {"id": "b_clock", "page": "main", "label": "Clock", "icon": "🕒", "color": "#4de2ff",
                 "action": {"type": "widget", "value": "clock"}},
                {"id": "b_cpu", "page": "main", "label": "CPU", "icon": "📊", "color": "#8a7dff",
                 "action": {"type": "widget", "value": "cpu", "junk": 1}},
            ],
        }
        clean = cfgmod.validate_layout(layout, self.cfg)
        self.assertEqual(clean["buttons"][0]["action"], {"type": "widget", "value": "clock"})
        self.assertEqual(clean["buttons"][1]["action"], {"type": "widget", "value": "cpu"})

        layout["buttons"][0]["action"] = {
            "type": "widget", "value": "world_clock",
            "options": {"style": "digital", "timezone": "Asia/Tokyo", "compact": True},
        }
        clean = cfgmod.validate_layout(layout, self.cfg)
        self.assertEqual(clean["buttons"][0]["action"], {
            "type": "widget", "value": "world_clock",
            "options": {"style": "digital", "timezone": "Asia/Tokyo", "compact": True},
        })

        layout["buttons"][0]["action"] = {"type": "widget", "value": "weather"}
        with self.assertRaises(ValueError):
            cfgmod.validate_layout(layout, self.cfg)
        layout["buttons"][0]["action"] = {"type": "widget", "value": "clock", "options": {"junk": 1}}
        with self.assertRaises(ValueError):
            cfgmod.validate_layout(layout, self.cfg)

    def test_toggle_states_are_validated_inside_a_layout(self):
        layout = {
            "pages": [{"id": "main", "name": "Main"}],
            "buttons": [{"id": "b_toggle", "page": "main", "label": "Toggle", "icon": "🔁", "color": "#4de2ff",
                         "action": {"type": "toggle", "states": [
                             {"action": {"type": "command", "value": "lock"}, "label": "Locked"},
                             {"action": {"type": "app", "value": "firefox"}},
                         ]}}],
        }
        clean = cfgmod.validate_layout(layout, self.cfg)
        self.assertEqual(clean["buttons"][0]["action"]["states"][0]["label"], "Locked")

        layout["buttons"][0]["action"]["states"][0] = {"action": {"type": "page", "value": "main"}}
        with self.assertRaises(ValueError):
            cfgmod.validate_layout(layout, self.cfg)
