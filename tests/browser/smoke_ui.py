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


VIEWPORTS = [
    (280, 653), (320, 568), (360, 640), (390, 844), (430, 932),
    (640, 360), (844, 390), (932, 430), (844, 560), (1280, 560),
    (768, 1024), (1024, 768), (1280, 900), (1440, 900),
]


def goto_screen(page, name):
    page.evaluate("(name) => { if (location.hash.slice(1) !== name) location.hash = name; }", name)
    page.wait_for_selector(f"#screen-{name}:not([hidden])", timeout=5000)
    page.wait_for_timeout(80)


def audit_viewport(page):
    """Measure horizontal fit, reachable controls and chrome geometry for the active screen."""
    return page.evaluate("""() => {
        const vw = window.innerWidth;
        const doc = document.documentElement;
        const screens = document.querySelector('#screens');
        const nav = document.querySelector('#nav');
        const rectOf = (el) => {
            const r = el.getBoundingClientRect();
            return { left: r.left, right: r.right, top: r.top, bottom: r.bottom,
                     width: r.width, height: r.height };
        };
        const isVisible = (el) => {
            if (!el || el.closest('[hidden]')) return false;
            const r = el.getBoundingClientRect();
            const s = getComputedStyle(el);
            return r.width > 0 && r.height > 0 && s.display !== 'none' && s.visibility !== 'hidden';
        };
        const STRIP_SELECTOR = '.chips, .template-chips, .audio-scenes, .deck-editbar';
        const stripFor = (el) => {
            const strip = el.closest(STRIP_SELECTOR);
            if (!strip || !screens.contains(strip) || !isVisible(strip)) return null;
            const ox = getComputedStyle(strip).overflowX;
            if (ox !== 'auto' && ox !== 'scroll') return null;
            return strip;
        };
        const controls = [...document.querySelectorAll(
            'button, a[href], input, select, textarea, [role="button"], [tabindex]:not([tabindex="-1"])')];
        const offenders = [];
        for (const el of controls) {
            if (!isVisible(el)) continue;
            const r = el.getBoundingClientRect();
            if (r.right <= vw + 1 && r.left >= -1) continue;
            const strip = stripFor(el);
            if (strip) {
                const sr = strip.getBoundingClientRect();
                const pr = strip.parentElement ? strip.parentElement.getBoundingClientRect() : sr;
                if (sr.left >= -1 && sr.right <= vw + 1 && pr.left >= -1 && pr.right <= vw + 1) continue;
            }
            offenders.push(`${el.tagName}.${String(el.className).slice(0, 36)}:${Math.round(r.left)}-${Math.round(r.right)}`);
        }
        const scrollerOffenders = [];
        const navButtons = [...document.querySelectorAll('#nav button')];
        const navVisible = navButtons.length === 5 && navButtons.every(isVisible);
        const activeScreen = document.querySelector('.screen:not([hidden])');
        const screensRight = screens.getBoundingClientRect().right;
        const screensLeft = screens.getBoundingClientRect().left;
        const screensStyle = getComputedStyle(screens);
        const contentRight = screensRight - (parseFloat(screensStyle.paddingRight) || 0);
        const contentLeft = screensLeft + (parseFloat(screensStyle.paddingLeft) || 0);
        const overflowers = [];
        for (const el of (activeScreen ? activeScreen.querySelectorAll('*') : [])) {
            if (!isVisible(el)) continue;
            const r = el.getBoundingClientRect();
            if (r.right <= contentRight + 1 && r.left >= contentLeft - 1) continue;
            if (stripFor(el)) continue;
            overflowers.push(`${el.tagName}.${String(el.className).slice(0, 40)}:${Math.round(r.left)}-${Math.round(r.right)}/${Math.round(r.width)}`);
        }
        const strips = activeScreen
            ? [...new Set(activeScreen.querySelectorAll(STRIP_SELECTOR))].filter((s) => isVisible(s) && screens.contains(s))
            : [];
        for (const strip of strips) {
            const style = getComputedStyle(strip);
            const sr = strip.getBoundingClientRect();
            const pr = strip.parentElement ? strip.parentElement.getBoundingClientRect() : sr;
            const tag = `${String(strip.className).slice(0, 40)}:${Math.round(sr.left)}-${Math.round(sr.right)}`;
            if (style.overflowX !== 'auto' && style.overflowX !== 'scroll') scrollerOffenders.push(`not-scrollable-x:${tag}`);
            if (style.flexWrap === 'wrap') scrollerOffenders.push(`wraps:${tag}`);
            if (sr.left < -1 || sr.right > vw + 1) scrollerOffenders.push(`strip-outside:${tag}`);
            if (pr.left < -1 || pr.right > vw + 1) scrollerOffenders.push(`parent-outside:${tag}`);
            if (strip.scrollWidth > strip.clientWidth + 1) {
                const saved = strip.scrollLeft;
                strip.scrollLeft = saved + 10;
                if (strip.scrollLeft === saved) scrollerOffenders.push(`cannot-scroll:${tag}`);
                strip.scrollLeft = saved;
            }
        }
        const h1 = activeScreen && activeScreen.querySelector('h1');
        let h1Visible = false;
        if (h1 && isVisible(h1)) {
            const r = h1.getBoundingClientRect();
            h1Visible = r.left >= -1 && r.right <= vw + 1;
        }
        return {
            docOverflow: doc.scrollWidth > vw + 1,
            docScrollWidth: doc.scrollWidth,
            screenOverflow: screens.scrollWidth > screens.clientWidth + 1,
            screenScrollWidth: screens.scrollWidth,
            screenClientWidth: screens.clientWidth,
            navVisible, h1Visible,
            offenders: offenders.slice(0, 12),
            overflowers: overflowers.slice(0, 12),
            scrollerOffenders,
            navRect: rectOf(nav),
            topbarRect: rectOf(document.querySelector('.topbar')),
            screensRect: rectOf(screens),
        };
    }""")


def settle_deck(page):
    """Wait for the resize-triggered fit rAF and the layout it produces."""
    page.evaluate("() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))")


DECK_METRICS_JS = """() => {
    const box = (el) => {
        if (!el) return null;
        const b = el.getBoundingClientRect();
        return { l: b.left, t: b.top, r: b.right, b: b.bottom, w: b.width, h: b.height };
    };
    const visible = (el) => !!(el && el.getClientRects().length && el.getBoundingClientRect().width > 0
        && getComputedStyle(el).display !== 'none');
    const deck = document.querySelector('#screen-deck');
    const grid = deck.querySelector('.grid');
    const head = deck.querySelector('.deck-head');
    const actions = deck.querySelector('.deck-actions');
    const exit = deck.querySelector('.deck-focus-btn');
    const rail = deck.querySelector('.page-rail');
    const strip = deck.querySelector('.deck-strip');
    const tiles = [...grid.querySelectorAll('.tile')];
    const rs = tiles.map((t) => t.getBoundingClientRect());
    let tileOverlaps = 0;
    for (let i = 0; i < rs.length; i++) for (let j = i + 1; j < rs.length; j++) {
        if (Math.min(rs[i].right, rs[j].right) - Math.max(rs[i].left, rs[j].left) > 0.5
            && Math.min(rs[i].bottom, rs[j].bottom) - Math.max(rs[i].top, rs[j].top) > 0.5) tileOverlaps++;
    }
    const ctrls = visible(head) ? [...head.querySelectorAll('button'), head] : [];
    let controlOverlaps = 0;
    for (const c of ctrls) {
        if (!visible(c)) continue;
        const cr = c.getBoundingClientRect();
        for (const tr of rs) {
            if (Math.min(cr.right, tr.right) - Math.max(cr.left, tr.left) > 0.5
                && Math.min(cr.bottom, tr.bottom) - Math.max(cr.top, tr.top) > 0.5) controlOverlaps++;
        }
    }
    const gapsX = [], gapsY = [];
    for (let i = 0; i < rs.length; i++) {
        let right = null, below = null;
        for (let j = 0; j < rs.length; j++) {
            if (i === j) continue;
            if (Math.abs(rs[i].top - rs[j].top) <= 0.5 && rs[j].left >= rs[i].right - 0.5
                && (!right || rs[j].left < right.left)) right = rs[j];
            if (Math.abs(rs[i].left - rs[j].left) <= 0.5 && rs[j].top >= rs[i].bottom - 0.5
                && (!below || rs[j].top < below.top)) below = rs[j];
        }
        if (right) gapsX.push(right.left - rs[i].right);
        if (below) gapsY.push(below.top - rs[i].bottom);
    }
    const clipped = [];
    for (let i = 0; i < tiles.length; i++) {
        for (const el of tiles[i].querySelectorAll('.lbl, .widget-name, .widget-value, .widget-sub')) {
            const er = el.getBoundingClientRect();
            if (er.width <= 0 || er.height <= 0) continue;
            if (er.top < rs[i].top - 0.5 || er.bottom > rs[i].bottom + 0.5
                || er.left < rs[i].left - 0.5 || er.right > rs[i].right + 0.5) {
                clipped.push((el.textContent || '').trim().slice(0, 24));
            }
        }
    }
    const uniq = (values) => [...new Set(values.map((v) => Math.round(v * 10) / 10))];
    const railVisible = visible(rail), stripVisible = visible(strip);
    return {
        vw: innerWidth, vh: innerHeight,
        docW: document.documentElement.scrollWidth, docH: document.documentElement.scrollHeight,
        focus: document.body.classList.contains('deck-focus'),
        fit: grid.dataset.fit || '', cols: Number(grid.dataset.cols || 0),
        head: visible(head) ? box(head) : null,
        actions: visible(actions) ? box(actions) : null,
        exit: visible(exit) ? box(exit) : null,
        rail: railVisible ? box(rail) : null,
        stripVisible, railVisible,
        grid: box(grid), count: tiles.length,
        tileW: uniq(rs.map((r) => r.width)), tileH: uniq(rs.map((r) => r.height)),
        tileOverlaps, controlOverlaps,
        gapXMin: gapsX.length ? Math.min(...gapsX) : null, gapXMax: gapsX.length ? Math.max(...gapsX) : null,
        gapYMin: gapsY.length ? Math.min(...gapsY) : null, gapYMax: gapsY.length ? Math.max(...gapsY) : null,
        clipped,
        gridSW: grid.scrollWidth, gridCW: grid.clientWidth,
        gridSH: grid.scrollHeight, gridCH: grid.clientHeight,
        minTileL: rs.length ? Math.min(...rs.map((r) => r.left)) : 0,
        maxTileR: rs.length ? Math.max(...rs.map((r) => r.right)) : 0,
        minTileT: rs.length ? Math.min(...rs.map((r) => r.top)) : 0,
        maxTileB: rs.length ? Math.max(...rs.map((r) => r.bottom)) : 0,
    };
}"""


