"""Render social-profile and Instagram assets for the PhoneDeck launch.

Usage:  python marketing/render_social.py
Requires: playwright (`pip install playwright && playwright install chromium`)
          and segno (`pip install segno`) for the QR code.

Outputs land in marketing/social/.
"""

import base64
from pathlib import Path

import segno
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "docs" / "screenshots"
OUT = Path(__file__).resolve().parent / "social"
OUT.mkdir(parents=True, exist_ok=True)

REPO = "github.com/ViruTheVirusAnu/PhoneDeck"
REPO_URL = "https://github.com/ViruTheVirusAnu/PhoneDeck"


def data_uri(name):
    raw = (SHOTS / name).read_bytes()
    return "data:image/png;base64," + base64.b64encode(raw).decode()


DECK = data_uri("deck.png")
DASHBOARD = data_uri("dashboard.png")
FOCUS = data_uri("deck-focus.png")
AUDIO = data_uri("audio.png")
GRAPHS = data_uri("graphs.png")

QR = segno.make(REPO_URL, error="m").svg_inline(
    scale=6, dark="#0d1117", light="#ffffff", border=2
)

BOLT = """
<svg viewBox="0 0 108 108" aria-hidden="true">
  <path fill="currentColor" d="M58,16 L34,58 h15 l-4,34 28,-47 h-16z"/>
</svg>
"""

BASE_CSS = """
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; background: #0d1117; }
body {
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, "Noto Sans", sans-serif;
  color: #e8edf3; -webkit-font-smoothing: antialiased;
  font-feature-settings: "kern" 1;
}
.stage { position: relative; width: 100vw; height: 100vh; overflow: hidden; background: #0d1117; }
.bg {
  position: absolute; inset: 0;
  background:
    radial-gradient(880px 720px at 82% 22%, rgba(98,168,255,.20), transparent 64%),
    radial-gradient(720px 620px at 4% 104%, rgba(98,168,255,.09), transparent 62%),
    linear-gradient(150deg, #0d1117 0%, #0a0e13 100%);
}
.grid {
  position: absolute; inset: 0;
  background-image: radial-gradient(rgba(98,168,255,.15) 1px, transparent 1px);
  background-size: 28px 28px;
  mask-image: radial-gradient(ellipse at 74% 46%, black 0%, transparent 70%);
  opacity: .5;
}
.top {
  position: absolute; z-index: 6; left: 72px; right: 72px; top: 62px;
  display: flex; align-items: center; justify-content: space-between;
}
.brand { display: flex; align-items: center; gap: 13px; font-size: 28px; font-weight: 760; letter-spacing: -.02em; }
.mark {
  width: 46px; height: 46px; border-radius: 14px; background: #62a8ff; color: #06121f;
  display: grid; place-items: center; box-shadow: 0 0 30px rgba(98,168,255,.28);
}
.mark svg { width: 29px; height: 29px; }
.count { color: #6f7d8c; font-size: 20px; font-weight: 700; letter-spacing: .12em; }
.eyebrow {
  color: #62a8ff; font-size: 21px; font-weight: 780; letter-spacing: .19em; text-transform: uppercase;
}
h1 { margin: 0; font-weight: 800; letter-spacing: -.05em; line-height: .94; }
h1 .accent { color: #62a8ff; }
.sub { color: #9aa7b5; line-height: 1.34; }
.chips { display: flex; flex-wrap: wrap; gap: 11px; }
.chip {
  padding: 11px 17px; border: 1px solid #2a3441; border-radius: 999px;
  background: rgba(21,27,35,.8); font-size: 20px; font-weight: 650; color: #e8edf3;
}
.chip .dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: #52c58a; margin-right: 9px; vertical-align: 2px; }
.foot {
  position: absolute; z-index: 6; left: 72px; right: 72px; bottom: 48px;
  display: flex; align-items: center; justify-content: space-between;
  color: #6f7d8c; font-size: 19px; font-weight: 600;
}
.foot .url { color: #62a8ff; font-weight: 720; }
.phone {
  position: absolute; z-index: 3; border: 9px solid #202a36; border-radius: 46px; background: #000;
  box-shadow: 0 44px 110px rgba(0,0,0,.66), 0 0 0 1px rgba(255,255,255,.09), 0 0 80px rgba(98,168,255,.13);
  overflow: hidden;
}
.phone img { display: block; width: 100%; height: 100%; object-fit: cover; }
.focus-card {
  position: absolute; z-index: 2; border: 1px solid rgba(255,255,255,.13); border-radius: 20px;
  overflow: hidden; box-shadow: 0 30px 90px rgba(0,0,0,.55); opacity: .92;
}
.focus-card img { display: block; width: 100%; height: 100%; object-fit: cover; }
.glow { position: absolute; z-index: 0; border-radius: 50%; filter: blur(90px); background: rgba(98,168,255,.20); }
.card {
  position: absolute; z-index: 3; border: 1px solid #2a3441; border-radius: 26px;
  background: rgba(21,27,35,.92); box-shadow: 0 40px 100px rgba(0,0,0,.55), 0 0 70px rgba(98,168,255,.08);
  overflow: hidden;
}
.card img { display: block; width: 100%; height: 100%; object-fit: cover; }
.bullet { display: flex; gap: 15px; align-items: flex-start; font-size: 27px; line-height: 1.3; color: #d5dde6; }
.bullet .tick {
  flex: none; width: 34px; height: 34px; margin-top: 1px; border-radius: 50%;
  background: rgba(82,197,138,.14); border: 1px solid rgba(82,197,138,.38);
  color: #52c58a; display: grid; place-items: center; font-size: 18px; font-weight: 800;
}
.step { display: flex; gap: 20px; align-items: flex-start; }
.step .n {
  flex: none; width: 46px; height: 46px; border-radius: 50%; background: #62a8ff; color: #06121f;
  display: grid; place-items: center; font-size: 22px; font-weight: 800;
}
.step .t { font-size: 27px; line-height: 1.3; color: #e8edf3; font-weight: 650; }
.step .d { font-size: 21px; line-height: 1.35; color: #9aa7b5; margin-top: 4px; }
code, .mono { font-family: ui-monospace, "Cascadia Code", "DejaVu Sans Mono", monospace; }
.qr { background: #fff; border-radius: 18px; padding: 10px; width: 196px; height: 196px; }
.qr svg { display: block; width: 100%; height: 100%; }
"""


