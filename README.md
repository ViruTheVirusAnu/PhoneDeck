# PhoneDeck

Your Android phone as a touchscreen control panel for a desktop PC: Linux (built for CachyOS, KDE Plasma, Wayland,
PipeWire), Windows or macOS.

The Control Center adds live telemetry with graphs, an adaptive landscape focus deck, an Audio Control Center
(master volume everywhere; on Linux also PipeWire output switching, app mixer and scenes) and safe HP fan Auto/Max
control on supported Linux laptops. The deck also has page and folder keys, shared two-state toggles, 35 live
widget keys, starter decks and portable deck profiles; deck keys can switch between **Dynamic Deck Mode** for
tactile hardware feel or stay in the calm **Classic** style. **Party mode** shows the now-playing album art behind
its light show and can pulse the phone with beat-synced haptics, and buttons or apps can use an icon cropped and
uploaded from the phone. **Aura mode** repaints the whole interface as a live aurora that reacts to laptop load and
playback; **Techno mode** turns it into a wireframe HUD with an animated circuit floor, angular controls and an
ignition sequence. Both sit on top of the multi-screen phone app, Apps/Commands manager, device capabilities,
discovered apps, command templates, soundboard, macros, backups and clipboard bridge. Everything stays on your LAN.

## Platform support

Linux keeps the original full integration set. Windows and macOS use native tools and APIs with no new Python
dependencies; features that depend on Linux PipeWire or HP hardware report an explicit **Unavailable** state
instead of failing silently or faking data.

| Feature | Linux | Windows | macOS |
|---|---|---|---|
| Core UI, pairing, decks, apps, commands, widgets, macros, backups | Yes | Yes | Yes |
| Master volume | `wpctl` (PipeWire) | Windows Core Audio | `osascript` |
| Media controls | `playerctl` / MPRIS with metadata and art | System media keys (play/pause/next/previous/stop; no metadata or album art) | AppleScript for a running Spotify or Music app (Spotify art supported) |
| Clipboard | `wl-copy`/`wl-paste`, `xclip` or `xsel` | PowerShell `Set-Clipboard`/`Get-Clipboard` | `pbcopy`/`pbpaste` |
| Soundboard | `paplay`, `pw-cat` or `aplay` | `winsound` for WAV, Windows MCI for other formats | `afplay` |
| Installed app discovery | XDG `.desktop` + Flatpak/Snap/Nix | Start menu via PowerShell `Get-StartApps` | `/Applications`, `~/Applications` and system Utilities `.app` bundles |
| Context page triggers | `kdotool`, Hyprland, Sway, X11 tools | Win32 foreground window (exe/class/title) | `lsappinfo` frontmost app name |
| System telemetry | `/proc`, `/sys`, `hwmon` | Win32 APIs, `netstat -e` | `sysctl`, `vm_stat`, `pmset`, `netstat -ib` |
| Output switching, app mixer and scenes | PipeWire / WirePlumber | Unavailable | Unavailable |
| Party mode audio reactivity and audio spectrum | `pw-cat` output monitor | Unavailable | Unavailable |
| Wi-Fi widget telemetry | `/proc/net/wireless` + `/sys/class/net` | Unavailable | Unavailable |
| HP fan Auto/Max | Supported HP laptops with the helper | Unavailable | Unavailable |
| Installer / user service | `install.sh` + systemd user unit | Manual startup | Manual startup |

## Screenshots

Captured by the browser smoke suite with fake telemetry and audio. Phone shots use a 390×844 viewport; the focus
deck is landscape and the Audio card is a close-up.

The UI adapts from 280 px fold-cover phones to tablets and desktops: compact phones keep the five-button bottom
nav, short landscape windows use a left rail, and spacious screens widen Dashboard, Settings, Tools and Apps.
Edit sheets dock to the right as a side panel on wide screens and stay bottom sheets on phones.

| Dashboard | Deck | Landscape focus |
|:---:|:---:|:---:|
| ![Dashboard](docs/screenshots/dashboard.png) | ![Deck](docs/screenshots/deck.png) | ![Landscape focus deck](docs/screenshots/deck-focus.png) |

| Tablet dashboard | Desktop dashboard |
|:---:|:---:|
| ![Tablet dashboard](docs/screenshots/dashboard-tablet.png) | ![Desktop dashboard](docs/screenshots/dashboard-desktop.png) |

