"""Render the PhoneDeck launch-kit images from the real UI screenshots.

Usage:  python marketing/render_banners.py
Requires: playwright (already in requirements-dev.txt) and `playwright install chromium`.
"""

import base64
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "docs" / "screenshots"
OUT = Path(__file__).resolve().parent / "banners"
OUT.mkdir(parents=True, exist_ok=True)


def data_uri(name):
    raw = (SHOTS / name).read_bytes()
    return "data:image/png;base64," + base64.b64encode(raw).decode()


DECK = data_uri("deck.png")
DASHBOARD = data_uri("dashboard.png")
FOCUS = data_uri("deck-focus.png")
AUDIO = data_uri("audio.png")

LOGO = """
<svg viewBox="0 0 108 108" aria-hidden="true">
  <path fill="currentColor" d="M58,16 L34,58 h15 l-4,34 28,-47 h-16z"/>
</svg>
"""

CSS = """
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; background: #0d1117; }
body {
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, "Noto Sans", sans-serif;
  color: #e8edf3; -webkit-font-smoothing: antialiased;
}
.stage { position: relative; width: 100vw; height: 100vh; overflow: hidden; background: #0d1117; }
.bg {
  position: absolute; inset: 0;
  background:
    radial-gradient(900px 620px at 78% 28%, rgba(98,168,255,.20), transparent 62%),
    radial-gradient(700px 520px at 8% 104%, rgba(98,168,255,.08), transparent 62%),
    linear-gradient(135deg, #0d1117 0%, #0b0f14 100%);
}
.grid {
  position: absolute; inset: 0;
  background-image: radial-gradient(rgba(98,168,255,.16) 1px, transparent 1px);
  background-size: 26px 26px;
  mask-image: radial-gradient(ellipse at 72% 44%, black 0%, transparent 68%);
  opacity: .55;
}
.content { position: relative; z-index: 2; height: 100%; display: flex; flex-direction: column; }
.logo-row { display: flex; align-items: center; gap: 14px; font-size: 22px; font-weight: 750; letter-spacing: -.02em; }
.logo {
  width: 46px; height: 46px; border-radius: 14px; background: #62a8ff; color: #06121f;
  display: grid; place-items: center; box-shadow: 0 0 34px rgba(98,168,255,.25);
}
.logo svg { width: 30px; height: 30px; }
.eyebrow {
  color: #62a8ff; font-size: 13px; font-weight: 750; letter-spacing: .18em; text-transform: uppercase;
}
h1 { margin: 0; font-weight: 800; letter-spacing: -.05em; }
h1 .accent { color: #62a8ff; }
.sub { color: #9aa7b5; line-height: 1.38; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip {
  padding: 7px 12px; border: 1px solid #2a3441; border-radius: 999px;
  background: rgba(21,27,35,.74); font-size: 13px; font-weight: 650; color: #e8edf3;
}
.chip .dot { display: inline-block; width: 6px; height: 6px; border-radius: 50%; background: #52c58a; margin-right: 7px; vertical-align: 1px; }
.cta { display: flex; align-items: center; gap: 14px; font-size: 15px; color: #9aa7b5; }
.cta strong { color: #e8edf3; font-weight: 700; }
.cta .url { color: #62a8ff; font-weight: 700; }
.cta .arrow {
  flex: none; width: 34px; height: 34px; border-radius: 50%; background: #62a8ff; color: #06121f;
  display: grid; place-items: center; font-size: 18px; font-weight: 800;
}
.phone {
  position: absolute; z-index: 3; border: 8px solid #202a36; border-radius: 42px; background: #000;
  box-shadow: 0 40px 100px rgba(0,0,0,.62), 0 0 0 1px rgba(255,255,255,.08), 0 0 70px rgba(98,168,255,.14);
  overflow: hidden;
}
.phone img { display: block; width: 100%; height: 100%; object-fit: cover; }
.focus-shot {
  position: absolute; z-index: 1; border: 1px solid rgba(255,255,255,.12); border-radius: 18px;
  overflow: hidden; box-shadow: 0 30px 80px rgba(0,0,0,.5); opacity: .9;
}
.focus-shot img { display: block; width: 100%; height: 100%; object-fit: cover; }
.glow { position: absolute; z-index: 0; border-radius: 50%; filter: blur(80px); background: rgba(98,168,255,.22); }
.badge {
  position: absolute; z-index: 4; display: flex; align-items: center; gap: 8px;
  padding: 8px 13px; border: 1px solid #2a3441; border-radius: 999px;
  background: rgba(21,27,35,.9); font-size: 12px; font-weight: 700; color: #9aa7b5;
}
.badge .dot { width: 7px; height: 7px; border-radius: 50%; background: #52c58a; }
"""


