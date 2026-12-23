# PhoneDeck

Your Android phone as a touchscreen control panel for a Linux PC (built for CachyOS, KDE Plasma, Wayland, PipeWire).

The Control Center adds live telemetry with graphs, an adaptive landscape focus deck, an Audio Control Center
(master volume, output device, app mixer and scenes) and safe HP fan Auto/Max control. The deck also has page and
folder keys, shared two-state toggles, 35 live widget keys, starter decks and portable deck profiles; deck keys
can switch between **Dynamic Deck Mode** for tactile hardware feel or stay in the calm **Classic** style. **Party
mode** shows the now-playing album art behind its light show and can pulse the phone with beat-synced haptics, and
buttons or apps can use an icon cropped and uploaded from the phone. **Aura mode** repaints the whole interface as
a live aurora that reacts to laptop load and playback; **Techno mode** turns it into a wireframe HUD with an
animated circuit floor, angular controls and an ignition sequence. Both sit on top of the multi-screen phone app,
Apps/Commands manager, device capabilities, discovered apps, command templates, soundboard, macros, backups and
clipboard bridge. Everything stays on your LAN.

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
  (dashboard)                                              |-- playerctl   -> MPRIS (Spotify, Firefox, VLC…)
  (deck)                                                   |-- wpctl       -> PipeWire volume + output device
  (apps)                                                   |-- wl-copy/xclip -> clipboard bridge
                                                           |-- pw-dump/wpctl -> app volume mixer + scenes
  (party mode)                                             |-- pw-cat (output monitor) -> audio levels
  (tools)                                                  |-- pw-cat/paplay/aplay -> soundboard
  (settings)                                               |-- systemd-run --user -> allowlisted apps
                                                           |-- phonedeck-fan (sudo) -> HP fan Auto/Max
                                                           `-- ~/.config/phonedeck/{config,devices}.json
```

The phone never sends shell text. It sends button IDs and fixed action descriptors; the laptop validates every action
against its own allowlists, capabilities and confirmation flags before running anything.

## Five screens

| Screen | What it does |
|---|---|
| Dashboard | Laptop status, now playing with album art, **Audio** (master volume, output, mixer and scenes), telemetry, HP Cooling (Auto/Max), quick shortcuts and **Party mode** with album art and optional beat haptics. |
| Deck | Multi-page custom buttons (apps, commands, media, volume, multi-action sequences, two-state toggles, page/back keys, sounds) and 35 live display-only widgets across system, time, audio, network and custom categories, with Classic or Dynamic deck style, real or phone-uploaded icons, drag-to-reorder, adaptive grids, live states, app-triggered pages, starter decks and portable profiles. |
| Apps | Discovered `.desktop` apps, custom apps, commands and command templates. Managers can add/edit/delete. |
| Tools | Clipboard bridge (send/get text), per-app volume mixer with saved scenes, and the soundboard. |
| Settings | Theme (Dark, Light, System, Aura, Techno), Deck style (Classic, Dynamic), haptics, fullscreen, paired devices, pairing codes, caps and connection details. |

## Install

Run each command in a terminal in this folder. Fish is fine; the scripts run under bash on their own.

| Command | What it does | Expected result |
|---|---|---|
| `bash scripts/preflight.sh` | Reports Wayland, PipeWire, playerctl and the port. Changes nothing. | A report naming anything missing. |
| `sudo pacman -S --needed playerctl wl-clipboard` | Installs MPRIS control and (optionally) Wayland clipboard tools. | Nothing to do, or a short install. |
| `sudo pacman -S --needed kdotool` (optional) | Enables context pages to detect the focused app on KDE Wayland. Without it, page triggers stay manual. | `kdotool` on your PATH. |
| `bash install.sh` | Stages the app, installs pinned dependencies in a private venv, installs the user service, starts it, and (on HP laptops) asks for sudo once to install the optional fan helper. Rolls back automatically on failure. | "PhoneDeck is running." |
| `phonedeck pair` | Asks the running service for a one-time 6-digit code and prints a QR code. | A terminal QR code, the one-time code and the phone address. |

If `phonedeck` is not found in Fish: `fish_add_path ~/.local/bin`

## Pair the phone

1. Phone and laptop on the same Wi-Fi.
2. On the laptop run `phonedeck pair`. It prints a QR code, the phone address and a one-time 6-digit code.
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
already-connected phone; there is no need to re-pair.