| Audio Control Center | Live graphs | Party mode |
|:---:|:---:|:---:|
| ![Audio Control Center](docs/screenshots/audio.png) | ![Live graphs](docs/screenshots/graphs.png) | ![Party mode](docs/screenshots/party.png) |

| Aura mode | Aura deck | Aura settings |
|:---:|:---:|:---:|
| ![Aura mode](docs/screenshots/aura.png) | ![Aura deck](docs/screenshots/aura-deck.png) | ![Aura settings](docs/screenshots/aura-settings.png) |

| Techno ignition | Techno dashboard |
|:---:|:---:|
| ![Techno ignition](docs/screenshots/techno-boot.png) | ![Techno dashboard](docs/screenshots/techno.png) |

| Techno deck | Techno settings |
|:---:|:---:|
| ![Techno deck](docs/screenshots/techno-deck.png) | ![Techno settings](docs/screenshots/techno-settings.png) |

| Dynamic deck | Live widgets | Dynamic settings |
|:---:|:---:|:---:|
| ![Dynamic deck](docs/screenshots/deck-dynamic.png) | ![Live widgets](docs/screenshots/widgets.png) | ![Dynamic settings](docs/screenshots/settings-dynamic.png) |

| Icon upload |
|:---:|
| ![Cropping and uploading an icon from the phone](docs/screenshots/icon-upload.png) |

## How it fits together

```
Phone browser  <--- HTTP + WebSocket (LAN only) --->  FastAPI service on the laptop
  (dashboard)                                              |-- platform integrations (see Platform support)
  (deck)                                                   |   Linux: playerctl, wpctl, wl-copy/xclip, pw-dump, pw-cat
  (apps)                                                   |   Windows: Core Audio, media keys, PowerShell clipboard
  (party mode)                                             |   macOS: osascript, pbcopy/pbpaste, afplay, lsappinfo
  (tools)                                                  |-- winsound/MCI, paplay, pw-cat or afplay -> soundboard
  (settings)                                               |-- Linux systemd-run / Windows ShellExecute / macOS open
                                                           |-- phonedeck-fan (sudo, Linux HP only) -> fan Auto/Max
                                                           `-- config/devices/icons in the per-user config directory
```

The phone never sends shell text. It sends button IDs and fixed action descriptors; the laptop validates every action
against its own allowlists, capabilities and confirmation flags before running anything.

Config and devices live in:

* Linux: `~/.config/phonedeck` (or `$XDG_CONFIG_HOME/phonedeck`)
* Windows: `%APPDATA%\PhoneDeck`
* macOS: `~/Library/Application Support/PhoneDeck`

## Five screens

| Screen | What it does |
|---|---|
| Dashboard | Laptop status, now playing with album art where the OS reports it, **Audio** (master volume; on Linux also output switching, mixer and scenes), telemetry, HP Cooling (supported Linux laptops), quick shortcuts and **Party mode** (audio-reactive on Linux). |
| Deck | Multi-page custom buttons (apps, commands, media, volume, multi-action sequences, two-state toggles, page/back keys, sounds) and 35 live display-only widgets across system, time, audio, network and custom categories, with Classic or Dynamic deck style, real or phone-uploaded icons, drag-to-reorder, adaptive grids, live states, app-triggered pages, starter decks and portable profiles. |
| Apps | Installed apps for the current OS, custom apps, commands and platform-appropriate command templates. Managers can add/edit/delete. |
| Tools | Clipboard bridge (send/get text), soundboard, and on Linux/PipeWire the per-app volume mixer with saved scenes (explicit unavailable elsewhere). |
| Settings | Theme (Dark, Light, System, Aura, Techno), Deck style (Classic, Dynamic), haptics, fullscreen, paired devices, pairing codes, caps and connection details. |

## Install

### Linux

Run each command in a terminal in this folder. Fish is fine; the scripts run under bash on their own. The package
commands below use Arch/CachyOS names; install the equivalents for your distribution.

| Command | What it does | Expected result |
|---|---|---|
| `bash scripts/preflight.sh` | Reports Wayland, PipeWire, playerctl and the port. Changes nothing. | A report naming anything missing. |
| `sudo pacman -S --needed playerctl wl-clipboard` | Installs MPRIS control and (optionally) Wayland clipboard tools. | Nothing to do, or a short install. |
| `sudo pacman -S --needed kdotool` (optional) | Enables context pages to detect the focused app on KDE Wayland. Without it, page triggers stay manual. | `kdotool` on your PATH. |
| `bash install.sh` | Stages the app, installs pinned dependencies in a private venv, installs the user service, starts it, and (on HP laptops) asks for sudo once to install the optional fan helper. Rolls back automatically on failure. | "PhoneDeck is running." |
| `phonedeck pair` | Asks the running service for a one-time 6-digit code and prints a QR code. | A terminal QR code, the one-time code and the phone address. |

If `phonedeck` is not found in Fish: `fish_add_path ~/.local/bin`

### Windows and macOS (manual run)

There is no Windows/macOS installer or background service script yet. Install Python 3.10 or newer, open a terminal
in the project folder, create a virtual environment and install the three runtime dependencies; then start PhoneDeck
from that terminal. No new dependency is required beyond `requirements.txt`.

Windows (PowerShell or Command Prompt; `py` works in place of `python` if the launcher is installed):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m phonedeck
```

