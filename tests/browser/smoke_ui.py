"""Maintained browser smoke test for the current five-screen UI (V2.7).

Starts a temporary PhoneDeck server with a throwaway config, pairs a device through the local admin API,
grants manage+input, then drives Chromium through Dashboard, Deck, Apps, Tools and Settings.

Requirements:  pip install -r requirements-dev.txt && python -m playwright install chromium
Run:           python tests/browser/smoke_ui.py
"""
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
import zlib
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[2]
PORT = int(os.environ.get("PHONEDECK_TEST_PORT", "8799"))
BASE = f"http://127.0.0.1:{PORT}"


def make_png(width=96, height=64, colour=(40, 120, 200)):
    """A valid PNG for upload and album-art smoke checks."""
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff))

    raw = b"".join(b"\x00" + bytes(colour) * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))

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

    # Local cover art + a fake MPRIS player so the phone receives an opaque /api/art URL.
    cover = tmp_path / "cover.png"
    cover.write_bytes(make_png(48, 48, (200, 70, 140)))
    icon_src = tmp_path / "icon-source.png"
    icon_src.write_bytes(make_png(120, 80, (30, 160, 190)))
    (bin_dir / "playerctl").write_text(
        "#!/bin/sh\ncase \"$*\" in *metadata*) printf 'Playing\\tDaft Punk\\tAround the World\\t"
        + cover.as_uri() + "\\tspotify\\n';; esac\nexit 0\n")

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
    for name in ("pw-dump", "wpctl", "pw-cat", "phonedeck-fan", "playerctl"):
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
            browser = p.chromium.launch(executable_path=os.environ.get("PHONEDECK_CHROMIUM") or None)
            ctx = browser.new_context(viewport={"width": 390, "height": 844})
            ctx.add_init_script(f"localStorage.setItem('phonedeck.token', {token!r})")
            # Headless Chromium has no motor, so record what the page asks the Vibration API to do.
            ctx.add_init_script("""
                window.__vibes = [];
                try {
                    Object.defineProperty(navigator, "vibrate", {
                        configurable: true,
                        value: (pattern) => { window.__vibes.push(pattern); return true; },
                    });
                } catch (_) {}
            """)
            page = ctx.new_page()
            page.on("console", lambda m: errors.append(f"console:{m.type}:{m.text}") if m.type == "error" else None)
            page.on("pageerror", lambda e: errors.append(f"pageerror:{e}"))
            page.goto(BASE, wait_until="networkidle")
            page.wait_for_selector("#screen-dashboard:not([hidden])", timeout=10000)
            page.wait_for_selector("#screen-dashboard >> text=Studio-PC", timeout=10000)
            # Album art reaches the phone only through an opaque same-origin URL.
            page.wait_for_function(
                "() => { const art = document.querySelector('#screen-dashboard .media .art');"
                " return art && /\\/api\\/art\\/[0-9a-f]{24}/.test(art.style.backgroundImage || ''); }",
                timeout=10000)
            assert page.locator("#screen-dashboard .media .np-title").inner_text() == "Around the World"
            assert page.locator("#screen-dashboard .media .np-sub").inner_text() == "Daft Punk"
            art_path = page.evaluate(
                "() => document.querySelector('#screen-dashboard .media .art')"
                ".style.backgroundImage.match(/\\/api\\/art\\/[0-9a-f]{24}/)[0]")
            assert page.evaluate("(src) => fetch(src).then((r) => r.status)", art_path) == 200

            # The bass-onset detector pulses only on a real rise, then respects its cooldown.
            beats = page.evaluate("""async () => {
                const { createBeatDetector } = await import('/js/beat.js');
                const d = createBeatDetector();
                return [d.push(0.10, 0), d.push(0.20, 1000), d.push(0.15, 1050),
                        d.push(0.50, 1100), d.push(0.90, 1150), d.push(0.90, 1400)];
            }""")
            assert beats == [False, False, False, True, False, True], beats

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

            # The dashboard expands into a responsive bento grid on tablets and desktops.
            page.set_viewport_size({"width": 768, "height": 1024})
            page.wait_for_timeout(150)
            tablet_layout = page.evaluate("""() => {
                const dash = document.querySelector('#screen-dashboard');
                const hero = dash.querySelector('.hero').getBoundingClientRect();
                const party = dash.querySelector('.party-card').getBoundingClientRect();
                const screens = document.querySelector('#screens');
                const right = screens.getBoundingClientRect().right;
                const left = screens.getBoundingClientRect().left;
                const offenders = [...dash.querySelectorAll('*')].filter((el) => {
                    const r = el.getBoundingClientRect();
                    return r.width > 0 && (r.right > right + 1 || r.left < left - 1);
                }).slice(0, 8).map((el) => `${el.tagName}.${String(el.className).slice(0, 40)}:${Math.round(el.getBoundingClientRect().left)}-${Math.round(el.getBoundingClientRect().right)}`);
                return {
                    display: getComputedStyle(dash).display,
                    columns: getComputedStyle(dash).gridTemplateColumns.split(' ').length,
                    sameRow: Math.abs(hero.top - party.top) < 2 && party.left >= hero.right - 1,
                    overflow: screens.scrollWidth > screens.clientWidth + 1,
                    scrollWidth: screens.scrollWidth, clientWidth: screens.clientWidth,
                    dashRight: dash.getBoundingClientRect().right,
                    offenders,
                };
            }""")
            assert tablet_layout["display"] == "grid" and tablet_layout["columns"] == 12, tablet_layout
            assert tablet_layout["sameRow"], f"hero and party should share a row on tablet: {tablet_layout}"
            assert not tablet_layout["overflow"], f"tablet dashboard overflows horizontally: {tablet_layout}"
            page.screenshot(path=str(Path(tempfile.gettempdir()) / "phonedeck-dashboard-tablet.png"))

            page.set_viewport_size({"width": 1280, "height": 900})
            page.wait_for_timeout(150)
            desktop_layout = page.evaluate("""() => {
                const dash = document.querySelector('#screen-dashboard');
                const width = dash.getBoundingClientRect().width;
                const deck = dash.querySelector('.dash-quick-deck').getBoundingClientRect();
                const apps = dash.querySelector('.dash-quick-apps').getBoundingClientRect();
                const screens = document.querySelector('#screens');
                return {
                    width,
                    quickRow: Math.abs(deck.top - apps.top) < 2 && apps.left >= deck.right - 1,
                    overflow: screens.scrollWidth > screens.clientWidth + 1,
                };
            }""")
            assert 900 <= desktop_layout["width"] <= 1120, desktop_layout
            assert desktop_layout["quickRow"], f"quick deck and apps should share a desktop row: {desktop_layout}"
            assert not desktop_layout["overflow"], f"desktop dashboard overflows horizontally: {desktop_layout}"
            page.screenshot(path=str(Path(tempfile.gettempdir()) / "phonedeck-dashboard-desktop.png"))
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(150)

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
            assert page.evaluate("() => document.querySelector('#app').inert === true"), "sheet must inert the app"
            page.wait_for_timeout(1600)
            assert page.locator("#sheet .graph-card").count() >= 4, "expected live graph cards"
            assert page.locator("#sheet .graph-card").first.inner_text().startswith("CPU")
            assert page.locator("#sheet .graph-card canvas.spark").first.evaluate("(el) => el.width > 0")
            page.wait_for_selector("#toast.show", state="hidden", timeout=5000)
            graphs_shot = Path(tempfile.gettempdir()) / "phonedeck-graphs.png"
            page.screenshot(path=str(graphs_shot))
            page.click("#sheet button:has-text('Close')")
            page.wait_for_selector("#sheet", state="hidden", timeout=5000)
            assert page.evaluate("() => document.querySelector('#app').inert === false"), "closing the sheet must clear inert"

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

            # Live widgets: the shortcut starts on Clock; switching the widget type keeps
            # the label/icon in sync. They must draw data without ever sending a press.
            page.click("#screen-deck .deck-editbar button:has-text('Widget')")
            page.wait_for_selector("#sheet:not([hidden])", timeout=5000)
            assert page.locator("#ed-type").input_value() == "widget"
            assert page.locator("#ed-label").input_value() == "Clock"
            page.click("#sheet .actions button.btn.primary")
            page.wait_for_selector("#sheet[hidden]", state="attached", timeout=5000)

            page.click("#screen-deck .deck-editbar button:has-text('Widget')")
            page.wait_for_selector("#sheet:not([hidden])", timeout=5000)
            page.select_option("#sheet select[aria-label='Which one']", "cpu")
            assert page.locator("#ed-label").input_value() == "CPU"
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

            # Custom icon: choose a photo on the phone, crop/drag/zoom it, upload one small PNG,
            # and save only the opaque custom:<hash> reference into the button.
            page.click("#screen-deck .tile.add")
            page.wait_for_selector("#sheet:not([hidden])", timeout=5000)
            page.fill("#ed-label", "Uploaded")
            page.set_input_files("#sheet .icon-upload input[type=file]", str(icon_src))
            page.wait_for_selector("#sheet .icon-crop:not([hidden])", timeout=5000)
            crop_canvas = page.locator("#sheet .icon-crop canvas")
            crop_canvas.scroll_into_view_if_needed()
            box = crop_canvas.bounding_box()
            assert box and box["width"] > 0 and box["height"] > 0, box
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            page.mouse.down()
            page.mouse.move(box["x"] + box["width"] / 2 + 24, box["y"] + box["height"] / 2 + 12, steps=5)
            page.mouse.up()
            page.locator("#sheet .icon-crop-zoom input[type=range]").evaluate(
                "(el) => { el.value = '2'; el.dispatchEvent(new Event('input', { bubbles: true })); }")
            page.click("#sheet .icon-crop button:has-text('Use this crop')")
            page.wait_for_function("""() => {
                const input = document.querySelector('#ed-icon-ref');
                const crop = document.querySelector('#sheet .icon-crop');
                return input && /^custom:[0-9a-f]{24}$/.test(input.value) && crop && crop.hidden;
            }""", timeout=10000)
            up_ref = page.locator("#ed-icon-ref").input_value()
            assert re.match(r"^custom:[0-9a-f]{24}$", up_ref), up_ref
            up_url = page.locator("#sheet .icon-upload-preview img").get_attribute("src")
            assert re.match(r"^/api/icons/[0-9a-f]{24}$", up_url or ""), up_url
            icon_hash = up_ref.split(":", 1)[1]
            assert re.match(r"^[0-9a-f]{24}$", icon_hash), icon_hash
            page.wait_for_function(
                "() => { const img = document.querySelector('#sheet .icon-upload-preview img');"
                " return img && img.complete && img.naturalWidth > 0; }", timeout=5000)
            assert page.evaluate(
                "(src) => fetch(src).then((r) => r.headers.get('content-type'))", up_url) == "image/png"
            page.wait_for_timeout(200)
            icon_shot = Path(tempfile.gettempdir()) / "phonedeck-icon-upload.png"
            page.locator("#sheet").screenshot(path=str(icon_shot))
            page.click("#sheet .actions button.btn.primary")
            page.wait_for_selector("#sheet[hidden]", state="attached", timeout=5000)
            saved = json.loads((Path(tmp.name) / "phonedeck" / "config.json").read_text())
            saved_btn = next(b for b in saved["buttons"] if b.get("label") == "Uploaded")
            assert saved_btn.get("icon_ref") == up_ref, saved_btn
            assert (Path(tmp.name) / "phonedeck" / "icons" / f"{icon_hash}.png").is_file()

            page.click("#screen-deck button:has-text('Done')")
            page.wait_for_selector("#screen-deck button:has-text('Edit deck')", timeout=5000)
            page.click("#screen-deck .grid .tile:has-text('More page')")
            page.wait_for_function(
                "() => document.querySelector('#screen-deck h1')?.textContent === 'More'", timeout=5000)

            clock = page.locator("#screen-deck .grid .tile.is-widget[data-widget='clock']")
            cpu = page.locator("#screen-deck .grid .tile.is-widget[data-widget='cpu']")
            page.wait_for_selector("#screen-deck .grid .tile.is-widget .widget-value", timeout=5000)
            assert clock.count() == 1 and cpu.count() == 1, "widget keys did not render"
            first_tick = clock.locator(".widget-value").inner_text()
            assert re.search(r"\d{1,2}:\d{2}:\d{2}", first_tick), first_tick
            assert clock.get_attribute("role") == "group", "a widget must be display-only outside editing"
            page.wait_for_timeout(1200)
            second_tick = clock.locator(".widget-value").inner_text()
            assert second_tick != first_tick, f"clock widget did not tick: {first_tick} -> {second_tick}"
            page.wait_for_function(
                "() => /%/.test(document.querySelector(\"#screen-deck .tile.is-widget[data-widget='cpu'] .widget-value\")?.textContent || '')",
                timeout=10000)
            widgets_shot = Path(tempfile.gettempdir()) / "phonedeck-widgets.png"
            page.screenshot(path=str(widgets_shot))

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
            uploaded = page.locator("#screen-deck .grid .tile", has_text="Uploaded")
            assert uploaded.count() == 1, "uploaded-icon button did not render on the deck"
            up_img = uploaded.locator(".ico-chip img.ico-img")
            assert up_img.get_attribute("src") == up_url, up_img.get_attribute("src")
            page.wait_for_function(
                "() => { const tile = [...document.querySelectorAll('#screen-deck .grid .tile')]"
                ".find((el) => el.textContent.includes('Uploaded'));"
                " const img = tile && tile.querySelector('.ico-chip img.ico-img');"
                " return img && img.complete && img.naturalWidth > 0; }", timeout=5000)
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
            page.focus(".party-card")
            page.click(".party-card")
            page.wait_for_selector("#party[data-state=live]", timeout=15000)
            assert page.get_attribute("#party", "aria-modal") == "true", "party mode must be a modal dialog"
            assert page.evaluate("""() => document.querySelector('#app').inert === true
                && document.querySelector('#party').contains(document.activeElement)"""), \
                "party mode must inert the app and move focus into the overlay"
            # The Party overlay shows the same opaque cover as a dimmed, beat-pulsing backdrop.
            assert page.evaluate("""() => {
                const art = document.querySelector('#party .party-art');
                return art && art.classList.contains('has-art')
                    && /^\\/api\\/art\\/[0-9a-f]{24}$/.test(art.dataset.src)
                    && art.style.backgroundImage.includes('/api/art/');
            }"""), "party overlay did not mount the album-art backdrop"
            assert page.evaluate(
                "() => fetch(document.querySelector('#party .party-art').dataset.src).then((r) => r.status)") == 200
            assert page.evaluate("() => document.querySelector('#party .party-now').textContent") == \
                "Around the World — Daft Punk"
            # Beat haptics are remembered for the Party show and use the 'beat' pattern.
            assert page.locator("#party [data-party-beat]").get_attribute("aria-pressed") == "true"
            assert page.evaluate("() => localStorage.getItem('phonedeck.party.beat')") is None
            page.click("#party [data-party-beat]")
            assert page.evaluate("() => localStorage.getItem('phonedeck.party.beat')") == "0"
            assert page.locator("#party [data-party-beat]").get_attribute("aria-pressed") == "false"
            assert page.locator("#party [data-party-beat]").inner_text() == "Beat haptics off"
            page.wait_for_timeout(300)
            page.click("#party [data-party-beat]")
            assert page.evaluate("() => localStorage.getItem('phonedeck.party.beat')") == "1"
            assert page.locator("#party [data-party-beat]").get_attribute("aria-pressed") == "true"
            page.wait_for_timeout(300)
            assert page.locator("#party .party-modes button").all_text_contents() == ["Bars", "Glow"]
            page.click("#party .party-modes button:has-text('Glow')")
            assert page.locator("#party .party-modes button[aria-pressed='true']").inner_text() == "Glow"
            page.click("#party .party-modes button:has-text('Bars')")
            party_shot = Path(tempfile.gettempdir()) / "phonedeck-party.png"
            page.screenshot(path=str(party_shot))
            page.click("#party .party-close")
            page.wait_for_selector("#party", state="detached", timeout=5000)
            assert page.evaluate("() => document.querySelector('#app').inert === false"), \
                "closing party mode must clear inert"
            assert page.evaluate("() => document.activeElement === document.querySelector('.party-card')"), \
                "closing party mode must restore focus to the opener"

            # Aura mode: a phone-side live skin. It must transform the theme, start the sky,
            # persist the choice, and turn off again without sending anything to the laptop.
            page.click("#aura-toggle")
            page.wait_for_function("() => document.documentElement.dataset.theme === 'aura'", timeout=5000)
            assert page.locator("#aura-sky").is_visible(), "Aura sky did not start"
            assert page.evaluate("localStorage.getItem('phonedeck.aura')") == "1"
            page.wait_for_selector("#toast:not(.show)", timeout=6000)
            page.wait_for_timeout(400)
            aura_shot = Path(tempfile.gettempdir()) / "phonedeck-aura.png"
            page.screenshot(path=str(aura_shot))
            page.click("#nav button[data-screen=deck]")
            page.wait_for_selector("#screen-deck:not([hidden])", timeout=5000)
            page.wait_for_timeout(350)
            aura_deck_shot = Path(tempfile.gettempdir()) / "phonedeck-aura-deck.png"
            page.screenshot(path=str(aura_deck_shot))
            page.click("#nav button[data-screen=settings]")
            page.wait_for_selector("#screen-settings:not([hidden])", timeout=5000)
            page.wait_for_selector(".aura-switch[aria-checked='true']", timeout=5000)
            assert page.locator('.seg[aria-label="Theme"] button').all_text_contents() == ["Dark", "Light", "System", "Aura", "Techno"]
            assert page.locator('.seg[aria-label="Theme"] button[aria-pressed="true"]').inner_text() == "Aura"
            page.wait_for_timeout(350)
            page.evaluate("""() => {
                const heading = [...document.querySelectorAll("#screen-settings .sec h2")]
                    .find((el) => el.textContent.trim() === "Appearance");
                if (heading) heading.scrollIntoView({ block: "start" });
            }""")
            page.wait_for_timeout(250)
            aura_settings_shot = Path(tempfile.gettempdir()) / "phonedeck-aura-settings.png"
            page.screenshot(path=str(aura_settings_shot))
            # A plain theme leaves Aura, and the Aura choice turns it back on.
            page.click('.seg[aria-label="Theme"] button:has-text("Dark")')
            page.wait_for_function("() => document.documentElement.dataset.theme !== 'aura'", timeout=5000)
            assert page.locator("#aura-sky").is_hidden(), "Aura sky did not stop"
            page.click('.seg[aria-label="Theme"] button:has-text("Aura")')
            page.wait_for_function("() => document.documentElement.dataset.theme === 'aura'", timeout=5000)
            page.wait_for_selector(".aura-switch[aria-checked='true']", timeout=5000)
            page.click(".aura-switch")
            page.wait_for_function("() => document.documentElement.dataset.theme !== 'aura'", timeout=5000)

            # Techno is a full skin: wireframe canvas, ignition overlay and the whole control language.
            page.click('.seg[aria-label="Theme"] button:has-text("Techno")')
            page.wait_for_function("() => document.documentElement.dataset.theme === 'techno'", timeout=5000)
            assert page.locator("#techno-grid").is_visible()
            assert page.locator("#techno-boot").is_visible()
            page.wait_for_timeout(320)
            techno_boot_shot = Path(tempfile.gettempdir()) / "phonedeck-techno-boot.png"
            page.screenshot(path=str(techno_boot_shot))
            page.wait_for_timeout(1400)
            assert page.locator("#techno-boot").is_hidden(), "Techno ignition overlay did not finish"
            page.click("#nav button[data-screen=dashboard]")
            page.wait_for_selector("#screen-dashboard:not([hidden])", timeout=5000)
            page.wait_for_timeout(500)
            techno_shot = Path(tempfile.gettempdir()) / "phonedeck-techno.png"
            page.screenshot(path=str(techno_shot))
            # Mono telemetry is wider than the base font; the two-column grid must still fit its card.
            assert page.evaluate("""() => {
                const grid = document.querySelector("#screen-dashboard .stats-grid");
                const card = grid && grid.closest(".sys-monitor");
                if (!grid || !card) return false;
                const cr = card.getBoundingClientRect();
                return grid.scrollWidth <= grid.clientWidth + 1
                    && [...grid.querySelectorAll(".stat-item:not([hidden])")]
                        .every((el) => el.getBoundingClientRect().right <= cr.right + 0.5);
            }"""), "Techno telemetry overflows its card"
            page.click("#nav button[data-screen=deck]")
            page.wait_for_selector("#screen-deck:not([hidden])", timeout=5000)
            page.wait_for_timeout(500)
            techno_deck_shot = Path(tempfile.gettempdir()) / "phonedeck-techno-deck.png"
            page.screenshot(path=str(techno_deck_shot))
            # The header actions share the title line, and the selected page chip keeps the accent fill.
            assert page.evaluate("""() => {
                const head = document.querySelector("#screen-deck .deck-head");
                const chip = document.querySelector('#screen-deck .page-rail button[aria-pressed="true"]');
                if (!head || !chip) return false;
                const rgb = (getComputedStyle(chip).backgroundColor.match(/\\d+/g) || []).map(Number);
                return head.getBoundingClientRect().height < 70
                    && rgb.length >= 3 && rgb[0] + rgb[1] + rgb[2] > 300;
            }"""), "Techno deck header or page chip is misaligned"
            page.click("#nav button[data-screen=settings]")
            page.wait_for_selector("#screen-settings:not([hidden])", timeout=5000)
            assert page.evaluate("localStorage.getItem('phonedeck.theme')") == "techno"
            page.evaluate("""() => {
                const heading = [...document.querySelectorAll("#screen-settings .sec h2")]
                    .find((el) => el.textContent.trim() === "Appearance");
                if (heading) heading.scrollIntoView({ block: "start" });
            }""")
            page.wait_for_timeout(250)
            techno_settings_shot = Path(tempfile.gettempdir()) / "phonedeck-techno-settings.png"
            page.screenshot(path=str(techno_settings_shot))
            # The five-way theme control is a full-width row inside the card's padding, with no internal overflow.
            assert page.evaluate("""() => {
                const seg = document.querySelector("#screen-settings .theme-row .seg");
                const card = seg && seg.closest(".card");
                const sw = document.querySelector("#screen-settings .aura-switch");
                if (!seg || !card || !sw) return false;
                const sr = seg.getBoundingClientRect(), cr = card.getBoundingClientRect();
                return sr.left >= cr.left + 8 && sr.right <= cr.right - 8
                    && seg.scrollWidth <= seg.clientWidth + 1
                    && getComputedStyle(sw).borderRadius === "0px";
            }"""), "Techno appearance card is misaligned"

            # Haptics are optional and persisted. The native app gets a real preferred pattern;
            # the browser smoke only checks the switch wiring because headless Chromium has no motor.
            assert page.locator('.seg[aria-label="Haptics"] button').all_text_contents() == ["On", "Off"]
            page.click('.seg[aria-label="Haptics"] button:has-text("Off")')
            page.wait_for_function("() => localStorage.getItem('phonedeck.haptics') === '0'", timeout=5000)
            page.click('.seg[aria-label="Haptics"] button:has-text("On")')
            page.wait_for_function("() => localStorage.getItem('phonedeck.haptics') === '1'", timeout=5000)
            assert page.locator(".haptics-note").is_visible()
            assert page.locator('.seg[aria-label="Haptic strength"] button[aria-pressed="true"]').inner_text().lower() == "normal"
            page.click(".haptics-card button:has-text('Preview')")
            page.wait_for_timeout(150)
            assert "preview" in page.locator("#toast").inner_text().lower()
            assert 45 in page.evaluate("window.__vibes")

            # Strength scales the short tap without touching the success/error patterns.
            page.click('.seg[aria-label="Haptic strength"] button:has-text("Strong")')
            page.wait_for_function("() => localStorage.getItem('phonedeck.haptics.strength') === 'strong'", timeout=5000)
            page.wait_for_timeout(150)
            page.evaluate("window.__vibes = []")
            page.click(".haptics-card button:has-text('Preview')")
            page.wait_for_timeout(150)
            assert 70 in page.evaluate("window.__vibes"), page.evaluate("window.__vibes")
            page.click('.seg[aria-label="Haptic strength"] button:has-text("Normal")')
            page.wait_for_function("() => localStorage.getItem('phonedeck.haptics.strength') === 'normal'", timeout=5000)

            # The delegated tap must reach ordinary buttons, and sliders tick during drag + settle on release.
            page.wait_for_timeout(150)
            page.evaluate("window.__vibes = []")
            page.click('#nav button[data-screen="deck"]')
            page.wait_for_timeout(150)
            assert 45 in page.evaluate("window.__vibes"), page.evaluate("window.__vibes")
            page.wait_for_timeout(150)
            page.evaluate("""() => {
                window.__vibes = [];
                const slider = document.querySelector('#screen-deck input[type=range]');
                if (!slider) throw new Error('deck volume slider missing');
                slider.value = String(Number(slider.value) + 1);
                slider.dispatchEvent(new Event('input', { bubbles: true }));
            }""")
            page.wait_for_timeout(150)
            assert 20 in page.evaluate("window.__vibes"), page.evaluate("window.__vibes")
            page.evaluate("window.__vibes = []")
            page.evaluate("""() => {
                const slider = document.querySelector('#screen-deck input[type=range]');
                slider.dispatchEvent(new Event('change', { bubbles: true }));
            }""")
            page.wait_for_timeout(150)
            assert 45 in page.evaluate("window.__vibes"), page.evaluate("window.__vibes")

            assert not errors, "browser errors: " + "; ".join(errors)
            browser.close()

        print("UI smoke OK — five screens, live telemetry + graphs, fan Auto/Max, audio output/mixer/scenes, multi-action buttons, page/back/toggle keys, live clock/CPU widgets, starter decks + profile export, real icons, drag reorder, context triggers, adaptive landscape focus deck, live capabilities, app mixer + scenes, Party mode audio levels, Aura + Techno modes, Add app/command, Tools, no browser errors")
        print(f"screenshot: {dashboard_shot} (dashboard), {cooling_shot} (cooling), {audio_shot} (audio), "
              f"{graphs_shot} (graphs), {deck_shot} (deck), {macro_shot} (multi-action editor), {toggle_shot} "
              f"(toggle editor), {icon_shot} (icon upload), {widgets_shot} (live widgets), {deck_tools_shot} (deck tools), "
              f"{focus_shot} (landscape focus), {aura_shot} (aura), {aura_deck_shot} (aura deck), "
              f"{aura_settings_shot} (aura settings), {techno_boot_shot} (techno boot), {techno_shot} (techno), "
              f"{techno_deck_shot} (techno deck), {techno_settings_shot} (techno settings), "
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
