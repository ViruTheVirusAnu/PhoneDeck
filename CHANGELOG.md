# Changelog

All notable changes to PhoneDeck will be documented here.

## [Unreleased]

### Added
- **QR pairing.** `phonedeck pair` now prints a terminal QR code above the existing one-time code and address.
  The payload `phonedeck://pair?v=1&host=...&port=...&code=...` is encoded by a self-contained pure-Python QR
  encoder (byte mode, error-correction level M, versions 1–6, no new Python dependency). The Android connect
  screen adds **Scan QR** using CameraX `1.4.1` and ZXing core `3.5.3` with an optional `CAMERA` permission and
  on-device decoding. A scanned payload is validated strictly, confirmed with the laptop address, then loaded as
  the normalized laptop origin with `#pair=<code>`; the web pairing screen prefills the code, removes the
  fragment with `history.replaceState`, and still requires an explicit **Pair** tap. Manual entry is unchanged.
- **LAN discovery.** The laptop runs a standard-library UDP responder on port `8766` (override with
  `PHONEDECK_DISCOVERY_PORT`; `0` disables it) that answers only valid probes from local private peers. The
  Android connect screen adds **Find laptops**, lists discovered laptops, and connects only after the user taps
  one. Replies contain only the display name, port, protocol and version — never pairing codes, tokens, device
  lists or configuration. QR scanning and discovery ship in the signed Android `0.2.0` release.
- **Dynamic Deck Mode.** **Settings → Appearance → Deck style** now offers **Classic** and **Dynamic**. The choice
  is saved per phone in `localStorage`, applies to the Deck without changing its pages or buttons, and is
  independent of the colour theme — Aura and Techno keep their skin while Dynamic layers on tactile key depth. In
  Dynamic mode keys depress and spring back with directional lighting, active and execution feedback, smooth
  icon transitions, toggle and timer state changes, macro progress bars, app-launch feedback and directional page
  transitions. A presentation-only lively layer adds restrained ambient light, touch ripples and live-value
  pulses across the app. It sends nothing to the laptop, respects reduced motion, keeps Classic unchanged and
  adds no dependency or build step.
- **Expanded live widgets.** Live widget keys grow from five to 35 display-only widgets: system (CPU gauge,
  CPU activity graph, RAM, GPU, temperature, network, disk and system overview), time and productivity
  (digital, analog and world clocks, date calendar, Pomodoro, stopwatch, countdown timer), audio and media (now
  playing, album art, audio spectrum, volume gauge, media status, audio output), network and connectivity
  (network speed, Wi-Fi status, connection quality, network traffic) and custom (text, image, progress bar,
  counter, status indicator, shortcut information). Each widget has a distinct visual style and typed options
  validated by the laptop; only real telemetry or state is shown, with an explicit unavailable state otherwise.
  The audio spectrum shares a ref-counted real output-level stream with Party mode, Audio Output reads
  `/api/outputs` through a 15-second cache, and hidden or removed widgets stop updating. Existing plain widget
  actions and configs remain valid.
- **Widget follow-up: real Wi-Fi telemetry, gauge styles, timer controls and grouped picker.** System telemetry
  now includes an additive, read-only `wifi` record built from `/proc/net/wireless` and `/sys/class/net`
  (interface, connected state, derived signal quality, signal/noise dBm and link speed when reported; no scan,
  SSID, credentials or subprocess). **Wi-Fi status** shows that real link or an explicit disconnected/unavailable
  state, and **Connection quality** adds the Wi-Fi signal to sync recency. System gauges (CPU, RAM, GPU,
  temperature, disk) expose Ring, Linear and Minimal style options. Timers gain Stopwatch Lap/Reset, Countdown
  Reset and a Pomodoro Focus/Break cycle with Skip/Reset, real tap haptics and disabled-until-relevant controls.
  The widget picker is grouped by category with filter chips while keeping existing button ids and plain widget
  action/config compatibility. Browser smoke coverage now walks the remaining widget catalog and timer flows.