macOS (Terminal):

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m phonedeck
```

The server prints the phone address. In a second terminal, run the laptop CLI through the module (Windows:
`.\.venv\Scripts\python.exe -m phonedeck.cli pair`, macOS: `.venv/bin/python -m phonedeck.cli pair`). See
`phonedeck.cli doctor` for a read-only health check. To keep PhoneDeck running after closing the terminal, add your
own Task Scheduler entry on Windows or launchd job on macOS; none is shipped. On macOS, allow Python to accept
incoming connections if the firewall prompts. Windows clipboard buttons use the built-in Windows PowerShell (or
PowerShell 7 `pwsh`); macOS buttons use built-in `osascript`, `pbcopy`/`pbpaste`, `afplay`, `lsappinfo` and `pmset`.

## Pair the phone

1. Phone and laptop on the same Wi-Fi.
2. On the laptop run the pairing command: `phonedeck pair` on Linux, or the `-m phonedeck.cli pair` command above on
   Windows/macOS. It prints a QR code, the phone address and a one-time 6-digit code.
3. In the Android app below, tap **Scan QR** and scan the terminal QR, or tap **Find laptops** to pick this
   laptop from the local network. To pair from Chrome, open the printed address (for example
   `http://192.168.1.23:8765`) on the phone, or install the Android app and enter the address by hand.
4. Enter the code (the Android app prefills it from the QR) and tap **Pair**. Scanning or discovering a laptop
   never pairs on its own. The phone stays paired until you unpair it or the laptop revokes it.

Tip: Chrome menu, then "Add to Home screen". Settings has a full-screen toggle.

## Android app (beta)

PhoneDeck also has an installable Android companion (Kotlin WebView shell, Android 8.0+). It saves laptop
addresses, reconnects to the last one at launch, and keeps the pairing token in the Android Keystore. It is still
LAN-only and uses the same laptop service, so every feature behaves exactly as it does in Chrome.

- Pair by scanning the QR printed by `phonedeck pair` (**Scan QR**), or pick a laptop found on the local
  network (**Find laptops**); manual address and code entry still work. QR scanning asks for the `CAMERA`
  permission and decodes only on the phone; no photo is saved or uploaded.