def hero():
    return f"""
    <div class="stage hero">
      <div class="bg"></div><div class="grid"></div>
      <div class="glow" style="width:430px;height:430px;right:40px;top:170px"></div>
      <div class="focus-shot" style="width:500px;height:231px;right:18px;top:58px;transform:rotate(2.5deg)">
        <img src="{FOCUS}" alt="">
      </div>
      <div class="phone" style="width:320px;height:693px;right:78px;bottom:-120px;transform:rotate(-4deg)">
        <img src="{DECK}" alt="">
      </div>
      <div class="badge" style="right:440px;bottom:46px"><span class="dot"></span> Beta · free &amp; open source</div>
      <div class="content" style="padding:52px 64px;padding-right:620px">
        <div class="logo-row"><span class="logo">{LOGO}</span> PhoneDeck</div>
        <div class="eyebrow" style="margin-top:46px">Open source · Android + Linux</div>
        <h1 style="font-size:66px;line-height:.98;margin-top:14px">Your phone<br>is the <span class="accent">deck.</span></h1>
        <div class="sub" style="margin-top:20px;max-width:560px;font-size:21px">
          A private, open-source Stream Deck for your Linux PC. No cloud, no subscription, no extra hardware.
        </div>
        <div class="chips" style="margin-top:24px">
          <span class="chip"><span class="dot"></span>LAN-only</span>
          <span class="chip">PipeWire audio</span>
          <span class="chip">KDE + Wayland</span>
          <span class="chip">MIT</span>
        </div>
        <div class="cta" style="margin-top:auto">
          <span class="arrow">→</span>
          <span><strong class="url">github.com/ViruTheVirusAnu/PhoneDeck</strong><br>
          <span>Signed APK · Android 8+ · early beta</span></span>
        </div>
      </div>
    </div>
    """


def bold():
    return f"""
    <div class="stage bold">
      <div class="bg"></div><div class="grid"></div>
      <div class="glow" style="width:420px;height:420px;right:20px;bottom:20px"></div>
      <div class="phone" style="width:300px;height:650px;right:46px;bottom:-100px;transform:rotate(3deg)">
        <img src="{DECK}" alt="">
      </div>
      <div class="content" style="padding:52px 64px">
        <div class="logo-row"><span class="logo">{LOGO}</span> PhoneDeck</div>
        <h1 style="font-size:104px;line-height:.88;letter-spacing:-.06em;margin-top:34px;max-width:920px">
          STREAM DECK.<br><span class="accent">WITHOUT THE</span><br>EXTRA HARDWARE.
        </h1>
        <div class="sub" style="margin-top:26px;max-width:600px;font-size:20px">
          An open-source control surface for Linux. Use the phone you already own.
        </div>
        <div class="chips" style="margin-top:22px">
          <span class="chip"><span class="dot"></span>LAN-only</span>
          <span class="chip">No subscription</span>
          <span class="chip">MIT</span>
        </div>
        <div class="cta" style="margin-top:auto">
          <span class="arrow">→</span>
          <span><strong class="url">github.com/ViruTheVirusAnu/PhoneDeck</strong><br>
          <span>Deck · audio · telemetry · macros</span></span>
        </div>
      </div>
    </div>
    """