- **Windows and macOS compatibility.** PhoneDeck now runs on Windows and macOS without new Python dependencies while
  keeping Linux paths, commands and integrations unchanged. Config, device data and icons use the native per-user
  location (`%APPDATA%\PhoneDeck`, `~/Library/Application Support/PhoneDeck`), with platform default apps/commands,
  app discovery (Windows Start menu via PowerShell; macOS `.app` bundles), active-window page triggers (Win32
  foreground window; macOS `lsappinfo`), telemetry and battery parsers, detached launching and platform-aware
  `doctor` diagnostics. Master volume uses Core Audio on Windows and `osascript` on macOS; Windows sends system media
  keys (no now-playing metadata), while macOS controls Spotify/Music through AppleScript. Clipboard uses PowerShell on
  Windows and `pbcopy`/`pbpaste` on macOS; soundboards use `winsound`/MCI on Windows and `afplay` on macOS. Linux-only
  features — HP fan Auto/Max, PipeWire output switching and app mixer/scenes, Party mode audio reactivity/audio
  spectrum, and Wi-Fi widget telemetry — return explicit unavailable states elsewhere. UI hints are platform-neutral
  or show the unavailable reason, and README/TESTING document the support matrix. Cross-platform paths and parsers
  are covered by mocked Windows/macOS tests in `tests/test_compat.py`.

### Changed
- The web pairing screen reads only an exact `#pair=<6 digits>` fragment, prefills the one-time code and removes
  the fragment with `history.replaceState` before connecting, without ever auto-submitting or sending the
  fragment in HTTP requests. Manual entry and the existing pairing flow are unchanged.
- **Adaptive shell from fold-cover phones to desktops.** The UI now fits screens from 280 px wide: compact
  controls, a truncated brand and a five-button bottom nav keep small phones overflow-free, while short landscape
  windows switch to a left navigation rail and spacious screens widen Settings, Tools and Apps. Settings keeps its
  DOM order in two columns (**This phone | Paired devices**, then **Appearance | Connection & System**), Tools
  places **Clipboard bridge** and **App volumes** on the first row with **Soundboard** below, and the installed
  Apps list uses two columns when populated. Edit sheets stay bottom sheets on phones and dock as a right-side
  panel on wide screens while keeping inert backgrounds and Escape/focus restoration. The viewport meta now
  resizes content for the keyboard (`interactive-widget=resizes-content`), fields keep a bottom scroll margin and
  `100dvh` sheets stay scrollable. Android adds a centered `layout-w600dp` connect form. Aura, Techno and Party
  canvases follow `visualViewport` resizes, and the Deck keeps at least 44 px tiles on compact screens. No new
  WebView dependency, permission or build dependency is added.

## [2.8.0] - 2026-12-17

### Added
- README screenshots for the Dashboard, Deck, landscape focus deck, Audio Control Center, live graphs, Party mode,
  icon upload, Aura mode and Techno mode. They are captured from the fake-data browser smoke run, so no real
  telemetry, app list or audio state is published.
- Server release workflow for `v*` tags. It verifies the tag against `pyproject.toml`, `phonedeck.__version__` and
  `CHANGELOG.md`, builds a source archive, writes `SHA256SUMS.txt`, and publishes both to the GitHub Release.
- CI now runs the browser smoke test on every push and keeps its screenshots as an artifact, adds Python 3.14 to
  the unit matrix, and runs a ruff check for syntax errors, undefined names and dead imports.
- Contributor guide, issue forms and pull request template; Dependabot watches GitHub Actions, pip and Gradle.
- `PHONEDECK_HOST_NAME` overrides the laptop name shown on the phone. It defaults to the machine hostname.
- **Deck pages and folder keys.** A page key switches the phone to another page, and a back key returns through
  the pages you visited (up to 24 steps). Pages can be added, renamed, duplicated, reordered and deleted while
  editing; deleting a page also removes its buttons and any page shortcuts that pointed to it. Page keys are
  phone-side navigation only and are refused inside macros and toggles.
