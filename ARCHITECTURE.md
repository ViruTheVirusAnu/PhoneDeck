# PhoneDeck Architecture

## 1. Overview

PhoneDeck uses a client–server architecture. The Android phone is a browser-based client; the laptop runs a
FastAPI service on Linux, Windows or macOS. Communication is HTTP + WebSocket over the local network only. Linux
keeps the full integration set; Windows/macOS use native platform APIs and report explicit unavailable states for
Linux-only features.

## 2. System architecture

```
    Android phone (5 screens)
          |  HTTP / WebSocket
          v
    FastAPI server.py  ---- middleware: LAN guard + security headers
          |
          +-- auth.py        pairing, hashed tokens, capabilities
          +-- session.py     protocol v2: validate -> confirm -> cap check -> execute -> ack
          +-- registry.py    the only list of runnable action types
          +-- hub.py         one shared telemetry poller (now playing, volume, system stats, active window)
          +-- connections.py per-device socket registry + broadcast
          +-- actions.py     binds action types to real effects
          +-- compat.py      platform detection, config/data paths, process and argv helpers
          +-- system.py      platform telemetry, volume, launching (list argv, never a shell)
          +-- winaudio.py    Windows Core Audio volume/mute via ctypes COM
          +-- fans.py        Linux-only read-only HP fan status + narrow Auto/Max helper
          +-- media.py       platform media: MPRIS/playerctl, Windows media keys, macOS AppleScript
          +-- discovery.py   platform app discovery and command templates (never auto-allowed)
          +-- icons.py       icon resolution, custom uploads and opaque icon URLs
          +-- activewindow.py best-effort focused-window adapters for context pages
          +-- mixer.py      Linux per-app PipeWire volume and mute (pw-dump + wpctl)
          +-- mixpresets.py saved per-app volume scenes (stored in config.json)
          +-- levels.py     Linux Party mode: output-monitor capture and 8-band analysis (pw-cat)
          +-- soundboard.py  scanned sound clips and platform playback
          +-- clipboard.py   platform clipboard bridge (text only, capped)
          +-- config.py      durable JSON storage, validation, backups, migrations
          +-- migrations.py  versioned config upgrades
          +-- cli.py         laptop-side pair / devices / allow / deny / revoke / doctor
          `-- web/           ES-module frontend (no build step)
