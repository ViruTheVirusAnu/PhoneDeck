# PhoneDeck launch copy

Ready-to-paste posts. Keep the tone honest: this is a beta, it is Linux-only, and it is not trying to replace
KDE Connect. Adjust the first line of each post so it sounds like you, not a press release.

Canonical links:

- Repo: <https://github.com/ViruTheVirusAnu/PhoneDeck>
- Android release: <https://github.com/ViruTheVirusAnu/PhoneDeck/releases/tag/android-v0.1.0>
- Screenshots: `docs/screenshots/`
- Social images: `marketing/social/`
- Banners: `marketing/banners/`

---

## Boilerplate (use everywhere)

**One-liner:** Your Android phone as a Stream Deck-style control surface for your Linux PC.

**Short description:** PhoneDeck is an open-source, LAN-only control panel for Linux. It runs a small service on your
PC and serves a touch UI to your phone: a 15-key deck with pages and focus mode, an audio mixer with scenes, live
telemetry, app launching, macros, a soundboard and a clipboard bridge. No cloud, no account, no subscription.

**Long description:** PhoneDeck turns a spare Android phone into a touch control surface for a Linux desktop. The
laptop runs a FastAPI service; the phone connects over the local network and gets a deck of buttons, an audio control
center, live CPU/GPU/temperature graphs, app and command launchers, multi-action macros, a soundboard and a clipboard
bridge. Paired devices start with deck access only; the laptop grants `manage`, `input` and `thermal` explicitly. The
phone sends fixed action descriptors, never shell text. Built for CachyOS/KDE Plasma/Wayland/PipeWire, MIT licensed,
currently in beta.

**Beta caveats (always mention):**

- Android 8.0+ companion app; the web UI also works in mobile Chrome (Safari is untested).
- The PC side is Linux (developed on CachyOS, KDE Plasma, Wayland, PipeWire).
- Pairing: run `phonedeck pair`, then scan the QR (fresh build) or type the address and code. QR pairing and LAN
  discovery are in the source tree; the published `0.1.0` APK still uses manual entry.
- iOS has no companion app; the web UI should work in Safari, but it is untested.
- Not affiliated with Elgato or Stream Deck.

---

## Reddit

Reddit is the highest-upside and highest-risk channel. Read each subreddit's self-promotion rules first. Many require
account age/karma, forbid direct links from new accounts, or require a flair. Post the write-up and screenshots, then
add the link in a comment if the rules prefer that. Never post the same text to five subs in ten minutes.

### r/cachyos

**Title:** I built a phone control deck for CachyOS + KDE (open source, LAN-only)

**Body:**

I wanted a Stream Deck but didn't want another device on the desk, so I built PhoneDeck around the phone I already
have. It runs a small FastAPI service on the laptop and serves a touch UI over the LAN.

What works on CachyOS/KDE Wayland:

- 15-key deck with pages, drag-to-reorder and an adaptive landscape focus mode
- app launching through an allowlist, multi-action macros, soundboard
- PipeWire audio: master volume, output switching, per-app mixer and saved scenes
- live CPU/memory/temperature/network/disk graphs
- HP fan Auto/Max on supported laptops (optional helper)
- party mode that reacts to the laptop's audio

The security model is the part I care about: the phone sends button IDs and fixed action descriptors, never shell
text. Paired devices start with deck-only access; `manage`, `input` and `thermal` are granted from the laptop.

It's beta. Pairing in the published `0.1.0` APK is manual (run `phonedeck pair`, type the address); QR scanning and LAN
discovery are in the source tree for the next signed APK. Context pages need the optional `kdotool`.
I'd especially like feedback from other CachyOS/KDE users on the deck layout and audio mixer.

Source, screenshots and the signed APK: https://github.com/ViruTheVirusAnu/PhoneDeck

### r/kde

**Title:** PhoneDeck: a phone-based deck for KDE Plasma (Wayland + PipeWire, beta)

