"""Shared two-state key state for the running server.

A toggle key belongs to the laptop, not one phone: every connected phone sees the same
state and the hub broadcasts changes. The state is deliberately in memory only, so a
server restart returns every toggle to its first state instead of pretending to know
what a light, microphone or OBS scene is doing.
"""
import asyncio


class ToggleStore:
    def __init__(self):
        self._states = {}
        self.lock = asyncio.Lock()      # serialize read-flip-run so two phones cannot race

    def state(self, button_id):
        return 1 if self._states.get(button_id) else 0

    def set(self, button_id, state):
        self._states[button_id] = 1 if state else 0

    def sync(self, cfg):
        """Drop state for buttons that no longer exist or are no longer toggles."""
        keep = {}
        for button in cfg.get("buttons", []):
            if not isinstance(button, dict):
                continue
            action = button.get("action")
            if isinstance(action, dict) and action.get("type") == "toggle":
                keep[button["id"]] = self.state(button["id"])
        self._states = keep

    def snapshot(self, cfg):
        """The public state map sent to phones: only current toggle buttons."""
        result = {}
        for button in cfg.get("buttons", []):
            if not isinstance(button, dict):
                continue
            action = button.get("action")
            if isinstance(action, dict) and action.get("type") == "toggle":
                result[button["id"]] = self.state(button["id"])
        return result