## Customise

* **Dashboard:** a single column on phones, and a two-column bento on tablets and desktops. The laptop card and
  Party mode share a row, Cooling stretches horizontally, and Quick deck sits beside Quick apps.
* **Deck:** tap the pencil, then any button to edit it, or "Add button". Pages are the chips at the top. While
  editing, long-press a button and drag it over another to reorder. Buttons use the app's real system icon when one
  is available; the emoji is the fallback. An optional **Real icon** field accepts a theme icon name (for example
  `firefox`) or an absolute image path.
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
  timezone. Widgets paint real hub data and refresh in place; anything the laptop does not report shows an
  explicit **Unavailable** state rather than a guess. The audio spectrum listens to the laptop's real output
  monitor alongside Party mode. They are display-only, so tapping a non-timer widget sends no action and the
  laptop refuses a forged widget press. The **Essentials** starter includes clock, CPU and now-playing examples.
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
  Detection is best-effort and read-only. On KDE Wayland it uses the optional `kdotool` helper; KWin's
  interactive `queryWindowInfo` D-Bus method is deliberately never called, because it turns the mouse pointer
  into a targeting reticule. Hyprland, Sway and X11 tools are tried next. A chip dot marks a page with triggers;
  manual page switching always still works.
* **Apps and commands:** use the Apps screen (requires `manage`) or edit `~/.config/phonedeck/config.json` directly.
  An entry looks like `{"id": "obs", "name": "OBS", "icon": "🎥", "icon_ref": "obs", "argv": ["obs"]}`.
  `icon_ref` is optional; discovered apps get it automatically when added.
* **Installed apps:** the Apps screen scans user, system, Flatpak, Snap and Nix `.desktop` directories (including
  subdirectories), and shows each app's real system icon. Tap **Add** to add one to your custom apps in one step;
  rename or customise it afterwards from the Custom tab. Use **Rescan** after installing something new. Entries the
  desktop hides are available under **Show hidden apps**; entries whose executable is currently missing are marked
  "not found" but can still be added and edited.
* **Commands:** in the Apps screen, open the Commands tab, then "Add command" or pick a supported template. Templates
  are only shown to phones with `manage`.
* **Sounds:** put `.ogg`, `.wav`, `.mp3` or `.flac` files in `~/.local/share/sounds` on the laptop, then open Tools.
* **Clipboard:** enable `input` as above; the Tools screen can copy text to the laptop clipboard and read it back.
* **App volumes:** the Dashboard **Audio** card keeps master volume, output device, app volumes and saved scenes
  together. Tap the output pill to switch between the sinks WirePlumber reports. Tap **Mixer** to see one slider
  per app (PipeWire); each slider and mute button only touches that app's own playback stream, and **Mute all**
  silences everything. **Save scene** stores the current mix so you can restore it later with one tap. The same
  mixer and scenes remain available on the Tools screen.
* **Party mode:** open it from the Dashboard. The phone becomes a full-screen light show that pulses with
  whatever the laptop is playing (Bars or Glow), with the current album art as a dimmed background when the player
  reports one. It listens to the laptop's own output monitor, never the microphone, and stops when you close it.
  **Beat haptics** (on by default) gives a short buzz on detected bass hits; toggle it off for a silent show. The
  choice is remembered on the phone and still respects **Settings → Appearance → Haptics** and its strength.
* **Port:** change `server.port` in `config.json` and restart. Each save keeps the last 5 backups.
* **Laptop name:** run `systemctl --user edit phonedeck`, add `Environment=PHONEDECK_HOST_NAME=Studio-PC` under
  `[Service]`, then restart the service. It defaults to the machine hostname.
* **Preferred player:** `media.preferred_player` (default `spotify`; others are used when it is not running).

## Security model

* Only private-network addresses are served; anything else gets 403. No reverse proxy is supported: forwarded headers
  are ignored so a remote client cannot spoof a loopback address and reach the local admin API.
* Pairing: one-time code, 5-minute expiry, rate limited per IP and globally, burned after repeated wrong guesses.
  Only a SHA-256 hash of each token is stored, in a `0600` file.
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
* Audio output switching accepts only a sink id that `wpctl status` reports right now. Mixer and scene changes
  address only live playback streams; neither path can name an arbitrary PipeWire node.