- Download the APK from the repository's **Releases** page (Android releases use `android-v*` tags).
- Add `https://github.com/ViruTheVirusAnu/PhoneDeck` to [Obtainium](https://github.com/ImranR98/Obtainium) for
  automatic APK updates.
- The app is MIT-licensed, so an IzzyOnDroid listing can be requested (see `android/README.md`).

The Android overflow menu also has a remembered **Keep screen on** switch for deck use. It only applies while the
deck is open, is cleared when the app is backgrounded, and needs no wake-lock permission.

The app is currently a beta. `0.2.0` adds QR pairing and LAN discovery; a reviewer demo mode is still a future
milestone. Build, signing and release steps live in [`android/README.md`](android/README.md). For the full
public-release path see [`LAUNCH.md`](LAUNCH.md); the app's data policy is in [`PRIVACY.md`](PRIVACY.md).

## Capabilities (least privilege)

Paired phones start with `deck` only. From the laptop, grant more only where needed:

```bash
phonedeck devices                      # find the device id
phonedeck allow <id> manage            # apps/commands CRUD, pairing codes, device admin, discovered apps
phonedeck allow manage                 # same, when exactly one phone is paired
phonedeck allow <id> input             # clipboard bridge (and future keyboard/touchpad input)
phonedeck allow <id> thermal           # HP fan Auto/Max through the installed helper
phonedeck deny <id> input              # take it back; changes take effect on the live socket
```

`manage`, `input` and `thermal` are off by default. Multi-action steps are checked against the same capabilities
as standalone actions, so a sequence cannot be used to escalate. Granting a capability applies immediately to an
already-connected phone; there is no need to re-pair. On manual Windows/macOS installs, use
`-m phonedeck.cli` with the same arguments (for example `.venv/bin/python -m phonedeck.cli allow <id> input` on
macOS). Fan control behind `thermal` is available only on supported Linux laptops.

## Customise

* **Dashboard:** a single column on phones, and a two-column bento on tablets and desktops. The laptop card and
  Party mode share a row, Cooling stretches horizontally, and Quick deck sits beside Quick apps.
* **Deck:** tap the pencil, then any button to edit it, or "Add button". Pages are the chips at the top. While
  editing, long-press a button and drag it over another to reorder. Buttons use the app's real system icon when one
  is available; the emoji is the fallback. An optional **Real icon** field accepts a theme icon name (for example
  `firefox`, resolved from icon themes on Linux) or an absolute image path (Windows and macOS paths are supported).
* **Upload an icon from the phone:** beside **Real icon** in the button editor (or the app editor), tap
  **Upload icon**, choose a photo, drag to reposition it, zoom, and tap **Use this crop**. The phone exports a
  square 256×256 PNG, uploads it once to the laptop, and fills in a `custom:<hash>` reference with a preview;
  **Remove** clears it. The laptop stores the validated PNG under its config directory and serves it through the
  same opaque `/api/icons/<id>` URL as theme icons. Emoji remains the fallback.
* **Pages and folder keys:** while editing, use the **+ Page** chip to add a page, then rename, duplicate, reorder
  or delete it from the edit bar. A button can switch to another page, and a **Back to previous page** key returns
  through the pages you visited. Deleting a page also removes its buttons and any shortcuts that pointed to it.
  App-triggered pages from **Triggers** continue to work.
* **Toggle keys:** choose **Toggle between two actions**, pick both actions, and optionally give each state its own
  label, icon and colour. The deck starts on state 1 and each press runs the other action. The state changes only
  after the laptop acknowledges the action, so a failed press leaves the key unchanged. Every phone sees the same
  state; it lives in memory and returns to state 1 when the server restarts.
* **Live widget keys:** choose **Live widget** in the button editor, or use the **Widget** shortcut in the deck edit
  bar. The catalog covers 35 display-only widgets in five groups — system (CPU gauge/activity, RAM, GPU,
  temperature, network, disk, system overview), time (digital, analog, world clock, date calendar, Pomodoro,
  stopwatch, countdown), audio/media (now playing, album art, audio spectrum, volume gauge, media status, audio
  output), network (speed, Wi-Fi status, connection quality, traffic) and custom (text, image, progress bar,
  counter, status indicator, shortcut information). Each has its own visual style and only the configuration
  fields that widget needs, such as style, metric, refresh interval, thresholds, accent colour, duration or
  timezone; the button editor groups widgets by category with category filter chips. System gauges offer Ring,
  Linear and Minimal presentations. Widgets paint real hub data and refresh in place; anything the laptop does
  not report shows an explicit **Unavailable** state rather than a guess. On Linux, Wi-Fi status reads the
  laptop's real wireless interface from `/proc/net/wireless` and `/sys/class/net` (interface, link quality, signal
  dBm and link speed when the driver exposes them; no scanning, SSIDs or external commands), and connection
  quality pairs sync recency with the real Wi-Fi signal when available; Windows and macOS show Unavailable for
  Wi-Fi telemetry. Stopwatch and countdown timers have Reset controls, Stopwatch has Lap, and Pomodoro alternates
  real Focus and Break phases with Skip, Reset and haptic feedback on taps. The audio spectrum listens to the
  laptop's real output monitor alongside Party mode where PipeWire monitoring is available (Linux). They are
  display-only, so tapping a non-timer widget sends no action and the laptop refuses a forged widget press. The
  **Essentials** starter includes clock, CPU and now-playing examples.