- **Shared two-state toggle keys.** A toggle holds two allowlisted actions, with optional per-state label, icon
  and colour. The deck starts on state 1; each press runs the other action, and the state changes only after the
  laptop accepts it. Every connected phone sees the same state. It is kept in memory, so a restart returns every
  toggle to state 1. Capability checks and "Ask before running" apply to the action that is about to run.
- **Live widget keys.** The editor offers **Clock**, **Date**, **CPU**, **Volume** and **Now playing**, and the deck
  edit bar has a **Widget** shortcut. Widgets paint live hub data directly on the key matrix, with the clock
  ticking every second, and refresh in place without rebuilding the deck. They are display-only: tapping one sends
  nothing, and the laptop refuses a forged widget press. The Essentials starter now includes clock, CPU and
  now-playing examples.
- **Aura mode.** **Aura** is the fourth theme choice, and there is also a spark in the top bar and a switch in
  **Settings → Appearance**. It turns the whole interface into a neon glass skin over a slow aurora drawn on a
  phone-side canvas. The aurora reacts to CPU load and whether the
  laptop is playing, and the scanline glass treatment covers the nav, keys, sheets and dialogs. The choice is
  remembered, reduced-motion devices get a still sky, and picking Dark or Light leaves Aura. It is presentation
  only: switching it on sends nothing to the laptop, and the server has no Aura endpoint or capability.
- **Techno mode.** **Techno** is the fifth theme choice. It replaces the whole interface with a wireframe HUD:
  chamfered buttons and keys, corner brackets on panels, uppercase telemetry labels, square neon sliders, a
  perspective circuit floor and data streams that react to CPU load and playback, plus a short **SYSTEM ONLINE**
  ignition overlay when the skin starts. It is drawn on a phone-side canvas and sends nothing to the laptop.
  Reduced-motion devices get a still wireframe with no ignition animation, and the choice is remembered.
  Telemetry tiles, the five-way theme picker, the deck header and page chips stay aligned from 360px up.
- **Haptic feedback.** Buttons, navigation tabs and deck keys give a crisp tactile tick, sliders tick while
  dragged and settle on release, and success, errors and switching Aura on use distinct patterns.
  **Settings → Appearance → Haptics** has an On/Off switch, **Light / Normal / Strong** strength that is
  remembered on the phone, and a **Preview** button. Browsers use the Vibration API; the Android shell adds the
  `VIBRATE` permission and routes haptics through its native bridge so system feedback settings still apply.
- **Starter decks and portable deck profiles.** **Deck tools** (the gear beside Focus) offers Essentials, Work
  and Play starters built only from apps and commands already allowlisted on this laptop. Export writes pages and
  buttons to JSON and strips server-generated icon URLs; import sends a profile back through the normal layout
  validation. Apps, commands, devices and pairing tokens are never included or added by a profile. Widget keys are
  portable like any other display key.
- **Adaptive focus grid.** Focus mode now chooses its column count from the key count and the screen aspect
  instead of always using eight, keeping dead slots to a minimum. For example, 13 keys become 7×2 on a landscape
  phone and 15 become 5×3. Rows stretch to fill the screen, and sparse portrait pages use larger keys.
- **Android keep screen on.** The Android overflow menu has a remembered **Keep screen on** switch. While the
  deck is open it sets `FLAG_KEEP_SCREEN_ON`; pausing the app or returning to the connect screen clears it. No
  wake-lock permission is added.
- **Album art in Party mode.** The Party overlay shows the current cover as a dimmed backdrop behind the Bars and
  Glow shows, and pulses it subtly with the bass (held still for reduced motion). The media card and Deck touch
  strip use the same cover. Phones only receive opaque same-origin `/api/art/<id>` URLs: the laptop maps the
  player's `mpris:artUrl` itself, accepting local image files or fetching public `http(s)` art with a 4 second
  timeout, 5 MB cap, signature check, three-redirect limit and a guard rejecting loopback, private and link-local
  addresses on every hop. Raw paths and external image hosts never reach the page, so the CSP stays unchanged.
