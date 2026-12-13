"""Shared two-state key state: no disk persistence, only current toggle buttons."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck.toggles import ToggleStore  # noqa: E402


def cfg(*buttons):
    return {"buttons": list(buttons)}


def toggle(button_id):
    return {"id": button_id, "action": {"type": "toggle", "states": []}}


def plain(button_id):
    return {"id": button_id, "action": {"type": "media", "value": "next"}}


class ToggleStoreTests(unittest.TestCase):
    def test_new_keys_start_on_state_one(self):
        store = ToggleStore()
        self.assertEqual(store.state("b1"), 0)
        store.set("b1", 1)
        self.assertEqual(store.state("b1"), 1)
        store.set("b1", False)
        self.assertEqual(store.state("b1"), 0)

    def test_snapshot_only_contains_current_toggle_buttons(self):
        store = ToggleStore()
        store.set("b1", 1)
        store.set("removed", 1)
        self.assertEqual(store.snapshot(cfg(toggle("b1"), plain("b2"))), {"b1": 1})

    def test_sync_keeps_state_for_surviving_toggles_and_drops_the_rest(self):
        store = ToggleStore()
        store.set("b1", 1)
        store.set("b2", 1)
        store.sync(cfg(toggle("b1"), plain("b3")))
        self.assertEqual(store.snapshot(cfg(toggle("b1"))), {"b1": 1})
        self.assertEqual(store.state("b2"), 0)
        self.assertEqual(store.snapshot(cfg(toggle("b2"))), {"b2": 0})

    def test_malformed_buttons_do_not_crash_sync(self):
        store = ToggleStore()
        store.set("b1", 1)
        store.sync({"buttons": [None, "nope", {}, {"id": "b1"}, toggle("b2")]})
        self.assertEqual(store.snapshot(cfg(toggle("b1"))), {"b1": 0})
        self.assertEqual(store.snapshot(cfg(toggle("b2"))), {"b2": 0})


if __name__ == "__main__":
    unittest.main()