* **Dynamic Deck Mode:** in **Settings → Appearance → Deck style**, pick **Classic** (the calm flat keys) or
  **Dynamic** (tactile keys with spring release, depth, directional lighting, active/execution feedback, macro
  progress, timer and toggle transitions, app-launch effects and directional page transitions). The choice is
  remembered on that phone and never changes your pages or buttons; switching back to Classic restores the
  previous look. Dynamic is independent of the theme, so Aura and Techno keep their skin, and reduced-motion
  devices get still keys without ambient motion.
* **Aura mode:** choose **Aura** in **Settings → Appearance → Theme**, tap the spark in the top bar, or use the
  switch below. The whole app switches to a neon glass skin over an animated aurora, and the sky shifts with CPU
  load and playback. It is drawn on the phone and sends nothing to the laptop. The choice is remembered;
  reduced-motion devices get a still sky, and picking Dark, Light or System turns Aura off.
* **Techno mode:** choose **Techno** in **Settings → Appearance → Theme**. The entire interface switches to a
  wireframe HUD: chamfered controls, corner brackets, uppercase telemetry labels, neon sliders, a live circuit
  floor and data streams that react to CPU load and playback, plus a short **SYSTEM ONLINE** ignition overlay.
  It is drawn on the phone and sends nothing to the laptop. The choice is remembered, and reduced-motion devices
  get a still wireframe with no ignition animation.
* **Haptics:** buttons, navigation and deck keys give a crisp tick, and sliders tick while dragged and settle on
  release. Success, error and Aura use distinct patterns. **Settings → Appearance → Haptics** has an On/Off switch,
  **Light / Normal / Strong** strength, and a **Preview** button. Browsers use the phone's Vibration API; inside
  the Android app the same events go through native system haptics.
* **Focus mode:** tap **Focus** for a full-screen landscape key matrix. The grid picks the column count that leaves
  the fewest empty keys and best matches the screen, then stretches the rows to fill the phone. The top bar, bottom
  nav and touch strip disappear; **Exit** restores them.
* **Deck tools:** the gear beside Focus opens three starter decks (Essentials, Work and Play) and deck profile
  import/export. Starters use only apps and commands already on this laptop. Exported profiles contain pages and
  buttons only; apps, commands, devices and pairing tokens stay on the laptop. Imported profiles go through the
  same validation as the editor.
* **Multi-action buttons:** choose **Multi-action sequence** in the button editor, then add up to 10 steps. Each
  step can play/pause or skip, change the volume, open an app, run a saved command or play a soundboard clip, and
  can wait up to 5 seconds before it runs. Use the arrows to reorder steps and the × to remove one. The tile shows
  how many steps it runs; validation and capabilities are checked for every step before the sequence starts, so a
  multi-action button can never do more than its individual steps could.
* **Context pages:** while editing, select a page and tap **Triggers…**. Enter app names, window classes or title
  fragments (for example `code, konsole, firefox`). When that app becomes focused, the deck switches to the page.
  Detection is best-effort and read-only. On Linux KDE Wayland it uses the optional `kdotool` helper; KWin's
  interactive `queryWindowInfo` D-Bus method is deliberately never called, because it turns the mouse pointer
  into a targeting reticule. Hyprland, Sway and X11 tools are tried next. Windows reads the foreground window's
  executable name, class and title through the Win32 API. macOS uses `lsappinfo` for the frontmost application
  name only (no window title and no Automation permission prompt). A chip dot marks a page with triggers; manual
  page switching always still works.
* **Apps and commands:** use the Apps screen (requires `manage`) or edit `config.json` directly in the config
  directory listed above. An entry looks like `{"id": "obs", "name": "OBS", "icon": "🎥", "icon_ref": "obs",
  "argv": ["obs"]}`. On Windows, a single-target entry not found on `PATH` can also be an App Paths executable or
  URI handler such as `steam://open/main` or `spotify:`; macOS entries use `open -a` or `open <path>`.
  `icon_ref` is optional; discovered apps get it automatically when added.
* **Installed apps:** on Linux the Apps screen scans user, system, Flatpak, Snap and Nix `.desktop` directories
  (including subdirectories) and shows each app's real system icon. On Windows it lists Start menu apps through
  PowerShell `Get-StartApps`; on macOS it scans `/Applications`, `~/Applications` and the system Utilities folders
  for `.app` bundles. Tap **Add** to add one to your custom apps in one step; rename or customise it afterwards
  from the Custom tab. Use **Rescan** after installing something new. On Linux, entries the desktop hides are
  available under **Show hidden apps**; entries whose executable is currently missing are marked "not found" but
  can still be added and edited.
