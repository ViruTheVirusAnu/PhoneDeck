# Marketing assets

Everything here is generated from the real UI screenshots in `docs/screenshots/`, so the images match the app. Re-run
the renderers after a UI change.

## Files

| File | Size | Use |
|---|---|---|
| `banners/hero-1280x640.png` | 1280×640 | GitHub social preview, blog header |
| `banners/bold-1280x640.png` | 1280×640 | Alternative hero direction |
| `banners/features-1280x640.png` | 1280×640 | Feature overview banner |
| `banners/youtube-1280x720.png` | 1280×720 | YouTube thumbnail |
| `banners/story-1080x1920.png` | 1080×1920 | Instagram/Facebook story |
| `banners/x-header-1500x500.png` | 1500×500 | X/Twitter header, Mastodon header |
| `social/avatar-1024.png` | 1024×1024 | Profile picture everywhere |
| `social/reddit-banner-1920x384.png` | 1920×384 | Reddit profile banner |
| `social/square-1080.png` | 1080×1080 | Square feed post |
| `social/instagram-01-hook.png` | 1080×1350 | Carousel slide 1 |
| `social/instagram-02-what.png` | 1080×1350 | Carousel slide 2 |
| `social/instagram-03-deck.png` | 1080×1350 | Carousel slide 3 |
| `social/instagram-04-audio.png` | 1080×1350 | Carousel slide 4 |
| `social/instagram-05-telemetry.png` | 1080×1350 | Carousel slide 5 |
| `social/instagram-06-privacy.png` | 1080×1350 | Carousel slide 6 |
| `social/instagram-07-cta.png` | 1080×1350 | Carousel slide 7 |

Upload the carousel in numeric order. Instagram crops the first slide to a square in the grid; the phone and headline
are placed to survive that crop.

## Render

```bash
python3 -m venv /tmp/opencode/pw
/tmp/opencode/pw/bin/pip install playwright segno
/tmp/opencode/pw/bin/playwright install chromium

/tmp/opencode/pw/bin/python marketing/render_banners.py
/tmp/opencode/pw/bin/python marketing/render_social.py
```

Both scripts read `docs/screenshots/` and write next to themselves. They need `playwright` and `segno`; neither is a
runtime dependency of PhoneDeck.

## Copy

- `LAUNCH-COPY.md` — ready-to-paste Reddit, HN, Mastodon, Bluesky, X, Instagram, TikTok, YouTube, Lemmy, Discord and
  creator-outreach copy, plus reply templates.
- `ACCOUNTS.md` — handles, bios, profile setup, Reddit warm-up and account security.
- `PLAN.md` — 30-day calendar, posting times, metrics and risks.

## Before publishing

- [ ] Re-render after any UI change; the screenshots must match the current build.
- [ ] Check the GitHub social preview at 1280×640.
- [ ] Set the avatar on every account; a mismatched avatar looks like a fan account.
- [ ] Put the repo link in every bio. Instagram captions cannot contain clickable links.
- [ ] Do not use the Elgato name or logo in the assets. "Stream Deck-style" is descriptive only.
- [ ] Keep the beta label. The published APK is 0.1.0 and uses manual pairing; ship a fresh signed APK to include QR
      scanning and LAN discovery.
