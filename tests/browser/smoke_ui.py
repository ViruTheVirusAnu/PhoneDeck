"""Maintained browser smoke test for the current five-screen UI (V2.7).

Starts a temporary PhoneDeck server with a throwaway config, pairs a device through the local admin API,
grants manage+input, then drives Chromium through Dashboard, Deck, Apps, Tools and Settings.

Requirements:  pip install -r requirements-dev.txt && python -m playwright install chromium
Run:           python tests/browser/smoke_ui.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[2]
PORT = int(os.environ.get("PHONEDECK_TEST_PORT", "8799"))
BASE = f"http://127.0.0.1:{PORT}"

# Fake PipeWire: two playing streams, and a wpctl that records changes into the same JSON,
# so the smoke can drive the real mixer UI without a desktop session.
FAKE_PWCTL = '''#!/usr/bin/env python3
import json, os, sys

args = sys.argv[1:]
state = os.environ.get("PHONEDECK_FAKE_PW")
default_state = os.environ.get("PHONEDECK_FAKE_DEFAULT")
doc = []
if state and os.path.exists(state):
    with open(state) as fh:
        doc = json.load(fh)


def node(node_id):
    return next((n for n in doc if str(n.get("id")) == node_id), None)


def save():
    if state:
        with open(state, "w") as fh:
            json.dump(doc, fh)


def get_default():
    if default_state and os.path.exists(default_state):
        with open(default_state) as fh:
            value = fh.read().strip()
        if value:
            return value
    return "48"


def set_default(value):
    if default_state:
        with open(default_state, "w") as fh:
            fh.write(value + "\\n")


if args and args[0] == "get-volume":
    print("Volume: 0.42")
elif args and args[0] == "inspect":
    print('node.name = "fake_sink"')
elif args and args[0] == "status":
    default = get_default()
    print("PipeWire 'pipewire-0'")
    print("Audio")
    print(" ├─ Sinks:")
    print(f" │  {'*' if default == '48' else ' '}   48. Built-in Audio Analog Stereo [vol: 0.40]")
    print(f" │  {'*' if default == '50' else ' '}   50. HDMI Audio [vol: 0.40]")
    print(" │")
    print(" ├─ Sources:")
    print(" │      52. Built-in Audio Analog Stereo [vol: 1.00]")
elif args and args[0] == "set-default" and len(args) >= 2:
    set_default(args[1])
elif args and args[0] == "set-volume" and len(args) >= 3:
    target = node(args[1])
    if target:
        target["info"]["params"]["Props"][0]["volume"] = float(args[2])
        save()
elif args and args[0] == "set-mute" and len(args) >= 3:
    target = node(args[1])
    if target:
        target["info"]["params"]["Props"][0]["mute"] = args[2] == "1"
        save()
sys.exit(0)
'''

# A fake capture: 8 kHz s16 mono, a bass note + a mid tone + a high tone, 50 ms frames.
# The server's Goertzel turns this into three lit bands, like real music would.
FAKE_PW_CAT = '''#!/usr/bin/env python3
import math, struct, sys, time
rate = 8000
try:
    while True:
        frame = b"".join(
            struct.pack("<h", int(6000 * math.sin(2 * math.pi * 120 * i / rate)
                                  + 5000 * math.sin(2 * math.pi * 960 * i / rate)
                                  + 3000 * math.sin(2 * math.pi * 3200 * i / rate)))
            for i in range(400))
        sys.stdout.buffer.write(frame)
        sys.stdout.buffer.flush()
        time.sleep(0.05)
except (BrokenPipeError, KeyboardInterrupt):
    pass
'''

PW_DUMP = [
    {"id": 68, "type": "PipeWire:Interface:Node", "info": {
        "props": {"media.class": "Stream/Output/Audio", "application.name": "Firefox",
                  "application.process.binary": "firefox", "media.name": "Playback"},
        "params": {"Props": [{"volume": 0.73, "mute": False}]}}},
    {"id": 71, "type": "PipeWire:Interface:Node", "info": {
        "props": {"media.class": "Stream/Output/Audio", "node.description": "Music",
                  "application.process.binary": "mpv"},
        "params": {"Props": [{"channelVolumes": [0.2, 0.4], "mute": True}]}}},
]


def call(method, path, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.load(r)


def main():
    tmp = tempfile.TemporaryDirectory()
    tmp_path = Path(tmp.name)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    pw_state = tmp_path / "pw.json"
    pw_state.write_text(json.dumps(PW_DUMP))
    default_sink = tmp_path / "default-sink"
    default_sink.write_text("48\n")
    (bin_dir / "pw-dump").write_text('#!/bin/sh\ncat "$PHONEDECK_FAKE_PW"\n')
    (bin_dir / "wpctl").write_text(FAKE_PWCTL)
    (bin_dir / "pw-cat").write_text(FAKE_PW_CAT)

    # Fake HP hwmon + helper: the smoke can exercise Auto/Max without touching
    # the host's real fan controller or needing sudo.
    fan_root = tmp_path / "hwmon"
    fan_chip = fan_root / "hwmon0"
    fan_chip.mkdir(parents=True)
    (fan_chip / "name").write_text("hp\n")
    (fan_chip / "fan1_input").write_text("2582\n")
    (fan_chip / "fan2_input").write_text("2401\n")
    (fan_chip / "pwm1_enable").write_text("2\n")
    (bin_dir / "phonedeck-fan").write_text("""#!/bin/sh