def top_bar(index, total):
    return f"""
    <div class="top">
      <div class="brand"><span class="mark">{BOLT}</span> PhoneDeck</div>
      <div class="count">{index:02d} / {total:02d}</div>
    </div>
    """


def footer(left=None):
    return f"""
    <div class="foot">
      <span class="url">{left or REPO}</span>
      <span>Free · open source · beta</span>
    </div>
    """


def slide_cover():
    return f"""
    <div class="stage">
      <div class="bg"></div><div class="grid"></div>
      <div class="glow" style="width:520px;height:520px;right:30px;top:380px"></div>
      {top_bar(1, 7)}
      <div style="position:absolute;z-index:5;left:72px;top:196px;width:610px">
        <div class="eyebrow">Open source · Android + Linux</div>
        <h1 style="font-size:102px;margin-top:20px">Your phone<br>is the <span class="accent">deck.</span></h1>
        <p class="sub" style="margin-top:26px;font-size:31px;width:540px">
          A private control surface for your Linux PC. No cloud, no subscription, no extra hardware.
        </p>
        <div class="chips" style="margin-top:30px">
          <span class="chip"><span class="dot"></span>LAN-only</span>
          <span class="chip">MIT</span>
          <span class="chip">Android 8+</span>
        </div>
      </div>
      <div class="phone" style="width:350px;height:736px;right:30px;top:470px;transform:rotate(-3deg)">
        <img src="{DECK}" alt="">
      </div>
      <div style="position:absolute;z-index:6;left:72px;bottom:100px;color:#9aa7b5;font-size:22px;font-weight:650">
        Swipe to see the deck <span style="color:#62a8ff">→</span>
      </div>
      {footer()}
    </div>
    """