- **Beat-synced haptics.** Party mode has a remembered **Beat haptics** toggle next to Bars/Glow. A small bass
  onset detector compares the low bands with a recent average, requires a real rise above a minimum level and
  enforces a ~280 ms cooldown before calling the existing `buzz("beat")` pattern, so steady loud music does not
  buzz continuously. It still respects the global Haptics switch and Light/Normal/Strong strength; no new
  permission or APK is needed.
- **Upload an icon from the phone.** The button editor and app editor gain an **Upload icon** picker: choose a
  photo, drag to reposition, zoom, and crop to a square 256×256 PNG on the phone (decoded without `blob:` URLs to
  keep the strict CSP). `POST /api/icons` accepts the PNG from a paired phone, validates signature, chunk CRCs,
  exact IEND, 1–1024 px dimensions and the 512 KB cap, then stores it content-addressed with `0600` permissions
  under the config directory and returns a `custom:<24-hex>` reference plus an opaque `/api/icons/<id>` preview
  URL. The reference is saved as `icon_ref` through the existing layout/app APIs and survives restart; **Remove**
  or editing the field falls back to the emoji or theme icon.
- Deck editor polish: duplicate a button, duplicate a page, and move pages earlier or later.

### Changed
- **Dashboard command center.** The Dashboard keeps a single column on phones, then becomes a 12-column
  bento layout on tablets and desktops: the laptop card and Party mode share a row, Cooling runs horizontally
  and Quick deck sits beside Quick apps. It gains a clearer header, status pill and summary counts, built on
  component tokens layered over the existing theme palette.
- **The Deck fills the phone.** The key matrix is sized from the real viewport instead of a fixed 4-column grid:
  portrait pages typically use 3 columns, and the landscape focus deck picks the column count that leaves the
  fewest empty slots and best matches the screen. Rows stretch to the available height; pages with too many keys
  scroll instead of squeezing the keys.
- Inside the Android app the duplicate web header is hidden, because the native toolbar already shows
  the laptop name and the menu. The web header still appears when the UI is opened in a browser.
- GitHub Actions now use the Node 24 releases instead of the deprecated Node 20 ones. Gradle setup stays on the
  last fully MIT-licensed major, and Android debug builds also run `lintDebug`.
- Testing and launch docs now match the public repository: exact test command, `android-v*` release tags, the
  browser job and the remaining on-device verification work.

### Fixed
- Screen readers now hear screen changes, connection status and error toasts through live regions. Sheets,
  dialogs and Party mode make the screen behind them inert and restore focus to the opener, and Escape closes
  Party mode. Text fields keep a visible keyboard focus ring, stale sync times turn warning-coloured, and touch
  targets reach 44px on phones across every theme, including the Techno HUD.
- The Deck header keeps its actions reachable on narrow phones. **Deck tools** is now a gear button with an
  accessible label, and the header can wrap instead of clipping the rightmost button.

## [2.7.0] - 2026-12-01

### Added
- **Advanced system monitor (2.7 Control Center, step 1).** The Dashboard now shows CPU load and thread count,
  RAM, GPU utilization and VRAM, CPU/GPU temperature, fan RPM, disk usage, live network throughput, battery
  state and uptime. NVIDIA GPUs are read through a cached `nvidia-smi` query; AMD GPUs, temperatures and fans
  come from sysfs, so there is no new Python dependency.
- Tap **Graphs** on the system card to open a live sheet with 60-sample sparklines for CPU, memory, GPU,
  temperature, network and disk. History is kept in the phone's memory only and is never uploaded.
- **Landscape focus deck (2.7 Control Center, step 2).** Tap **Focus** on the Deck to turn the phone into a
  full-screen key matrix: the top bar, bottom nav and touch strip disappear, an 8-column grid fills a landscape
  phone, and the page rail moves to the bottom. It requests fullscreen and tries to lock the orientation; if the
  browser refuses, the layout still works and the phone can be rotated manually. **Exit** restores the app.