* **Commands:** in the Apps screen, open the Commands tab, then "Add command" or pick a supported template. Templates
  are platform-specific (Linux desktop tools; Windows lock, browser, PowerShell, Explorer, notification, Snipping
  Tool and sleep; macOS lock, `open`, notification, `screencapture` and `pmset` sleep) and are only shown to phones
  with `manage`. On macOS the lock template drives System Events and may prompt for Accessibility/Automation
  permission.
* **Sounds:** put `.ogg`, `.wav`, `.mp3`, `.flac` (or another supported audio format) in the laptop's sound folder,
  then open Tools. Linux: `~/.local/share/sounds` or `/usr/share/sounds`. Windows: `%APPDATA%\PhoneDeck\sounds` or
  `C:\Windows\Media`. macOS: `~/Library/Sounds`, `/Library/Sounds`,
  `/System/Library/Sounds` or `~/Library/Application Support/PhoneDeck/sounds`.
* **Clipboard:** enable `input` as above; the Tools screen can copy text to the laptop clipboard and read it back.
  Linux uses `wl-copy`/`wl-paste`, `xclip` or `xsel`; Windows uses PowerShell `Set-Clipboard`/`Get-Clipboard`;
  macOS uses built-in `pbcopy`/`pbpaste`.
* **App volumes:** on Linux with PipeWire, the Dashboard **Audio** card keeps master volume, output device, app
  volumes and saved scenes together. Tap the output pill to switch between the sinks WirePlumber reports. Tap
  **Mixer** to see one slider per app; each slider and mute button only touches that app's own playback stream, and
  **Mute all** silences everything. **Save scene** stores the current mix so you can restore it later with one tap.
  The same mixer and scenes remain available on the Tools screen. Master volume works on Windows (Core Audio) and
  macOS (`osascript`); output switching, the app mixer and scenes report explicit Unavailable states there.
* **Party mode:** open it from the Dashboard. On Linux with PipeWire the phone becomes a full-screen light show
  that pulses with whatever the laptop is playing (Bars or Glow), with the current album art as a dimmed background
  when the player reports one. It listens to the laptop's own output monitor, never the microphone, and stops when
  you close it. On Windows and macOS the overlay opens but reports audio reactivity as unavailable. **Beat haptics**
  (on by default) gives a short buzz on detected bass hits; toggle it off for a silent show. The choice is
  remembered on the phone and still respects **Settings → Appearance → Haptics** and its strength.
* **Port:** change `server.port` in `config.json` and restart. Each save keeps the last 5 backups.
* **Laptop name:** PhoneDeck uses the machine hostname by default. Set `PHONEDECK_HOST_NAME=Studio-PC` before
  starting it; on Linux with the installed service, run `systemctl --user edit phonedeck`, add
  `Environment=PHONEDECK_HOST_NAME=Studio-PC` under `[Service]`, then restart the service.
* **Preferred player:** `media.preferred_player` (default `spotify`; others are used when it is not running) applies
  to Linux `playerctl`; macOS uses a running Spotify before Music, and Windows sends system media keys without
  reading player metadata.

## Security model

* Only private-network addresses are served; anything else gets 403. No reverse proxy is supported: forwarded headers
  are ignored so a remote client cannot spoof a loopback address and reach the local admin API.
* Pairing: one-time code, 5-minute expiry, rate limited per IP and globally, burned after repeated wrong guesses.
  Only a SHA-256 hash of each token is stored, in `devices.json`, with private file permissions (`0600` on
  Linux/macOS; on Windows it lives under the user-profile `%APPDATA%\PhoneDeck` directory and uses Windows ACLs).
* QR pairing uses a strict `phonedeck://pair?v=1&host=…&port=…&code=…` payload. The Android app validates the
  host, port and six-digit code, shows the laptop address for confirmation, and only loads the normalized
  laptop origin with the code in the `#pair=<6 digits>` fragment. The web pairing screen prefills the code,
  removes the fragment with `history.replaceState`, and still waits for an explicit **Pair** tap. The fragment
  is never sent in HTTP requests and is never auto-submitted.