def slide_one_phone():
    return f"""
    <div class="stage">
      <div class="bg"></div><div class="grid"></div>
      <div class="glow" style="width:460px;height:460px;right:20px;top:420px"></div>
      {top_bar(2, 7)}
      <div style="position:absolute;z-index:5;left:72px;top:206px;width:610px">
        <div class="eyebrow">One device, five screens</div>
        <h1 style="font-size:88px;margin-top:18px">One phone.<br>Your whole<br><span class="accent">desktop.</span></h1>
        <p class="sub" style="margin-top:24px;font-size:28px;width:560px">
          Deck, audio, telemetry and macros — without a cloud account.
        </p>
        <div style="display:grid;gap:18px;margin-top:34px;width:560px">
          <div class="bullet"><span class="tick">✓</span><span>Tap a key to launch an app, change volume or run a macro.</span></div>
          <div class="bullet"><span class="tick">✓</span><span>Mix apps and switch outputs from the same screen.</span></div>
          <div class="bullet"><span class="tick">✓</span><span>Works in Chrome, or as a signed Android app.</span></div>
        </div>
      </div>
      <div class="phone" style="width:340px;height:715px;right:52px;top:496px;transform:rotate(2deg)">
        <img src="{DASHBOARD}" alt="">
      </div>
      {footer()}
    </div>
    """


def slide_deck():
    return f"""
    <div class="stage">
      <div class="bg"></div><div class="grid"></div>
      <div class="glow" style="width:480px;height:480px;left:40px;top:430px"></div>
      {top_bar(3, 7)}
      <div class="phone" style="width:352px;height:741px;left:64px;top:456px;transform:rotate(-2deg)">
        <img src="{DECK}" alt="">
      </div>
      <div style="position:absolute;z-index:5;right:66px;top:250px;width:530px">
        <div class="eyebrow">The deck</div>
        <h1 style="font-size:84px;margin-top:18px">15 keys.<br>Pages.<br><span class="accent">Focus mode.</span></h1>
        <p class="sub" style="margin-top:24px;font-size:27px">
          Apps, media, volume, macros and sounds. Long-press to reorder, or turn the phone sideways for an adaptive
          full-screen deck.
        </p>
        <div class="chips" style="margin-top:26px">
          <span class="chip">Drag to reorder</span>
          <span class="chip">Multi-action</span>
          <span class="chip">Live states</span>
        </div>
      </div>
      {footer()}
    </div>
    """


def slide_audio():
    return f"""
    <div class="stage">
      <div class="bg"></div><div class="grid"></div>
      <div class="glow" style="width:620px;height:420px;left:230px;top:760px"></div>
      {top_bar(4, 7)}
      <div style="position:absolute;z-index:5;left:72px;top:196px;width:900px">
        <div class="eyebrow">Audio Control Center</div>
        <h1 style="font-size:86px;margin-top:18px">Your mixer,<br><span class="accent">on the phone.</span></h1>
        <p class="sub" style="margin-top:22px;font-size:28px;width:800px">
          Master volume, output device, per-app mixer and saved scenes — no need to switch windows.
        </p>
      </div>
      <div class="phone" style="width:300px;height:628px;right:60px;top:556px;transform:rotate(2deg)">
        <img src="{DASHBOARD}" alt="">
      </div>
      <div class="card" style="left:72px;top:760px;width:650px;height:416px;transform:rotate(-1.5deg)">
        <img src="{AUDIO}" alt="">
      </div>
      {footer()}
    </div>
    """


def slide_telemetry():
    return f"""
    <div class="stage">
      <div class="bg"></div><div class="grid"></div>
      <div class="glow" style="width:470px;height:470px;right:30px;top:430px"></div>
      {top_bar(5, 7)}
      <div style="position:absolute;z-index:5;left:72px;top:218px;width:600px">
        <div class="eyebrow">Live telemetry</div>
        <h1 style="font-size:86px;margin-top:18px">See the<br>temps.<br><span class="accent">Skip the app.</span></h1>
        <p class="sub" style="margin-top:24px;font-size:27px;width:540px">
          CPU, memory, temperature, network and disk graphs — plus HP fan Auto/Max on supported laptops.
        </p>
        <div class="chips" style="margin-top:28px">
          <span class="chip">Live graphs</span>
          <span class="chip">Fan control</span>
        </div>
      </div>
      <div class="phone" style="width:342px;height:719px;right:60px;top:470px;transform:rotate(2deg)">
        <img src="{GRAPHS}" alt="">
      </div>
      {footer()}
    </div>
    """


