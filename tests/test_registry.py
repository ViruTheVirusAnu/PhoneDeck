"""Action registry tests: only allowlisted actions validate; V1 rules are unchanged."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck.errors import ActionError          # noqa: E402
from phonedeck.registry import REGISTRY, ActionRegistry, ActionType  # noqa: E402

CFG = {"apps": [{"id": "firefox", "argv": ["firefox"]}], "commands": [{"id": "lock", "argv": ["x"]}]}


class RegistryTests(unittest.IsolatedAsyncioTestCase):
    def test_builtin_types_present(self):
        self.assertEqual(REGISTRY.names(), ["app", "command", "media", "volume", "volume_set"])

    def test_valid_actions_pass_and_are_cleaned(self):
        self.assertEqual(REGISTRY.validate({"type": "media", "value": "next", "junk": 1}, CFG),
                         {"type": "media", "value": "next"})
        self.assertEqual(REGISTRY.validate({"type": "app", "value": "firefox"}, CFG)["value"], "firefox")
        self.assertEqual(REGISTRY.validate({"type": "command", "value": "lock"}, CFG)["value"], "lock")

    def test_everything_else_is_refused(self):
        for bad in [{"type": "shell", "value": "rm -rf ~"}, {"type": "media", "value": "play-pause; reboot"},
                    {"type": "app", "value": "../../bin/sh"}, {"type": "command", "value": "nope"},
                    {"type": "volume", "value": "set"}, "string", None, {}, {"type": ["media"]},
                    {"type": "media", "value": ["next"]}, {"type": "media", "value": {"a": 1}},
                    {"type": "app", "value": ["firefox"]}, {"type": "command", "value": None},
                    {"type": {"x": 1}, "value": "next"}]:
            with self.assertRaises(ValueError, msg=str(bad)):
                REGISTRY.validate(bad, CFG)

    def test_error_message_matches_v1(self):
        with self.assertRaises(ValueError) as cm:
            REGISTRY.validate({"type": "app", "value": "evil"}, CFG)
        self.assertEqual(str(cm.exception), "Action is not allowed: app:evil")

    def test_slider_action_is_not_allowed_on_buttons(self):
        REGISTRY.validate({"type": "volume_set", "level": 40}, CFG)
        with self.assertRaises(ValueError):
            REGISTRY.validate({"type": "volume_set", "level": 40}, CFG, for_button=True)

    def test_volume_level_must_be_a_whole_number_0_to_100(self):
        for ok in (0, 42, 100, 42.0):
            self.assertEqual(REGISTRY.validate({"type": "volume_set", "level": ok}, CFG)["level"], int(ok))
        for bad in (-1, 101, 42.5, "42", True, None):
            with self.assertRaises(ValueError, msg=str(bad)):
                REGISTRY.validate({"type": "volume_set", "level": bad}, CFG)

    def test_builtin_types_need_the_deck_capability(self):
        self.assertTrue(all(REGISTRY.get(n).cap == "deck" for n in REGISTRY.names()))

    async def test_execute_runs_handler_with_clean_action(self):
        reg, calls = ActionRegistry(), []
        reg.register(ActionType("ping", lambda a, c: {"type": "ping", "value": a.get("value")}))

        async def handler(action, cfg):
            calls.append(action)
        reg.bind("ping", handler)
        await reg.execute({"type": "ping", "value": 1, "extra": "dropped"}, {})
        self.assertEqual(calls, [{"type": "ping", "value": 1}])

    async def test_execute_errors_are_coded(self):
        reg = ActionRegistry()
        reg.register(ActionType("unbound", lambda a, c: {"type": "unbound"}))
        with self.assertRaises(ActionError) as cm:
            await reg.execute({"type": "unbound"}, {})
        self.assertEqual(cm.exception.code, "unavailable")
        with self.assertRaises(ActionError) as cm:
            await reg.execute({"type": "nope"}, {})
        self.assertEqual(cm.exception.code, "bad_request")

    def test_duplicate_registration_is_an_error(self):
        reg = ActionRegistry()
        reg.register(ActionType("a", lambda a, c: a))
        with self.assertRaises(ValueError):
            reg.register(ActionType("a", lambda a, c: a))


if __name__ == "__main__":
    unittest.main()