* LAN discovery is a UDP responder on port `8766` (override with `PHONEDECK_DISCOVERY_PORT`; `0` disables it)
  that answers only valid v1 probes from private, loopback or link-local peers. Replies contain only the
  display name, server port, protocol and version — never pairing codes, tokens, device lists, paths or
  configuration. Discovery and QR scanning never auto-connect or auto-pair.
* The phone can only trigger fixed actions and entries in your allowlists. All command lines live on the laptop.
  No `shell=True`, `os.system` or interpolated command strings anywhere in the backend.
* "Ask before running" is enforced for every path into an action (button press, direct message or macro), not just
  the deck button. Discovered apps and command templates require `manage`.
* On Linux, audio output switching accepts only a sink id that `wpctl status` reports right now. Mixer and scene
  changes address only live playback streams; neither path can name an arbitrary PipeWire node. On Windows and
  macOS those endpoints and actions answer with explicit unavailable states.
* Album art reaches the phone only through opaque `/api/art/<id>` URLs resolved by the laptop from the player's
  own metadata. Remote art must be a public `http(s)` image, is fetched with a short timeout, a 5 MB cap and a
  redirect limit, and rejects loopback, private and link-local addresses on every hop; local art must be a regular
  image file. The phone never receives a raw path or makes an external image request.
* Uploaded icons are cropped on the phone and accepted at `POST /api/icons` only from a paired device. The laptop
  requires a structurally valid PNG (signature, chunk CRCs, exact IEND), 1–1024 px per side and at most 512 KB,
  stores it content-addressed under its config directory with `0600` permissions on Linux/macOS (user-profile ACLs
  on Windows), and exposes it only as an opaque `/api/icons/<id>` URL. The strict CSP stays `img-src 'self' data:`;
  no `blob:` or remote image origins.
* HTTP responses carry a strict CSP restricted to same-origin WebSockets, plus `nosniff`, `DENY` framing and
  `no-referrer`. Do not port-forward this service; use only on networks you trust.

## Firewall (only if the phone cannot connect)

PhoneDeck uses TCP `8765` (and UDP `8766` for **Find laptops** discovery). Allow them only on your private/home
network.