- **Fan boost (2.7 Control Center, step 3).** A new **Cooling** card on the Dashboard shows both HP fan speeds
  and switches the laptop between **Auto** and **Max**. The write goes through a narrow root helper that accepts
  only those two fixed words; the new `thermal` permission is off by default and is granted from the laptop with
  `phonedeck allow <id> thermal`. HP's `hp-wmi` driver exposes no writable duty-cycle file on this model, so there
  is no 0–100% slider, and laptop fan direction cannot be reversed. Max is loud by design.
- `install.sh` installs `/usr/local/libexec/phonedeck-fan` and a matching sudoers rule when it detects the HP fan
  controller. This is the only sudo step; set `PHONEDECK_FAN_HELPER=0` to skip it.
- `GET /api/system/stats` now includes `cpu_name`, `cores`, `load`, `temps`, `fans`, `fan_control`, `cpu_temp`,
  `gpu_temp`, `gpu`, `net` and `disk_io`, in addition to the existing `cpu`, `ram`, `disk`, `battery` and `uptime`.
- `POST /api/fans/mode` accepts only `auto` or `max` and requires the `thermal` capability.
- **Audio Control Center (2.7 Control Center, step 4).** The Dashboard now has one **Audio** card for master
  volume, output device, per-app mixer and saved scenes. Tap the output pill to switch between the sinks
  WirePlumber reports; only a live id is accepted before `wpctl set-default` runs. **Mixer** opens the same
  per-app volume and mute controls as Tools, plus scene apply/save/delete, without leaving the Dashboard.
- `GET /api/outputs` lists live output devices and marks the default; `POST /api/outputs/default` switches to a
  currently listed sink. Both require the regular `deck` capability, because they control audio rather than
  administer the laptop.
- **Multi-action buttons (2.7 Control Center, step 5).** The deck editor now has a **Multi-action sequence**
  type: add up to 10 steps, choose media, volume, app, command or soundboard actions, set a delay before each
  one, and reorder or remove steps. The tile shows its step count, and the sequence runs in order when tapped.
  Steps are validated with the same allowlists and `button_ok` rules as ordinary buttons; nested macros are
  refused, every step's capability is checked before the sequence starts, and an existing "Ask before running"
  button still confirms before any step runs. Actions now run on a serialized per-session worker, so a long
  sequence cannot block pings or make the laptop look offline; pending work is cancelled when the phone leaves.
- **Android companion (beta).** A new `android/` Kotlin app wraps the existing UI in a locked-down WebView,
  remembers recent laptop addresses, and keeps each pairing token in the Android Keystore (AES-GCM) instead of
  plain WebView storage. It stays LAN-only and blocks navigation away from the paired laptop. CI builds a debug
  APK and publishes a signed release APK/AAB plus SHA-256 checksums on `android-v*` tags; Obtainium and
  IzzyOnDroid are the intended distribution paths. The Python suite now also checks the Android scaffolding for
  drift.
- **MIT license.** `LICENSE`, `pyproject.toml`, the README and the Android docs now name MIT, which also unblocks
  an IzzyOnDroid listing.

### Fixed
- The Android shell now applies the status bar, display cutout and navigation bar insets, so the toolbar and the
  deck no longer sit under the system UI on Android 15 (edge-to-edge), and the keyboard no longer covers the
  bottom of the screen.
- The user service no longer sets `NoNewPrivileges=true`; that flag blocked the narrowly scoped fan helper from
  using its NOPASSWD sudoers rule. Re-run `install.sh` to update an existing unit.
- Renaming or deleting a custom app or command now also rewrites or prunes matching multi-action steps. A deleted
  target removes only that step; a sequence with no steps left is removed with its button, so no dangling
  reference can remain in the deck.

## [2.6.0]

