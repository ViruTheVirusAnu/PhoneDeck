"""Tests for Stage 1: Foundational 5-Tab Navigation & Dual Modal Stacking Architecture.

Verifies:
1. Five-tab navigation in index.html (dashboard, deck, apps, tools, settings).
2. Dual modal DOM elements (#sheet and #dialog + #dialog-scrim).
3. JS modules existence and exports (dashboard.js, deck.js, settings.js, apps.js, core.js, shims).
4. Backward compatibility routing aliases (home -> dashboard, controls -> deck, devices -> settings).
5. Config schema version invariance (schema version remains 2).
6. Device management capabilities and least-privilege contracts.
"""

import re
import tempfile
import unittest
from pathlib import Path

from phonedeck import config as cfgmod
from phonedeck.auth import Auth
from phonedeck.registry import WIDGET_VALUES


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
        self.aura_js = (WEB_DIR / "js" / "aura.js").read_text(encoding="utf-8")
        self.techno_js = (WEB_DIR / "js" / "techno.js").read_text(encoding="utf-8")
        self.party_js = (WEB_DIR / "js" / "party.js").read_text(encoding="utf-8")
        self.beat_js = (WEB_DIR / "js" / "beat.js").read_text(encoding="utf-8")
        self.icon_upload_js = (WEB_DIR / "js" / "icon-upload.js").read_text(encoding="utf-8")
        self.widgets_js = (WEB_DIR / "js" / "widgets.js").read_text(encoding="utf-8")
        self.lively_js = (WEB_DIR / "js" / "lively.js").read_text(encoding="utf-8")
        self.levels_js = (WEB_DIR / "js" / "levels.js").read_text(encoding="utf-8")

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
        for filename in ["dashboard.js", "deck.js", "settings.js", "apps.js", "tools.js", "audio.js", "aura.js", "lively.js",
                         "core.js", "main.js", "party.js", "beat.js", "icon-upload.js"]:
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

    def test_dashboard_uses_responsive_bento_layout_and_component_tokens(self):
        # Header hierarchy, status pill, and party dialog affordance stay in the dashboard module.
        self.assertIn('class: "screen-head dash-head"', self.dashboard_js)
        self.assertIn('class: "dash-kicker"', self.dashboard_js)
        self.assertIn('"aria-haspopup": "dialog"', self.dashboard_js)
        self.assertIn('classList.add("dash-quick", cls)', self.dashboard_js)
        self.assertIn('"dash-quick-deck"', self.dashboard_js)
        self.assertIn('"dash-quick-apps"', self.dashboard_js)
        # Component tokens sit on top of the existing semantic palette, not a replacement.
        for token in ("--space-1:", "--space-section:", "--dash-gap:", "--dash-hero-glow:",
                      "--dash-hover-border:", "--dash-gap: var(--space-section)"):
            self.assertIn(token, self.style_css)
        # Dashboard grid works on a phone, then expands into a 12-column bento on tablets/desktops.
        self.assertIn("#screen-dashboard { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--dash-gap);", self.style_css)
        self.assertIn("@media (min-width: 760px) and (min-height: 600px)", self.style_css)
        self.assertIn("#screen-dashboard > .hero { grid-column: span 6; }", self.style_css)
        self.assertIn("#screen-dashboard > .party-card { grid-column: span 6; height: 100%; }", self.style_css)
        self.assertIn("#screen-dashboard > .dash-quick { grid-column: span 6; }", self.style_css)
        self.assertIn("@media (min-width: 1024px) and (min-height: 600px)", self.style_css)
        self.assertIn("#screen-dashboard > .hero { grid-column: span 7; }", self.style_css)
        self.assertIn("#screen-dashboard > .party-card { grid-column: span 5; }", self.style_css)
        # Hover polish is desktop-only and theme-safe, and Techno keeps its square pills.
        self.assertIn("@media (hover: hover)", self.style_css)
        self.assertIn(':root[data-theme="techno"] .hero-sub { border-radius: 0; }', self.style_css)
        # The dashboard remains inert-safe and phone-side only; no network or shell calls were added.
        self.assertNotIn("fetch(", self.dashboard_js)
        self.assertNotIn("api(", self.dashboard_js)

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
        self.assertIn("initAura", self.main_js)

    def test_aura_mode_is_a_phone_side_skin(self):
        # The canvas and header switch exist, and the theme has its own token block.
        self.assertIn('id="aura-sky"', self.index_html)
        self.assertIn('id="aura-toggle"', self.index_html)
        self.assertIn('data-theme="aura"', self.style_css)
        self.assertIn(".aura-sky", self.style_css)
        # The choice is stored locally and exposed through core helpers.
        self.assertIn("AURA_KEY", self.core_js)
        self.assertIn("export function getAura", self.core_js)
        self.assertIn("export function setAura", self.core_js)
        # Aura is a first-class fourth theme choice, not only a hidden card.
        self.assertIn('["aura", "Aura"]', self.settings_js)
        # It animates on the phone, respects reduced motion, and never calls the laptop.
        self.assertIn("export function initAura", self.aura_js)
        self.assertIn("requestAnimationFrame", self.aura_js)
        self.assertIn("prefers-reduced-motion", self.aura_js)
        self.assertNotIn("perform(", self.aura_js)
        self.assertNotIn("WebSocket", self.aura_js)
        self.assertNotIn("conn.js", self.aura_js)

    def test_techno_mode_is_a_full_phone_side_skin(self):
        # A dedicated wireframe canvas and ignition overlay are part of the shell.
        self.assertIn('id="techno-grid"', self.index_html)
        self.assertIn('id="techno-boot"', self.index_html)
        self.assertIn("SYSTEM ONLINE", self.index_html)
        self.assertIn('data-theme="techno"', self.style_css)
        self.assertIn(".techno-grid", self.style_css)
        # Techno is a first-class fifth theme choice.
        self.assertIn('["techno", "Techno"]', self.settings_js)
        self.assertIn("initTechno", self.main_js)
        # It renders on the phone only and respects reduced motion.
        self.assertIn("export function initTechno", self.techno_js)
        self.assertIn("requestAnimationFrame", self.techno_js)
        self.assertIn("prefers-reduced-motion", self.techno_js)
        self.assertNotIn("perform(", self.techno_js)
        self.assertNotIn("WebSocket", self.techno_js)
        self.assertNotIn("conn.js", self.techno_js)
        # Choosing Techno leaves Aura, and the meta theme colour follows the skin.
        self.assertIn('effective === "techno"', self.core_js)
        # Layout guards: mono telemetry fits two columns, and five theme choices get their own row.
        self.assertIn("repeat(2, minmax(0, 1fr))", self.style_css)
        self.assertIn(".theme-row", self.style_css)
        self.assertIn(".card.row", self.style_css)
        # The themed page chips keep the accent fill instead of being flattened by the panel rule.
        self.assertIn('data-theme="techno"] .chips button[aria-pressed="true"]', self.style_css)

    def test_haptics_are_wired_with_an_off_switch(self):
        # One haptic helper drives browser vibration and the native Android bridge.
        self.assertIn("HAPTICS_KEY", self.core_js)
        self.assertIn("export function getHaptics", self.core_js)
        self.assertIn("export function setHaptics", self.core_js)
        self.assertIn("export function initHaptics", self.core_js)
        self.assertIn("export function hapticsStatus", self.core_js)
        self.assertIn("window.PhoneDeckNative", self.core_js)
        self.assertIn("initHaptics", self.main_js)
        self.assertIn('"aria-label": "Haptics"', self.settings_js)
        self.assertIn('"aria-label": "Haptic strength"', self.settings_js)
        self.assertIn("export function getHapticStrength", self.core_js)
        self.assertIn("export function setHapticStrength", self.core_js)
        self.assertIn("setHaptics(false)", self.settings_js)
        self.assertIn("Haptic preview sent", self.settings_js)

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

    def test_accessibility_live_regions_modal_inertness_and_touch_targets(self):
        # Status chip, screen changes, and toast errors are announced to assistive tech.
        self.assertIn(
            'id="screen-status" class="sr-only" role="status" aria-live="polite" aria-atomic="true"',
            self.index_html)
        self.assertIn(
            'id="chip" class="chip" data-state="connecting" role="status" aria-live="polite" aria-atomic="true"',
            self.index_html)
        self.assertIn('$("#screen-status")', self.main_js)
        self.assertIn("status.textContent = `${SCREEN_LABELS[name] || name} screen`", self.main_js)
        self.assertIn('el.setAttribute("role", kind === "error" ? "alert" : "status")', self.core_js)
        self.assertIn('el.setAttribute("aria-live", kind === "error" ? "assertive" : "polite")', self.core_js)

        # Sheets, dialogs, and Party mode make the app inert and restore focus on close.
        self.assertIn("export function syncModalInert()", self.core_js)
        self.assertIn("el.inert = modalOpen", self.core_js)
        self.assertGreaterEqual(self.core_js.count("syncModalInert();"), 4)
        self.assertIn('"aria-modal": "true"', self.party_js)
        self.assertIn('document.body.classList.add("party-open");\n  syncModalInert();', self.party_js)
        self.assertIn("restoreFocus", self.party_js)
        self.assertIn("target.focus({ preventScroll: true })", self.party_js)
        self.assertIn('onkeydown: trapFocus', self.party_js)

        # Stale sync labels and keyboard focus on text fields stay visible.
        self.assertIn("[data-sync].stale", self.style_css)
        for selector in (
            ".search-input:focus-visible",
            ".clipboard-input:focus-visible",
            ".deck-profile-text:focus-visible",
        ):
            self.assertIn(selector, self.style_css)
        self.assertNotIn(".search-input:focus { border-color: var(--accent); outline: none; }", self.style_css)
        self.assertNotIn(".clipboard-input:focus { border-color: var(--accent); outline: none; }", self.style_css)
        self.assertNotIn(".deck-profile-text:focus { border-color: var(--accent); outline: none; }", self.style_css)

        # Coarse-pointer targets stay >= 44px even after theme overrides.
        coarse = self.style_css.rsplit("@media (pointer: coarse)", 1)[1]
        for rule in (
            ".audio-out { min-height: 44px; }",
            ".strip-btn { width: 44px; height: 44px; }",
            ".link { display: inline-flex; align-items: center; min-height: 44px; padding-inline: 6px; }",
            '.aura-switch,\n  :root[data-theme="techno"] .aura-switch { min-height: 44px; height: 44px; }',
            "body.deck-focus .page-rail button { min-height: 44px; }",
            ".seg button { min-width: 44px; }",
            ".page-rail button,",
            ".deck-actions .btn.icon-only { width: 44px; min-width: 44px; }",
        ):
            self.assertIn(rule, coarse)

    def test_multi_action_button_editor_is_wired(self):
        self.assertIn('["macro", "Multi-action sequence"]', self.deck_js)
        self.assertIn("macro-builder", self.deck_js)
        self.assertIn("renderSteps", self.deck_js)
        self.assertIn('type: "macro"', self.deck_js)
        self.assertIn("Runs these actions in order", self.deck_js)
        widgets_js = (WEB_DIR / "js" / "widgets.js").read_text(encoding="utf-8")
        self.assertIn("function actionText", widgets_js)
        self.assertIn("Multi-action", widgets_js)

    def test_party_art_beat_haptics_and_phone_icon_upload_are_wired(self):
        # Album art is opaque and same-origin; the shared sanitizer is the only art URL gate.
        self.assertIn("export function safeArtUrl", self.core_js)
        self.assertIn("ART_PATH_RE = /^\\/api\\/art\\/[0-9a-f]{24}$/;", self.core_js)
        self.assertIn("kind === \"beat\" ? strength.beat", self.core_js)
        self.assertIn('buzz("beat")', self.party_js)
        self.assertIn('import { createBeatDetector } from "./beat.js";', self.party_js)
        self.assertIn('const BEAT_KEY = "phonedeck.party.beat";', self.party_js)
        self.assertIn('"data-party-art"', self.party_js)
        self.assertIn('"data-party-beat"', self.party_js)
        self.assertIn("safeArtUrl((S.np || {}).art)", self.party_js)
        self.assertIn("export function createBeatDetector", self.beat_js)
        self.assertIn("cooldownMs", self.beat_js)
        self.assertIn("lastBeatAt", self.beat_js)
        self.assertIn("safeArtUrl", self.widgets_js)
        self.assertNotIn("safeUrl(", self.widgets_js)
        self.assertIn("safeArtUrl(np.art)", self.widgets_js)

        # The phone crops and uploads a small PNG; only an opaque custom ref reaches the config.
        self.assertIn("export function createIconUpload", self.icon_upload_js)
        self.assertIn('fetch("/api/icons"', self.icon_upload_js)
        self.assertIn("REF_RE = /^custom:[0-9a-f]{24}$/;", self.icon_upload_js)
        self.assertIn("URL_RE = /^\\/api\\/icons\\/[0-9a-f]{24}$/;", self.icon_upload_js)
        self.assertIn("EXPORT_SIZE = 256", self.icon_upload_js)
        self.assertIn("toBlob(resolve, \"image/png\")", self.icon_upload_js)
        self.assertIn('"Content-Type": "image/png"', self.icon_upload_js)
        self.assertIn("decodeSource", self.icon_upload_js)
        self.assertIn("createImageBitmap", self.icon_upload_js)
        self.assertIn("readAsDataURL", self.icon_upload_js)
        self.assertNotIn("createObjectURL", self.icon_upload_js)
        self.assertIn("createIconUpload({ refInput: iconRef", self.deck_js)
        self.assertIn("iconUpload.el", self.deck_js)
        self.assertIn("createIconUpload({", self.apps_js)
        self.assertIn("iconUpload.el", self.apps_js)

        # The crop and party layers keep their own styling and touch targets.
        for selector in (".icon-upload", ".icon-crop canvas", ".party-art", ".party-beat",
                         ".party-controls", ".party-art { transform: none !important; }"):
            self.assertIn(selector, self.style_css)
        self.assertIn(".icon-upload .btn,\n  .icon-crop .btn { min-height: 44px; }", self.style_css)

    def test_adaptive_shell_compact_foundation(self):
        self.assertIn(
            'content="width=device-width, initial-scale=1, viewport-fit=cover, interactive-widget=resizes-content"',
            self.index_html)
        for rule in (
            "text-size-adjust: 100%",
            "--pad-x: clamp(",
            ".screens { overflow-y: auto;",
            "@media (max-width: 340px)",
            ".chip span { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }",
            ".nav button { min-width: 0;",
            "scroll-padding: 8px 0 calc(var(--nav-h) + 24px);",
            "input, select, textarea { scroll-margin-bottom: calc(var(--nav-h) + 24px); }",
            "max-height: 90dvh;",
        ):
            self.assertIn(rule, self.style_css)
        # Coarse-pointer safety block must remain the final block in the stylesheet.
        coarse_at = self.style_css.rfind("@media (pointer: coarse)")
        self.assertNotEqual(coarse_at, -1)
        coarse_tail = self.style_css[coarse_at:]
        self.assertIn(".audio-out { min-height: 44px; }", coarse_tail)
        self.assertEqual(coarse_tail.count("@media"), 1)

    def test_adaptive_shell_themes_share_fluid_padding(self):
        self.assertIn(':root[data-theme="aura"] .topbar { padding: 14px var(--pad-x) 8px; }', self.style_css)
        self.assertIn(':root[data-theme="aura"] .screens { padding: 8px var(--pad-x) 22px; }', self.style_css)
        self.assertNotIn("padding: 14px 16px 8px;", self.style_css)
        self.assertNotIn("padding: 8px 16px 22px;", self.style_css)

    def test_adaptive_shell_layout_modes(self):
        self.assertIn("@media (orientation: landscape) and (max-height: 599px)", self.style_css)
        self.assertNotIn("@media (orientation: landscape) and (max-height: 540px)", self.style_css)
        self.assertIn(".nav { grid-column: 1; grid-row: 1 / 4; flex-direction: column; justify-content: center; border-top: 0; border-right: 1px solid var(--line); padding: 8px 6px calc(8px + var(--safe-b)); }", self.style_css)
        self.assertIn("#screen-dashboard { max-width: 1120px; grid-template-columns: repeat(12, minmax(0, 1fr)); }", self.style_css)

    def test_adaptive_shell_wide_screens(self):
        tools_js = (WEB_DIR / "js" / "tools.js").read_text(encoding="utf-8")
        for cls in ("settings-phone", "settings-devices", "settings-appearance", "settings-system"):
            self.assertIn(f'class: "settings-section {cls}"', self.settings_js)
        for cls in ("tools-clipboard", "tools-mixer", "tools-sound"):
            self.assertIn(f"tools-section {cls}", tools_js)
        for rule in (
            "#screen-apps, #screen-tools, #screen-settings { max-width: 1120px;",
            "#screen-deck { max-width: none; width: 100%; }",
            "#screen-settings > .screen-head, #screen-tools > .screen-head { grid-column: 1 / -1; }",
            "#screen-settings, #screen-tools { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));",
            "#screen-apps .list { grid-template-columns: repeat(2, minmax(0, 1fr)); }",
        ):
            self.assertIn(rule, self.style_css)

    def test_adaptive_shell_side_sheet(self):
        self.assertIn("@keyframes sheet-side", self.style_css)
        spacious = self.style_css.split("@media (min-width: 760px) and (min-height: 600px)")[-1]
        for rule in (
            "#sheet { top: 0; bottom: 0; left: auto; right: 0; width: min(440px, 42vw);",
            "max-width: none; max-height: none; margin: 0;",
            "animation: sheet-side .2s ease-out;",
        ):
            self.assertIn(rule, spacious)

    def test_adaptive_shell_deck_compact_fallback(self):
        self.assertIn("const compact = landscape && window.innerHeight <= 480;", self.deck_js)
        self.assertIn("const minTileW = compact ? 44 : 52;", self.deck_js)
        self.assertIn("if (rect.width < 80 || rect.height < 1) return;", self.deck_js)
        self.assertIn("const fit = chooseGrid(count, width, height, gapX, gapY, maxCols, fitTileLimit(), minTileW);", self.deck_js)
        self.assertIn('grid.dataset.fit = "scroll";', self.deck_js)
        self.assertIn('grid.dataset.fit = "fill";', self.deck_js)
        self.assertIn('.grid[data-fit="scroll"] .tile', self.style_css)
        self.assertIn("#screen-deck .grid .tile { aspect-ratio: auto; }", self.style_css)
        self.assertIn("#screen-deck[data-pages=\"1\"]:not([data-editing=\"1\"]) .page-rail { display: none; }", self.style_css)
        self.assertIn(".nav button { min-height: clamp(36px, 16vh, 52px); padding: 4px 2px; }", self.style_css)
        self.assertIn("body:not(.deck-focus) #screen-deck .deck-editbar { margin-bottom: 6px; flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; }", self.style_css)
        self.assertIn('body.deck-focus .grid[data-fit="scroll"] .tile', self.style_css)

    def test_landscape_deck_fits_available_space_and_focus_header_stays_in_flow(self):
        for rule in (
            ".screens { overflow-y: auto; overflow-x: hidden;",
            ".screen { max-width: 720px; min-width: 0; margin: 0 auto;",
            ".grid > * { min-width: 0; }",
            "#screen-deck .grid { flex: 1 1 auto; min-height: 0; min-width: 0; max-width: 100%;",
            "overflow-x: hidden; overflow-y: auto; overscroll-behavior: contain;",
            "body:not(.deck-focus) #screens { padding: 4px 8px 8px; }",
            "#screen-deck { max-width: none; width: 100%; margin: 0; }",
            "#screen-deck .deck-head,\n#screen-deck .page-rail,\n#screen-deck .deck-strip,\n#screen-deck .deck-editbar,\n#screen-deck .grid { width: 100%; max-width: var(--deck-w, 100%); margin-left: auto; margin-right: auto; }",
            "@media (orientation: landscape) and (max-height: 330px)",
            ".topbar { padding: 2px 8px; }",
            "@media (orientation: landscape) and (max-height: 260px)",
            ".nav button { min-height: 44px; padding: 2px 1px; gap: 0; font-size: 10px; line-height: 1.1; }",
            "body.deck-focus .screens { height: 100dvh; overflow: hidden; padding: 0; }",
            "padding: calc(var(--safe-t) + clamp(4px, 1.2vmin, 8px)) calc(var(--safe-r) + clamp(4px, 1.2vmin, 8px))",
            "body.deck-focus .deck-head { flex: none; min-height: 44px; margin: 0; padding: 0; justify-content: flex-end; }",
            "body.deck-focus .deck-title { display: none; }",
            "body.deck-focus .deck-actions > :not(.deck-focus-btn) { display: none; }",
            "body.deck-focus .deck-focus-btn {\n  min-height: 44px;",
            'body.deck-focus #screen-deck[data-pages="1"]:not([data-editing="1"]) .page-rail { display: none; }',
            "body.deck-focus .grid { order: 2; flex: 1 1 auto; min-height: 0; min-width: 0;",
            "@container (max-width: 74px)",
            ".widget-head { flex-direction: column; gap: 1px; }",
            ".widget-name { text-align: center; }",
        ):
            self.assertIn(rule, self.style_css)

        self.assertIn("const TILE_RATIO = 1.24;", self.deck_js)
        self.assertIn("function fitTileLimit()", self.deck_js)
        self.assertIn("function chooseGrid(count, width, height, gapX, gapY, maxCols, maxTile, minTileW)", self.deck_js)
        self.assertIn("function fitGrid()", self.deck_js)
        self.assertIn('root.style.setProperty("--deck-w", `${fit.usedW.toFixed(2)}px`);', self.deck_js)
        self.assertIn("setNativeFullscreen(true);", self.deck_js)
        self.assertIn("setNativeFullscreen(false);", self.deck_js)
        self.assertIn('class: "btn small deck-focus-btn"', self.deck_js)
        self.assertIn("function setNativeFullscreen(on)", self.deck_js)
        self.assertIn('if (bridge && typeof bridge.setFullscreen === "function") bridge.setFullscreen(Boolean(on));', self.deck_js)
        self.assertIn('window.addEventListener("phonedeck:exit-focus"', self.deck_js)

    def test_stream_deck_tiles_categories_meters_and_focus_hint(self):
        # Live widgets expose structured data for layout: CPU/volume meters, muted and play states.
        for needle in (
            "function percentLevel(value)",
            "function appName(value)",
            "level = percentLevel(cpu)",
            'class: "tile-meter widget-meter"',
            'class: "widget-art", "aria-hidden": "true"',
            'safeArtUrl(np.art)',
            'art.classList.toggle("has-art", Boolean(url));',
            'class: "widget-live", "aria-hidden": "true"',
            '"aria-hidden": "true" }) : null].filter(Boolean));',
            't.classList.toggle("is-muted", Boolean(view.muted));',
            'if (a.type === "toggle") t.classList.add("is-switch");',
            "function deckKind(a, text)",
            'if (a.type === "media") return "media";',
            'if (a.type === "volume") return "volume";',
            'if (a.type === "app") return "app";',
            'if (a.type === "command") return a.value === "lock" || /\\block\\b/i.test(text) ? "lock" : "command";',
            '"data-kind": deckKind(a, text)',
        ):
            self.assertIn(needle, self.widgets_js)
        # Per-category sizing, readable execution states, and the non-overlapping portrait hint.
        for rule in (
            '.grid .tile[data-kind="media"] .ico-chip,',
            '.grid .tile[data-kind="app"] .ico-chip,',
            '.grid .tile[data-kind="volume"] { padding-bottom: clamp(11px, 2.5vmin, 20px); }',
            '.grid .tile[data-kind="command"] .lbl { font-family: ui-monospace',
            '.grid .tile[data-kind="macro"] { border-color: color-mix(in srgb, var(--c) 32%, var(--line));',
            '.grid .tile.is-switch::before { content: "OFF";',
            '.grid .tile.is-switch:not(.is-active) .ico-chip { opacity: .78; filter: saturate(.72); }',
            '.grid .tile.is-switch.is-active .ico-chip {',
            '.grid .tile.is-switch.is-active::before { content: "ON";',
            '.grid .tile[data-kind="page"] .ico-chip {',
            '.grid .tile[data-kind="back"] .ico-chip {',
            '.grid .tile[data-kind="key"] .ico-chip {',
            ".grid .tile.ok .tile-state,",
            ".tile.is-widget[data-widget=\"clock\"] .widget-name,\n.tile.is-widget[data-widget=\"now_playing\"] .widget-name { display: none; }",
            ".widget-art.has-art { border-color:",
            "@keyframes widget-live {",
            '.tile.is-widget[data-widget="volume"].is-muted .widget-meter i { background: var(--danger); }',
            "overflow-wrap: anywhere; word-break: break-word;",
            ".tile-row .tile.is-widget { gap: 1px; padding: 10px 4px 8px; }",
            ".tile-row .tile.is-widget .widget-value { font-size: clamp(12px, 18cqi, 24px); line-height: 1.08; }",
            ".grid .tile.pending::after {",
            ".grid .tile.ok { box-shadow: inset 0 0 0 2px var(--ok),",
            ".grid .tile.err { box-shadow: inset 0 0 0 2px var(--danger),",
            '.tile.is-widget[data-widget="cpu"] .widget-value { font-size: clamp(13px, 24cqi, 72px); line-height: 1.15;',
            '.tile.is-widget[data-widget="clock"] .widget-value,\n.tile.is-widget[data-widget="world_clock"] .widget-value,\n.tile.is-widget[data-widget="digital_clock"] .widget-value { font-size: clamp(8.5px, 17.5cqi, 56px);',
            '.tile.is-widget[data-widget="clock"][data-style="large"] .widget-value,',
            ".widget-value { width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; text-align: center;",
            "body.deck-focus #toast { left: calc(var(--safe-l) + clamp(4px, 1.2vmin, 8px)); right: auto; bottom: auto;",
            "body.deck-focus #toast.show { transform: translateY(0); }",
        ):
            self.assertIn(rule, self.style_css)
        # Landscape 14-key decks prefer the physical 7x2 panel while the keys still clear the limits.
        for needle in (
            "return Math.min(288, Math.max(64, vmin * 0.32));",
            'const landscape = window.matchMedia("(orientation: landscape)").matches;',
            "if (landscape && count === 14 && cols === 7 && rows === 2) physical = candidate;",
            "const ratio = physical.tileH / physical.tileW;",
            "if (physical.tileW >= Math.max(56, minTileW) && physical.tileH >= 44 && ratio >= 0.65 && ratio <= 1.25) {",
        ):
            self.assertIn(needle, self.deck_js)

    def test_lively_layer_is_phone_side_and_motion_safe(self):
        # Presentation-only motion layer: reads shared state, never calls the laptop.
        self.assertIn('import { initLively } from "./lively.js";', self.main_js)
        self.assertIn("initLively();", self.main_js)
        self.assertIn("export function initLively", self.lively_js)
        for forbidden in ("fetch(", "perform(", "WebSocket", "conn.js"):
            self.assertNotIn(forbidden, self.lively_js)
        for needle in (
            'layer.setAttribute("aria-hidden", "true")',
            'ripple.setAttribute("aria-hidden", "true")',
            "prefers-reduced-motion: reduce",
            'root.dataset.playing = playing ? "1" : "0";',
            'bus.on("state", updateEnergy);',
            'MutationObserver',
        ):
            self.assertIn(needle, self.lively_js)
        # Ambient/ripple chrome is transparent to input and stays beneath the app.
        for rule in (
            "#lively-ambient { position: fixed; inset: 0; z-index: 0; pointer-events: none; overflow: hidden;",
            ".lively-ripple { position: fixed; z-index: 160; pointer-events: none;",
            ':root[data-theme="aura"] #lively-ambient,\n:root[data-theme="techno"] #lively-ambient,\nbody.party-open #lively-ambient { display: none; }',
            ":root[data-playing=\"1\"] .media .art,",
        ):
            self.assertIn(rule, self.style_css)
        # The lively block has its own reduced-motion guard and the coarse-pointer block stays last.
        lively_pos = self.style_css.index("/* ---------- Lively layer:")
        reduce_pos = self.style_css.rindex("@media (prefers-reduced-motion: reduce)")
        coarse_pos = self.style_css.rindex("@media (pointer: coarse)")
        self.assertLess(lively_pos, reduce_pos)
        self.assertLess(reduce_pos, coarse_pos)

    def test_dynamic_deck_mode_is_persisted_theme_independent_and_tactile(self):
        for needle in (
            'const DECK_MODE_KEY = "phonedeck.deck.mode";',
            "export function getDeckMode()",
            'localStorage.getItem(DECK_MODE_KEY) === "dynamic" ? "dynamic" : "classic"',
            "export function applyDeckMode()",
            "document.documentElement.dataset.deckMode = getDeckMode();",
            "export function setDeckMode(mode)",
            'if (mode !== "classic" && mode !== "dynamic") return;',
            "localStorage.setItem(DECK_MODE_KEY, mode);",
            'bus.emit("deckmode");',
        ):
            self.assertIn(needle, self.core_js)
        # Startup applies colour theme then deck mode; the two choices never overwrite each other.
        self.assertLess(self.main_js.index("applyTheme();"), self.main_js.index("applyDeckMode();"))
        for needle in (
            "getDeckMode", "setDeckMode", 'class: "card deck-mode-card"',
            'aria-label": "Deck style"', '[["classic", "Classic"], ["dynamic", "Dynamic"]]',
            "Theme colours stay as selected.", 'bus.on("deckmode", render);',
        ):
            self.assertIn(needle, self.settings_js)
        # Page transitions only animate in Dynamic mode and follow the real navigation direction.
        for needle in (
            'let pageFx = "";', 'pageFx = "next";', 'pageFx = "back";',
            'if (grid && pageFx && document.documentElement.dataset.deckMode === "dynamic") {',
            'const cls = pageFx === "back" ? "page-enter-back" : "page-enter-next";',
            "pageFx = \"\";",
        ):
            self.assertIn(needle, self.deck_js)
        # Tactile key styling is scoped to the deck and layered after all theme skins.
        dynamic_pos = self.style_css.index("/* ---------- Dynamic Deck Mode:")
        lively_pos = self.style_css.index("/* ---------- Lively layer:")
        reduce_pos = self.style_css.rindex("@media (prefers-reduced-motion: reduce)")
        coarse_pos = self.style_css.rindex("@media (pointer: coarse)")
        self.assertLess(dynamic_pos, lively_pos)
        self.assertLess(lively_pos, reduce_pos)
        self.assertLess(reduce_pos, coarse_pos)
        for rule in (
            ':root[data-deck-mode="dynamic"] #screen-deck:not([hidden]) {',
            ':root[data-deck-mode="dynamic"] #screen-deck .grid .tile:not(.add) {',
            "transition: transform .34s cubic-bezier(.18, 1.5, .34, 1), box-shadow .22s ease,",
            ":root[data-deck-mode=\"dynamic\"] #screen-deck .grid .tile:not(.is-widget):active:not(:disabled):not(.add):not(.dragging) {",
            ':root[data-deck-mode="dynamic"] #screen-deck .grid .tile.is-widget[role="button"]:active {',
            "transform: translateY(3px) scale(.986);",
            "dyn-active-pulse", "dyn-media-eq", "dyn-macro-scan", "dyn-app-launch",
            "dyn-key-ok", "dyn-key-err", "dyn-page-next", "dyn-page-back",
            "prefers-reduced-motion: reduce",
            ".deck-mode-card .row { padding-bottom: 2px; flex-wrap: wrap; gap: 8px 12px; }",
            ".deck-mode-note { display: block; margin-top: 6px; font-size: 12.5px; line-height: 1.35; }",
        ):
            self.assertIn(rule, self.style_css)

    def test_audio_levels_stream_is_ref_counted_across_party_and_widgets(self):
        for needle in (
            "const owners = new Set();",
            "export function acquireLevels(owner)",
            "if (owners.has(owner)) return;",
            "if (owners.size === 1) request(true);",
            "export function releaseLevels(owner)",
            "if (!owners.delete(owner)) return;",
            "if (!owners.size) request(false);",
            "export function levelsActive()",
            "return owners.size > 0;",
            'if (S.conn === "online") send({ type: "levels", on });',
            'bus.on("conn", () => {',
            'if (S.conn === "online" && owners.size) request(true);',
            'bus.on("unpaired", () => {',
            "owners.clear();",
        ):
            self.assertIn(needle, self.levels_js)
        self.assertIn('import { acquireLevels, levelsActive, releaseLevels } from "./levels.js";', self.party_js)
        self.assertIn('acquireLevels("party");', self.party_js)
        self.assertIn('releaseLevels("party");', self.party_js)
        self.assertIn("if (!levelsActive()) S.levels = null;", self.party_js)
        self.assertNotIn('type: "levels"', self.party_js)
        self.assertIn('import { acquireLevels, releaseLevels } from "./levels.js";', self.widgets_js)
        self.assertIn("acquireLevels(s);", self.widgets_js)
        self.assertIn("releaseLevels(s);", self.widgets_js)
        self.assertNotIn('type: "levels"', self.widgets_js)

    def test_expanded_widget_catalog_options_renderers_and_lifecycle(self):
        for key in WIDGET_VALUES:
            self.assertIn(f'"{key}"', self.widgets_js, key)
        for needle in (
            "export const WIDGET_CATEGORIES = {",
            'clock: "time"', 'cpu: "system"', 'now_playing: "media"',
            'network_speed: "network"', 'text_display: "custom"',
            "export function widgetDefaults(value, raw)",
            "export function widgetOptionsEditor(value, current, onChange)",
            "const WIDGET_FIELDS = {",
            "const STYLE_CHOICES = {",
            "const METRIC_CHOICES = {",
            "function makeAnalogClock(opts)",
            "const parts = new Intl.DateTimeFormat(\"en-GB\", { timeZone: opts.timezone",
            "function makeTimer(kind, opts)",
            "const totalSeconds = kind === \"stopwatch\" ? 0",
            "let running = false;",
            "t.classList.toggle(\"is-running\", Boolean(timer && view.running));",
            "t.classList.toggle(\"is-done\", Boolean(timer && view.done));",
            "t.classList.toggle(\"is-unavailable\", Boolean(view.unavailable));",
            "t.classList.toggle(\"is-warn\", view.level >= warn && view.level < critical);",
            "t.classList.toggle(\"is-critical\", view.level >= critical);",
            "t.setAttribute(\"role\", \"button\");",
            "function drawSpark(canvas, series, top, mode = \"line\")",
            "if (mode === \"bars\") {",
            "function safeWidgetImage(raw)",
            "/^\\/api\\/(?:icons|art)\\/[0-9a-f]{24}$/",
            "api(\"GET\", \"/api/outputs\")",
            "Date.now() - outputsCache.at < 15000",
            "outputsCacheFresh()",
            "const refreshMs = refreshEvery ? Math.max(1, Number(opts.refresh) || 2) * 1000 : 0;",
            'class: "widget-ring"',
            'class: "widget-spark"',
            'class: "widget-spectrum"',
            "ringGauge", "hasMeter",
            "const spectrumEl", "syncSpectrums()",
            'data-style": opts.style || ""',
            'class: "widget-status-dot"',
            'class: "widget-image"',
            "if (valueKey === \"audio_spectrum\") requestAnimationFrame",
        ):
            self.assertIn(needle, self.widgets_js, needle)
        # Lifecycle: hidden screens/ancestors pause work, removed widgets prune and clean up.
        for needle in (
            'function inHiddenAncestor(el) { const parent = el.parentElement; return Boolean(parent && parent.closest("[hidden]")); }',
            "function isHidden(el) { return !el.isConnected || inHiddenAncestor(el); }",
            "function pruneLive()",
            "function syncSpectrums()",
            "if (!item.el.isConnected) tickers.delete(item);",
            "else if (!inHiddenAncestor(item.el)) item.update();",
            'bus.on("screen", () => { refreshAll(); syncSpectrums(); });',
            'bus.on("config", () => { pruneLive(); syncSpectrums(); });',
            "if (s.acquired) { releaseLevels(s); s.acquired = false; }",
        ):
            self.assertIn(needle, self.widgets_js, needle)
        self.assertNotIn('closest("[hidden]")', self.widgets_js.replace(
            'const parent = el.parentElement; return Boolean(parent && parent.closest("[hidden]"));', ''))

        # Editor: options appear only for widgets and only non-default options are saved.
        for needle in (
            "widgetDefaults, widgetOptionsEditor",
            'const widgetOptionsBox = h("div", { class: "widget-options-wrap", hidden: true });',
            "if (typeSel.value !== \"widget\") { widgetOptionsBox.hidden = true; return; }",
            "widgetOptionsBox.replaceChildren(widgetOptionsEditor(valSel.value, widgetOptions",
            "if (JSON.stringify(clean[key]) !== JSON.stringify(base[key])) options[key] = clean[key];",
            "if (Object.keys(options).length) nd.action.options = options;",
        ):
            self.assertIn(needle, self.deck_js, needle)
        for rule in (
            ".widget-ring { --ring: var(--wa);",
            "background: conic-gradient(var(--ring) var(--level, 0%),",
            ".widget-spark { display: block;",
            ".widget-spectrum { display: flex;",
            ".widget-spectrum.mirror { align-items: center; }",
            ".widget-clockface { width: clamp(50px, 62cqi, 128px);",
            ".widget-art.album-art-lg { width: clamp(42px, 50cqi, 104px);",
            ".widget-image { display: block;",
            ".widget-status-dot { display: block;",
            ".widget-options { padding-top: 12px; border-top: 1px solid var(--line); }",
            '.tile.is-widget[data-style="large"] .widget-value {',
            '.tile.is-widget[data-style="minimal"] .widget-sub,',
            ".tile.is-widget .widget-visual.has-ring ~ .tile-meter { display: none; }",
        ):
            self.assertIn(rule, self.style_css, rule)
        self.assertIn('id="i-image"', self.index_html)

    def test_followup_wifi_styles_timers_and_grouped_picker_contracts(self):
        system_src = (REPO_ROOT / "phonedeck" / "system.py").read_text(encoding="utf-8")
        self.assertIn('"wifi": _wifi_info(),', system_src)
        self.assertIn("def _parse_wireless_table(text):", system_src)
        self.assertIn("def _wifi_info(net_base=Path(\"/sys/class/net\"), proc_wireless=\"/proc/net/wireless\"):", system_src)
        wifi_body = system_src.split("def _wifi_info(", 1)[1].split("\ndef _rate(", 1)[0]
        self.assertNotIn("subprocess", wifi_body)
        self.assertIn('"signal_dbm"', wifi_body)
        self.assertIn('if connected and level is not None else None', wifi_body)

        for needle in (
            "export const WIDGET_CATEGORY_LABELS = {",
            "export const WIDGET_CATEGORY_ORDER = [\"system\", \"time\", \"media\", \"network\", \"custom\"];",
            "export const widgetCategory = (value) => WIDGET_CATEGORIES[value] || \"custom\";",
            "if (value === \"wifi_status\") {",
            "const wifi = s.wifi;",
            "primary: \"Disconnected\", secondary: wifi.interface || \"Wi-Fi adapter\"",
            "primary: \"Unavailable\", secondary: \"Laptop does not report Wi-Fi\"",
            "const wifiNote = wifi && wifi.connected && wifi.quality != null",
            "level: grade === \"Good\" ? 92 : grade === \"Lagging\" ? 55 : 20",
            "const breakSeconds = kind === \"pomodoro_timer\" ? Math.max(1, Math.round(totalSeconds / 5)) : 0;",
            "const reset = () => {",
            "const lap = () => {",
            "const skip = () => {",
            "laps.push(current - lapStart);",
            "phase = phase === \"focus\" ? \"break\" : \"focus\";",
            "notice = `${finished} done · ${phase === \"focus\" ? \"Focus\" : \"Break\"} ready`;",
            "const timerAction = (text, ariaLabel, handler) => {",
            "class: \"timer-action\"",
            '"aria-label": ariaLabel',
            "timerLap = timerAction(\"Lap\", \"Record stopwatch lap\"",
            "timerReset = timerAction(\"Reset\", \"Reset countdown timer\"",
            "timerSkip = timerAction(\"Skip\", \"Switch Pomodoro phase\"",
            "timerActions = timer && !onTap ? h(\"div\", { class: \"timer-actions\" }) : null;",
            "t.classList.toggle(\"is-break\", Boolean(valueKey === \"pomodoro_timer\" && view.phase === \"break\"));",
            "t.dataset.phase = view.phase || \"\";",
            "if (timerLap) timerLap.disabled = !view.canLap;",
            "if (timerReset) timerReset.disabled = !view.canReset;",
            "const toggleTimer = () => { buzz(); timer.toggle(); update(true); };",
        ):
            self.assertIn(needle, self.widgets_js, needle)
        # Style controls cover each system gauge.
        for gauge in ("cpu_gauge", "ram_monitor", "gpu_monitor", "temperature_monitor", "disk_monitor"):
            self.assertRegex(self.widgets_js, rf"{gauge}: \[\"style\"(?:, [^\]]*)?\],")
        self.assertIn('data-style": opts.style || ""', self.widgets_js)

        for needle in (
            "import { WIDGETS, WIDGET_CATEGORY_LABELS, WIDGET_CATEGORY_ORDER, WIDGET_ICONS,",
            "widgetCategory, widgetDefaults, widgetOptionsEditor } from \"./widgets.js\";",
            'const widgetPicker = h("div", { class: "widget-picker", hidden: true });',
            'role: "group", "aria-label": "Widget category"',
            "widgetCategoryFilter = value;",
            "paintWidgetChoices(\"\", true);",
            "const paintWidgetChoices = (preferred = \"\", selectOnChange = false) => {",
            "h(\"optgroup\", { label }, items.map(([value, name]) => h(\"option\", { value }, name)))",
            "if (selectOnChange && valSel.value !== before) applyWidgetSelection();",
            "widgetPicker.hidden = !isWidget;",
            "h(\"div\", { class: \"field\" }, h(\"label\", { for: \"ed-type\" }, \"What it does\"), typeSel, widgetPicker, valSel,",
        ):
            self.assertIn(needle, self.deck_js, needle)
        for rule in (
            ".widget-picker { margin-top: 8px; }",
            ".widget-picker .chips button {",
            ".tile.is-widget.is-timer-widget { gap: clamp(1px, 1.2cqi, 4px);",
            ".timer-actions { display: flex;",
            ".timer-action { display: inline-flex;",
            ".timer-action:disabled { opacity: .38;",
            ".tile.is-widget.is-break .widget-value { color: var(--ok); }",
            ".tile-row .tile.is-widget .timer-actions { display: none; }",
        ):
            self.assertIn(rule, self.style_css, rule)

    def test_adaptive_shell_canvas_resize_hooks(self):
        for src in (self.aura_js, self.techno_js):
            self.assertIn("window.visualViewport?.addEventListener(\"resize\", sync, { passive: true })", src)
            self.assertIn("W = Math.max(1, canvas.clientWidth || window.innerWidth);", src)
        self.assertIn("function onViewportResize() { resize(); }", self.party_js)
        self.assertIn("window.visualViewport?.addEventListener(\"resize\", onViewportResize)", self.party_js)
        self.assertIn("window.visualViewport?.removeEventListener(\"resize\", onViewportResize)", self.party_js)

    def test_pairing_screen_accepts_scanned_code_fragment_without_auto_pair(self):
        self.assertIn("const PAIR_HASH_RE = /^#pair=(\\d{6})$/;", self.main_js)
        self.assertIn("history.replaceState(null, \"\", location.pathname + location.search)", self.main_js)
        self.assertIn("#pair-code", self.main_js)
        self.assertIn("initialPairCode", self.main_js)
        match = re.search(r"(?s)if \(conn\.token\(\)\) startApp\(\); else \{.*?initialPairCode.*?\}",
                          self.main_js)
        self.assertIsNotNone(match, "pair fragment must only prefill when unpaired")
        self.assertNotIn("doPair()", match.group(0))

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
