# PhoneDeck Roadmap

## V1 — Working Foundation
- [x] Android dashboard
- [x] Media controls
- [x] Master volume control
- [x] Application launcher
- [x] Customizable button deck
- [x] LAN pairing and authentication

## V1.1 — Reliability and Polish
- [x] Git development workflow
- [x] Documentation
- [x] WebSocket heartbeat and reconnection
- [x] Action acknowledgements
- [x] Server-side device revocation
- [x] Shared media polling
- [x] Atomic installer and safe upgrades
- [x] Configuration migrations
- [x] Dependency pinning
- [x] Dark and light themes
- [x] Accessibility improvements
- [x] Improved button editor

## V2 — Advanced Controls
- [x] Soundboard
- [x] Custom macros
- [x] Advanced shortcuts (command templates, discovered apps)
- [x] System monitoring
- [x] Clipboard bridge
- [ ] Soundux integration
- [ ] Discord integration
- [ ] Remote touchpad (input capability groundwork is in place)
- [x] Per-application volume mixer

## V2.4 — Deck Feel
- [x] Real application icons resolved from desktop icon themes
- [x] Safe icon endpoint with emoji fallback
- [x] Icon selection for custom apps and buttons
- [x] Long-press drag-to-reorder deck buttons
- [x] Live button states for media and volume
- [x] Context-aware pages with best-effort active-window switching (`kdotool` on KDE Wayland; Hyprland, Sway,
      X11 adapters) — validated on a live KDE Wayland session
- [x] Custom icon upload/cropping from the phone

## V2.5 — Integrations
- [ ] OBS WebSocket: scenes, record/stream, mic mute, source visibility
- [ ] Discord mute/deafen
- [ ] Keyboard shortcut and text-snippet actions
- [x] Per-application volume mixer
- [ ] Macro timeline editor

## V2.6 — Party Mode
- [x] Audio-reactive light show from the laptop's own output monitor (`pw-cat`, 8 bands, 20 Hz over the session socket)
- [x] Bars and ambient Glow looks, with the now-playing title
- [x] Album-art background and beat-synced haptics

## V2.7 — Control Center
- [x] Advanced system monitor with live graphs
- [x] Landscape focus deck (8-column full-screen key matrix)
- [x] HP fan Auto/Max boost behind the off-by-default `thermal` capability
- [x] Audio Control Center: master volume, output device, per-app mixer and scenes
- [x] Multi-action buttons: up to 10 validated steps with per-step delays
- [ ] Manual fan duty cycle or reversal (not exposed by `hp-wmi` on this laptop)

## V2.8 — Deck Workflows
- [x] Adaptive focus grid based on key count and screen aspect
- [x] Page keys and folder-style back keys with visit history
- [x] Page duplicate/reorder and button duplicate in the editor
- [x] Shared two-state toggle keys with per-state label, icon and colour
- [x] Live display-only widget keys (clock, date, CPU, volume, now playing)
- [x] Starter decks built only from existing allowlisted apps and commands
- [x] Portable deck profile export/import (pages and buttons only)
- [x] Android keep-screen-on while the deck is open
- [x] Aura mode: a phone-side live aurora skin that reacts to laptop load and playback
- [x] App-wide haptic feedback with native Android haptics and a Settings switch
- [x] QR pairing: terminal QR from `phonedeck pair` and in-app camera scanner in the Android app
- [x] LAN discovery: UDP broadcast search from the Android connect screen
- [ ] On-device verification of the Deck portrait and Focus landscape layouts
- [ ] On-device verification of QR scanning and LAN discovery with the signed `0.2.0` release
- [x] Release the 2.8.0 server tag
- [ ] Verify the signed Android `0.2.0` release on-device and update `gh-pages`

## V3 — Product Architecture
- [x] Modular backend (thin server, registry/session split)
- [ ] Versioned API
- [ ] Plugin/action system
- [x] Automated integration tests (Python unittest suite)
- [ ] Platform adapter architecture

## V4 — Public Application
- [x] Signed Android APK/AAB release pipeline (GitHub Actions, checksums on `android-v*` tags)
- [x] Android companion app (beta WebView shell, saved laptops, Keystore tokens)
- [x] QR pairing and LAN discovery
- [ ] Demo mode for store and first-run reviewers
- [x] MIT license and privacy policy
- [ ] Store metadata (screenshots, feature graphic, Data Safety form)
- [ ] IzzyOnDroid / F-Droid listing
- [ ] Google Play closed testing (optional)
- [ ] Desktop application
- [ ] Multi-laptop profiles (the Android app already saves several addresses)