def features():
    return f"""
    <div class="stage features">
      <div class="bg"></div><div class="grid"></div>
      <div class="content" style="padding:48px 56px">
        <div style="display:flex;align-items:center;justify-content:space-between">
          <div class="logo-row"><span class="logo">{LOGO}</span> PhoneDeck</div>
          <div class="badge" style="position:static"><span class="dot"></span> Open source · LAN-only</div>
        </div>
        <h1 style="font-size:52px;line-height:1;letter-spacing:-.045em;margin-top:30px;max-width:900px">
          One phone.<br>Your whole <span class="accent">Linux desktop.</span>
        </h1>
        <div class="sub" style="margin-top:12px;font-size:18px">
          Deck, audio, telemetry and macros — without a cloud account.
        </div>
        <div style="display:grid;grid-template-columns:1.05fr 1.05fr 1.5fr;gap:18px;margin-top:auto">
          <div class="feature-card" style="height:250px">
            <img src="{DECK}" alt="" style="width:102px;height:221px;object-fit:cover;border-radius:12px;flex:none">
            <div><div class="badge" style="position:static;margin-bottom:12px">01</div>
              <div style="font-size:21px;font-weight:750">Deck</div>
              <div style="color:#9aa7b5;font-size:14px;line-height:1.4;margin-top:4px">15 keys, pages, focus mode and drag-to-reorder.</div>
            </div>
          </div>
          <div class="feature-card" style="height:250px">
            <img src="{DASHBOARD}" alt="" style="width:102px;height:221px;object-fit:cover;border-radius:12px;flex:none">
            <div><div class="badge" style="position:static;margin-bottom:12px">02</div>
              <div style="font-size:21px;font-weight:750">Telemetry</div>
              <div style="color:#9aa7b5;font-size:14px;line-height:1.4;margin-top:4px">CPU, GPU, fans, temperatures and live graphs.</div>
            </div>
          </div>
          <div class="feature-card" style="height:250px">
            <img src="{AUDIO}" alt="" style="width:100%;height:145px;object-fit:cover;border-radius:12px">
            <div style="margin-top:12px;display:flex;align-items:flex-end;justify-content:space-between;gap:12px">
              <div><div style="font-size:21px;font-weight:750">Audio</div>
                <div style="color:#9aa7b5;font-size:14px;line-height:1.4;margin-top:4px">Mixer, output switching and saved scenes.</div>
              </div>
              <div style="color:#62a8ff;font-weight:800;font-size:13px;white-space:nowrap">MIT</div>
            </div>
          </div>
        </div>
      </div>
      <style>
        .feature-card {{
          background: rgba(21,27,35,.88); border: 1px solid #2a3441; border-radius: 22px;
          padding: 14px; display: flex; gap: 14px; align-items: center;
        }}
      </style>
    </div>
    """


def youtube():
    return f"""
    <div class="stage yt">
      <div class="bg"></div><div class="grid"></div>
      <div class="glow" style="width:460px;height:460px;right:30px;bottom:10px"></div>
      <div class="phone" style="width:280px;height:606px;right:64px;bottom:-70px;transform:rotate(-3deg)">
        <img src="{DECK}" alt="">
      </div>
      <div class="content" style="padding:48px 56px">
        <div class="logo-row"><span class="logo">{LOGO}</span> PhoneDeck</div>
        <h1 style="font-size:112px;line-height:.86;letter-spacing:-.065em;margin-top:70px">
          STREAM DECK<br><span class="accent">FOR LINUX.</span>
        </h1>
        <div class="sub" style="margin-top:26px;max-width:620px;font-size:24px">
          Your old Android phone. No extra hardware.
        </div>
        <div class="chips" style="margin-top:22px">
          <span class="chip"><span class="dot"></span>Open source</span>
          <span class="chip">LAN-only</span>
          <span class="chip">Beta</span>
        </div>
        <div class="cta" style="margin-top:auto">
          <span class="arrow">→</span>
          <span><strong class="url">github.com/ViruTheVirusAnu/PhoneDeck</strong></span>
        </div>
      </div>
    </div>
    """


