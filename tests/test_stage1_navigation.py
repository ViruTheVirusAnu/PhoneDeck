"""Tests for Stage 1: Foundational 5-Tab Navigation & Dual Modal Stacking Architecture.

Verifies:
1. Five-tab navigation in index.html (dashboard, deck, apps, tools, settings).
2. Dual modal DOM elements (#sheet and #dialog + #dialog-scrim).
3. JS modules existence and exports (dashboard.js, deck.js, settings.js, apps.js, core.js, shims).
4. Backward compatibility routing aliases (home -> dashboard, controls -> deck, devices -> settings).
5. Config schema version invariance (schema version remains 2).
6. Device management capabilities and least-privilege contracts.
"""

import json
import re
import tempfile
import unittest
from pathlib import Path

from phonedeck import config as cfgmod
from phonedeck.auth import Auth


REPO_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = REPO_ROOT / "phonedeck" / "web"


class TestStage1Navigation(unittest.TestCase):
    def setUp(self):
        self.index_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
        self.style_css = (WEB_DIR / "style.css").read_text(encoding="utf-8")
        self.core_js = (WEB_DIR / "js" / "core.js").read_text(encoding="utf-8")
        self.main_js = (WEB_DIR / "js" / "main.js").read_text(encoding="utf-8")
        self.dashboard_js = (WEB_DIR / "js" / "dashboard.js").read_text(encoding="utf-8")
        self.deck_js = (WEB_DIR / "js" / "deck.js").read_text(encoding="utf-8")
        self.settings_js = (WEB_DIR / "js" / "settings.js").read_text(encoding="utf-8")
        self.apps_js = (WEB_DIR / "js" / "apps.js").read_text(encoding="utf-8")

    def test_index_html_contains_five_tabs_and_dual_modals(self):
        # 1. Check the five nav buttons
        nav_buttons = re.findall(r'<button[^>]*data-screen="([^"]+)"', self.index_html)
        self.assertEqual(nav_buttons, ["dashboard", "deck", "apps", "tools", "settings"])

        # 2. Check screens
        screens = re.findall(r'<section[^>]*id="screen-([^"]+)"', self.index_html)
        self.assertEqual(screens, ["dashboard", "deck", "apps", "tools", "settings"])
        self.assertNotIn("screen-devices", screens)
        self.assertNotIn("screen-home", screens)
        self.assertNotIn("screen-controls", screens)

        # 3. Check dual modal structure
        self.assertIn('id="sheet"', self.index_html)
        self.assertIn('id="scrim"', self.index_html)
        self.assertIn('id="dialog-scrim"', self.index_html)
        self.assertIn('id="dialog"', self.index_html)
        self.assertIn('role="alertdialog"', self.index_html)

    def test_js_modules_exist_and_export_required_initializers(self):
        # Verify files exist
        for filename in ["dashboard.js", "deck.js", "settings.js", "apps.js", "tools.js", "audio.js", "core.js", "main.js"]:
            path = WEB_DIR / "js" / filename
            self.assertTrue(path.exists(), f"{filename} does not exist")

        # Verify initializers are exported
        self.assertIn("export function initDashboard", self.dashboard_js)
        self.assertIn("export function initDeck", self.deck_js)
        self.assertIn("export function initSettings", self.settings_js)
        self.assertIn("export function initApps", self.apps_js)
        self.assertIn("export function initTools", (WEB_DIR / "js" / "tools.js").read_text(encoding="utf-8"))
        self.assertIn("export function audioCard", (WEB_DIR / "js" / "audio.js").read_text(encoding="utf-8"))

        # Verify core dual modal exports
        for fn in ["openSheet", "closeSheet", "openDialog", "closeDialog", "confirmDialog", "textDialog"]:
            self.assertIn(f"export function {fn}", self.core_js)

        # Verify backward compatibility shims
        home_js = (WEB_DIR / "js" / "home.js").read_text(encoding="utf-8")
        self.assertIn("initDashboard as initHome", home_js)

        controls_js = (WEB_DIR / "js" / "controls.js").read_text(encoding="utf-8")
        self.assertIn("initDeck as initControls", controls_js)

        devices_js = (WEB_DIR / "js" / "devices.js").read_text(encoding="utf-8")
        self.assertIn("initSettings as initDevices", devices_js)

    def test_main_js_routing_and_backward_compatibility_aliases(self):
        # Verify SCREENS definition
        self.assertIn('const SCREENS = ["dashboard", "deck", "apps", "tools", "settings"]', self.main_js)

        # Verify ALIASES mapping
        self.assertIn("home: \"dashboard\"", self.main_js)
        self.assertIn("controls: \"deck\"", self.main_js)
        self.assertIn("devices: \"settings\"", self.main_js)

        # Verify initializers invoked in main
        self.assertIn("initDashboard", self.main_js)
        self.assertIn("initDeck", self.main_js)
        self.assertIn("initApps", self.main_js)
        self.assertIn("initSettings", self.main_js)

    def test_css_modal_stacking_and_touch_targets(self):
        # Dialog scrim z-index 30, dialog modal z-index 31, toast z-index 40
        self.assertIn("z-index: 30", self.style_css)
        self.assertIn("z-index: 31", self.style_css)
        self.assertIn("z-index: 40", self.style_css)

        # Nav button minimum touch target >= 48px
        match = re.search(r'\.nav button\s*\{[^}]*min-height:\s*(\d+)px', self.style_css)
        self.assertIsNotNone(match, "Could not find min-height for .nav button")
        min_height = int(match.group(1))
        self.assertGreaterEqual(min_height, 48)

    def test_multi_action_button_editor_is_wired(self):
        self.assertIn('["macro", "Multi-action sequence"]', self.deck_js)
        self.assertIn("macro-builder", self.deck_js)
        self.assertIn("renderSteps", self.deck_js)
        self.assertIn('type: "macro"', self.deck_js)
        self.assertIn("Runs these actions in order", self.deck_js)
        widgets_js = (WEB_DIR / "js" / "widgets.js").read_text(encoding="utf-8")
        self.assertIn("function actionText", widgets_js)
        self.assertIn("Multi-action", widgets_js)

    def test_config_schema_remains_unmodified(self):
        # Invariant 5: No Config Schema Increment (schema version 2)
        from phonedeck import migrations
        self.assertEqual(migrations.CURRENT_VERSION, 2)
        self.assertEqual(cfgmod.DEFAULT_CONFIG["version"], 2)