def slide_privacy():
    return f"""
    <div class="stage">
      <div class="bg"></div><div class="grid"></div>
      <div style="position:absolute;z-index:1;right:-140px;bottom:-180px;width:760px;height:760px;border-radius:50%;border:1px solid rgba(98,168,255,.18)"></div>
      <div style="position:absolute;z-index:1;right:-60px;bottom:-100px;width:600px;height:600px;border-radius:50%;border:1px solid rgba(98,168,255,.24)"></div>
      <div style="position:absolute;z-index:1;right:20px;bottom:-20px;width:440px;height:440px;border-radius:50%;background:rgba(98,168,255,.10);border:1px solid rgba(98,168,255,.3)"></div>
      <div style="position:absolute;z-index:2;right:140px;bottom:96px;width:200px;height:200px;border-radius:50%;background:#62a8ff;color:#06121f;display:grid;place-items:center;box-shadow:0 0 90px rgba(98,168,255,.35)">
        <span style="display:block;width:112px;height:112px">{BOLT}</span>
      </div>
      {top_bar(6, 7)}
      <div style="position:absolute;z-index:5;left:72px;top:206px;width:820px">
        <div class="eyebrow">Privacy by design</div>
        <h1 style="font-size:84px;margin-top:20px">No cloud.<br>No account.<br><span class="accent">No subscription.</span></h1>
        <p class="sub" style="margin-top:26px;font-size:29px;width:620px">
          Your phone talks straight to your PC over your own Wi-Fi. Nothing leaves the LAN.
        </p>
        <div class="chips" style="margin-top:32px">
          <span class="chip"><span class="dot"></span>LAN-only</span>
          <span class="chip">Keystore tokens</span>
          <span class="chip">MIT</span>
        </div>
      </div>
      {footer()}
    </div>
    """


def slide_cta():
    return f"""
    <div class="stage">
      <div class="bg"></div><div class="grid"></div>
      <div class="glow" style="width:560px;height:560px;left:-120px;bottom:-160px"></div>
      {top_bar(7, 7)}
      <div style="position:absolute;z-index:5;left:72px;top:190px;width:920px">
        <div class="eyebrow">Beta · free · MIT</div>
        <h1 style="font-size:96px;margin-top:18px">Try it <span class="accent">tonight.</span></h1>
        <p class="sub" style="margin-top:22px;font-size:28px;width:760px">
          One Linux PC, one Android phone, same Wi-Fi. No account, no cloud.
        </p>
      </div>
      <div style="position:absolute;z-index:5;left:72px;top:560px;width:670px;display:grid;gap:30px">
        <div class="step"><span class="n">1</span><div><div class="t">Install on the laptop</div><div class="d mono" style="font-size:18px">git clone {REPO_URL}<br>cd PhoneDeck &amp;&amp; bash install.sh</div></div></div>
        <div class="step"><span class="n">2</span><div><div class="t">Pair the phone</div><div class="d mono" style="font-size:18px">phonedeck pair</div></div></div>
        <div class="step"><span class="n">3</span><div><div class="t">Open the address</div><div class="d">Type the printed URL into Chrome, or into the Android app.</div></div></div>
      </div>
      <div class="chips" style="position:absolute;z-index:5;left:72px;top:1082px">
        <span class="chip">KDE Plasma</span>
        <span class="chip">PipeWire</span>
        <span class="chip">Android 8+</span>
        <span class="chip">Same Wi-Fi</span>
      </div>
      <div style="position:absolute;z-index:5;right:72px;top:700px;width:250px">
        <div class="qr">{QR}</div>
        <div style="text-align:center;color:#9aa7b5;font-size:19px;margin-top:14px;line-height:1.3">Scan for the<br>source + APK</div>
      </div>
      {footer()}
    </div>
    """