### Added
- **Party mode:** a full-screen light show on the phone that reacts to the laptop's real audio output. The
  laptop records the monitor of the default sink with `pw-cat`, turns it into 8 frequency bands with a
  Goertzel filter bank, and streams them over the existing session socket at 20 Hz. The phone only draws a
  canvas: no microphone permission, and no audio ever leaves the laptop.
- Two looks: **Bars** (radial spectrum plus a pulsing orb) and **Glow** (ambient light). Both follow the beat
  and show the now-playing title.
- Capture is ref-counted across phones and stops 8 seconds after the last one leaves, so rotating the phone or
  briefly losing the connection does not restart it. When capture is impossible the phone is told exactly why
  (`pw-cat` missing, no output monitor found).

### Changed
- `phonedeck doctor` now reports whether `pw-cat` is available for Party mode.
- **The Deck now feels like hardware.** A dense 4-column key matrix (5 on small tablets, 6 on wide screens),
  square keys with inset depth and physical press feedback, a numbered page rail, a compact page header, and a
  Stream Deck+ style touch strip for now-playing and master volume. The page editor is compact too, so more
  keys fit on screen.

### Fixed
- The first connection no longer sits on "Connecting…" while icon themes are scanned. The theme search is
  bounded to the current theme and the usual fallbacks, the public view is warmed at startup, and the `ready`
  payload is built off the event loop so other requests stay responsive.

## [2.5.1]

### Added
- Mixer scenes: save the current per-app mix under a name ("Gaming", "Movie night") and re-apply it with one
  tap. Scenes are stored in `config.json` by app name, so they survive restarts and stream-id changes, and are
  included in config backups. Saving, applying and deleting are separate permissions (`manage` to write,
  `deck` to apply).
- **Solo** on each mixer row: unmute that app and mute every other one.
- **Mute all / Unmute all** for the whole mixer.
- `GET /api/mixer` now reports which PipeWire tools are missing (`tools` and `reason`), and the Tools screen
  shows that instead of a generic "unavailable" card.

### Fixed
- Mixer sliders no longer snap back: a change is applied optimistically and the value reported by the poll is
  ignored for that app for a moment, instead of immediately re-reading and overwriting the slider.
- The 3 s refresh can no longer move a slider while a finger is on it, and it no longer rebuilds the screen
  under the user (which could also disturb the clipboard textarea or a scene name being typed).
- The stream list is cached for under a second, so one change no longer runs `pw-dump` twice and rapid polls do
  not spawn a process each time.
- The mixer rows now lay out correctly on a phone: slider on its own line, Mute and Solo reachable.

## [2.5.0]

### Added
- Per-app volume mixer on the Tools screen: one slider and mute button for every app currently playing audio
  (PipeWire `pw-dump` supplies the list, `wpctl` applies changes). A stream id is validated against the live list
  before anything is changed, so a phone can only address a stream that is playing; routing and other nodes are
  never touched. The list is only read while the Tools screen is open.

## [2.4.2]

### Added
- `phonedeck doctor` now reports whether a clipboard tool (`wl-copy`, `xclip` or `xsel`) is present, with the
  package to install when it is missing.

### Changed
- The state hub only queries the focused window when at least one deck page has triggers, so installs that never
  use context pages start no helper process while a phone is connected.

## [2.4.1]

### Fixed
- **Desktop mouse pointer hijacked on KDE Wayland while a phone was connected.** The active-window poller
  called `org.kde.KWin.queryWindowInfo`, which is not a query: KWin turns the pointer into a targeting
  reticule and waits for a click before replying. Because the state hub polls every 1.5 s while a phone is
  connected, the cursor stayed in selection mode and clicks were swallowed. KDE Wayland detection now uses
  only the optional `kdotool` helper, and `activewindow.py` refuses interactive KWin methods outright.
  `phonedeck doctor` now reports whether context-page detection has a usable source.

## [2.4.0]

### Added
- Real application icons on the deck and in the Apps screen. Icons are resolved from the desktop's icon theme
  (including Breeze, Papirus, hicolor, Flatpak, Snap and Nix exports), cached by content, and served through
  opaque, LAN-only `/api/icons/<id>` URLs. Emoji remain as the fallback.