def deck_metrics(page):
    return page.evaluate(DECK_METRICS_JS)


def check_deck_layout(m, label):
    """Geometry regressions shared by normal and Focus decks at every size."""
    assert m["fit"] in ("fill", "scroll"), (label, m)
    assert m["docW"] == m["vw"] and m["docH"] == m["vh"], f"{label}: document scrolls: {m}"
    assert m["gridSW"] == m["gridCW"], f"{label}: grid scrolls sideways: {m}"
    if m["fit"] == "fill":
        assert m["gridSH"] <= m["gridCH"] + 1, f"{label}: fitted grid still scrolls vertically: {m}"
    assert m["tileOverlaps"] == 0, f"{label}: tiles overlap: {m}"
    assert m["controlOverlaps"] == 0, f"{label}: header controls cover the grid: {m}"
    assert m["clipped"] == [], f"{label}: tile content is clipped: {m['clipped']}"
    assert m["head"] and m["grid"], (label, m)
    head, grid = m["head"], m["grid"]
    assert abs(head["l"] - grid["l"]) <= 1 and abs(head["r"] - grid["r"]) <= 1, (
        f"{label}: header and grid edges are not aligned: {m}")
    assert head["b"] <= grid["t"] + 0.5, f"{label}: header overlaps the grid: {m}"
    assert 0 <= grid["l"] < grid["r"] <= m["vw"] + 0.5, f"{label}: grid clips sideways: {m}"
    assert grid["t"] >= -0.5 and grid["b"] <= m["vh"] + 0.5, f"{label}: grid clips vertically: {m}"
    assert m["minTileL"] >= -0.5 and m["maxTileR"] <= m["vw"] + 0.5, f"{label}: tiles clip sideways: {m}"
    if m["fit"] == "fill":
        assert m["tileW"] and max(m["tileW"]) - min(m["tileW"]) <= 0.5, f"{label}: tile widths vary: {m}"
        assert m["tileH"] and max(m["tileH"]) - min(m["tileH"]) <= 0.5, f"{label}: tile heights vary: {m}"
        tile_w = sum(m["tileW"]) / len(m["tileW"])
        tile_h = sum(m["tileH"]) / len(m["tileH"])
        ratio = tile_h / tile_w
        assert 0.65 <= ratio <= 1.25, f"{label}: unbalanced tile ratio {ratio:.2f}: {m}"
    for axis in ("gapX", "gapY"):
        lo, hi = m[axis + "Min"], m[axis + "Max"]
        if lo is not None:
            assert abs(hi - lo) <= 0.5, f"{label}: uneven {axis} gaps {lo}..{hi}: {m}"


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
           "PHONEDECK_DISCOVERY_PORT": "0",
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

            page.click("#screen-deck .deck-editbar button:has-text('Widget')")
            page.wait_for_selector("#sheet:not([hidden])", timeout=5000)
            page.select_option("#sheet select[aria-label='Which one']", "now_playing")
            assert page.locator("#ed-label").input_value() == "Now playing"
            page.click("#sheet .actions button.btn.primary")
            page.wait_for_selector("#sheet[hidden]", state="attached", timeout=5000)

            # Expanded live widgets: the editor shows only the fields relevant to the chosen
            # widget, saves typed options, and widgets render real time/custom/missing telemetry.
            page.click("#screen-deck .deck-editbar button:has-text('Widget')")
            page.wait_for_selector("#sheet:not([hidden])", timeout=5000)
            for gauge in ("cpu_gauge", "ram_monitor", "gpu_monitor", "temperature_monitor", "disk_monitor"):
                page.select_option("#sheet select[aria-label='Which one']", gauge)
                assert page.locator("#ed-widget-style").count() == 1, f"{gauge} must expose style controls"
                assert page.locator("#ed-widget-style option").all_text_contents() == ["Ring", "Linear", "Minimal"]
            assert page.locator("#sheet .widget-picker").is_visible()
            grouped = page.locator("#sheet select[aria-label='Which one'] optgroup").evaluate_all(
                "els => els.map((e) => e.label)")
            assert grouped == ["System", "Time", "Media", "Network", "Custom"], grouped
            page.click("#sheet .widget-picker button[data-category='network']")
            network_options = page.locator("#sheet select[aria-label='Which one'] option").all_text_contents()
            assert network_options == ["Network monitor", "Network speed", "Wi-Fi status",
                                       "Connection quality", "Network traffic"], network_options
            assert page.locator("#ed-label").input_value() == "Network monitor"
            page.click("#sheet .widget-picker button[data-category='all']")
            page.select_option("#sheet select[aria-label='Which one']", "world_clock")
            assert page.locator("#ed-label").input_value() == "World clock"
            assert page.locator("#ed-widget-style").count() == 1
            assert page.locator("#ed-widget-timezone").count() == 1
            assert page.locator("#ed-widget-compact").count() == 1
            assert page.locator("#ed-widget-duration").count() == 0, "irrelevant options must stay hidden"
            page.select_option("#ed-widget-style", "large")
            page.fill("#ed-widget-timezone", "Asia/Tokyo")
            page.click("#sheet .actions button.btn.primary")
            page.wait_for_selector("#sheet[hidden]", state="attached", timeout=5000)
            world = page.locator("#screen-deck .grid .tile.is-widget[data-widget='world_clock']")
            assert world.count() == 1 and world.get_attribute("data-style") == "large"
            assert re.match(r"\d{2}:\d{2}:\d{2}", world.locator(".widget-value").inner_text())
            assert world.locator(".widget-sub").inner_text() == "Asia/Tokyo"
            assert world.locator(".widget-value").get_attribute("title") is None
            for clock_widget in ("clock", "world_clock"):
                fits = page.evaluate("""(name) => {
                    const value = document.querySelector(`#screen-deck .tile.is-widget[data-widget='${name}'] .widget-value`);
                    return value ? { scroll: value.scrollWidth, client: value.clientWidth,
                                     text: value.textContent } : null;
                }""", clock_widget)
                assert fits and fits["scroll"] <= fits["client"] + 1, f"{clock_widget} value overflows: {fits}"

            page.click("#screen-deck .deck-editbar button:has-text('Widget')")
            page.wait_for_selector("#sheet:not([hidden])", timeout=5000)
            page.select_option("#sheet select[aria-label='Which one']", "progress_bar")
            page.select_option("#ed-widget-style", "ring")
            page.fill("#ed-widget-progress", "37")
            page.fill("#ed-widget-accent", "#ff8800")
            page.click("#sheet .actions button.btn.primary")
            page.wait_for_selector("#sheet[hidden]", state="attached", timeout=5000)
            progress_w = page.locator("#screen-deck .grid .tile.is-widget[data-widget='progress_bar']")
            assert progress_w.count() == 1 and progress_w.get_attribute("data-style") == "ring"
            assert progress_w.locator(".widget-ring .widget-value").inner_text() == "37%"
            assert progress_w.locator(".widget-value").evaluate("el => getComputedStyle(el.closest('.tile')).getPropertyValue('--wa').trim()") == "#ff8800"

            page.click("#screen-deck .deck-editbar button:has-text('Widget')")
            page.wait_for_selector("#sheet:not([hidden])", timeout=5000)
            page.select_option("#sheet select[aria-label='Which one']", "ram_monitor")
            page.select_option("#ed-widget-style", "linear")
            page.click("#sheet .actions button.btn.primary")
            page.wait_for_selector("#sheet[hidden]", state="attached", timeout=5000)
            ram_w = page.locator("#screen-deck .grid .tile.is-widget[data-widget='ram_monitor']")
            assert ram_w.count() == 1 and ram_w.get_attribute("data-style") == "linear"
            assert ram_w.locator(".widget-ring").count() == 0, "linear RAM gauge must not draw a ring"
            assert ram_w.locator(".tile-meter.widget-meter").count() == 1, "linear RAM gauge needs its meter"

            page.click("#screen-deck .deck-editbar button:has-text('Widget')")
            page.wait_for_selector("#sheet:not([hidden])", timeout=5000)
            page.select_option("#sheet select[aria-label='Which one']", "countdown_timer")
            assert page.locator("#ed-widget-duration").count() == 1
            page.fill("#ed-widget-duration", "2")
            page.click("#sheet .actions button.btn.primary")
            page.wait_for_selector("#sheet[hidden]", state="attached", timeout=5000)
            timer_w = page.locator("#screen-deck .grid .tile.is-widget[data-widget='countdown_timer']")
            assert timer_w.count() == 1 and timer_w.locator(".widget-value").inner_text() == "00:02"

            page.click("#screen-deck .deck-editbar button:has-text('Widget')")
            page.wait_for_selector("#sheet:not([hidden])", timeout=5000)
            page.select_option("#sheet select[aria-label='Which one']", "wifi_status")
            page.click("#sheet .actions button.btn.primary")
            page.wait_for_selector("#sheet[hidden]", state="attached", timeout=5000)
            wifi_w = page.locator("#screen-deck .grid .tile.is-widget[data-widget='wifi_status']")
            assert wifi_w.count() == 1
            stats = call("GET", "/api/system/stats", None, {"Authorization": f"Bearer {token}"})["stats"]
            wifi = stats.get("wifi")
            if wifi and wifi.get("connected"):
                assert "is-unavailable" not in (wifi_w.get_attribute("class") or ""), wifi
                assert re.fullmatch(r"(\d+%|Connected)", wifi_w.locator(".widget-value").inner_text()), wifi
                assert wifi["interface"] in wifi_w.locator(".widget-sub").inner_text(), wifi
            elif wifi:
                assert "is-unavailable" in (wifi_w.get_attribute("class") or "")
                assert wifi_w.locator(".widget-value").inner_text() == "Disconnected"
                assert wifi["interface"] in wifi_w.locator(".widget-sub").inner_text()
            else:
                assert "is-unavailable" in (wifi_w.get_attribute("class") or "")
                assert wifi_w.locator(".widget-value").inner_text() == "Unavailable"
                assert "does not report Wi-Fi" in wifi_w.locator(".widget-sub").inner_text()

            page.click("#screen-deck .deck-editbar button:has-text('Widget')")
            page.wait_for_selector("#sheet:not([hidden])", timeout=5000)
            page.select_option("#sheet select[aria-label='Which one']", "audio_spectrum")
            page.select_option("#ed-widget-style", "mirror")
            page.click("#sheet .actions button.btn.primary")
            page.wait_for_selector("#sheet[hidden]", state="attached", timeout=5000)
            spectrum_w = page.locator("#screen-deck .grid .tile.is-widget[data-widget='audio_spectrum']")
            assert spectrum_w.count() == 1 and spectrum_w.locator(".widget-spectrum.mirror i").count() == 8
            page.wait_for_function(
                "() => [...document.querySelectorAll(\"#screen-deck .tile.is-widget[data-widget='audio_spectrum'] .widget-spectrum i\")]"
                ".some((el) => Number(el.style.getPropertyValue('--band')) > 0.01)", timeout=15000)

            # Remaining widget catalog: add every type not covered above through the real
            # editor, with representative typed options for system/custom widgets.
            def add_widget(widget_key, configure=None):
                page.click("#screen-deck .deck-editbar button:has-text('Widget')")
                page.wait_for_selector("#sheet:not([hidden])", timeout=5000)
                page.select_option("#sheet select[aria-label='Which one']", widget_key)
                if configure:
                    configure()
                page.click("#sheet .actions button.btn.primary")
                page.wait_for_selector("#sheet[hidden]", state="attached", timeout=5000)
                loc = page.locator(f"#screen-deck .grid .tile.is-widget[data-widget='{widget_key}']")
                assert loc.count() == 1, f"{widget_key} did not save"
                return loc

            add_widget("date")
            add_widget("digital_clock")
            add_widget("analog_clock")
            add_widget("date_calendar")
            add_widget("stopwatch")
            add_widget("pomodoro_timer", lambda: page.fill("#ed-widget-duration", "1"))
            add_widget("cpu_gauge")
            add_widget("cpu_activity")
            add_widget("gpu_monitor")
            add_widget("temperature_monitor", lambda: page.select_option("#ed-widget-style", "minimal"))
            add_widget("network_monitor")
            add_widget("disk_monitor")
            add_widget("system_overview")
            add_widget("volume")
            add_widget("album_art")
            add_widget("volume_gauge")
            add_widget("media_status")
            add_widget("audio_output")
            add_widget("network_speed")
            add_widget("connection_quality")
            add_widget("network_traffic")
            add_widget("text_display", lambda: page.fill("#ed-widget-text", "Hello deck"))

            def configure_image():
                page.fill("#ed-widget-text", "Cover art")
                page.fill("#ed-widget-image", art_path)

            def configure_counter():
                page.fill("#ed-widget-counter", "7")
                page.fill("#ed-widget-target", "10")

            def configure_status():
                page.select_option("#ed-widget-state", "warn")
                page.fill("#ed-widget-text", "Check doors")

            def configure_shortcut():
                page.fill("#ed-widget-text", "Open panel")
                page.fill("#ed-widget-detail", "Long press")

            add_widget("image_display", configure_image)
            add_widget("counter", configure_counter)
            add_widget("status_indicator", configure_status)
            add_widget("shortcut_info", configure_shortcut)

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
            assert cpu.locator(".tile-meter.widget-meter").count() == 1, "CPU widget must expose its load meter"
            assert page.evaluate(
                "() => /^\\d+%$/.test(document.querySelector(\"#screen-deck .tile.is-widget[data-widget='cpu']\")"
                ".style.getPropertyValue('--level'))"), "CPU widget meter must track the reported load"
            assert clock.locator(".tile-meter").count() == 0, "clock widget should stay clean without a meter"
            assert not clock.locator(".widget-name").is_visible(), "clock widget should not repeat a redundant label"
            assert cpu.locator(".widget-live").count() == 1, "CPU widget must expose its live indicator"
            now = page.locator("#screen-deck .grid .tile.is-widget[data-widget='now_playing']")
            assert now.count() == 1, "now playing widget did not render"
            assert not now.locator(".widget-name").is_visible(), "now playing widget should not repeat a label"
            page.wait_for_function(
                "() => { const art = document.querySelector(\"#screen-deck .tile.is-widget[data-widget='now_playing'] .widget-art\");"
                " return art && art.classList.contains('has-art')"
                " && /\\/api\\/art\\/[0-9a-f]{24}/.test(art.style.backgroundImage || ''); }", timeout=10000)
            assert now.locator(".widget-value").inner_text() == "Around the World"
            assert now.locator(".widget-sub").inner_text() == "Daft Punk · Spotify", now.locator(".widget-sub").inner_text()
            assert now.get_attribute("title") is None and now.locator(".widget-value").get_attribute("title") == "Around the World"
            assert page.locator("#screen-deck .grid .tile[data-kind='back']").count() == 1, "back key should be classified"
            widgets_shot = Path(tempfile.gettempdir()) / "phonedeck-widgets.png"
            page.screenshot(path=str(widgets_shot))

            # Timer widgets start paused and toggle from real taps, not network actions.
            timer_tile = page.locator("#screen-deck .grid .tile.is-widget[data-widget='countdown_timer']")
            assert timer_tile.get_attribute("role") == "button"
            assert timer_tile.locator(".widget-value").inner_text() == "00:02"
            assert timer_tile.locator(".timer-action[aria-label='Reset countdown timer']").is_disabled()
            page.evaluate("window.__vibes = []")
            timer_tile.locator(".widget-value").click()
            assert 45 in page.evaluate("window.__vibes"), "timer tap must give real haptic feedback"
            page.wait_for_selector("#screen-deck .tile.is-widget[data-widget='countdown_timer'].is-running", timeout=3000)
            page.wait_for_function(
                "() => document.querySelector(\"#screen-deck .tile.is-widget[data-widget='countdown_timer'] .widget-value\")"
                "?.textContent !== '00:02'", timeout=4000)
            paused_value = timer_tile.locator(".widget-value").inner_text()
            assert paused_value != "00:02", f"countdown timer did not tick: {paused_value}"
            timer_tile.locator(".widget-value").click()
            page.wait_for_function(
                "() => !document.querySelector(\"#screen-deck .tile.is-widget[data-widget='countdown_timer']\")"
                ".classList.contains('is-running')", timeout=3000)
            timer_tile.locator(".timer-action[aria-label='Reset countdown timer']").click()
            assert timer_tile.locator(".widget-value").inner_text() == "00:02"
            assert timer_tile.locator(".widget-sub").inner_text() == "Paused · tap to start"
            assert timer_tile.locator(".timer-action[aria-label='Reset countdown timer']").is_disabled()

            # Stopwatch: start, lap, pause and reset with real tap feedback and no outer toggle leak.
            stop_tile = page.locator("#screen-deck .grid .tile.is-widget[data-widget='stopwatch']")
            stop_lap = stop_tile.locator(".timer-action[aria-label='Record stopwatch lap']")
            stop_reset = stop_tile.locator(".timer-action[aria-label='Reset stopwatch']")
            assert stop_tile.locator(".widget-value").inner_text() == "00:00"
            assert stop_lap.is_disabled() and stop_reset.is_disabled()
            page.wait_for_timeout(150)     # let the previous tap's haptic debounce clear
            page.evaluate("window.__vibes = []")
            stop_tile.locator(".widget-value").click()
            assert 45 in page.evaluate("window.__vibes"), "stopwatch tap must buzz"
            page.wait_for_selector("#screen-deck .tile.is-widget[data-widget='stopwatch'].is-running", timeout=3000)
            page.wait_for_timeout(1150)
            stop_lap.click()
            assert 45 in page.evaluate("window.__vibes"), "lap button must buzz"
            assert re.match(r"Lap 1 · \d{2}:\d{2}", stop_tile.locator(".widget-sub").inner_text())
            stop_tile.locator(".widget-value").click()
            page.wait_for_function(
                "() => !document.querySelector(\"#screen-deck .tile.is-widget[data-widget='stopwatch']\")"
                ".classList.contains('is-running')", timeout=3000)
            stop_reset.click()
            assert stop_tile.locator(".widget-value").inner_text() == "00:00"
            assert stop_tile.locator(".widget-sub").inner_text() == "Tap to start"
            assert stop_lap.is_disabled() and stop_reset.is_disabled()

            # Pomodoro: real Focus -> Break phase handoff, Skip and Reset without stray clicks.
            pomo_tile = page.locator("#screen-deck .grid .tile.is-widget[data-widget='pomodoro_timer']")
            pomo_skip = pomo_tile.locator(".timer-action[aria-label='Switch to break']")
            pomo_reset = pomo_tile.locator(".timer-action[aria-label='Reset Pomodoro timer']")
            assert pomo_skip.count() == 1
            assert pomo_tile.get_attribute("data-phase") == "focus"
            assert pomo_tile.locator(".widget-value").inner_text() == "00:01"
            assert pomo_reset.is_disabled()
            page.wait_for_timeout(150)     # clear the stopwatch reset tap debounce
            page.evaluate("window.__vibes = []")
            pomo_tile.locator(".widget-value").click()
            assert 45 in page.evaluate("window.__vibes"), "pomodoro tap must buzz"
            page.wait_for_selector("#screen-deck .tile.is-widget[data-widget='pomodoro_timer'].is-break", timeout=5000)
            assert pomo_tile.get_attribute("data-phase") == "break"
            assert pomo_tile.locator(".widget-value").inner_text() == "00:01"
            assert "Focus done · Break ready" in pomo_tile.locator(".widget-sub").inner_text()
            pomo_tile.locator(".timer-action[aria-label='Switch to focus']").click()
            assert pomo_tile.get_attribute("data-phase") == "focus"
            assert "is-break" not in (pomo_tile.get_attribute("class") or "")
            assert pomo_tile.locator(".widget-sub").inner_text() == "Focus · tap to start"
            assert pomo_tile.locator(".widget-value").inner_text() == "00:01"
            assert pomo_reset.is_disabled()
            pomo_tile.locator(".widget-value").click()
            page.wait_for_selector("#screen-deck .tile.is-widget[data-widget='pomodoro_timer'].is-running", timeout=3000)
            pomo_reset.click()
            assert not pomo_tile.evaluate("el => el.classList.contains('is-running')")
            assert pomo_tile.locator(".widget-value").inner_text() == "00:01"
            assert pomo_tile.locator(".widget-sub").inner_text() == "Focus · tap to start"
            assert pomo_reset.is_disabled()

            # Every remaining catalog widget renders either real data or an explicit unavailable state.
            def widget_tile(widget_key):
                loc = page.locator(f"#screen-deck .grid .tile.is-widget[data-widget='{widget_key}']")
                assert loc.count() == 1, f"missing widget {widget_key}"
                return loc

            date_w = widget_tile("date")
            assert re.search(r"\d", date_w.locator(".widget-value").inner_text())
            digital_w = widget_tile("digital_clock")
            assert digital_w.get_attribute("data-style") == "large"
            assert re.fullmatch(r"\d{2}:\d{2}:\d{2}", digital_w.locator(".widget-value").inner_text())
            analog_w = widget_tile("analog_clock")
            assert analog_w.locator("svg.widget-clockface .wc-hour").count() == 1
            assert re.search(r"\d{1,2}:\d{2}", analog_w.locator(".widget-value").inner_text())
            cal_w = widget_tile("date_calendar")
            assert re.fullmatch(r"\d{1,2}", cal_w.locator(".widget-value").inner_text())

            cpu_gauge = widget_tile("cpu_gauge")
            page.wait_for_function(
                "() => /%/.test(document.querySelector(\"#screen-deck .tile.is-widget[data-widget='cpu_gauge'] .widget-value\")?.textContent || '')",
                timeout=10000)
            assert cpu_gauge.locator(".widget-ring .widget-value").count() == 1
            cpu_act = widget_tile("cpu_activity")
            page.wait_for_function(
                "() => { const c = document.querySelector(\"#screen-deck .tile.is-widget[data-widget='cpu_activity'] canvas.widget-spark\");"
                " return c && c.width > 0; }", timeout=5000)
            assert re.search(r"%", cpu_act.locator(".widget-value").inner_text())
            gpu_w = widget_tile("gpu_monitor")
            gpu_text = gpu_w.locator(".widget-value").inner_text()
            if "is-unavailable" in (gpu_w.get_attribute("class") or ""):
                assert gpu_text == "—", gpu_text
            else:
                assert re.fullmatch(r"\d+%", gpu_text), gpu_text
            temp_w = widget_tile("temperature_monitor")
            assert temp_w.get_attribute("data-style") == "minimal"
            assert temp_w.locator(".widget-ring").count() == 0
            assert temp_w.locator(".tile-meter.widget-meter").evaluate("el => getComputedStyle(el).display") == "none"
            assert temp_w.locator(".widget-sub").evaluate("el => getComputedStyle(el).display") == "none"
            temp_text = temp_w.locator(".widget-value").inner_text()
            assert temp_text == "—" or re.fullmatch(r"-?\d+°C", temp_text), temp_text
            disk_w = widget_tile("disk_monitor")
            page.wait_for_function(
                "() => /%/.test(document.querySelector(\"#screen-deck .tile.is-widget[data-widget='disk_monitor'] .widget-value\")?.textContent || '')",
                timeout=10000)
            assert disk_w.locator(".widget-ring").count() == 1
            overview = widget_tile("system_overview")
            page.wait_for_function(
                "() => /%/.test(document.querySelector(\"#screen-deck .tile.is-widget[data-widget='system_overview'] .widget-value\")?.textContent || '')",
                timeout=10000)
            assert "RAM" in overview.locator(".widget-sub").inner_text()

            nm = widget_tile("network_monitor")
            page.wait_for_function(
                "() => { const c = document.querySelector(\"#screen-deck .tile.is-widget[data-widget='network_monitor'] canvas.widget-spark\");"
                " return c && c.width > 0; }", timeout=5000)
            assert "↓" in nm.locator(".widget-value").inner_text()
            ns = widget_tile("network_speed")
            assert ns.locator(".widget-sub").inner_text() == "Network speed"
            assert "↓" in ns.locator(".widget-value").inner_text()
            nt = widget_tile("network_traffic")
            assert nt.locator(".widget-sub").inner_text() == "Session traffic"
            nt_text = nt.locator(".widget-value").inner_text()
            assert "↓" in nt_text and "GB" in nt_text, nt_text
            cq = widget_tile("connection_quality")
            page.wait_for_function(
                "() => /^(Good|Lagging|Stale)$/.test(document.querySelector(\"#screen-deck .tile.is-widget[data-widget='connection_quality'] .widget-value\")?.textContent || '')",
                timeout=10000)
            assert "Synced" in cq.locator(".widget-sub").inner_text()
            conn_stats = call("GET", "/api/system/stats", None, {"Authorization": f"Bearer {token}"})["stats"]
            cwifi = conn_stats.get("wifi")
            if cwifi and cwifi.get("connected") and cwifi.get("quality") is not None:
                page.wait_for_function(
                    "() => /Wi-Fi \\d+%/.test(document.querySelector(\"#screen-deck .tile.is-widget[data-widget='connection_quality'] .widget-sub\")?.textContent || '')",
                    timeout=10000)

            vol = widget_tile("volume")
            assert vol.locator(".tile-meter.widget-meter").count() == 1
            assert re.fullmatch(r"\d+%|Muted|—", vol.locator(".widget-value").inner_text())
            assert vol.locator(".widget-sub").inner_text() == "Master volume"
            vg = widget_tile("volume_gauge")
            assert vg.locator(".widget-ring").count() == 1
            assert re.fullmatch(r"\d+%|Muted|—", vg.locator(".widget-value").inner_text())
            art_w = widget_tile("album_art")
            assert art_w.locator(".widget-value").inner_text() == "Around the World"
            assert art_w.locator(".widget-sub").inner_text() == "Daft Punk · Spotify"
            page.wait_for_function(
                "() => { const art = document.querySelector(\"#screen-deck .tile.is-widget[data-widget='album_art'] .widget-art.album-art-lg\");"
                " return art && art.classList.contains('has-art')"
                " && /\\/api\\/art\\/[0-9a-f]{24}/.test(art.style.backgroundImage || ''); }", timeout=10000)
            ms = widget_tile("media_status")
            assert ms.locator(".widget-value").inner_text() == "Around the World"
            assert ms.locator(".widget-sub").inner_text() == "Playing · Spotify"
            ao = widget_tile("audio_output")
            page.wait_for_function(
                "() => document.querySelector(\"#screen-deck .tile.is-widget[data-widget='audio_output'] .widget-value\")?.textContent === 'Built-in Audio Analog Stereo'",
                timeout=10000)
            assert ao.locator(".widget-sub").inner_text() == "Audio output"

            td = widget_tile("text_display")
            assert td.locator(".widget-value").inner_text() == "Hello deck"
            assert td.locator(".widget-sub").inner_text() == "Custom text"
            img_w = widget_tile("image_display")
            assert img_w.locator(".widget-value").inner_text() == "Cover art"
            assert img_w.locator(".widget-image").count() == 1
            assert img_w.locator(".widget-image").get_attribute("src") == art_path
            img_w.scroll_into_view_if_needed()
            page.wait_for_function(
                "() => { const im = document.querySelector(\"#screen-deck .tile.is-widget[data-widget='image_display'] .widget-image\");"
                " return im && im.complete && im.naturalWidth > 0; }", timeout=5000)
            counter = widget_tile("counter")
            assert counter.locator(".widget-value").inner_text() == "7"
            assert counter.locator(".widget-sub").inner_text() == "of 10"
            assert counter.evaluate("el => el.style.getPropertyValue('--level')") == "70%"
            status_w = widget_tile("status_indicator")
            assert status_w.locator(".widget-value").inner_text() == "Check doors"
            assert status_w.locator(".widget-sub").inner_text() == "Warning"
            assert status_w.get_attribute("data-state") == "warn"
            assert status_w.locator(".widget-status-dot").get_attribute("data-state") == "warn"
            shortcut = widget_tile("shortcut_info")
            assert shortcut.locator(".widget-value").inner_text() == "Open panel"
            assert shortcut.locator(".widget-sub").inner_text() == "Long press"

            # Typed options round-trip through the laptop's config alongside plain widget actions.
            saved_cfg = json.loads((Path(tmp.name) / "phonedeck" / "config.json").read_text())
            by_label = {b.get("label"): b for b in saved_cfg["buttons"]}
            assert by_label["World clock"]["action"] == {
                "type": "widget", "value": "world_clock",
                "options": {"style": "large", "timezone": "Asia/Tokyo"}}, by_label["World clock"]
            assert by_label["Progress bar"]["action"]["options"] == {
                "style": "ring", "progress": 37, "accent": "#ff8800"}, by_label["Progress bar"]
            assert by_label["RAM monitor"]["action"]["options"] == {"style": "linear"}, by_label["RAM monitor"]
            assert by_label["Countdown timer"]["action"]["options"] == {"duration": 2}, by_label["Countdown timer"]
            assert by_label["Audio spectrum"]["action"]["options"] == {"style": "mirror"}, by_label["Audio spectrum"]
            assert by_label["Wi-Fi status"]["action"] == {"type": "widget", "value": "wifi_status"}, by_label["Wi-Fi status"]
            assert by_label["Connection quality"]["action"] == {
                "type": "widget", "value": "connection_quality"}, by_label["Connection quality"]
            assert by_label["Temperature monitor"]["action"]["options"] == {"style": "minimal"}
            assert by_label["Pomodoro timer"]["action"]["options"] == {"duration": 1}
            assert by_label["Text display"]["action"]["options"] == {"text": "Hello deck"}
            assert by_label["Image display"]["action"]["options"] == {"text": "Cover art", "image": art_path}
            assert by_label["Counter"]["action"]["options"] == {"counter": 7, "target": 10}
            assert by_label["Status indicator"]["action"]["options"] == {"state": "warn", "text": "Check doors"}
            assert by_label["Shortcut information"]["action"]["options"] == {
                "text": "Open panel", "detail": "Long press"}

            # Remove the temporary widgets again so the layout checks keep the same deck.
            page.click("#screen-deck button:has-text('Edit deck')")
            page.wait_for_selector("#screen-deck .grid.editing", timeout=5000)
            for widget_key in (
                "world_clock", "progress_bar", "ram_monitor", "countdown_timer", "wifi_status", "audio_spectrum",
                "date", "digital_clock", "analog_clock", "date_calendar", "stopwatch", "pomodoro_timer",
                "cpu_gauge", "cpu_activity", "gpu_monitor", "temperature_monitor", "network_monitor",
                "disk_monitor", "system_overview", "volume", "album_art", "volume_gauge", "media_status",
                "audio_output", "network_speed", "connection_quality", "network_traffic",
                "text_display", "image_display", "counter", "status_indicator", "shortcut_info",
            ):
                tile = page.locator(f"#screen-deck .grid .tile.is-widget[data-widget='{widget_key}']")
                assert tile.count() == 1, widget_key
                tile.click()
                page.wait_for_selector("#sheet:not([hidden])", timeout=5000)
                page.click("#sheet .actions button.btn.danger:has-text('Delete')")
                page.wait_for_selector("#dialog:not([hidden])", timeout=5000)
                page.click("#dialog button:has-text('Delete')")
                page.wait_for_selector("#sheet[hidden]", state="attached", timeout=5000)
                assert page.locator(
                    f"#screen-deck .grid .tile.is-widget[data-widget='{widget_key}']").count() == 0, widget_key
            page.click("#screen-deck button:has-text('Done')")
            page.wait_for_selector("#screen-deck button:has-text('Edit deck')", timeout=5000)

            page.click("#screen-deck .grid .tile:has-text('Back')")
            page.wait_for_function(
                "() => document.querySelector('#screen-deck h1')?.textContent === 'Main'", timeout=5000)
            kinds = page.evaluate(
                "() => [...new Set([...document.querySelectorAll('#screen-deck .grid .tile[data-kind]')]"
                ".map((t) => t.dataset.kind))]")
            for kind in ("media", "volume", "app", "lock", "macro", "toggle", "page"):
                assert kind in kinds, f"missing {kind} tile category: {kinds}"
            switch = page.locator("#screen-deck .grid .tile[data-kind='toggle']").first
            assert "is-switch" in (switch.get_attribute("class") or ""), "toggle key must be marked as a switch"
            assert switch.evaluate("el => getComputedStyle(el, '::before').content") in ('"ON"', '"OFF"'), \
                "toggle key must show a recognizable ON/OFF badge"
            assert page.locator("#screen-deck .grid .tile[data-kind='volume'] .tile-meter").count() >= 3, \
                "volume controls need bottom level indicators"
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
            switch_on = page.locator("#screen-deck .grid .tile[data-kind='toggle'].is-active")
            assert switch_on.count() == 1, "active toggle must light its switch state"
            assert switch_on.evaluate("el => getComputedStyle(el, '::before').content") == '"ON"', \
                "active toggle must show an ON badge"
            page.locator("#screen-deck .grid .tile", has_text="Vol down").click()
            page.wait_for_function(
                "() => [...document.querySelectorAll('#screen-deck .grid .tile')]"
                ".some(el => el.textContent.includes('Vol up') && el.querySelector('.ico-chip')?.textContent === '🔊'"
                " && el.getAttribute('aria-pressed') === 'false')", timeout=5000)
            switch_off = page.locator("#screen-deck .grid .tile[data-kind='toggle']")
            assert switch_off.evaluate("el => getComputedStyle(el, '::before').content") == '"OFF"', \
                "inactive toggle must return to an OFF badge"

            # Dynamic Deck Mode: a remembered visual/interaction mode independent of the colour theme.
            classic_style = page.evaluate("""() => {
                const tile = document.querySelector("#screen-deck .grid .tile:not(.add)");
                const cs = getComputedStyle(tile);
                return { shadow: cs.boxShadow, transitionDuration: cs.transitionDuration };
            }""")
            page.click("#nav button[data-screen=settings]")
            page.wait_for_selector("#screen-settings:not([hidden])", timeout=5000)
            assert page.locator('.seg[aria-label="Deck style"] button').all_text_contents() == ["Classic", "Dynamic"]
            assert page.locator('.seg[aria-label="Deck style"] button[aria-pressed="true"]').inner_text() == "Classic"
            assert page.evaluate("() => document.documentElement.dataset.deckMode") == "classic"
            assert page.evaluate("() => localStorage.getItem('phonedeck.deck.mode')") is None
            page.click('.seg[aria-label="Deck style"] button:has-text("Dynamic")')
            page.wait_for_function("() => document.documentElement.dataset.deckMode === 'dynamic'", timeout=5000)
            assert page.evaluate("() => localStorage.getItem('phonedeck.deck.mode')") == "dynamic"
            assert page.locator('.seg[aria-label="Deck style"] button[aria-pressed="true"]').inner_text() == "Dynamic"
            assert "Tactile hardware keys" in page.locator(".deck-mode-note").inner_text()
            # The selected theme keeps its colour tokens while Dynamic Deck mode provides key feel.
            page.click('.seg[aria-label="Theme"] button:has-text("Light")')
            page.wait_for_function("() => document.documentElement.dataset.theme === 'light'", timeout=5000)
            assert page.evaluate("() => document.documentElement.dataset.deckMode") == "dynamic"
            dynamic_light_bg = page.evaluate(
                "() => getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()")
            page.evaluate("""() => {
                const heading = [...document.querySelectorAll("#screen-settings .sec h2")]
                    .find((el) => el.textContent.trim() === "Appearance");
                if (heading) heading.scrollIntoView({ block: "start" });
            }""")
            page.wait_for_timeout(200)
            dynamic_settings_shot = Path(tempfile.gettempdir()) / "phonedeck-settings-dynamic.png"
            page.screenshot(path=str(dynamic_settings_shot))
            page.click('.seg[aria-label="Theme"] button:has-text("Dark")')
            page.wait_for_function("() => document.documentElement.dataset.theme === 'dark'", timeout=5000)
            page.click("#nav button[data-screen=deck]")
            page.wait_for_selector("#screen-deck:not([hidden])", timeout=5000)
            page.set_viewport_size({"width": 390, "height": 844})
            settle_deck(page)
            dynamic_style = page.evaluate("""() => {
                const tile = document.querySelector("#screen-deck .grid .tile:not(.add)");
                const cs = getComputedStyle(tile);
                const deck = getComputedStyle(document.querySelector("#screen-deck"));
                return {
                    shadow: cs.boxShadow, transitionDuration: cs.transitionDuration,
                    deckBg: deck.backgroundImage, mode: document.documentElement.dataset.deckMode,
                    theme: document.documentElement.dataset.theme,
                    bg: getComputedStyle(document.documentElement).getPropertyValue('--bg').trim(),
                };
            }""")
            assert dynamic_style["mode"] == "dynamic" and dynamic_style["theme"] == "dark"
            assert dynamic_style["shadow"] != classic_style["shadow"], "Dynamic mode must add tactile key elevation"
            assert dynamic_style["transitionDuration"] != classic_style["transitionDuration"], dynamic_style
            assert "radial-gradient" in dynamic_style["deckBg"], dynamic_style["deckBg"]
            assert dynamic_light_bg and dynamic_style["bg"] and dynamic_light_bg != dynamic_style["bg"], \
                "Theme colours must stay as selected while Dynamic Deck mode is active"

            # Real-state category feedback: playing media, switches, macros and page transitions.
            media_active = page.locator("#screen-deck .grid .tile[data-kind='media'].is-active").first
            assert media_active.count() == 1, "playing media key should be active"
            assert media_active.evaluate("el => getComputedStyle(el, '::before').animationName") == "dyn-media-eq"
            macro_tile = page.locator("#screen-deck .grid .tile[data-kind='macro']").first
            assert macro_tile.locator(".tile-progress").evaluate("el => getComputedStyle(el).display") == "block"
            page.locator("#screen-deck .grid .tile", has_text="Vol up").click()
            page.wait_for_function(
                "() => document.querySelector('#screen-deck .grid .tile.is-switch')?.classList.contains('is-active')",
                timeout=5000)
            switch_active = page.locator("#screen-deck .grid .tile.is-switch.is-active")
            assert switch_active.evaluate("el => getComputedStyle(el, '::before').content") == '"ON"'
            assert "transform" in switch_active.evaluate(
                "el => getComputedStyle(el, '::before').transitionProperty")
            page.locator("#screen-deck .grid .tile", has_text="Vol down").click()
            page.wait_for_function(
                "() => !document.querySelector('#screen-deck .grid .tile.is-switch')?.classList.contains('is-active')",
                timeout=5000)
            macro_tile.click()
            page.wait_for_selector("#screen-deck .grid .tile[data-kind='macro'].ok", timeout=5000)
            assert page.locator("#screen-deck .grid .tile[data-kind='macro'].ok").evaluate(
                "el => getComputedStyle(el).animationName") == "dyn-key-ok"
            page.wait_for_timeout(1100)
            transition_next = page.evaluate("""() => {
                const tile = [...document.querySelectorAll("#screen-deck .grid .tile")]
                    .find((el) => el.textContent.includes("More page"));
                tile.click();
                const grid = document.querySelector("#screen-deck .grid");
                return { title: document.querySelector("#screen-deck h1")?.textContent,
                         cls: grid.className, anim: getComputedStyle(grid).animationName };
            }""")
            assert transition_next["title"] == "More" and "page-enter-next" in transition_next["cls"], transition_next
            assert transition_next["anim"] == "dyn-page-next", transition_next
            transition_back = page.evaluate("""() => {
                const tile = [...document.querySelectorAll("#screen-deck .grid .tile")]
                    .find((el) => el.dataset.kind === "back");
                tile.click();
                const grid = document.querySelector("#screen-deck .grid");
                return { title: document.querySelector("#screen-deck h1")?.textContent,
                         cls: grid.className, anim: getComputedStyle(grid).animationName };
            }""")
            assert transition_back["title"] == "Main" and "page-enter-back" in transition_back["cls"], transition_back
            assert transition_back["anim"] == "dyn-page-back", transition_back
            page.wait_for_timeout(260)
            settle_deck(page)
            check_deck_layout(deck_metrics(page), "dynamic portrait deck 390x844")
            dynamic_deck_shot = Path(tempfile.gettempdir()) / "phonedeck-deck-dynamic.png"
            page.screenshot(path=str(dynamic_deck_shot))
            page.set_viewport_size({"width": 844, "height": 390})
            settle_deck(page)
            check_deck_layout(deck_metrics(page), "dynamic landscape deck 844x390")
            page.set_viewport_size({"width": 390, "height": 844})
            settle_deck(page)

            # Preference persists across a reload without touching the deck configuration.
            page.evaluate("() => { location.hash = 'deck'; }")
            page.reload(wait_until="networkidle")
            page.wait_for_selector("#screen-deck:not([hidden])", timeout=10000)
            settle_deck(page)
            assert page.evaluate("() => document.documentElement.dataset.deckMode") == "dynamic"
            assert page.evaluate("() => localStorage.getItem('phonedeck.deck.mode')") == "dynamic"
            assert page.locator("#screen-deck .grid .tile[data-kind='macro']").count() == 1, \
                "deck configuration must survive switching modes"
            assert page.locator("#screen-deck .page-rail button").count() == 2, "deck pages must survive the reload"
            assert page.locator("#screen-deck .page-rail button", has_text="Main").count() == 1
            assert page.locator("#screen-deck .page-rail button", has_text="More").count() == 1
            assert page.evaluate(
                "() => getComputedStyle(document.querySelector('#screen-deck .grid .tile:not(.add)')).boxShadow"
            ) == dynamic_style["shadow"]
            page.click("#nav button[data-screen=settings]")
            page.wait_for_selector("#screen-settings:not([hidden])", timeout=5000)
            assert page.locator('.seg[aria-label="Deck style"] button[aria-pressed="true"]').inner_text() == "Dynamic"
            page.click("#nav button[data-screen=deck]")
            page.wait_for_selector("#screen-deck:not([hidden])", timeout=5000)
            settle_deck(page)

            # Reduced motion turns off Dynamic Deck animations/transitions but keeps mode + navigation.
            page.emulate_media(reduced_motion="reduce")
            page.wait_for_timeout(120)
            reduced = page.evaluate("""() => {
                const tile = document.querySelector("#screen-deck .grid .tile:not(.add)");
                const cs = getComputedStyle(tile);
                const more = [...document.querySelectorAll("#screen-deck .grid .tile")]
                    .find((el) => el.textContent.includes("More page"));
                more.click();
                const grid = document.querySelector("#screen-deck .grid");
                return { transitionDuration: cs.transitionDuration, anim: getComputedStyle(grid).animationName,
                         cls: grid.className };
            }""")
            durations = [part.strip() for part in reduced["transitionDuration"].split(",") if part.strip()]
            assert all(part in ("0s", "0ms") for part in durations), reduced
            assert reduced["anim"] == "none" and "page-enter-next" in reduced["cls"], reduced
            page.wait_for_function("() => document.querySelector('#screen-deck h1')?.textContent === 'More'", timeout=5000)
            page.evaluate("""() => {
                const back = [...document.querySelectorAll("#screen-deck .grid .tile")]
                    .find((el) => el.dataset.kind === "back");
                if (back) back.click();
            }""")
            page.wait_for_function("() => document.querySelector('#screen-deck h1')?.textContent === 'Main'", timeout=5000)
            page.emulate_media(reduced_motion="no-preference")
            page.wait_for_timeout(100)

            # Switch back to Classic: the remembered choice updates without losing the deck.
            page.click("#nav button[data-screen=settings]")
            page.wait_for_selector("#screen-settings:not([hidden])", timeout=5000)
            page.click('.seg[aria-label="Deck style"] button:has-text("Classic")')
            page.wait_for_function("() => document.documentElement.dataset.deckMode === 'classic'", timeout=5000)
            assert page.evaluate("() => localStorage.getItem('phonedeck.deck.mode')") == "classic"
            assert page.locator('.seg[aria-label="Deck style"] button[aria-pressed="true"]').inner_text() == "Classic"
            assert "Flat, calm keys" in page.locator(".deck-mode-note").inner_text()
            page.click("#nav button[data-screen=deck]")
            page.wait_for_selector("#screen-deck:not([hidden])", timeout=5000)
            settle_deck(page)
            classic_again = page.evaluate(
                "() => getComputedStyle(document.querySelector('#screen-deck .grid .tile:not(.add)')).boxShadow")
            assert classic_again != dynamic_style["shadow"], "Classic mode must remove tactile key elevation"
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
            portrait = deck_metrics(page)
            check_deck_layout(portrait, "portrait deck 390x844")
            assert portrait["fit"] == "fill" and portrait["cols"] == 4, (
                f"expected a balanced 4-column portrait deck, got {portrait}")

            # Portrait focus: the rotate hint sits in the header gutter and never covers keys.
            page.click("#screen-deck .deck-actions button:has-text('Focus')")
            page.wait_for_selector("body.deck-focus", timeout=5000)
            page.wait_for_function(
                "() => { const g = document.querySelector('#screen-deck .grid');"
                " const e = document.querySelector('#screen-deck .deck-focus-btn');"
                " return g?.dataset.fit && e?.getBoundingClientRect().height >= 44; }", timeout=5000)
            page.wait_for_selector("#toast.show", timeout=5000)
            page.wait_for_timeout(240)                 # let the hint finish sliding into the header gutter
            settle_deck(page)
            portrait_focus = deck_metrics(page)
            check_deck_layout(portrait_focus, "portrait focus 390x844")
            assert portrait_focus["focus"], portrait_focus
            assert page.evaluate("""() => {
                const toast = document.querySelector('#toast');
                const grid = document.querySelector('#screen-deck .grid');
                const exit = document.querySelector('#screen-deck .deck-focus-btn');
                if (!toast || !grid || !exit) return false;
                const t = toast.getBoundingClientRect();
                const g = grid.getBoundingClientRect();
                const e = exit.getBoundingClientRect();
                return t.width > 0 && t.height > 0 && t.top >= 0 && t.left >= 0
                    && t.bottom <= g.top + 0.5
                    && (t.right <= e.left - 2 || t.bottom <= e.top + 0.5);
            }"""), "portrait focus hint must stay above the matrix and clear of Exit"
            page.click("#screen-deck .deck-focus-btn")
            page.wait_for_selector("body:not(.deck-focus)", timeout=5000)
            settle_deck(page)
            assert page.locator("#nav").is_visible(), "portrait exit must restore navigation"
            assert not deck_metrics(page)["focus"], "portrait exit must leave focus mode"

            # Landscape focus: the compact Exit header stays in flow above a balanced matrix.
            page.evaluate("""() => {
                window.__fullscreenCalls = [];
                window.PhoneDeckNative = { setFullscreen(on) { window.__fullscreenCalls.push(Boolean(on)); } };
            }""")
            page.set_viewport_size({"width": 844, "height": 390})
            settle_deck(page)
            page.click("#screen-deck button:has-text('Focus')")
            page.wait_for_selector("body.deck-focus", timeout=5000)
            page.wait_for_function(
                "() => { const g = document.querySelector('#screen-deck .grid');"
                " const e = document.querySelector('#screen-deck .deck-focus-btn');"
                " return g?.dataset.fit && e?.getBoundingClientRect().height >= 44; }", timeout=5000)
            settle_deck(page)
            assert page.evaluate("window.__fullscreenCalls") == [True], "focus must ask the Android shell to hide its chrome"
            assert page.locator(".topbar").is_hidden(), "focus mode must hide the top bar"
            assert page.locator("#nav").is_hidden(), "focus mode must hide the nav"
            assert page.locator("#screen-deck .deck-strip").is_hidden(), "focus mode must hide the touch strip"
            count = page.locator("#screen-deck .grid .tile[data-button-id]").count()
            cols = page.locator("#screen-deck .grid").evaluate(
                "el => getComputedStyle(el).gridTemplateColumns.split(' ').filter(Boolean).length")
            rows = -(-count // cols)
            empty = rows * cols - count
            assert cols <= 8, f"expected at most 8 landscape columns, got {cols}"
            assert empty <= 2, f"adaptive grid left {empty} dead slots for {count} keys in {cols} columns"
            focus = deck_metrics(page)
            assert focus["focus"], focus
            check_deck_layout(focus, "focus 844x390")
            assert focus["fit"] == "fill", f"844x390 focus should fit without scrolling: {focus}"
            assert focus["exit"] and focus["exit"]["h"] >= 44, focus
            assert 0 <= focus["exit"]["l"] < focus["exit"]["r"] <= focus["vw"], focus
            assert 0 <= focus["exit"]["t"] < focus["exit"]["b"] <= focus["vh"], focus
            assert abs(focus["exit"]["r"] - focus["grid"]["r"]) <= 1, f"Exit must align with the matrix edge: {focus}"
            assert focus["exit"]["t"] >= focus["head"]["t"] - 0.5 and focus["exit"]["b"] <= focus["head"]["b"] + 0.5, focus
            assert focus["railVisible"], "multi-page focus deck must keep page navigation"
            assert 0 <= focus["rail"]["l"] < focus["rail"]["r"] <= focus["vw"], focus
            assert 0 < focus["rail"]["t"] < focus["rail"]["b"] <= focus["vh"], focus
            assert focus["grid"]["b"] <= focus["rail"]["t"] + 0.5, f"grid overlaps the page rail: {focus}"
            assert page.locator("#screen-deck .deck-title").is_hidden(), "focus mode must hide the deck title"
            assert page.locator("#screen-deck .deck-focus-btn").is_visible()
            assert page.locator("#screen-deck .deck-actions button:has-text('Edit deck')").is_hidden()
            focus_shot = Path(tempfile.gettempdir()) / "phonedeck-deck-focus.png"
            page.screenshot(path=str(focus_shot))
            page.click("#screen-deck button:has-text('Exit')")
            page.wait_for_selector("body:not(.deck-focus)", timeout=5000)
            settle_deck(page)
            assert page.evaluate("window.__fullscreenCalls") == [True, False], "exit must restore Android chrome"
            page.evaluate("delete window.PhoneDeckNative")
            assert page.locator("#nav").is_visible(), "exiting focus mode must restore the nav"
            page.wait_for_timeout(250)

            # Normal landscape (not just focus mode) must fit: compact chrome, no tile
            # overlap, no document overflow, and a scrolled grid only when genuinely short.
            for width, height in ((844, 390), (800, 300), (720, 260), (568, 240), (480, 230)):
                page.set_viewport_size({"width": width, "height": height})
                settle_deck(page)
                page.wait_for_timeout(60)
                land = page.evaluate("""() => {
                    const grid = document.querySelector('#screen-deck .grid');
                    const screens = document.querySelector('#screens');
                    const nav = document.querySelector('#nav');
                    const tiles = [...grid.querySelectorAll('.tile')];
                    const rs = tiles.map((t) => t.getBoundingClientRect());
                    let overlaps = 0;
                    for (let i = 0; i < rs.length; i++) for (let j = i + 1; j < rs.length; j++) {
                        if (Math.min(rs[i].right, rs[j].right) - Math.max(rs[i].left, rs[j].left) > 0.5
                            && Math.min(rs[i].bottom, rs[j].bottom) - Math.max(rs[i].top, rs[j].top) > 0.5) overlaps++;
                    }
                    const gr = grid.getBoundingClientRect();
                    const sr = screens.getBoundingClientRect();
                    const navButtons = [...nav.querySelectorAll('button')].map((b) => b.getBoundingClientRect().height);
                    return {
                        fit: grid.dataset.fit || "", cols: Number(grid.dataset.cols || 0),
                        gridH: grid.clientHeight, tiles: tiles.length, overlaps,
                        gridSW: grid.scrollWidth, gridCW: grid.clientWidth,
                        leftGap: gr.left - sr.left, rightGap: sr.right - gr.right,
                        maxR: Math.max(...rs.map((r) => r.right)), minL: Math.min(...rs.map((r) => r.left)),
                        navMinH: Math.min(...navButtons),
                        docW: document.documentElement.scrollWidth,
                        docH: document.documentElement.scrollHeight,
                    };
                }""")
                assert land["fit"] in ("fill", "scroll"), (width, height, land)
                assert land["cols"] >= 2, (width, height, land)
                assert land["gridH"] >= 40, f"{width}x{height}: landscape deck grid is crushed: {land}"
                assert land["overlaps"] == 0, f"{width}x{height}: landscape tiles overlap: {land}"
                assert land["gridSW"] == land["gridCW"], f"{width}x{height}: grid scrolls sideways: {land}"
                assert abs(land["leftGap"] - land["rightGap"]) <= 1 and land["leftGap"] <= 12, (
                    f"{width}x{height}: landscape deck is off-center in its cell: {land}")
                assert land["minL"] >= 0 and land["maxR"] <= width, (
                    f"{width}x{height}: landscape deck clips sideways: {land}")
                assert land["navMinH"] >= 44, f"{width}x{height}: landscape nav target is too small: {land}"
                assert land["docW"] == width and land["docH"] == height, (
                    f"{width}x{height}: landscape deck overflows the document: {land}")

            # Requested deck viewports: balanced matrix and aligned chrome in both modes.
            for width, height in ((2048, 921), (1920, 1080), (1536, 691), (1366, 768), (1024, 768), (844, 390), (720, 260), (568, 240)):
                label = f"{width}x{height}"
                page.set_viewport_size({"width": width, "height": height})
                settle_deck(page)
                normal = deck_metrics(page)
                assert not normal["focus"], normal
                check_deck_layout(normal, f"normal {label}")
                assert normal["actions"] and normal["actions"]["w"] > 0, normal
                page.click("#screen-deck button:has-text('Focus')")
                page.wait_for_selector("body.deck-focus", timeout=5000)
                page.wait_for_function(
                    "() => { const g = document.querySelector('#screen-deck .grid');"
                    " const e = document.querySelector('#screen-deck .deck-focus-btn');"
                    " return g?.dataset.fit && e?.getBoundingClientRect().height >= 44; }", timeout=5000)
                settle_deck(page)
                focus = deck_metrics(page)
                assert focus["focus"], focus
                check_deck_layout(focus, f"focus {label}")
                assert focus["exit"] and focus["exit"]["h"] >= 44, focus
                assert abs(focus["exit"]["r"] - focus["grid"]["r"]) <= 1, f"focus {label}: Exit is misaligned: {focus}"
                assert focus["exit"]["t"] >= focus["head"]["t"] - 0.5 and focus["exit"]["b"] <= focus["head"]["b"] + 0.5, focus
                if focus["railVisible"]:
                    assert focus["grid"]["b"] <= focus["rail"]["t"] + 0.5, f"focus {label}: grid overlaps the page rail: {focus}"
                page.click("#screen-deck button:has-text('Exit')")
                page.wait_for_selector("body:not(.deck-focus)", timeout=5000)
                settle_deck(page)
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

            # Adaptive shell: every viewport from fold-cover phones to desktops must fit and route cleanly.
            page.evaluate("() => { localStorage.setItem('phonedeck.theme', 'dark'); location.hash = 'dashboard'; }")
            page.reload(wait_until="networkidle")
            page.wait_for_selector("#screen-dashboard:not([hidden])", timeout=10000)

            for width, height in VIEWPORTS:
                page.set_viewport_size({"width": width, "height": height})
                page.wait_for_timeout(180)
                for name in ("dashboard", "deck", "apps", "tools", "settings"):
                    goto_screen(page, name)
                    info = audit_viewport(page)
                    where = f"{width}x{height} {name}"
                    assert not info["docOverflow"], f"{where}: document overflows horizontally: {info}"
                    assert not info["screenOverflow"], f"{where}: screens overflow horizontally: {info}"
                    assert info["navVisible"], f"{where}: a nav button is missing or hidden: {info}"
                    assert info["h1Visible"], f"{where}: active heading is not visible: {info}"
                    assert not info["offenders"], f"{where}: controls outside viewport: {info['offenders']}"
                    assert not info["overflowers"], f"{where}: content outside screen padding: {info['overflowers']}"
                    assert not info["scrollerOffenders"], (
                        f"{where}: horizontal scroller is clipped, wrapped or cannot scroll: {info['scrollerOffenders']}")

            # Compact mode uses the bottom nav and single-column Settings.
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(180)
            goto_screen(page, "settings")
            compact = page.evaluate("""() => {
                const nav = document.querySelector('#nav').getBoundingClientRect();
                const settings = document.querySelector('#screen-settings');
                return { navTop: nav.top, navWidth: nav.width, settingsDisplay: getComputedStyle(settings).display };
            }""")
            assert compact["navTop"] > 600 and compact["navWidth"] > 300, compact
            assert compact["settingsDisplay"] != "grid", compact

            # Short landscape windows use the left rail, not a stretched bottom bar.
            for width, height in ((844, 390), (640, 360), (844, 560), (1280, 560)):
                page.set_viewport_size({"width": width, "height": height})
                page.wait_for_timeout(180)
                goto_screen(page, "settings")
                rail = page.evaluate("""() => {
                    const nav = document.querySelector('#nav').getBoundingClientRect();
                    const screens = document.querySelector('#screens').getBoundingClientRect();
                    return { navLeft: nav.left, navRight: nav.right, navHeight: nav.height, screensLeft: screens.left };
                }""")
                assert rail["navLeft"] < 20 and rail["navRight"] < 120 and rail["navHeight"] > 200, (width, height, rail)
                assert rail["screensLeft"] >= rail["navRight"] - 1, (width, height, rail)

            # Spacious mode: wide Settings/Tools/Apps, with Settings source order kept row by row.
            for width, height in ((768, 1024), (1024, 768), (1280, 900), (1440, 900)):
                page.set_viewport_size({"width": width, "height": height})
                page.wait_for_timeout(180)
                goto_screen(page, "settings")
                page.wait_for_selector("#screen-settings .settings-phone", timeout=5000)
                layout = page.evaluate("""() => {
                    const box = (sel) => {
                        const r = document.querySelector(sel).getBoundingClientRect();
                        return { top: r.top, left: r.left, right: r.right, bottom: r.bottom,
                                 width: r.width, height: r.height };
                    };
                    return {
                        phone: box('.settings-phone'), devices: box('.settings-devices'),
                        appearance: box('.settings-appearance'), system: box('.settings-system'),
                    };
                }""")
                where = f"{width}x{height}"
                assert abs(layout["phone"]["top"] - layout["devices"]["top"]) < 2, (where, layout)
                assert layout["devices"]["left"] >= layout["phone"]["right"] - 1, (where, layout)
                assert abs(layout["appearance"]["top"] - layout["system"]["top"]) < 2, (where, layout)
                assert layout["appearance"]["top"] >= max(layout["phone"]["bottom"], layout["devices"]["bottom"]) - 1, \
                    (where, layout)
                ordered = sorted(
                    (("phone", layout["phone"]), ("devices", layout["devices"]),
                     ("appearance", layout["appearance"]), ("system", layout["system"])),
                    key=lambda item: (round(item[1]["top"]), item[1]["left"]))
                assert [name for name, _ in ordered] == ["phone", "devices", "appearance", "system"], (where, ordered)
                for name in ("apps", "tools", "settings"):
                    goto_screen(page, name)
                    px = page.evaluate(
                        "(name) => document.querySelector('#screen-' + name).getBoundingClientRect().width", name)
                    assert px >= 719, f"{where} {name}: screen is too narrow ({px}px)"
                    if width >= 1024:
                        assert px > 720, f"{where} {name}: wide screen did not widen ({px}px)"
                    assert px <= 1121, f"{where} {name}: screen exceeded the 1120px cap ({px}px)"

            # Spacious Tools: Clipboard and App volumes share row 1; Soundboard sits under Clipboard.
            page.set_viewport_size({"width": 1280, "height": 900})
            page.wait_for_timeout(180)
            goto_screen(page, "tools")
            page.wait_for_selector("#screen-tools .tools-sound", timeout=5000)
            tools_layout = page.evaluate("""() => {
                const box = (sel) => {
                    const r = document.querySelector(sel).getBoundingClientRect();
                    return { top: r.top, left: r.left, right: r.right, bottom: r.bottom };
                };
                return { clipboard: box('.tools-clipboard'), mixer: box('.tools-mixer'), sound: box('.tools-sound') };
            }""")
            assert abs(tools_layout["clipboard"]["top"] - tools_layout["mixer"]["top"]) < 2, tools_layout
            assert tools_layout["mixer"]["left"] >= tools_layout["clipboard"]["right"] - 1, tools_layout
            assert tools_layout["sound"]["top"] >= tools_layout["clipboard"]["bottom"] - 1, tools_layout

            # Spacious Apps: the installed list uses two columns when it has multiple items.
            goto_screen(page, "apps")
            page.wait_for_selector("#disc-apps-list .app-list-item", timeout=10000)
            apps_layout = page.evaluate("""() => {
                const list = document.querySelector('#disc-apps-list');
                if (!list) return { items: 0 };
                const r = list.getBoundingClientRect();
                return {
                    items: list.children.length,
                    columns: getComputedStyle(list).gridTemplateColumns.split(' ').filter(Boolean).length,
                    right: r.right,
                    vw: window.innerWidth,
                };
            }""")
            assert apps_layout["items"] >= 2, apps_layout
            assert apps_layout["columns"] == 2, apps_layout
            assert apps_layout["right"] <= apps_layout["vw"] + 1, apps_layout

            # Sheets are bottom sheets on compact screens and dock to the right on spacious screens.
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(180)
            goto_screen(page, "dashboard")
            page.wait_for_selector("#screen-dashboard .audio-out", timeout=5000)
            page.click("#screen-dashboard .audio-out")
            page.wait_for_selector("#sheet:not([hidden])", timeout=5000)
            page.wait_for_selector("#sheet .output-row", timeout=5000)
            page.evaluate(
                "() => Promise.all(document.querySelector('#sheet').getAnimations().map((a) => a.finished.catch(() => {})))")
            page.wait_for_timeout(60)
            sheet_bottom = page.evaluate("""() => {
                const r = document.querySelector('#sheet').getBoundingClientRect();
                return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, vh: innerHeight };
            }""")
            assert abs(sheet_bottom["bottom"] - sheet_bottom["vh"]) <= 2, sheet_bottom
            assert sheet_bottom["width"] <= 560, sheet_bottom
            assert page.evaluate("() => document.querySelector('#app').inert === true"), "compact sheet must inert the app"

            page.set_viewport_size({"width": 1280, "height": 900})
            page.wait_for_timeout(180)
            page.evaluate(
                "() => Promise.all(document.querySelector('#sheet').getAnimations().map((a) => a.finished.catch(() => {})))")
            page.wait_for_timeout(60)
            sheet_side = page.evaluate("""() => {
                const r = document.querySelector('#sheet').getBoundingClientRect();
                return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width,
                         vw: innerWidth, vh: innerHeight };
            }""")
            assert abs(sheet_side["right"] - sheet_side["vw"]) <= 2, sheet_side
            assert sheet_side["top"] <= 1, sheet_side
            assert sheet_side["bottom"] - sheet_side["top"] >= sheet_side["vh"] - 2, sheet_side
            assert sheet_side["width"] <= 442, sheet_side
            assert page.evaluate("() => document.querySelector('#app').inert === true"), "side sheet must inert the app"

            # Resizing back to compact while open returns the sheet to a bottom sheet.
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(180)
            page.evaluate(
                "() => Promise.all(document.querySelector('#sheet').getAnimations().map((a) => a.finished.catch(() => {})))")
            page.wait_for_timeout(60)
            sheet_again = page.evaluate("""() => {
                const r = document.querySelector('#sheet').getBoundingClientRect();
                return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, vh: innerHeight };
            }""")
            assert abs(sheet_again["bottom"] - sheet_again["vh"]) <= 2, sheet_again
            assert sheet_again["width"] <= 560, sheet_again
            assert page.evaluate("() => document.querySelector('#app').inert === true"), \
                "resized sheet must keep the app inert"
            page.keyboard.press("Escape")
            page.wait_for_selector("#sheet", state="hidden", timeout=5000)
            assert page.evaluate("() => document.querySelector('#app').inert === false"), \
                "closing the sheet must clear inert"
            assert page.evaluate(
                "() => document.activeElement === document.querySelector('#screen-dashboard .audio-out')"), \
                "closing the sheet must restore focus to its opener"

            # Keyboard/IME simulation: a focused clipboard field stays visible in a reduced viewport.
            page.set_viewport_size({"width": 390, "height": 420})
            page.wait_for_timeout(180)
            goto_screen(page, "tools")
            page.wait_for_selector("#screen-tools textarea.clipboard-input", timeout=5000)
            page.focus("#screen-tools textarea.clipboard-input")
            page.wait_for_timeout(120)
            keyboard = page.evaluate("""() => {
                const input = document.querySelector('#screen-tools textarea.clipboard-input');
                const r = input.getBoundingClientRect();
                const screens = document.querySelector('#screens');
                const sr = screens.getBoundingClientRect();
                return {
                    top: r.top, bottom: r.bottom, vh: innerHeight,
                    screenTop: sr.top, screenBottom: sr.bottom,
                    focused: document.activeElement === input,
                    screensScroll: screens.scrollTop,
                };
            }""")
            assert keyboard["focused"], keyboard
            assert keyboard["top"] >= keyboard["screenTop"] - 1, keyboard
            assert keyboard["bottom"] <= keyboard["screenBottom"] + 1, keyboard
            assert keyboard["bottom"] <= keyboard["vh"] + 1, keyboard
            assert keyboard["screensScroll"] >= 0, keyboard

            # Compact Deck: tiles stay at least 44px high with no horizontal page overflow.
            for width, height in ((320, 568), (280, 653)):
                page.set_viewport_size({"width": width, "height": height})
                page.wait_for_timeout(180)
                goto_screen(page, "deck")
                page.wait_for_timeout(240)
                deck_layout = page.evaluate("""() => {
                    const grid = document.querySelector('#screen-deck .grid');
                    if (!grid) return { tiles: 0 };
                    const tiles = [...grid.querySelectorAll('.tile')];
                    const r = grid.getBoundingClientRect();
                    return {
                        columns: getComputedStyle(grid).gridTemplateColumns.split(' ').filter(Boolean).length,
                        left: r.left, right: r.right, vw: innerWidth,
                        tiles: tiles.length,
                        minHeight: tiles.length ? Math.min(...tiles.map((t) => t.getBoundingClientRect().height)) : 0,
                    };
                }""")
                assert deck_layout["tiles"] > 0, (width, height, deck_layout)
                assert deck_layout["columns"] >= 2, (width, height, deck_layout)
                assert deck_layout["left"] >= -1 and deck_layout["right"] <= deck_layout["vw"] + 1, (width, height, deck_layout)
                assert deck_layout["minHeight"] >= 44, (width, height, deck_layout)

            # Every theme shares the responsive rules; Aura/Techno canvases follow viewport resizes.
            for theme_name, canvas_sel in (("light", None), ("system", None),
                                           ("aura", "#aura-sky"), ("techno", "#techno-grid")):
                page.evaluate("""(theme) => {
                    localStorage.setItem('phonedeck.theme', theme === 'aura' ? 'dark' : theme);
                    localStorage.setItem('phonedeck.aura', theme === 'aura' ? '1' : '0');
                    localStorage.setItem('phonedeck.deck.mode',
                        theme === 'aura' || theme === 'techno' ? 'dynamic' : 'classic');
                    location.hash = 'dashboard';
                }""", theme_name)
                page.reload(wait_until="networkidle")
                page.wait_for_selector("#screen-dashboard:not([hidden])", timeout=10000)
                expected_mode = "dynamic" if theme_name in ("aura", "techno") else "classic"
                assert page.evaluate("() => document.documentElement.dataset.deckMode") == expected_mode, \
                    f"{theme_name} must keep its deck mode preference"
                actual_theme = page.evaluate("() => document.documentElement.dataset.theme")
                if theme_name == "system":
                    assert actual_theme in ("dark", "light"), f"system theme resolved to {actual_theme}"
                else:
                    assert actual_theme == theme_name, f"{theme_name} theme lost with deck mode: {actual_theme}"
                for width, height in ((280, 653), (320, 568), (844, 390), (1280, 900)):
                    page.set_viewport_size({"width": width, "height": height})
                    page.wait_for_timeout(200)
                    for name in ("dashboard", "deck", "apps", "tools", "settings"):
                        goto_screen(page, name)
                        info = audit_viewport(page)
                        where = f"theme={theme_name} {width}x{height} {name}"
                        assert not info["docOverflow"], f"{where}: document overflows horizontally: {info}"
                        assert not info["screenOverflow"], f"{where}: screens overflow horizontally: {info}"
                        assert info["navVisible"], f"{where}: a nav button is missing or hidden: {info}"
                        assert info["h1Visible"], f"{where}: active heading is not visible: {info}"
                        assert not info["offenders"], f"{where}: controls outside viewport: {info['offenders']}"
                        assert not info["overflowers"], f"{where}: content outside screen padding: {info['overflowers']}"
                        assert not info["scrollerOffenders"], (
                            f"{where}: horizontal scroller is clipped, wrapped or cannot scroll: "
                            f"{info['scrollerOffenders']}")
                    if canvas_sel:
                        dims = page.evaluate("""(sel) => {
                            const c = document.querySelector(sel);
                            const r = c.getBoundingClientRect();
                            const dpr = Math.min(1.5, window.devicePixelRatio || 1);
                            const w = Math.max(1, c.clientWidth || innerWidth);
                            const h = Math.max(1, c.clientHeight || innerHeight);
                            return {
                                hidden: c.hidden, width: c.width, height: c.height,
                                expectedWidth: Math.round(w * dpr), expectedHeight: Math.round(h * dpr),
                                rectWidth: Math.round(r.width), rectHeight: Math.round(r.height),
                                vw: innerWidth, vh: innerHeight,
                            };
                        }""", canvas_sel)
                        where = f"theme={theme_name} {width}x{height} canvas"
                        assert not dims["hidden"], (where, dims)
                        assert dims["width"] == dims["expectedWidth"], (where, dims)
                        assert dims["height"] == dims["expectedHeight"], (where, dims)

            page.evaluate("""() => {
                localStorage.setItem('phonedeck.theme', 'dark');
                localStorage.setItem('phonedeck.aura', '0');
                localStorage.setItem('phonedeck.deck.mode', 'classic');
            }""")
            page.set_viewport_size({"width": 390, "height": 844})

            # Pair screen: no token, no overflow, card and controls fit on a fold cover and a tablet.
            for width, height in ((280, 568), (768, 1024)):
                pair_ctx = browser.new_context(viewport={"width": width, "height": height})
                pair_page = pair_ctx.new_page()
                pair_page.on("pageerror", lambda e: errors.append(f"pair-pageerror:{e}"))
                pair_page.goto(BASE, wait_until="networkidle")
                pair_page.wait_for_selector("#pair:not([hidden])", timeout=10000)
                pair = pair_page.evaluate("""() => {
                    const card = document.querySelector('#pair .pair-card').getBoundingClientRect();
                    const code = document.querySelector('#pair-code');
                    const go = document.querySelector('#pair-go');
                    const box = (el) => { const r = el.getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, bottom: r.bottom }; };
                    return {
                        overflow: document.documentElement.scrollWidth > innerWidth + 1,
                        vw: innerWidth, vh: innerHeight,
                        card: box(document.querySelector('#pair .pair-card')),
                        code: box(code), go: box(go),
                    };
                }""")
                where = f"pair {width}x{height}"
                assert not pair["overflow"], (where, pair)
                for key in ("card", "code", "go"):
                    assert pair[key]["left"] >= -1 and pair[key]["right"] <= pair["vw"] + 1, (where, key, pair)
                    assert pair[key]["top"] >= -1 and pair[key]["bottom"] <= pair["vh"] + 1, (where, key, pair)
                assert pair_page.locator("#pair-code").is_visible() and pair_page.locator("#pair-code").is_enabled()
                assert pair_page.locator("#pair-go").is_visible() and pair_page.locator("#pair-go").is_enabled()
                pair_ctx.close()

            # A scanned pairing code arrives only in the URL fragment, is prefilled, and is removed.
            scanned_code = call("POST", "/api/local/pairing-code", {}, local)["code"]
            scan_ctx = browser.new_context(viewport={"width": 390, "height": 844})
            scan_page = scan_ctx.new_page()
            scan_page.on("console", lambda m: errors.append(f"scan-console:{m.type}:{m.text}")
                         if m.type == "error" else None)
            scan_page.on("pageerror", lambda e: errors.append(f"scan-pageerror:{e}"))
            scan_page.goto(f"{BASE}/#pair={scanned_code}", wait_until="networkidle")
            scan_page.wait_for_selector("#pair:not([hidden])", timeout=10000)
            assert scan_page.input_value("#pair-code") == scanned_code
            assert scan_page.evaluate("() => location.search + location.hash") == ""
            scan_page.click("#pair-go")
            scan_page.wait_for_selector("#screen-dashboard:not([hidden])", timeout=10000)
            assert scan_page.evaluate("() => localStorage.getItem('phonedeck.token')")
            scan_ctx.close()

            assert not errors, "browser errors: " + "; ".join(errors)
            browser.close()

        print("UI smoke OK — five screens, live telemetry + graphs, fan Auto/Max, audio output/mixer/scenes, multi-action buttons, page/back/toggle keys, full 35-widget catalog with options/real/missing data, timer lap/skip/reset, Dynamic + Classic deck modes, starter decks + profile export, real icons, drag reorder, context triggers, adaptive landscape focus deck, live capabilities, app mixer + scenes, Party mode audio levels, Aura + Techno modes, Add app/command, Tools, no browser errors")
        print(f"screenshot: {dashboard_shot} (dashboard), {cooling_shot} (cooling), {audio_shot} (audio), "
              f"{graphs_shot} (graphs), {deck_shot} (deck), {macro_shot} (multi-action editor), {toggle_shot} "
              f"(toggle editor), {icon_shot} (icon upload), {widgets_shot} (live widgets), "
              f"{dynamic_deck_shot} (dynamic deck), {dynamic_settings_shot} (dynamic settings), {deck_tools_shot} (deck tools), "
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
