# PhoneDeck demo video

`phonedeck-demo-1080x1920.mp4` — **35.6 s, 1080×1920 (9:16), H.264, silent.**
`poster.jpg` — cover frame from the deck section.

This is a **UI preview recorded against the fake backend** used by `tests/browser/smoke_ui.py`.
The video says `UI PREVIEW · SIMULATED LINUX DESKTOP` under the phone throughout. It shows the
real web UI and real interactions, but the telemetry, apps and audio streams are simulated. Do not
present it as a live capture of a real PC.

Use it for account setup, dry runs, and a labelled teaser. The main launch video should be filmed on
the real phone and laptop, following the shot list in `marketing/LAUNCH-COPY.md` ("TikTok / Reels /
Shorts"). Keep this version's captions and end card if they work.

## Timeline

| Time | Shot |
|---|---|
| 0:00–0:02 | Title: PhoneDeck — "Your PC. In your hand." |
| 0:02–0:06 | Dashboard, live telemetry cards, cooling |
| 0:06–0:10 | Deck: Volume up ×2, Mute, action checks |
| 0:10–0:16 | Audio card and per-app mixer, Firefox slider + Music mute |
| 0:16–0:21 | System graphs: CPU, memory, temperature, network |
| 0:21–0:27 | Party mode reacting to the simulated monitor capture |
| 0:27–0:30 | Apps & Commands list |
| 0:30–0:31 | Closing deck shot |
| 0:31–0:36 | End card: repo, MIT, no cloud/account |

## Posting

- Add licensed music in the platform's editor. The file is intentionally silent so it works on mute
  and does not carry a copyright claim.
- Use `poster.jpg` as the Reels/Shorts cover.
- Keep the `UI PREVIEW` label. If you replace the footage with a real capture, remove the label.
- YouTube Shorts, Reels and TikTok all accept 1080×1920. The file is under 4 MB, so it uploads fast.

## Rebuild

Requirements: the Playwright venv from the smoke test and `ffmpeg`.

```sh
python marketing/record_demo.py
```

The recorder:

1. starts the same fake backend as `tests/browser/smoke_ui.py` in a temp directory;
2. serves `marketing/demo/ad.html` from the app's own origin and frames the app;
3. strips `X-Frame-Options` for the framed document and disables Chromium local-network checks
   **in the recorder browser only**;
4. drives the UI with Playwright at 1080×1920 and writes the MP4 + poster with ffmpeg.

Edit `marketing/demo/ad.html` for captions, timing copy or the end card. The driver and timing live
in `marketing/record_demo.py`.

The fake backend means no real apps launch, no audio plays and no host settings are touched.
