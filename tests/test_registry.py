"""Action registry tests: only allowlisted actions validate; V1 rules are unchanged."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck.errors import ActionError          # noqa: E402
from phonedeck.registry import REGISTRY, ActionRegistry, ActionType  # noqa: E402

CFG = {"apps": [{"id": "firefox", "argv": ["firefox"]}], "commands": [{"id": "lock", "argv": ["x"]}],
       "pages": [{"id": "main", "name": "Main"}, {"id": "apps", "name": "Apps"}]}


class RegistryTests(unittest.IsolatedAsyncioTestCase):
    def test_builtin_types_present(self):
        self.assertEqual(REGISTRY.names(), ["app", "command", "macro", "media", "page", "page_back",
                                            "sound", "toggle", "volume", "volume_set", "widget"])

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

    def test_macro_validation_cleans_and_orders_steps(self):
        action = {"type": "macro", "steps": [
            {"action": {"type": "media", "value": "play-pause"}, "delay": 250},
            {"action": {"type": "app", "value": "firefox"}, "delay": "nope"},
            {"action": {"type": "command", "value": "lock"}},
        ]}
        clean = REGISTRY.validate(action, CFG, for_button=True)
        self.assertEqual(clean, {"type": "macro", "steps": [
            {"action": {"type": "media", "value": "play-pause"}, "delay": 250},
            {"action": {"type": "app", "value": "firefox"}, "delay": 0},
            {"action": {"type": "command", "value": "lock"}, "delay": 0},
        ]})

    def test_macro_delays_are_clamped(self):
        clean = REGISTRY.validate({"type": "macro", "steps": [
            {"action": {"type": "volume", "value": "up"}, "delay": -40},
            {"action": {"type": "volume", "value": "down"}, "delay": 999999},
        ]}, CFG)
        self.assertEqual([s["delay"] for s in clean["steps"]], [0, 5000])

    def test_page_keys_reference_a_page_in_the_new_layout(self):
        self.assertEqual(REGISTRY.validate({"type": "page", "value": "apps"}, CFG),
                         {"type": "page", "value": "apps"})
        self.assertEqual(REGISTRY.validate({"type": "page", "value": "apps", "junk": 1}, CFG),
                         {"type": "page", "value": "apps"})
        self.assertEqual(REGISTRY.validate({"type": "page_back", "value": "ignored"}, CFG),
                         {"type": "page_back"})
        for bad in ({"type": "page", "value": "ghost"}, {"type": "page", "value": ""},
                    {"type": "page", "value": ["apps"]}, {"type": "page"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                REGISTRY.validate(bad, CFG)
        with self.assertRaises(ValueError):
            REGISTRY.validate({"type": "page", "value": "apps"}, {"apps": []})

    def test_widget_keys_are_display_only_and_strictly_allowlisted(self):
        for value in ("clock", "date", "cpu", "volume", "now_playing"):
            self.assertEqual(REGISTRY.validate({"type": "widget", "value": value}, CFG),
                             {"type": "widget", "value": value})
        for bad in ({"type": "widget", "value": "weather"}, {"type": "widget", "value": ""},
                    {"type": "widget", "value": ["clock"]}, {"type": "widget"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                REGISTRY.validate(bad, CFG)
        # Display-only logic never becomes a macro step or a toggle state.
        for wrapped in (
            {"type": "macro", "steps": [{"action": {"type": "widget", "value": "clock"}}]},
            {"type": "toggle", "states": [
                {"action": {"type": "widget", "value": "clock"}},
                {"action": {"type": "media", "value": "next"}}]},
        ):
            with self.subTest(wrapped=wrapped), self.assertRaises(ValueError):
                REGISTRY.validate(wrapped, CFG, for_button=True)

    def test_toggle_has_exactly_two_cleaned_states(self):
        action = {"type": "toggle", "states": [
            {"action": {"type": "media", "value": "next"}, "label": " Next ", "icon": " ⏭️ ",
             "color": " #4de2ff ", "junk": 1},
            {"action": {"type": "app", "value": "firefox"}},
        ]}
        self.assertEqual(REGISTRY.validate(action, CFG, for_button=True), {"type": "toggle", "states": [
            {"action": {"type": "media", "value": "next"}, "label": "Next", "icon": "⏭️", "color": "#4de2ff"},
            {"action": {"type": "app", "value": "firefox"}},
        ]})

    def test_toggle_rejects_bad_shapes_and_button_logic(self):
        bad = [
            {"type": "toggle", "states": []},
            {"type": "toggle", "states": [{"action": {"type": "media", "value": "next"}}]},
            {"type": "toggle", "states": [{"action": {"type": "media", "value": "next"}}] * 3},
            {"type": "toggle", "states": "nope"},
            {"type": "toggle", "states": ["nope", "nope"]},
            {"type": "toggle", "states": [{}, {"action": {"type": "media", "value": "next"}}]},
            {"type": "toggle", "states": [
                {"action": {"type": "page", "value": "apps"}},
                {"action": {"type": "media", "value": "next"}}]},
            {"type": "toggle", "states": [
                {"action": {"type": "toggle", "states": []}},
                {"action": {"type": "media", "value": "next"}}]},
            {"type": "toggle", "states": [
                {"action": {"type": "media", "value": "next"}, "label": "x" * 25},
                {"action": {"type": "media", "value": "next"}}]},
            {"type": "toggle", "states": [
                {"action": {"type": "media", "value": "next"}, "color": "red"},
                {"action": {"type": "media", "value": "next"}}]},
            {"type": "toggle", "states": [
                {"action": {"type": "media", "value": "next"}, "icon": "x" * 17},
                {"action": {"type": "media", "value": "next"}}]},
            {"type": "toggle", "states": [
                {"action": {"type": "media", "value": "next"}, "icon": 3},
                {"action": {"type": "media", "value": "next"}}]},
        ]
        for action in bad:
            with self.subTest(action=action), self.assertRaises(ValueError):
                REGISTRY.validate(action, CFG, for_button=True)

    def test_macro_rejects_bad_shapes_nested_macros_and_disallowed_steps(self):
        bad = [
            {},
            {"type": "macro", "steps": []},
            {"type": "macro", "steps": "nope"},
            {"type": "macro", "steps": ["media"]},
            {"type": "macro", "steps": [{"action": "nope"}]},
            {"type": "macro", "steps": [{"action": {"type": "macro", "steps": []}}]},
            {"type": "macro", "steps": [{"action": {"type": "shell", "value": "x"}}]},
            {"type": "macro", "steps": [{"action": {"type": "volume_set", "level": 40}}]},
            {"type": "macro", "steps": [{"action": {"type": "app", "value": "evil"}}]},
            {"type": "macro", "steps": [{"action": {"type": "page", "value": "apps"}}]},
            {"type": "macro", "steps": [{"action": {"type": "page_back"}}]},
            {"type": "macro", "steps": [{"action": {"type": "toggle", "states": []}}]},
        ]
        for action in bad:
            with self.assertRaises(ValueError, msg=str(action)):
                REGISTRY.validate(action, CFG, for_button=True)
        too_many = {"type": "macro", "steps": [{"action": {"type": "media", "value": "next"}}] * 11}
        with self.assertRaises(ValueError):
            REGISTRY.validate(too_many, CFG)

    async def test_macro_handler_runs_steps_in_order_and_caps_delays(self):
        from phonedeck import actions
        seen = []

        class FakeRegistry:
            async def execute(self, action, cfg):
                seen.append(action)

        async def fake_sleep(delay):
            seen.append(("sleep", delay))

        macro = {"type": "macro", "steps": [
            {"action": {"type": "media", "value": "next"}, "delay": 0},
            {"action": {"type": "volume", "value": "up"}, "delay": 250},
            {"action": {"type": "app", "value": "firefox"}, "delay": 9000},
        ]}
        with mock.patch.object(actions, "REGISTRY", FakeRegistry()), \
                mock.patch.object(actions.asyncio, "sleep", fake_sleep):
            await actions._macro(macro, CFG)
        self.assertEqual(seen, [
            {"type": "media", "value": "next"}, ("sleep", 0.25),
            {"type": "volume", "value": "up"}, ("sleep", 5.0),
            {"type": "app", "value": "firefox"},
        ])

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
