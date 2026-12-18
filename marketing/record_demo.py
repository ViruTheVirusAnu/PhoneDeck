"""Record the vertical PhoneDeck demo against the fake backend used by the browser smoke test.

Usage:
    python marketing/record_demo.py

Outputs:
    marketing/demo/phonedeck-demo-1080x1920.mp4
    marketing/demo/poster.jpg

The fake backend means no real apps are launched, no audio is played and no host
settings are touched. The composition labels the video as a simulated desktop.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests" / "browser"))
os.environ["PHONEDECK_TEST_PORT"] = "8798"

import smoke_ui as smoke  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

OUT = Path(__file__).resolve().parent / "demo"
OUT.mkdir(parents=True, exist_ok=True)
AD_HTML = (OUT / "ad.html").read_text()
VIDEO = OUT / "phonedeck-demo-1080x1920.mp4"
POSTER = OUT / "poster.jpg"

FAKE_PLAYERCTL = """#!/bin/sh
if [ "$1" = "-p" ]; then shift 2; fi
case "$1" in
  metadata) printf 'Playing\\tNova\\tMidnight Drive\\t\\tSpotify\\n' ;;
  status) echo "Playing" ;;
  play-pause|next|previous|stop) ;;
esac
exit 0
"""


def start_backend():
    tmp = tempfile.TemporaryDirectory()
    tmp_path = Path(tmp.name)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    pw_state = tmp_path / "pw.json"
    pw_state.write_text(json.dumps(smoke.PW_DUMP))
    default_sink = tmp_path / "default-sink"
    default_sink.write_text("48\n")
    (bin_dir / "pw-dump").write_text('#!/bin/sh\ncat "$PHONEDECK_FAKE_PW"\n')
    (bin_dir / "wpctl").write_text(smoke.FAKE_PWCTL)
    (bin_dir / "pw-cat").write_text(smoke.FAKE_PW_CAT)
    (bin_dir / "playerctl").write_text(FAKE_PLAYERCTL)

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
    for name in ("pw-dump", "wpctl", "pw-cat", "playerctl", "phonedeck-fan"):
        (bin_dir / name).chmod(0o755)

    env = {**os.environ, "XDG_CONFIG_HOME": tmp.name, "PHONEDECK_HOST": "127.0.0.1",
           "PHONEDECK_PORT": str(smoke.PORT), "PHONEDECK_LOG_LEVEL": "ERROR",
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
    for _ in range(80):
        try:
            smoke.call("GET", "/api/health")
            break
        except Exception:
            time.sleep(0.25)
    else:
        server.terminate()
        raise SystemExit("server did not start")

    local = {"X-PhoneDeck-CLI": "1"}
    code = smoke.call("POST", "/api/local/pairing-code", {}, local)["code"]
    token = smoke.call("POST", "/api/pair", {"code": code, "name": "DemoPhone"})["token"]
    device_id = smoke.call("GET", "/api/local/devices", None, local)["devices"][0]["id"]
    for cap in ("manage", "input", "thermal"):
        smoke.call("POST", f"/api/local/devices/{device_id}/caps", {"cap": cap, "enabled": True}, local)
    return server, tmp, token


def drag_slider(page, locator, fraction):
    box = locator.bounding_box()
    if not box:
        return
    y = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + box["width"] * 0.55, y)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] * fraction, y, steps=14)
    page.mouse.up()


def record(token):
    video_dir = tempfile.TemporaryDirectory()
    with sync_playwright() as p:
        # The framed UI talks to 127.0.0.1 from inside an iframe. Chromium's local-network
        # checks block that in headless mode; disable only those checks for this recorder.
        browser = p.chromium.launch(args=[
            "--disable-features=LocalNetworkAccessChecks,PrivateNetworkAccessChecks",
        ])
        ctx = browser.new_context(
            viewport={"width": 1080, "height": 1920},
            device_scale_factor=1,
            record_video_dir=video_dir.name,
            record_video_size={"width": 1080, "height": 1920},
        )
        # The app stores its device token in localStorage; init scripts run inside the iframe
        # as well, so the framed UI pairs without ever loading the app in the top window.
        ctx.add_init_script(f"try {{ localStorage.setItem('phonedeck.token', {token!r}) }} catch (e) {{}}")

        # Serve the ad shell from the app's own origin so the iframe stays same-origin and
        # Chromium allows its WebSocket. Strip X-Frame-Options only for the framed app.
        def serve_ad(route):
            route.fulfill(status=200, content_type="text/html; charset=utf-8",
                          body=AD_HTML.replace("__APP_URL__", smoke.BASE + "/"))

        def strip_frame_deny(route):
            resp = route.fetch()
            headers = {k: v for k, v in resp.headers.items() if k.lower() != "x-frame-options"}
            route.fulfill(response=resp, headers=headers)

        ctx.route(smoke.BASE + "/ad", serve_ad)
        ctx.route(smoke.BASE + "/", strip_frame_deny)

        page = ctx.new_page()
        page.goto(smoke.BASE + "/ad", wait_until="load")
        app = page.frame_locator("#app-frame")
        app.locator("#screen-dashboard:not([hidden])").wait_for(timeout=20000)
        app.locator("#screen-dashboard >> text=Studio-PC").wait_for(timeout=15000)

        page.evaluate("startProgress(35500)")
        page.wait_for_timeout(1000)
        page.evaluate("hideIntro()")
        page.wait_for_timeout(700)

        # Telemetry on the dashboard.
        page.evaluate("setCaption('Live telemetry, at a glance.')")
        page.mouse.move(540, 1000)
        page.wait_for_timeout(450)
        page.mouse.wheel(0, 320)
        page.wait_for_timeout(1500)
        page.mouse.wheel(0, -320)
        page.wait_for_timeout(800)

        # Deck taps.
        page.evaluate("setCaption('One-tap controls. Zero alt-tabs.')")
        app.locator("#nav button[data-screen=deck]").click()
        app.locator("#screen-deck:not([hidden])").wait_for(timeout=5000)
        page.wait_for_timeout(700)
        for _ in range(2):
            app.locator("#screen-deck .grid .tile:has-text('Volume up')").click()
            page.wait_for_timeout(650)
        app.locator("#screen-deck .grid .tile:has-text('Mute')").click()
        page.wait_for_timeout(900)

        # Per-app mixer.
        page.evaluate("setCaption('Per-app volume, in your hand.')")
        app.locator("#nav button[data-screen=dashboard]").click()
        app.locator("#screen-dashboard:not([hidden])").wait_for(timeout=5000)
        page.wait_for_timeout(600)
        app.locator("#screen-dashboard .audio-card .audio-actions button:has-text('Mixer')").click()
        app.locator("#sheet .mixer-row").first.wait_for(timeout=8000)
        page.wait_for_timeout(900)
        slider = app.locator("#sheet .mixer-row .mixer-slider").first
        drag_slider(page, slider, 0.18)
        page.wait_for_timeout(650)
        drag_slider(page, slider, 0.78)
        page.wait_for_timeout(700)
        app.locator("#sheet button:has-text('Close')").click()
        app.locator("#sheet").wait_for(state="hidden", timeout=5000)
        page.wait_for_timeout(600)

        # Live graphs.
        page.evaluate("setCaption('CPU, temps and network — live.')")
        app.locator("#screen-dashboard .sys-monitor button:has-text('Graphs')").click()
        app.locator("#sheet .graph-card canvas.spark").first.wait_for(timeout=8000)
        page.wait_for_timeout(3100)
        app.locator("#sheet button:has-text('Close')").click()
        app.locator("#sheet").wait_for(state="hidden", timeout=5000)
        page.wait_for_timeout(600)

        # Party mode.
        page.evaluate("setCaption('Party mode. Your phone glows.')")
        app.locator("#screen-dashboard .party-card").click()
        app.locator("#party[data-state=live]").wait_for(timeout=15000)
        page.wait_for_timeout(3800)
        app.locator("#party .party-close").click()
        app.locator("#party").wait_for(state="detached", timeout=5000)
        page.wait_for_timeout(600)

        # Apps and commands.
        page.evaluate("setCaption('Launch apps. Run commands.')")
        app.locator("#nav button[data-screen=apps]").click()
        app.locator("#screen-apps:not([hidden])").wait_for(timeout=5000)
        page.wait_for_timeout(900)
        page.mouse.move(540, 1000)
        page.mouse.wheel(0, 260)
        page.wait_for_timeout(1100)
        page.mouse.wheel(0, -260)
        page.wait_for_timeout(400)

        # End on the deck.
        page.evaluate("setCaption('Your PC. In your hand.')")
        app.locator("#nav button[data-screen=deck]").click()
        app.locator("#screen-deck:not([hidden])").wait_for(timeout=5000)
        page.wait_for_timeout(1000)
        app.locator("#screen-deck .grid .tile:has-text('Volume up')").click()
        page.wait_for_timeout(1800)

        page.evaluate("showEnd()")
        page.wait_for_timeout(3700)

        video = page.video
        ctx.close()
        raw = Path(video.path())   # read before the browser connection closes
        browser.close()

    target = OUT / "phonedeck-demo-raw.webm"
    shutil.copyfile(raw, target)
    video_dir.cleanup()
    print(f"recorded {target} ({target.stat().st_size / 1024 / 1024:.1f} MB)")
    return target


def main():
    server, tmp, token = start_backend()
    try:
        raw = record(token)
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
        tmp.cleanup()

    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw),
         "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "slow",
         "-crf", "19", "-movflags", "+faststart", "-an", str(VIDEO)],
        check=True,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-ss", "7.4", "-i", str(VIDEO),
         "-frames:v", "1", "-q:v", "2", str(POSTER)],
        check=True,
    )
    raw.unlink(missing_ok=True)
    print(f"wrote {VIDEO}")
    print(f"wrote {POSTER}")


if __name__ == "__main__":
    main()