**Body:**

I built an open-source control surface that uses an Android phone as the display. The laptop side is a Python
service; the phone side is a web UI (plus an optional Kotlin shell).

KDE-specific bits:

- MPRIS through `playerctl`
- PipeWire through `wpctl` / `pw-dump` for volume, outputs, app streams and scenes
- context pages use `kdotool` to switch the deck when a chosen app is focused
- user service through systemd, no root except the optional HP fan helper
- apps are launched through an allowlist, not arbitrary commands

The deck is 15 keys in portrait and fills the screen in adaptive landscape focus mode. I'm still tuning the layout on
real phones, so feedback from KDE users would help.

MIT, beta, LAN-only. https://github.com/ViruTheVirusAnu/PhoneDeck

### r/linux

**Title:** I turned an old Android phone into a Stream Deck for Linux

**Body:**

My spare phone was sitting in a drawer, so I made it useful: PhoneDeck serves a control UI from the Linux PC and the
phone talks to it over Wi-Fi.

- Deck with pages, focus mode, drag-to-reorder, multi-action buttons
- Audio Control Center: master volume, output device, per-app mixer, scenes
- Live telemetry graphs and optional HP fan control
- App/command launcher with an allowlist, soundboard, clipboard bridge, party mode
- No cloud, no account, no analytics; pairing tokens are stored in the Android Keystore

It is deliberately boring on security: the phone never sends shell text. It sends action IDs, and the laptop checks
them against its own capabilities and allowlists.

Beta caveats: Linux-only PC side, the published APK still uses manual pairing (QR scan and LAN discovery are in the
source tree for the next signed APK), KDE/Wayland is the best-supported desktop. The Android app
is a signed APK; the web UI also runs in Chrome.

Happy to answer questions about the architecture or the audio/telemetry side. Source:
https://github.com/ViruTheVirusAnu/PhoneDeck

### r/ArchLinux

**Title:** PhoneDeck – a LAN-only phone control panel for Arch/KDE (beta, MIT)

**Body:**

Sharing a project I've been using on Arch/CachyOS. It turns an Android phone into a touch deck for the desktop.

Install path is intentionally simple: `bash install.sh` stages a private venv, installs a systemd user service and
starts it. `phonedeck pair` prints a one-time code and the LAN address.

Dependencies are the usual suspects: `playerctl`, PipeWire tools, optional `wl-clipboard` and `kdotool`. The optional
HP fan helper needs sudo once.

What I'd like from Arch users: packaging feedback (PKGBUILD? AUR?), and whether the systemd service behaves on your
setup. I'm not packaging it yet because I want the beta to settle first.

Source: https://github.com/ViruTheVirusAnu/PhoneDeck

### r/selfhosted

**Title:** PhoneDeck – a LAN-only control panel for your Linux PC (no cloud, no account)

**Body:**

Most "phone as a remote" apps want an account and a relay. PhoneDeck doesn't: the laptop serves the UI directly on
your LAN, and the phone connects to it.

- Pairing code + hashed device tokens; Android Keystore for the companion app
- Explicit capabilities per device (`deck`, `manage`, `input`, `thermal`)
- Fixed action descriptors, allowlisted apps, no arbitrary shell input
- systemd user service, JSON config under `~/.config/phonedeck`
- MIT, Python + vanilla JS, no external services

It's not a remote desktop and not a KDE Connect replacement. It's a dedicated deck: buttons, audio mixer, telemetry,
macros and a soundboard.

Beta, Linux PC required. Source and screenshots: https://github.com/ViruTheVirusAnu/PhoneDeck

### r/AndroidApps

**Title:** [Beta] PhoneDeck – control your Linux PC from an Android phone (open source, LAN-only)

**Body:**

PhoneDeck is an Android companion + Linux service that turns your phone into a control surface for your PC.

App side:

- saves laptop addresses, reconnects to the last one
- pairing token in the Android Keystore
- fullscreen WebView shell, edge-to-edge, Android 8.0+
- signed APK, no ads, no trackers, no account

PC side (required):

- Linux, ideally KDE Plasma + Wayland + PipeWire
- Python 3.10+ service, installed with `bash install.sh`
- deck, audio mixer, telemetry, app launcher, macros, soundboard

It is beta and the PC side is Linux-only. If you only want to try the UI, the same web app runs in Chrome; the APK
adds address management and Keystore-backed tokens.

APK: https://github.com/ViruTheVirusAnu/PhoneDeck/releases/tag/android-v0.1.0
Source: https://github.com/ViruTheVirusAnu/PhoneDeck

### r/opensource

**Title:** PhoneDeck: MIT-licensed phone control surface for Linux – feedback wanted

**Body:**

I've been building PhoneDeck in the open: a phone UI + Linux service for deck buttons, audio mixing, telemetry and
macros. MIT, Python/FastAPI + vanilla JS, Kotlin WebView shell for Android.

Things I'd love help with:

- packaging (AUR/PKGBUILD, Flatpak for the server?)
- testing on other desktops (GNOME, Sway, X11)
- accessibility and layout on small/large phones
- docs and onboarding for non-KDE users

The security model is documented in `SECURITY.md`: explicit capabilities, fixed descriptors, no shell text from the
phone. The test suite is 300+ tests and CI runs the browser smoke suite.

Repo: https://github.com/ViruTheVirusAnu/PhoneDeck

### r/linuxquestions / r/linux4noobs (only if answering a relevant thread)

Do not start a promo thread here. When someone asks "phone as a Stream Deck on Linux?", answer the question first,
mention PhoneDeck as one option, and disclose that you built it.

---

## Hacker News

**Title:** Show HN: PhoneDeck – use an old Android phone as a Stream Deck for Linux

**First comment (post immediately):**

Author here. I wanted a hardware deck without buying more hardware, so the phone became the display and the Linux PC
does the work.

How it works: a FastAPI service on the PC serves the UI and a WebSocket. The phone sends fixed action IDs, not shell
commands. The laptop validates each action against its own allowlist and per-device capabilities. Paired devices start
with deck access only; `manage`, `input` and `thermal` are opt-in.

What's in the beta: 15-key deck with pages and landscape focus mode, PipeWire mixer with scenes, live telemetry, app
launcher, multi-action macros, soundboard, clipboard bridge, party mode, optional HP fan control.

Caveats: Linux-only server, KDE/Wayland is the best-tested path, the published APK still uses manual pairing
(QR scan and LAN discovery are built from source for the next signed APK), Android app is a WebView shell. MIT licensed.

Happy to answer questions about the audio/telemetry implementation or the security model.

---

## Mastodon

**Post 1:**

Your old Android phone can be a Stream Deck for your Linux PC. 🎛️

PhoneDeck is open source, LAN-only, and free: 15 keys, pages, focus mode, an audio mixer, live telemetry and macros.
No cloud, no account, no subscription.

Beta, MIT. https://github.com/ViruTheVirusAnu/PhoneDeck

**Post 2:**

The PC side is a small FastAPI service. The phone gets a touch UI over your own Wi-Fi.

Audio: PipeWire master volume, output switching, per-app mixer and scenes.
Telemetry: CPU, memory, temperature, network, disk.
Deck: apps, media, volume, multi-action macros, sounds.

**Post 3:**

Security model: paired devices start with deck-only access. The phone sends fixed action descriptors, never shell
text. `manage`, `input` and `thermal` are granted explicitly from the laptop.

Built for CachyOS/KDE/Wayland, but the UI is just a web app. Feedback welcome.

---

## Bluesky

Your old Android phone can be a Stream Deck for your Linux PC.

PhoneDeck: open source, LAN-only, no cloud or subscription. 15 keys, pages, focus mode, audio mixer, live telemetry.