* **Linux:** check `systemctl is-active ufw firewalld`. ufw: `sudo ufw allow from 192.168.0.0/16 to any port 8765
  proto tcp` plus UDP `8766` if you use discovery (adjust the range to your router's network). firewalld:
  `sudo firewall-cmd --add-port=8765/tcp` (and `8766/udp`), add `--permanent` to keep it.
* **Windows:** in an elevated PowerShell, allow the port on Private networks:
  `New-NetFirewallRule -DisplayName "PhoneDeck" -Direction Inbound -Protocol TCP -LocalPort 8765 -Action Allow
  -Profile Private` and, for discovery, the same rule with `-Protocol UDP -LocalPort 8766`.
* **macOS:** System Settings → Network → Firewall → Options, then allow incoming connections for the Python
  executable you use to run PhoneDeck. Allow UDP `8766` as well if you use **Find laptops**.

## Troubleshooting

| Symptom | Check |
|---|---|
| Service will not start | Linux: `journalctl --user -u phonedeck -n 40`. Windows/macOS: start it again in a terminal and read the error. A config error names the file and the problem. |
| Phone cannot open the page | Same Wi-Fi? Router "client isolation" off? Firewall step above. `phonedeck url` (or `-m phonedeck.cli url`) shows the address. |
| "Not paired" or pairing code rejected | Run the pairing command again; codes work once and expire in 5 minutes. |
| "Find laptops" finds nothing | Both devices must be on the same Wi-Fi and UDP port 8766 must reach the laptop; allow it in the laptop firewall, or use **Scan QR** / enter the address by hand. Set `PHONEDECK_DISCOVERY_PORT=0` to disable discovery. |
| Music buttons say no player | Linux: start Spotify and run `playerctl -l`. macOS: start Spotify or Music; allow Automation if macOS prompts. Windows: media keys control the active player automatically. |
| Windows music buttons do nothing | Click the player window first, then press a media button; Windows does not report now-playing metadata or album art. |
| Volume does nothing | Linux: `wpctl get-volume @DEFAULT_AUDIO_SINK@` should print a number. macOS: `osascript -e 'get volume settings'` should return `output volume`. Windows: check the default playback device and volume mixer in Settings. |
| Audio card has no output devices | Linux: `wpctl status` must list a **Sinks** section; `wpctl` comes from `wireplumber`. Windows/macOS: output switching is Linux/PipeWire-only and shows Unavailable, which is expected. |
| App button fails | Linux: `which <program>`. macOS: check the app name in `open -a <App>`. Windows: use a name on `PATH`, a Start menu app, or an URI entry such as `steam://open/main`. Fix the entry in `config.json` (for example `code` vs `code-oss`). |
| App opens but not on screen | Linux: `systemctl --user show-environment \| grep WAYLAND` should list `WAYLAND_DISPLAY`. |
| "Clipboard access is disabled" | Run `phonedeck allow <id> input` on the laptop (`-m phonedeck.cli allow <id> input` on manual installs). |
| Windows clipboard fails | Put Windows PowerShell or PowerShell 7 (`pwsh`) on `PATH`; `-m phonedeck.cli doctor` reports whether it was found. |
| "Fan control is disabled for this phone" | Run `phonedeck allow <id> thermal` on the laptop. Fan control is Linux HP-laptop only. |
| Fan card says the helper is not installed | Re-run `bash install.sh` and approve its one sudo prompt for the HP fan helper. |
| Max says `sudo: The "no new privileges" flag is set` | The installed Linux service unit is old. Re-run `bash install.sh` on the host (or remove `NoNewPrivileges=true` from the user unit) and restart the service. |
| No 0–100% fan slider | HP's `hp-wmi` driver exposes Auto/Max only on this laptop; fan direction is not reversible in software. On Windows/macOS fan control is unavailable. |
| No sound clips in Tools | Add audio files to the sound folder for your OS (see **Sounds** above), then tap **Refresh**. |
| Party mode says `pw-cat` is missing | Linux: install PipeWire (`sudo pacman -S pipewire` on Arch/CachyOS). On Windows/macOS audio reactivity is unavailable by design. |
| Party mode stays silent | Linux: play something on the laptop and check that the default output is the one you hear (`wpctl status`). |
| Party mode shows no album art | Linux: the player must report `mpris:artUrl` (`playerctl metadata mpris:artUrl`). macOS: Spotify artwork is used. Windows has no now-playing metadata or album art. Remote art is only fetched from public `http(s)` hosts, never LAN or private addresses. |
| Wi-Fi widget says Unavailable | Wi-Fi telemetry is Linux-only; Unavailable is expected on Windows and macOS. |
| macOS context page does not switch | macOS exposes the frontmost app name through `lsappinfo`; triggers match app names only, not window titles or classes. |
| macOS lock command asks for permission | The lock template drives System Events; allow Accessibility/Automation access when macOS prompts. |
| Icon upload says the laptop rejected it | Pick a PNG, JPEG, WebP or GIF under 25 MB. The laptop stores only a valid PNG up to 1024 px and 512 KB after the phone crops it. |
| Actions say "needs confirmation" | Re-send with the confirmation sheet, or remove the button's confirm flag on the laptop. |

## Uninstall

* **Linux:** `bash uninstall.sh` removes the service, app and (if present) the HP fan helper. Your settings stay; add
  `--purge` to remove them too.
* **Windows/macOS:** stop the PhoneDeck process, then delete the project `.venv` if you created one and the config
  directory (`%APPDATA%\PhoneDeck` on Windows, `~/Library/Application Support/PhoneDeck` on macOS) to remove
  settings and paired devices.

## Tests and development

* `python3 -m unittest discover -s tests -v` — no network needed (435 tests, including mocked Windows/macOS
  compatibility paths).
* `bash scripts/test_install.sh` — Linux installer rollback self-test with fake `systemctl`.
* Browser smoke test: `python3 tests/browser/smoke_ui.py` (needs `pip install -r requirements-dev.txt` and
  `playwright install chromium`). The older `tests/browser/ui_suite.py` files target the pre-2.4 UI and are legacy.
* GitHub Actions runs ruff, the full suite on Python 3.10–3.14, the installer test and the browser smoke test on
  every push; the browser job keeps its screenshots as a build artifact.
* See `TESTING.md`, `ARCHITECTURE.md`, `SECURITY.md` and `DEVELOPMENT.md` for details.

## Contributing

Bug reports and pull requests are welcome. Read [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`SECURITY.md`](SECURITY.md)
first: the execution, capability and LAN-only invariants are not optional.

## License

PhoneDeck is released under the [MIT License](LICENSE). You may use, modify and redistribute it, including
commercially, as long as the copyright notice and permission notice are kept.