def story():
    return f"""
    <div class="stage story">
      <div class="bg"></div><div class="grid"></div>
      <div class="glow" style="width:620px;height:620px;left:50%;top:880px;transform:translateX(-50%)"></div>
      <div class="content" style="padding:84px 72px">
        <div class="logo-row" style="font-size:28px"><span class="logo" style="width:58px;height:58px;border-radius:18px">{LOGO}</span> PhoneDeck</div>
        <h1 style="font-size:118px;line-height:.9;letter-spacing:-.06em;margin-top:86px">Your phone.<br><span class="accent">The deck.</span></h1>
        <div class="sub" style="margin-top:26px;max-width:850px;font-size:32px">
          A private, open-source Stream Deck for your Linux PC.
        </div>
      </div>
      <div class="phone" style="width:430px;height:930px;left:50%;top:610px;transform:translateX(-50%) rotate(-1.5deg)">
        <img src="{DECK}" alt="">
      </div>
      <div style="position:absolute;z-index:5;left:72px;right:72px;bottom:96px">
        <div class="chips" style="justify-content:center">
          <span class="chip" style="padding:12px 18px;font-size:18px"><span class="dot"></span>LAN-only</span>
          <span class="chip" style="padding:12px 18px;font-size:18px">No subscription</span>
          <span class="chip" style="padding:12px 18px;font-size:18px">MIT</span>
        </div>
        <div class="cta" style="justify-content:center;margin-top:30px;font-size:23px">
          <span class="url">github.com/ViruTheVirusAnu/PhoneDeck</span>
        </div>
      </div>
    </div>
    """


def xheader():
    return f"""
    <div class="stage xheader">
      <div class="bg"></div><div class="grid"></div>
      <div class="glow" style="width:360px;height:360px;right:30px;top:80px"></div>
      <div class="focus-shot" style="width:400px;height:185px;right:16px;top:46px;transform:rotate(2deg)">
        <img src="{FOCUS}" alt="">
      </div>
      <div class="phone" style="width:250px;height:541px;right:58px;bottom:-150px;transform:rotate(-3deg)">
        <img src="{DECK}" alt="">
      </div>
      <div class="content" style="padding:40px 56px;padding-right:500px">
        <div class="logo-row"><span class="logo" style="width:40px;height:40px;border-radius:12px">{LOGO}</span> PhoneDeck</div>
        <h1 style="font-size:56px;line-height:.95;letter-spacing:-.05em;margin-top:26px">Your phone.<br><span class="accent">The deck.</span></h1>
        <div class="sub" style="margin-top:14px;max-width:520px;font-size:18px">
          A private, open-source Stream Deck for Linux. No extra hardware.
        </div>
        <div class="chips" style="margin-top:18px">
          <span class="chip"><span class="dot"></span>LAN-only</span>
          <span class="chip">MIT</span>
        </div>
        <div class="cta" style="margin-top:auto;font-size:14px">
          <span class="url">github.com/ViruTheVirusAnu/PhoneDeck</span>
        </div>
      </div>
    </div>
    """


def render(html, width, height, name):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        page.set_content(f"<!doctype html><html><head><style>{CSS}</style></head><body>{html}</body></html>",
                         wait_until="load")
        page.wait_for_function("() => [...document.images].every((img) => img.complete && img.naturalWidth > 0)")
        path = OUT / name
        page.screenshot(path=str(path), clip={"x": 0, "y": 0, "width": width, "height": height})
        browser.close()
        print(f"{path.relative_to(ROOT)}  {width}x{height}")


def main():
    for name, fn, size in [
        ("hero-1280x640.png", hero, (1280, 640)),
        ("bold-1280x640.png", bold, (1280, 640)),
        ("features-1280x640.png", features, (1280, 640)),
        ("youtube-1280x720.png", youtube, (1280, 720)),
        ("story-1080x1920.png", story, (1080, 1920)),
        ("x-header-1500x500.png", xheader, (1500, 500)),
    ]:
        html = fn()
        render(html, size[0], size[1], name)


if __name__ == "__main__":
    main()