def square():
    return f"""
    <div class="stage">
      <div class="bg"></div><div class="grid"></div>
      <div class="glow" style="width:520px;height:520px;right:-60px;bottom:60px"></div>
      {top_bar(1, 1)}
      <div style="position:absolute;z-index:5;left:72px;top:196px;width:660px">
        <div class="eyebrow">Open source · LAN-only</div>
        <h1 style="font-size:96px;margin-top:18px">Your phone<br>is the <span class="accent">deck.</span></h1>
        <p class="sub" style="margin-top:22px;font-size:29px;width:520px">
          A private Stream Deck-style control surface for your Linux PC.
        </p>
        <div class="chips" style="margin-top:26px">
          <span class="chip"><span class="dot"></span>No cloud</span>
          <span class="chip">MIT</span>
        </div>
      </div>
      <div class="phone" style="width:312px;height:654px;right:56px;top:396px;transform:rotate(-3deg)">
        <img src="{DECK}" alt="">
      </div>
      <div class="foot" style="bottom:44px">
        <span class="url">{REPO}</span>
      </div>
    </div>
    """


def avatar():
    return f"""
    <div class="stage" style="background:#0d1117">
      <div style="position:absolute;inset:0;background:radial-gradient(560px 560px at 50% 40%, rgba(98,168,255,.22), transparent 70%)"></div>
      <div style="position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:720px;height:720px;border-radius:50%;border:1px solid rgba(98,168,255,.28)"></div>
      <div style="position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:600px;height:600px;border-radius:50%;background:#62a8ff;color:#06121f;display:grid;place-items:center;box-shadow:0 0 120px rgba(98,168,255,.35)">
        <span style="display:block;width:330px;height:330px">{BOLT}</span>
      </div>
    </div>
    """


def reddit_banner():
    return f"""
    <div class="stage">
      <div class="bg"></div><div class="grid"></div>
      <div class="glow" style="width:420px;height:420px;right:180px;top:60px"></div>
      <div style="position:absolute;z-index:5;left:56px;top:52px;display:flex;align-items:center;gap:14px">
        <span class="mark" style="width:54px;height:54px;border-radius:16px">{BOLT}</span>
        <span style="font-size:32px;font-weight:760;letter-spacing:-.02em">PhoneDeck</span>
        <span style="margin-left:10px;padding:7px 13px;border:1px solid #2a3441;border-radius:999px;font-size:15px;font-weight:700;color:#9aa7b5">OPEN SOURCE · LAN-ONLY</span>
      </div>
      <div style="position:absolute;z-index:5;left:56px;top:140px">
        <div style="font-size:62px;font-weight:800;letter-spacing:-.045em;line-height:.95">Your phone. <span style="color:#62a8ff">The deck.</span></div>
        <div style="margin-top:12px;font-size:21px;color:#9aa7b5">A private Stream Deck-style control surface for your Linux PC.</div>
        <div style="margin-top:14px;font-size:19px;color:#62a8ff;font-weight:700">{REPO}</div>
      </div>
      <div class="focus-card" style="width:352px;height:163px;right:330px;top:34px;transform:rotate(2deg)">
        <img src="{FOCUS}" alt="">
      </div>
      <div class="phone" style="width:232px;height:489px;right:70px;top:26px;transform:rotate(-3deg);border-width:7px;border-radius:34px">
        <img src="{DECK}" alt="">
      </div>
    </div>
    """


def render(html, width, height, name):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        page.set_content(
            f"<!doctype html><html><head><meta charset='utf-8'><style>{BASE_CSS}</style></head>"
            f"<body>{html}</body></html>",
            wait_until="load",
        )
        page.wait_for_function("() => [...document.images].every((i) => i.complete && i.naturalWidth > 0)")
        path = OUT / name
        page.screenshot(path=str(path), clip={"x": 0, "y": 0, "width": width, "height": height})
        browser.close()
        print(f"{path.relative_to(ROOT)}  {width}x{height}")


def main():
    slides = [
        ("instagram-01-hook.png", slide_cover),
        ("instagram-02-what.png", slide_one_phone),
        ("instagram-03-deck.png", slide_deck),
        ("instagram-04-audio.png", slide_audio),
        ("instagram-05-telemetry.png", slide_telemetry),
        ("instagram-06-privacy.png", slide_privacy),
        ("instagram-07-cta.png", slide_cta),
    ]
    for name, fn in slides:
        render(fn(), 1080, 1350, name)

    render(square(), 1080, 1080, "square-1080.png")
    render(avatar(), 1024, 1024, "avatar-1024.png")
    render(reddit_banner(), 1920, 384, "reddit-banner-1920x384.png")


if __name__ == "__main__":
    main()