* Album art reaches the phone only through opaque `/api/art/<id>` URLs resolved by the laptop from the player's
  own MPRIS metadata. Remote art must be a public `http(s)` image, is fetched with a short timeout, a 5 MB cap and
  a redirect limit, and rejects loopback, private and link-local addresses on every hop; local art must be a
  regular image file. The phone never receives a raw path or makes an external image request.
* Uploaded icons are cropped on the phone and accepted at `POST /api/icons` only from a paired device. The laptop
  requires a structurally valid PNG (signature, chunk CRCs, exact IEND), 1–1024 px per side and at most 512 KB,
  stores it content-addressed with `0600` permissions under its config directory, and exposes it only as an
  opaque `/api/icons/<id>` URL. The strict CSP stays `img-src 'self' data:`; no `blob:` or remote image origins.
* HTTP responses carry a strict CSP restricted to same-origin WebSockets, plus `nosniff`, `DENY` framing and
  `no-referrer`. Do not port-forward this service; use only on networks you trust.

## Firewall (only if the phone cannot connect)

Check which one is active: `systemctl is-active ufw firewalld`

* ufw: `sudo ufw allow from 192.168.0.0/16 to any port 8765 proto tcp` (adjust the range to your router's network)
* firewalld: `sudo firewall-cmd --add-port=8765/tcp` to try it, add `--permanent` to keep it

## Troubleshooting

| Symptom | Check |
|---|---|
| Service will not start | `journalctl --user -u phonedeck -n 40`. A config error names the file and the problem. |
| Phone cannot open the page | Same Wi-Fi? Router "client isolation" off? Firewall step above. `phonedeck url` shows the address. |
| "Not paired" or pairing code rejected | Run `phonedeck pair` again; codes work once and expire in 5 minutes. |
| "Find laptops" finds nothing | Both devices must be on the same Wi-Fi and UDP port 8766 must reach the laptop; allow it in the laptop firewall, or use **Scan QR** / enter the address by hand. Set `PHONEDECK_DISCOVERY_PORT=0` to disable discovery. |
| Music buttons say no player | Start Spotify first. `playerctl -l` should list it. |
| Volume does nothing | `wpctl get-volume @DEFAULT_AUDIO_SINK@` should print a number. |
| Audio card has no output devices | `wpctl status` must list a **Sinks** section. `wpctl set-default <id>` switches it; `wpctl` comes from `wireplumber`. |
| App button fails | `which <program>`. Fix the name in `config.json` (for example `code` vs `code-oss`). |
| App opens but not on screen | `systemctl --user show-environment \| grep WAYLAND`. It should list `WAYLAND_DISPLAY`. |
| "Clipboard access is disabled" | Run `phonedeck allow <id> input` on the laptop. |
| "Fan control is disabled for this phone" | Run `phonedeck allow <id> thermal` on the laptop. |
| Fan card says the helper is not installed | Re-run `bash install.sh` and approve its one sudo prompt for the HP fan helper. |
| Max says `sudo: The "no new privileges" flag is set` | The installed service unit is old. Re-run `bash install.sh` on the host (or remove `NoNewPrivileges=true` from the user unit) and restart the service. |
| No 0–100% fan slider | HP's `hp-wmi` driver exposes Auto/Max only on this laptop; fan direction is not reversible in software. |
| No sound clips in Tools | Add audio files to `~/.local/share/sounds` or `/usr/share/sounds`. |
| Party mode says `pw-cat` is missing | Install PipeWire: `sudo pacman -S pipewire`. |
| Party mode stays silent | Play something on the laptop and check that the default output is the one you hear (`wpctl status`). |
| Party mode shows no album art | The player must report `mpris:artUrl` (`playerctl metadata mpris:artUrl`). Remote art is only fetched from public `http(s)` hosts, never LAN or private addresses. |
| Icon upload says the laptop rejected it | Pick a PNG, JPEG, WebP or GIF under 25 MB. The laptop stores only a valid PNG up to 1024 px and 512 KB after the phone crops it. |
| Actions say "needs confirmation" | Re-send with the confirmation sheet, or remove the button's confirm flag on the laptop. |

## Uninstall

`bash uninstall.sh` removes the service, app and (if present) the HP fan helper. Your settings stay; add `--purge` to remove them too.

## Tests and development

* `python3 -m unittest discover -s tests -v` — no network needed (369 tests).
* `bash scripts/test_install.sh` — installer rollback self-test with fake `systemctl`.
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