```

## 3. Request flow

1. **Pairing:** `phonedeck pair` asks `POST /api/devices/pairing-code` (local admin header) for a one-time code.
   The phone posts it to `/api/pair` and receives a random token. Only its SHA-256 hash is saved in `devices.json`.
2. **Connect:** the phone opens `/ws`, sends `{type:"auth",token}`, and receives `ready` with config, host, version,
   capabilities and heartbeat settings. A watchdog drops silent sockets; the phone reconnects with backoff.
3. **Actions:** every message becomes a descriptor (`{type,value}`). `Session` resolves it through `REGISTRY`,
   applies the confirm flag of any matching button, checks the device's capabilities (including every macro step),
   executes the bound handler, and answers with an ack carrying the request id.
4. **State:** `StateHub` polls only subscribed topics, sends only changes, and broadcasts to all phones in parallel.
   A `poke()` after an action refreshes state immediately without losing pokes that arrive during the settle window.
5. **Party mode (Linux):** a phone sends `{type:"levels",on:true}` to receive `levels` messages (8 bands, RMS and a
   `silent` flag) at 20 Hz. `on:false` or disconnecting releases that phone's share of the single shared
   `pw-cat` capture; the last one out stops it after an 8-second linger. On Windows/macOS the stream reports an
   explicit unavailable reason.

## 4. Backend modules

| Module | Responsibility |
|---|---|
| `server.py` | Routes, LAN guard, CSP, pairing, config CRUD, backups, clipboard, mixer, sounds, telemetry. |
| `session.py` | Per-phone protocol state machine: auth, heartbeat, validation, confirmation, capabilities, acks. Actions run on a serialized worker so long multi-action delays never starve heartbeats; pending work is cancelled when the phone disconnects. |
| `registry.py` | Action types, validators, capability metadata, macro validation, execution dispatch. A macro holds 1–10 steps, each validated as a button action; nested macros are refused. |
| `auth.py` | Pairing codes, throttling, token hashes, device capabilities, revocation. |
| `compat.py` | Platform checks, per-user config/data directories, permission helpers, detached/no-window process kwargs and platform-aware command-line splitting. |
| `config.py` | Default config (platform defaults), validation, atomic+fsynced writes, rotating backups. |
| `clipboard.py` | Phone ↔ desktop clipboard text bridge: Wayland/X11 tools on Linux, PowerShell on Windows, `pbcopy`/`pbpaste` on macOS. |
| `mixer.py` | Linux/PipeWire per-app volume/mute; ids are validated against the live list, and routing is never changed. Other platforms return unavailable. |
| `outputs.py` | Linux WirePlumber sinks from `wpctl status`; switches the default only after the chosen id appears in that live list. Other platforms return unavailable. |
| `mixpresets.py` | Named volume scenes stored in `config.json` by app name, so they survive stream-id changes; sanitised on every config load. |
| `levels.py` | Linux Party mode: records the default sink's monitor with `pw-cat` and turns 50 ms PCM frames into 8 bands. Ref-counted, output-only, stopped when the last phone leaves; unavailable elsewhere. |
| `discovery.py` | Read-only discovery of installed apps: XDG/Flatpak/Snap/Nix on Linux, Start menu via PowerShell on Windows, `.app` bundles on macOS; platform command templates. |
| `icons.py` | Resolves icon names/absolute paths (XDG themes on Linux), caches by content, and exposes only opaque LAN-only ids. |
| `activewindow.py` | Read-only focused-window detection: `kdotool` (KDE Wayland), Hyprland, Sway and X11 on Linux; Win32 foreground window on Windows; `lsappinfo` app name on macOS. Returns `app`, `class` and bounded `title` for context-page switching. Never calls KWin's interactive `queryWindowInfo`, which would take over the pointer. |
| `soundboard.py` | Platform sound-directory scan and allowlisted playback (`paplay`/`pw-cat`/`aplay` on Linux, `winsound`/MCI on Windows, `afplay` on macOS). |
| `system.py` | Subprocess runner, platform telemetry, volume and app launching; Linux uses `wpctl`/`systemd-run`/procfs, Windows uses Win32/Core Audio helpers, macOS uses `osascript`/`sysctl`/`vm_stat`/`pmset`. |
| `winaudio.py` | Synchronous Windows Core Audio wrapper (ctypes COM) for default-output volume and mute. |
| `fans.py` | Linux-only: reads HP `hwmon` fan RPM and `pwm1_enable`, and calls the installed root helper for only `auto` or `max`; never writes sysfs itself. Other platforms report unsupported. |
| `hub.py` / `connections.py` | Shared state polling and socket fan-out. |
| `cli.py` / `__main__.py` | Laptop CLI and uvicorn startup (proxy headers disabled). |

## 5. Frontend

Located in `phonedeck/web/`, ES modules with no bundler.

* `index.html` — app shell, five `#screen-*` sections, nav, pair screen, `#sheet` and `#dialog` modals.
* `main.js` — hash routing, aliases (`home`, `controls`, `devices`), connection chrome, startup wiring.
* `core.js` — `h()` DOM helper (text nodes only), event bus, state, toasts, focus-trapped sheets/dialogs, theme.
* `conn.js` — WebSocket, connect timeout, heartbeat, reconnection, acked requests, pairing.
* `dashboard.js`, `deck.js`, `apps.js`, `tools.js`, `settings.js` — screen modules.
* `deck.js` — button matrix, long-press reordering, page triggers and the multi-action step editor (media, volume,
  app, command and sound steps with delays; the laptop re-validates every step).
* `party.js` — full-screen canvas light show (Bars and Glow) driven by the `levels` stream; audio-reactive on Linux, explicit unavailable elsewhere.
* `audio.js` — Audio Control Center: master volume everywhere, plus Linux/PipeWire output switching, per-app mixer and saved scenes.
* `widgets.js` — shared media, volume, deck tile, app tile, telemetry and Cooling cards, the 35-widget catalog, grouped picker and timer controls.
* `style.css` — dark/light themes, 100dvh shell, safe-area insets, touch-sized controls, reduced-motion support.

`home.js`, `controls.js` and `devices.js` are compatibility shims for older bookmarks; aliases live in `main.js`.

## 6. Trust boundaries

* **Network:** private ranges only; no forwarded-header trust; strict same-origin CSP.
* **Allowlist:** only ids present in `config.json` can be launched by a `deck` device. Discovered apps/templates need
  `manage`.
* **Capabilities:** `deck` (default), `input` (clipboard, future keyboard/touchpad), `manage` (admin actions),
  `thermal` (HP fan Auto/Max; off by default).
* **Execution:** list-form subprocess calls only; no shell, no caller-supplied paths (sounds use scanned ids), no
  unbounded text (clipboard capped at 20 000 characters). Windows ShellExecute fallback is limited to a
  single-target allowlisted entry not found on `PATH`. Icons are served by opaque content-derived ids; the endpoint
  does not accept a path, and only resolved image files under the size cap are registered. The Linux fan helper is
  the one privileged call and accepts only `auto` or `max`; a matching sudoers rule limits it to those exact
  commands. The user service therefore omits `NoNewPrivileges=true`; see `SECURITY.md`. On Linux, audio output
  switching accepts only a sink id currently listed by `wpctl status`, so arbitrary PipeWire nodes remain
  unreachable; other platforms expose no such path.
* **Storage:** config writes are fsynced and backed up; revoked tokens are removed from `devices.json` immediately.