Beta, MIT. github.com/ViruTheVirusAnu/PhoneDeck

---

## X / Twitter thread

**1/**

Your old Android phone can be a Stream Deck for your Linux PC.

PhoneDeck is open source, LAN-only, and free. No cloud. No account. No subscription.

Beta, MIT. 🧵

**2/**

The laptop runs a small FastAPI service. The phone opens a touch UI over Wi-Fi.

15 keys, pages, drag-to-reorder, and an adaptive landscape focus mode.

**3/**

Audio Control Center: master volume, output switching, per-app mixer and saved scenes — without alt-tabbing.

**4/**

Live telemetry: CPU, memory, temperature, network, disk. Optional HP fan Auto/Max.

Plus app launching, multi-action macros, a soundboard and a clipboard bridge.

**5/**

Security: paired devices start with deck-only access. The phone sends fixed action IDs, never shell text.

Built for CachyOS/KDE/Wayland. MIT.

github.com/ViruTheVirusAnu/PhoneDeck

---

## Instagram

**Carousel:** `marketing/social/instagram-01-hook.png` … `instagram-07-cta.png`

**Caption:**

Your phone is the deck. 🎛️

PhoneDeck turns an Android phone into a control surface for a Linux PC: 15 keys, pages, focus mode, an audio mixer,
live telemetry and macros — over your own Wi-Fi.

No cloud. No account. No subscription. Open source, MIT.

Beta. Link in bio for the source and the signed APK.

**Hashtags (first comment):**

#linux #kde #opensource #foss #streamdeck #selfhosted #android #archlinux #cachyos #pipewire #linuxdesktop
#techtok

Use 8–12, not all 30. Rotate them between posts.

**Story:**

Share slide 1 with a "Swipe up / link" sticker to the repo. Add a poll: "Would you use your old phone as a deck?"
Yes / Already do / No.

---

## TikTok / Reels / Shorts (30 seconds)

**Hook (0–3s):** "This is a $0 Stream Deck. It's the phone in your pocket."

**Shot list:**

1. 0–3s: phone on desk next to laptop, tap a key, app opens on the laptop. Text: "old phone → deck".
2. 3–8s: swipe through pages, tap Focus, rotate to landscape.
3. 8–14s: audio mixer: drag master volume, switch output, open the app mixer.
4. 14–20s: graphs and fan control.
5. 20–26s: party mode / soundboard, one quick reaction.
6. 26–30s: repo URL on screen. "Open source. LAN-only. Beta."

**Caption:** "Your old Android phone can be a Stream Deck for your Linux PC. Open source, LAN-only, no subscription.
Beta — link in bio. #linux #opensource #streamdeck #android"

**Rules:** film the phone and laptop in the same shot; show a real tap causing a real change. No fake UI.

**Preview asset:** `marketing/demo/phonedeck-demo-1080x1920.mp4` is a 35s silent UI preview recorded
against the fake backend. It is labelled `SIMULATED LINUX DESKTOP` on screen, so it is safe to post as a
labelled teaser while you set up accounts. For the launch, record the real phone and laptop; replace the
preview, keep the captions, and use `marketing/demo/poster.jpg` as the cover.

---

## YouTube

**Title:** I turned an old phone into a Stream Deck for Linux (open source)

**Description:**

PhoneDeck is an open-source, LAN-only control surface for Linux. In this video I set it up on CachyOS/KDE and use an
old Android phone as the deck: buttons, pages, focus mode, audio mixer, telemetry and macros.

Chapters:
00:00 What it is
00:40 Install on the laptop
01:30 Pair the phone
02:20 Deck and focus mode
03:30 Audio Control Center
04:30 Telemetry and fan control
05:20 Security model
06:00 What's next

Repo: https://github.com/ViruTheVirusAnu/PhoneDeck
APK: https://github.com/ViruTheVirusAnu/PhoneDeck/releases/tag/android-v0.1.0
MIT. Beta. Not affiliated with Elgato.

---

## Lemmy

Post to the relevant community (e.g. `!linux@lemmy.ml`, `!opensource@lemmy.ml`, `!selfhosted@lemmy.world`) with the
same body as the Reddit r/linux or r/selfhosted post. Read the community rules; some require a flair or forbid
self-promotion.

---

## Discord / Matrix

Keep it short and only post where self-promotion is allowed:

> I built PhoneDeck, an open-source phone control surface for Linux: deck, audio mixer, telemetry, macros, LAN-only.
> Beta, MIT. If you have a spare Android phone and a KDE/Wayland box, I'd love feedback:
> https://github.com/ViruTheVirusAnu/PhoneDeck

---

## Creator outreach (email / DM)

**Subject:** PhoneDeck — an open-source phone deck for Linux (beta)

Hi [name],

I watch [specific video] and thought your audience might like this: PhoneDeck turns an old Android phone into a
Stream Deck-style control surface for Linux. It's open source, LAN-only, and free — no cloud or subscription.

It runs a small service on the PC and serves a touch UI to the phone: 15-key deck, pages, focus mode, PipeWire mixer,
live telemetry and macros. Beta, MIT, signed APK.

Repo + screenshots: https://github.com/ViruTheVirusAnu/PhoneDeck

If it's useful, I can send a short demo clip and a test key. No obligation, and no affiliate deal.

Thanks,
[your name]

Personalize every email. Do not mass-BCC.

---

## AlternativeTo

**Name:** PhoneDeck

**Tagline:** Turn an Android phone into a control surface for Linux.

**Description:** Open-source, LAN-only control panel for Linux. Deck buttons, pages, focus mode, PipeWire audio mixer,
live telemetry, app launcher, macros, soundboard and clipboard bridge. No cloud, no account. MIT.

**Alternatives to:** Stream Deck, Touch Portal, Deckboard, KDE Connect (partially)

**Platforms:** Linux, Android

---

## Product Hunt (later)

**Tagline:** Your phone is the Stream Deck for your Linux PC.

**Description:** PhoneDeck is an open-source control surface for Linux. Use an Android phone as a 15-key deck with
pages and focus mode, a PipeWire audio mixer, live telemetry, macros and a soundboard. LAN-only, no account, MIT.

**First comment:** Why I built it, what works today, beta caveats, and a direct link to the repo. Ask for feedback on
the deck layout and audio mixer.

---

## Reply templates

**"Why not KDE Connect?"**
KDE Connect is great for notifications, file transfer and remote input. PhoneDeck is a dedicated, always-on deck:
pages of buttons, app launching, audio scenes, telemetry and macros. They complement each other; I use both.

**"Why not just open the web page?"**
You can. The Android app adds saved addresses, reconnect-on-launch and Keystore-backed tokens. The UI is the same.

**"Is it secure?"**
LAN-only by design. Pairing uses a one-time code; device tokens are hashed on the server and stored in the Android
Keystore. Paired devices start with deck-only access. The phone sends fixed action IDs, never shell text, and the
laptop checks every action against its allowlists and capabilities. Details in `SECURITY.md`.

**"iOS?"**
The web UI should work in Safari, but it is untested. There is no iOS companion app yet; the Android app is a
WebView shell, so iOS is mostly a packaging problem, not a protocol problem.

**"Windows/macOS?"**
No. The server is Linux-specific (PipeWire, MPRIS, systemd, KDE/Wayland helpers). A portable core is possible, but it
is not on the roadmap yet.

**"Does it work on GNOME/Sway/X11?"**
The web UI and deck do; audio and context-page features are best tested on KDE/Wayland + PipeWire. Reports welcome.

**"Stream Deck trademark?"**
PhoneDeck is not affiliated with Elgato. "Stream Deck-style" is used descriptively only.

**"Price?"**
Free and MIT. No paid tier, no telemetry, no account.
