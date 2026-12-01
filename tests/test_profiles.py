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