case "$1" in
  auto) printf '2\\n' > "$PHONEDECK_FAKE_HWMON/pwm1_enable" ;;
  max)  printf '0\\n' > "$PHONEDECK_FAKE_HWMON/pwm1_enable" ;;
  *) exit 64 ;;
esac
""")
    for name in ("pw-dump", "wpctl", "pw-cat", "phonedeck-fan"):
        (bin_dir / name).chmod(0o755)
    env = {**os.environ, "XDG_CONFIG_HOME": tmp.name, "PHONEDECK_HOST": "127.0.0.1",
           "PHONEDECK_PORT": str(PORT), "PHONEDECK_LOG_LEVEL": "ERROR",
           "PHONEDECK_HOST_NAME": "Studio-PC",
           "PHONEDECK_FAKE_PW": str(pw_state),
           "PHONEDECK_FAKE_DEFAULT": str(default_sink),
           "PHONEDECK_FAN_HELPER": str(bin_dir / "phonedeck-fan"),
           "PHONEDECK_FAN_HWMON": str(fan_root),
           "PHONEDECK_FAKE_HWMON": str(fan_chip),
           "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}"}
    server = subprocess.Popen([sys.executable, "-m", "phonedeck"], cwd=REPO, env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                call("GET", "/api/health")
                break
            except Exception:
                time.sleep(0.25)
        else:
            raise SystemExit("server did not start")

        local = {"X-PhoneDeck-CLI": "1"}
        code = call("POST", "/api/local/pairing-code", {}, local)["code"]
        token = call("POST", "/api/pair", {"code": code, "name": "SmokePhone"})["token"]
        device_id = call("GET", "/api/local/devices", None, local)["devices"][0]["id"]
        for cap in ("manage", "input", "thermal"):
            call("POST", f"/api/local/devices/{device_id}/caps", {"cap": cap, "enabled": True}, local)

        mixer_state = call("GET", "/api/mixer", None, {"Authorization": f"Bearer {token}"})
        assert isinstance(mixer_state.get("streams"), list), mixer_state
        assert any(s["name"] == "Firefox" for s in mixer_state["streams"]), mixer_state

        errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 390, "height": 844})
            ctx.add_init_script(f"localStorage.setItem('phonedeck.token', {token!r})")
            page = ctx.new_page()
            page.on("console", lambda m: errors.append(f"console:{m.type}:{m.text}") if m.type == "error" else None)
            page.on("pageerror", lambda e: errors.append(f"pageerror:{e}"))
            page.goto(BASE, wait_until="networkidle")
            page.wait_for_selector("#screen-dashboard:not([hidden])", timeout=10000)
            page.wait_for_selector("#screen-dashboard >> text=Studio-PC", timeout=10000)

            assert page.locator("#nav button").count() == 5, "expected five nav buttons"
            for name, marker in [("dashboard", "System telemetry"), ("deck", "Deck"),
                                 ("apps", "Apps & Commands"), ("tools", "Clipboard bridge"),
                                 ("settings", "Settings")]:
                page.click(f"#nav button[data-screen={name}]")
                page.wait_for_selector(f"#screen-{name}:not([hidden])", timeout=5000)
                if marker:
                    page.wait_for_selector(f"#screen-{name} >> text={marker}", timeout=5000)

            # System telemetry: live stats and the expandable graph sheet.
            page.click("#nav button[data-screen=dashboard]")
            page.wait_for_selector("#screen-dashboard:not([hidden])", timeout=5000)
            page.wait_for_function(
                "() => { const el = document.querySelector('#screen-dashboard .sys-monitor [data-stat=\"cpu\"] .stat-val');"
                " return el && /\\d/.test(el.textContent); }", timeout=15000)
            page.wait_for_timeout(1600)
            for stat in ("cpu", "ram", "disk", "net", "uptime"):
                assert page.locator(f"#screen-dashboard .sys-monitor [data-stat={stat}]").count() == 1, stat
            dashboard_shot = Path(tempfile.gettempdir()) / "phonedeck-dashboard.png"
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=str(dashboard_shot))

            # Fan boost: the fake HP controller starts in Auto; Max and Auto must both
            # reach the helper and be confirmed by a fresh sysfs read.
            page.wait_for_selector("#screen-dashboard .fan-card:not([hidden])", timeout=10000)
            assert page.locator("#screen-dashboard .fan-card .fan-mode").get_attribute("data-mode") == "auto"
            assert "Fan 1" in page.locator("#screen-dashboard .fan-card .fan-rpm").inner_text()
            assert not page.locator("#screen-dashboard .fan-card button:has-text('Max')").is_disabled()
            cooling_shot = Path(tempfile.gettempdir()) / "phonedeck-cooling.png"
            page.locator("#screen-dashboard .fan-card").screenshot(path=str(cooling_shot))
            page.click("#screen-dashboard .fan-card button:has-text('Max')")
            page.wait_for_function(
                "() => document.querySelector('#screen-dashboard .fan-card .fan-mode')?.dataset.mode === 'max'",
                timeout=10000)
            assert (fan_chip / "pwm1_enable").read_text().strip() == "0"
            page.click("#screen-dashboard .fan-card button:has-text('Auto')")
            page.wait_for_function(
                "() => document.querySelector('#screen-dashboard .fan-card .fan-mode')?.dataset.mode === 'auto'",
                timeout=10000)
            assert (fan_chip / "pwm1_enable").read_text().strip() == "2"

            # Audio Control Center: output switching must reach wpctl, and the card must
            # keep master volume, mixer access and saved scenes together.
            page.wait_for_selector("#screen-dashboard .audio-card", timeout=10000)
            page.wait_for_function(
                "() => document.querySelector('#screen-dashboard .audio-out-name')?.textContent === 'Built-in Audio Analog Stereo'",
                timeout=10000)
            page.click("#screen-dashboard .audio-card .audio-out")
            page.wait_for_selector("#sheet .output-row", timeout=5000)
            assert "HDMI Audio" in page.locator("#sheet .output-list").inner_text()
            page.locator("#sheet .output-row", has_text="HDMI Audio").click()
            page.wait_for_selector("#sheet", state="hidden", timeout=5000)
            page.wait_for_function(
                "() => document.querySelector('#screen-dashboard .audio-out-name')?.textContent === 'HDMI Audio'",
                timeout=10000)
            switched = call("GET", "/api/outputs", None, {"Authorization": f"Bearer {token}"})
            assert switched["default"] == "50", switched

            page.click("#screen-dashboard .audio-card .audio-out")
            page.wait_for_selector("#sheet .output-row", timeout=5000)
            page.locator("#sheet .output-row", has_text="Built-in Audio Analog Stereo").click()
            page.wait_for_selector("#sheet", state="hidden", timeout=5000)
            switched = call("GET", "/api/outputs", None, {"Authorization": f"Bearer {token}"})
            assert switched["default"] == "48", switched
            audio_shot = Path(tempfile.gettempdir()) / "phonedeck-audio.png"
            page.locator("#screen-dashboard .audio-card").screenshot(path=str(audio_shot))

            page.click("#screen-dashboard .sys-monitor button:has-text('Graphs')")
            page.wait_for_selector("#sheet .graph-card canvas.spark", timeout=5000)
            page.wait_for_timeout(1600)
            assert page.locator("#sheet .graph-card").count() >= 4, "expected live graph cards"
            assert page.locator("#sheet .graph-card").first.inner_text().startswith("CPU")
            assert page.locator("#sheet .graph-card canvas.spark").first.evaluate("(el) => el.width > 0")
            page.wait_for_selector("#toast.show", state="hidden", timeout=5000)
            graphs_shot = Path(tempfile.gettempdir()) / "phonedeck-graphs.png"
            page.screenshot(path=str(graphs_shot))
            page.click("#sheet button:has-text('Close')")
            page.wait_for_selector("#sheet", state="hidden", timeout=5000)

            page.click("#nav button[data-screen=tools]")
            page.wait_for_selector("#screen-tools textarea.clipboard-input", timeout=5000)
            page.wait_for_selector("#screen-tools >> text=Soundboard", timeout=5000)
            page.wait_for_selector("#screen-tools >> text=App volumes", timeout=5000)

            # Mixer: one row per stream, and every control must reach the backend.
            page.wait_for_selector("#screen-tools .mixer-row", timeout=10000)
            assert "Firefox" in page.locator("#screen-tools .mixer-row").first.inner_text()
            page.locator("#screen-tools .mixer-row .mixer-slider").first.evaluate(
                "(el) => { el.value = '25';"
                " el.dispatchEvent(new Event('input', {bubbles: true}));"
                " el.dispatchEvent(new Event('change', {bubbles: true})); }")
            page.wait_for_timeout(800)
            streams = call("GET", "/api/mixer", None, {"Authorization": f"Bearer {token}"})["streams"]
            assert next(s for s in streams if s["name"] == "Firefox")["volume"] == 25, streams

            page.locator("#screen-tools .mixer-row").first.locator("button:has-text('Solo')").click()
            page.wait_for_timeout(800)
            streams = call("GET", "/api/mixer", None, {"Authorization": f"Bearer {token}"})["streams"]
            assert [s["muted"] for s in streams] == [False, True], streams

            page.click("#screen-tools button:has-text('Mute all')")
            page.wait_for_timeout(800)
            streams = call("GET", "/api/mixer", None, {"Authorization": f"Bearer {token}"})["streams"]
            assert all(s["muted"] for s in streams), streams

            page.click("#screen-tools button:has-text('Save scene')")
            page.fill("#screen-tools .scene-input", "Smoke scene")
            page.click("#screen-tools .scene-editor button:has-text('Save')")
            page.wait_for_selector("#screen-tools .scene-chip >> text=Smoke scene", timeout=10000)
            presets = call("GET", "/api/mixer/presets", None,
                           {"Authorization": f"Bearer {token}"})["presets"]
            assert [p["name"] for p in presets] == ["Smoke scene"], presets

            # The Audio card must pick up the new scene and expose the same mixer without
            # sending the user back to Tools.
            page.click("#nav button[data-screen=dashboard]")
            page.wait_for_selector("#screen-dashboard:not([hidden])", timeout=5000)
            page.wait_for_selector("#screen-dashboard .audio-card .scene-pill >> text=Smoke scene", timeout=10000)
            page.click("#screen-dashboard .audio-card .audio-actions button:has-text('Mixer')")
            page.wait_for_selector("#sheet .mixer-row", timeout=10000)
            page.locator("#sheet .mixer-row .mixer-slider").first.evaluate(
                "(el) => { el.value = '60';"
                " el.dispatchEvent(new Event('input', {bubbles: true}));"
                " el.dispatchEvent(new Event('change', {bubbles: true})); }")
            page.wait_for_timeout(800)
            streams = call("GET", "/api/mixer", None, {"Authorization": f"Bearer {token}"})["streams"]
            assert next(s for s in streams if s["name"] == "Firefox")["volume"] == 60, streams
            page.click("#sheet button:has-text('Close')")
            page.wait_for_selector("#sheet", state="hidden", timeout=5000)
            page.locator("#screen-dashboard .audio-card .scene-pill").first.click()
            page.wait_for_selector("#toast.show", timeout=5000)

            page.click("#nav button[data-screen=tools]")
            page.wait_for_selector("#screen-tools:not([hidden])", timeout=5000)

            tools_shot = Path(tempfile.gettempdir()) / "phonedeck-tools.png"
            page.screenshot(path=str(tools_shot), full_page=True)

            # Deck: long-press drag must reorder buttons without opening the editor.
            page.click("#nav button[data-screen=deck]")
            page.wait_for_selector("#screen-deck:not([hidden])", timeout=5000)

            # Deck tools: starter decks must be visible, and export must produce a portable profile.
            page.click("#screen-deck button[aria-label='Deck tools']")
            page.wait_for_selector("#sheet .starter-card", timeout=5000)
            assert page.locator("#sheet .starter-card").count() == 3, "expected three starter decks"
            page.wait_for_selector("#toast:not(.show)", timeout=6000)   # keep the previous scene toast out of the shot
            deck_tools_shot = Path(tempfile.gettempdir()) / "phonedeck-deck-tools.png"
            page.locator("#sheet").screenshot(path=str(deck_tools_shot))
            page.click("#sheet button:has-text('Export deck')")
            page.wait_for_selector("#sheet .deck-profile-text", timeout=5000)
            exported = page.locator("#sheet .deck-profile-text").input_value()
            assert '"kind": "deck-profile"' in exported and '"icon_url"' not in exported
            page.click("#sheet button:has-text('Close')")
            page.wait_for_selector("#sheet", state="hidden", timeout=5000)

            # Import the exported profile back: the laptop must validate it like any other layout.
            page.click("#screen-deck button[aria-label='Deck tools']")
            page.wait_for_selector("#sheet .starter-card", timeout=5000)
            page.click("#sheet button:has-text('Import deck')")
            page.wait_for_selector("#sheet .deck-profile-text", timeout=5000)
            page.fill("#sheet .deck-profile-text", exported)
            page.click("#sheet button:has-text('Import')")
            page.wait_for_selector("#dialog:not([hidden])", timeout=5000)
            page.click("#dialog button:has-text('Import')")
            page.wait_for_selector("#sheet", state="hidden", timeout=5000)
            page.wait_for_selector("#toast.show >> text=Deck imported", timeout=5000)

            page.click("#screen-deck button:has-text('Edit deck')")
            tiles = page.locator("#screen-deck .grid .tile[data-button-id]")
            page.wait_for_timeout(300)
            before = tiles.locator(".lbl").all_text_contents()
            if len(before) >= 2:
                first, second = tiles.nth(0), tiles.nth(1)
                b1, b2 = first.bounding_box(), second.bounding_box()
                page.mouse.move(b1["x"] + b1["width"] / 2, b1["y"] + b1["height"] / 2)
                page.mouse.down()
                page.wait_for_timeout(500)
                page.mouse.move(b2["x"] + b2["width"] * .8, b2["y"] + b2["height"] / 2, steps=8)
                page.mouse.up()
                page.wait_for_timeout(1000)
                after = page.locator("#screen-deck .grid .tile[data-button-id]").locator(".lbl").all_text_contents()
                assert after[:2] == [before[1], before[0]], f"drag did not reorder: {before[:2]} -> {after[:2]}"
            # Context pages: save a trigger and confirm it survives the round-trip.
            page.click("#screen-deck button:has-text('Triggers')")
            page.fill("#dlg-input", "firefox, code")
            page.click("#dialog button:has-text('Save')")
            page.wait_for_timeout(500)
            first_chip = page.locator("#screen-deck .chips button").first
            assert "firefox" in (first_chip.get_attribute("title") or "")

            # Multi-action buttons: build a two-step sequence in the editor, then run it.
            page.click("#screen-deck .tile.add")
            page.wait_for_selector("#sheet:not([hidden])", timeout=5000)
            page.select_option("#ed-type", "macro")
            page.fill("#ed-label", "Combo")
            page.click("#sheet button:has-text('Add step')")
            page.select_option("#sheet select[aria-label='Step 1 action']", "volume")
            page.select_option("#sheet select[aria-label='Step 2 action']", "volume")
            page.select_option("#sheet select[aria-label='Step 2 choice']", "down")
            page.fill("#sheet input[aria-label='Wait before step 2 in milliseconds']", "150")
            macro_shot = Path(tempfile.gettempdir()) / "phonedeck-macro.png"
            page.screenshot(path=str(macro_shot), full_page=True)
            page.click("#sheet .actions button.btn.primary")
            page.wait_for_selector("#sheet[hidden]", state="attached", timeout=5000)
            combo = page.locator("#screen-deck .grid .tile", has_text="Combo")
            assert combo.locator(".tile-tag").inner_text() == "2×", "macro tile must show its step count"

            # Pages: add a second page, a page key on Main, a back key on More, and a toggle key.
            page.click("#screen-deck .page-rail button:has-text('Page')")
            page.wait_for_selector("#dialog:not([hidden])", timeout=5000)
            page.fill("#dlg-input", "More")
            page.click("#dialog button:has-text('Add')")
            page.wait_for_selector("#screen-deck .page-rail button:has-text('More')", timeout=5000)
            page.click("#screen-deck .tile.add")
            page.wait_for_selector("#sheet:not([hidden])", timeout=5000)
            page.select_option("#ed-type", "page_back")
            page.fill("#ed-label", "Back")
            page.click("#sheet .actions button.btn.primary")
            page.wait_for_selector("#sheet[hidden]", state="attached", timeout=5000)

            page.locator("#screen-deck .page-rail button", has_text="Main").click()
            page.wait_for_timeout(200)
            page.click("#screen-deck .tile.add")
            page.wait_for_selector("#sheet:not([hidden])", timeout=5000)
            page.select_option("#ed-type", "page")
            page.select_option("#sheet select[aria-label='Which one']", label="More")
            page.fill("#ed-label", "More page")
            page.click("#sheet .actions button.btn.primary")
            page.wait_for_selector("#sheet[hidden]", state="attached", timeout=5000)

            page.click("#screen-deck .tile.add")
            page.wait_for_selector("#sheet:not([hidden])", timeout=5000)
            page.select_option("#ed-type", "toggle")
            page.fill("#ed-label", "Vol toggle")
            page.select_option("#sheet select[aria-label='State 1 action']", "volume")
            page.select_option("#sheet select[aria-label='State 1 choice']", "up")
            page.select_option("#sheet select[aria-label='State 2 action']", "volume")
            page.select_option("#sheet select[aria-label='State 2 choice']", "down")
            page.fill("#sheet input[aria-label='State 1 label']", "Vol up")
            page.fill("#sheet input[aria-label='State 2 label']", "Vol down")
            page.fill("#sheet input[aria-label='State 1 icon']", "🔊")
            page.fill("#sheet input[aria-label='State 2 icon']", "🔇")
            page.click("#sheet button[aria-label='State 2 colour #ff7a7a']")
            toggle_shot = Path(tempfile.gettempdir()) / "phonedeck-toggle.png"
            page.locator("#sheet select[aria-label='State 2 choice']").scroll_into_view_if_needed()
            page.screenshot(path=str(toggle_shot))
            page.click("#sheet .actions button.btn.primary")
            page.wait_for_selector("#sheet[hidden]", state="attached", timeout=5000)

            page.click("#screen-deck button:has-text('Done')")
            page.wait_for_selector("#screen-deck button:has-text('Edit deck')", timeout=5000)
            page.click("#screen-deck .grid .tile:has-text('More page')")
            page.wait_for_function(
                "() => document.querySelector('#screen-deck h1')?.textContent === 'More'", timeout=5000)
            page.click("#screen-deck .grid .tile:has-text('Back')")
            page.wait_for_function(
                "() => document.querySelector('#screen-deck h1')?.textContent === 'Main'", timeout=5000)
            page.wait_for_function(
                "() => [...document.querySelectorAll('#screen-deck .grid .tile')]"
                ".some(el => el.textContent.includes('Vol up') && el.querySelector('.ico-chip')?.textContent === '🔊'"
                " && el.getAttribute('aria-pressed') === 'false')", timeout=5000)
            page.locator("#screen-deck .grid .tile", has_text="Vol up").click()
            page.wait_for_function(
                "() => [...document.querySelectorAll('#screen-deck .grid .tile')]"
                ".some(el => el.textContent.includes('Vol down') && el.querySelector('.ico-chip')?.textContent === '🔇'"
                " && el.getAttribute('aria-pressed') === 'true'"
                " && el.style.getPropertyValue('--c') === '#ff7a7a')", timeout=5000)
            page.locator("#screen-deck .grid .tile", has_text="Vol down").click()
            page.wait_for_function(
                "() => [...document.querySelectorAll('#screen-deck .grid .tile')]"
                ".some(el => el.textContent.includes('Vol up') && el.querySelector('.ico-chip')?.textContent === '🔊'"
                " && el.getAttribute('aria-pressed') === 'false')", timeout=5000)
            page.wait_for_selector("#screen-deck button:has-text('Edit deck')", timeout=5000)
            page.click("#screen-deck .grid .tile:has-text('Combo')")
            page.wait_for_function(
                "() => [...document.querySelectorAll('#screen-deck .grid .tile.ok')]"
                ".some(el => el.textContent.includes('Combo'))", timeout=5000)
            page.wait_for_selector("#screen-deck button:has-text('Edit deck')", timeout=5000)
            page.wait_for_timeout(1100)                 # let the green success checks fade for a clean screenshot
            deck_shot = Path(tempfile.gettempdir()) / "phonedeck-deck.png"
            page.screenshot(path=str(deck_shot))
            cols = page.locator("#screen-deck .grid").evaluate(
                "el => getComputedStyle(el).gridTemplateColumns.split(' ').filter(Boolean).length")
            assert cols == 3, f"expected 3 portrait columns, got {cols}"

            # Landscape focus: the deck fills the phone and avoids dead slots.
            page.set_viewport_size({"width": 844, "height": 390})
            page.click("#screen-deck button:has-text('Focus')")
            page.wait_for_selector("body.deck-focus", timeout=5000)
            assert page.locator(".topbar").is_hidden(), "focus mode must hide the top bar"
            assert page.locator("#nav").is_hidden(), "focus mode must hide the nav"
            assert page.locator("#screen-deck .deck-strip").is_hidden(), "focus mode must hide the touch strip"
            count = page.locator("#screen-deck .grid .tile[data-button-id]").count()
            cols = page.locator("#screen-deck .grid").evaluate(
                "el => getComputedStyle(el).gridTemplateColumns.split(' ').filter(Boolean).length")
            rows = -(-count // cols)
            empty = rows * cols - count
            assert cols <= 8, f"expected at most 8 landscape columns, got {cols}"
            assert empty <= 1, f"adaptive grid left {empty} dead slots for {count} keys in {cols} columns"
            focus_shot = Path(tempfile.gettempdir()) / "phonedeck-deck-focus.png"
            page.screenshot(path=str(focus_shot))
            page.click("#screen-deck button:has-text('Exit')")
            page.wait_for_selector("body:not(.deck-focus)", timeout=5000)
            assert page.locator("#nav").is_visible(), "exiting focus mode must restore the nav"
            page.set_viewport_size({"width": 390, "height": 844})

            # Apps: capabilities must unlock live, discovered apps must be one-click addable,
            # and commands must be creatable from the phone.
            page.click("#nav button[data-screen=apps]")
            page.wait_for_selector("#screen-apps:not([hidden])", timeout=5000)
            page.click("#screen-apps .seg-tabs button:has-text('Commands')")
            page.wait_for_selector("#screen-apps >> text=Custom commands", timeout=5000)

            call("POST", f"/api/local/devices/{device_id}/caps", {"cap": "manage", "enabled": False}, local)
            page.wait_for_selector("#screen-apps .card.info >> text=Managing apps & commands", timeout=10000)
            call("POST", f"/api/local/devices/{device_id}/caps", {"cap": "manage", "enabled": True}, local)
            page.wait_for_selector("#screen-apps button:has-text('Add command')", timeout=10000)

            page.click("#screen-apps button:has-text('Add command')")
            page.fill("#cmd-name", "Smoke Command")
            page.fill("#cmd-id", "smoke_command")
            page.fill("#cmd-argv", "echo phonedeck")
            page.click("#sheet .actions button.btn.primary")
            page.wait_for_selector("#screen-apps >> text=Smoke Command", timeout=10000)

            page.click("#screen-apps .seg-tabs button:has-text('Installed')")
            page.wait_for_selector("#disc-apps-list .app-list-item", timeout=10000)
            # If the host has any icon themes, at least one real icon must actually decode.
            real_icons = page.locator("#disc-apps-list img.ico-img")
            if real_icons.count():
                assert real_icons.first.get_attribute("src").startswith("/api/icons/")
                page.wait_for_function(
                    "() => [...document.querySelectorAll('#disc-apps-list img.ico-img')]"
                    ".some((img) => img.complete && img.naturalWidth > 0)", timeout=10000)
            page.click("#screen-apps button[aria-label='Rescan installed applications']")
            page.wait_for_timeout(500)
            first_add = page.locator("#disc-apps-list .app-list-item .app-list-actions .btn.primary").first
            if first_add.count():
                first_add.click()
                page.wait_for_selector("#disc-apps-list .mini-badge.ok", timeout=10000)

            out = Path(tempfile.gettempdir()) / "phonedeck-apps.png"
            page.screenshot(path=str(out), full_page=True)

            # Party mode: real band levels from the fake capture must light the overlay.
            page.click("#nav button[data-screen=dashboard]")
            page.wait_for_selector("#screen-dashboard:not([hidden])", timeout=5000)
            page.click(".party-card")
            page.wait_for_selector("#party[data-state=live]", timeout=15000)
            party_shot = Path(tempfile.gettempdir()) / "phonedeck-party.png"
            page.screenshot(path=str(party_shot))
            page.click("#party .party-close")
            page.wait_for_selector("#party", state="detached", timeout=5000)

            assert not errors, "browser errors: " + "; ".join(errors)
            browser.close()

        print("UI smoke OK — five screens, live telemetry + graphs, fan Auto/Max, audio output/mixer/scenes, multi-action buttons, page/back/toggle keys, starter decks + profile export, real icons, drag reorder, context triggers, adaptive landscape focus deck, live capabilities, app mixer + scenes, Party mode audio levels, Add app/command, Tools, no browser errors")
        print(f"screenshot: {dashboard_shot} (dashboard), {cooling_shot} (cooling), {audio_shot} (audio), "
              f"{graphs_shot} (graphs), {deck_shot} (deck), {macro_shot} (multi-action editor), {toggle_shot} "
              f"(toggle editor), {deck_tools_shot} (deck tools), {focus_shot} (landscape focus), "
              f"{tools_shot} (mixer), {out} (apps) and {party_shot} (party)")
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
        tmp.cleanup()


if __name__ == "__main__":
    main()