class TestDeviceManagementInSettings(unittest.TestCase):
    """Verifies all device management logic integrated into Settings retains security invariants."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.devices_path = Path(self.tmp.name) / "devices.json"
        self.auth = Auth(self.devices_path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_device_capabilities_and_least_privilege(self):
        # Pair manager phone
        code1, _ = self.auth.new_pairing_code()
        mgr_token = self.auth.pair(code1, "Manager Phone", "192.168.1.10")
        mgr_id = self.auth.verify(mgr_token)
        self.auth.set_cap(mgr_id, "manage", True)

        # Pair normal phone
        code2, _ = self.auth.new_pairing_code()
        norm_token = self.auth.pair(code2, "Normal Phone", "192.168.1.11")
        norm_id = self.auth.verify(norm_token)

        # Manager phone has both 'deck' and 'manage'
        mgr_dev = self.auth.get_device(mgr_id)
        self.assertIn("manage", mgr_dev["caps"])
        self.assertIn("deck", mgr_dev["caps"])

        # Normal phone has only 'deck'
        norm_dev = self.auth.get_device(norm_id)
        self.assertEqual(norm_dev["caps"], ["deck"])

        # Rename device works
        self.assertTrue(self.auth.rename(norm_id, "Renamed Phone"))
        self.assertEqual(self.auth.get_device(norm_id)["name"], "Renamed Phone")

        # Revoke device works
        self.assertTrue(self.auth.revoke(norm_id))
        self.assertIsNone(self.auth.verify(norm_token))
        self.assertIsNone(self.auth.get_device(norm_id))

        # Manager is unaffected
        self.assertEqual(self.auth.verify(mgr_token), mgr_id)

        # Unpairing self (revoking manager)
        self.assertTrue(self.auth.revoke(mgr_id))
        self.assertIsNone(self.auth.verify(mgr_token))


if __name__ == "__main__":
    unittest.main()