- Discovered apps now carry their `.desktop` `Icon=` value; one-click **Add** persists it, and the app/button editors
  accept a theme icon name or an absolute image path.
- Drag-to-reorder in the deck editor: long-press a button, drag it over another, and release. The existing
  move-earlier/move-later buttons remain for keyboard and screen-reader use.
- Live deck states: the play/pause button shows when media is playing, mute shows when the output is muted, and
  volume buttons display the current level. Buttons update from the shared state hub without a full reload.
- Context-aware pages: give a page app/window triggers and it switches when the focused app changes. Adapters are
  best-effort and read-only: `kdotool` on KDE Wayland, plus Hyprland, Sway and X11 tools. (2.4.1 removed the
  KWin D-Bus path, which took over the mouse pointer.) Manual page chips keep working when no adapter is
  available.

### Fixed / hardened
- Icon serving only returns files that were resolved from a known icon lookup or an explicit local path; the id is
  content-derived and never accepts a caller-supplied path. SVG/PNG/WebP/JPEG/GIF are supported; XPM is skipped.
- Deck tiles no longer start a native image drag on touch, which previously cancelled long-press reordering.

## [2.3.0]

### Added
- Tools screen: two-way clipboard bridge with the desktop (needs the `input` capability) and a soundboard for
  discovered audio clips.
- System telemetry card on the dashboard, with a live/stale/offline indicator.
- Apps/Commands manager with discovered apps, command templates, editing and manager-only controls.
- One-click add for discovered apps, a rescan button, hidden-app toggle, and "not found" badges. Discovery now scans
  nested, Flatpak, Snap and Nix application directories and exposes every `.desktop` entry instead of dropping
  entries whose executable is not on the server's PATH.
- Capability changes now propagate live: granting `manage` or `input` updates the open phone without reconnecting.
- Macro actions and sound actions in the registry and deck editor, with per-step capability checks.
- Config backups/restore endpoints and a durable, collision-free config writer.
- Pinned `requirements.lock` and `requirements-dev.txt`; installer prefers the lock file.

### Fixed / hardened
- Discovered applications can be rescanned from the phone instead of requiring a server restart.
- "Ask before running" is now enforced for direct messages and macros, not just deck button presses.
- Discovered apps and command templates require `manage`; arbitrary filesystem paths are no longer valid sound ids.
- Restore validates imported configs before writing them; malformed payloads return HTTP 400.
- Uvicorn ignores forwarded headers, so a LAN client cannot spoof loopback to reach the local admin API.
- CSP now allows only same-origin WebSockets and local/data images.
- Paired device ids are 64-bit; device files are shape-checked and tightened to `0600` on load.
- WebSocket connections have a connect timeout, safe JSON parsing, validated heartbeat values, per-phone and global
  socket caps, and a full state reset on unpair; modals close on unpair/back navigation.
- Sheets clean up their timers/listeners when replaced; bus handler errors are isolated.
- Volume sliders keep drag state per card; album art URLs are scheme-restricted.
- Installer rollback now also covers `enable --now` failures and restores the service unit and helper.

### Security & Hardening
- Added comprehensive `SECURITY.md` detailing the threat model, execution invariants, and developer/AI guidelines.
- Configured hardened HTTP security headers (`Content-Security-Policy`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`) in `server.py`.
- Mitigated pairing denial-of-service in `auth.py` by separating individual IP throttling (`MAX_BAD_PER_IP = 5`) from the global code burn threshold (`MAX_BAD_PER_CODE = 15`).
- Added automated test coverage in `tests/test_server_glue.py` for security headers.

### Added
- Documentation and development workflow improvements.

## [1.0.0] - 2026-11-02

### Added
- Initial PhoneDeck V1 release.
- Android dashboard.
- Media and volume controls.
- Application launcher.
- Customizable button deck.
- LAN pairing and authentication.
