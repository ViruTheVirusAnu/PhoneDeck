# PhoneDeck — Agent Guide

LAN-only control panel where an Android phone (or browser) controls a Linux desktop over local HTTP/WebSocket.
Read `SECURITY.md` before touching actions, capabilities, tokens, the Android bridge, the LAN guard or CSP.
Architecture details are in `ARCHITECTURE.md`; setup, releases and Android steps are in `README.md`,
`DEVELOPMENT.md`, `TESTING.md` and `android/README.md`.

## Layout / entrypoints

- `phonedeck/` — Python 3.10+ FastAPI service. `server.py`: thin HTTP/WS routes, LAN guard, CSP, security headers.
  `session.py`: protocol v2 validation → confirmation → capability check → ack (serialized macro runner);
  `registry.py`: the only action-type list; `auth.py`: pairing codes, throttling, token hashes, capabilities,
  revocation; `protocol.py`: WS constants; `hub.py`/`connections.py`: shared telemetry poller and per-device
  sockets; `config.py`/`migrations.py`: validated config, atomic fsynced writes, backups, versioned migrations.
  Feature modules: `actions.py`, `system.py`, `media.py`, `mixer.py`, `mixpresets.py`, `outputs.py`, `levels.py`,
  `fans.py`, `icons.py`, `art.py`, `activewindow.py`, `discovery.py`, `soundboard.py`, `clipboard.py`, `toggles.py`.
  `cli.py`: laptop CLI (`phonedeck pair` prints terminal QR + code/address; device/cap/doctor commands).
  `__main__.py`: uvicorn startup plus UDP discovery responder; `lan.py`, `pairing.py`, `qr.py`: discovery payload
  and QR URI; `doctor.py`: read-only diagnostics.
- `phonedeck/web/` — dependency-free vanilla ES modules, no node/bundler/build step. `index.html` shell;
  `main.js` hash router/startup (consumes only exact `#pair=<6 digits>`, clears fragment before connecting);
  `core.js` DOM helper/event bus/toasts/focus-trapped sheets/theme; `conn.js` WS reconnect/acks; screen modules
  `dashboard.js`, `deck.js`, `apps.js`, `tools.js`, `settings.js`, `devices.js`, `audio.js`, `party.js`,
  `aura.js`, `techno.js`, `beat.js`, `widgets.js`, `icon-upload.js`; `home.js`/`controls.js` are compatibility
  shims; `style.css` holds all tokens, themes and accessibility/coarse-pointer rules.
- `android/` — independent Kotlin WebView companion (minSdk 26, target/compileSdk 35, JDK 17, Gradle 8.9 wrapper;
  own `versionCode`/`versionName` and `android-v*` release line). `MainActivity.kt` owns connect screen, WebView,
  origin-scoped `PhoneDeckNative` bridge and scanner/discovery UI; `TokenStore.kt` keeps tokens in Android
  Keystore AES-GCM (never plaintext); `HostStore.kt` holds saved laptops; QR/discovery helpers are
  `QrScanActivity.kt`, `PairingQr.kt`, `LaptopTarget.kt`, `LanDiscovery.kt`.
  `res/layout/activity_main.xml` and `res/layout-w600dp/activity_main.xml` must keep identical ordered IDs.
- `tests/` — unittest + static guardrails; `tests/browser/smoke_ui.py` is the maintained fake-server Playwright
  smoke. `scripts/` installer helpers/self-test. `.github/workflows/`: CI, server `v*` releases, Android
  `android-v*` releases. No GitHub Pages workflow exists.
- Public site lives only on the separate `origin/gh-pages` branch at
  `https://viruthevirusanu.github.io/PhoneDeck/` (static landing page with `robots.txt`, `sitemap.xml`, JSON-LD,
  404 page and its own assets). It is not in the worktree and is not deployed by the server; update it separately
  only with approval. Do not confuse it with the LAN app UI, add SEO/meta files to the repo root expecting them
  served, move hosting to Vercel/cloud, invent search/ranking claims, or run paid SEO/backlink actions.

## Hard rules

- No commit, push, tag, release, deploy or Android build without explicit user approval. Ask before deleting files
  or installing dependencies. Never touch untracked root `input`, `manage`, `thermal`.
- LAN-only: private/loopback/link-local peers only; no cloud relay, accounts, analytics, telemetry or remote access.
  Preserve `require_token`/`require_local`, capability checks (`deck` default; `manage`, `input`, `thermal` off by
  default), fixed action descriptors/allowlists, confirmation rules, CSP and origin-scoped `PhoneDeckNative`.
- Never call `org.kde.KWin.queryWindowInfo` (interactive pointer hijack; `activewindow.py` forbids it). Read-only
  adapters only.
- No new Python packages, npm/build steps, fonts/CDNs or Android permissions/libraries without approval. Approved
  Android QR stack is CameraX `1.4.1` + ZXing core `3.5.3`; manifest adds only `CAMERA` with camera hardware
  marked optional. No Play Services, ML Kit, location, storage, microphone or analytics.
- QR/discovery may only prefill/offer a laptop address and one-time code; the user must still confirm and tap
  **Pair**. Codes expire in 5 minutes and work once. Web consumes only exact `#pair=<6 digits>`, fills `#pair-code`,
  clears it with `history.replaceState` before connecting, never auto-submits, and never sends the fragment in HTTP
  or logs. Discovery is UDP `8766` (override `PHONEDECK_DISCOVERY_PORT`; `0` disables) and replies contain only
  `phonedeck`, `v`, `name`, `port`, `protocol`, `version` — never codes, tokens, devices, config or paths.
- Frontend conventions: preserve the five-screen nav and vanilla ES modules; don't duplicate DOM/state logic or
  add a framework/state layer. Keep safe-area/`100dvh` layout, touch/keyboard accessibility, live-region updates,
  inert/focus-restored sheets, visible focus, ≥44px coarse-pointer targets (coarse rules stay last in `style.css`),
  reduced-motion rules, loading/disconnected/error states, and the theme/token system (`Dark`, `Light`, `System`,
  `Aura`, `Techno`). Aura/Techno are phone-side presentation only and never call the laptop.
- Config/migrations (`config.py`, `migrations.py`): preserve validation, atomic fsynced `0o600` writes, rotating
  backups and versioned migrations; never silently discard user config. Runtime data lives under
  `~/.config/phonedeck/` (`config.json`, `devices.json`), never in the repo.
- Release rules: server `vX.Y.Z` tags require `phonedeck/__init__.py`, `pyproject.toml` and a matching
  `## [X.Y.Z]` section in `CHANGELOG.md`; Android `android-vX.Y.Z` tags require matching `versionName` and bumped
  `versionCode` in `android/app/build.gradle.kts`, with CI refusing missing `PHONEDECK_*` signing secrets. Keep
  `CHANGELOG.md` under `## [Unreleased]` until release approval; never create/push tags or publish releases without
  explicit authorization. MIT license, copyright `ViruTheVirusAnu`.
- Action types, capabilities, validation/auth/protocol or config-schema changes need regression tests (`tests/`,
  `TESTING.md`). Use test fakes and temporary directories; never touch real audio, fan, clipboard or user config.

## Commands (run from repo root)

```bash
# Use the existing .venv: system python3 lacks FastAPI, so direct module commands fail with imports.
# Unit/integration suite: no server, network or desktop tools needed (fake wpctl/playerctl/loginctl on PATH).
.venv/bin/python -m unittest discover -s tests
.venv/bin/python -m unittest tests.test_hardening -v        # focused security/config regression module
.venv/bin/python -m unittest tests.test_android_shell -v    # Android static guardrails
.venv/bin/python -m unittest discover -s tests -p test_lan_discovery.py -v

# Installer rollback self-test (fake systemctl, temporary HOME; never touches the real service).
bash scripts/test_install.sh

# Lint (CI: ruff check phonedeck tests scripts; E9/F only, no formatter).
# ruff is not on PATH in this shell; use the installed binary:
/tmp/opencode/pw/bin/ruff check phonedeck tests scripts

# Browser smoke: starts a throwaway fake server on port 8799 with PHONEDECK_DISCOVERY_PORT=0,
# writes /tmp/phonedeck-*.png screenshots. Prereqs: pip install -r requirements-dev.txt && playwright install chromium.
# System python lacks Playwright here; .venv/bin/python has it. Chromium path for this shell:
PHONEDECK_CHROMIUM=/home/viru/.hermes/tools/chromium-1208/chrome-linux64/chrome \
  .venv/bin/python tests/browser/smoke_ui.py

# XML parse check after Android resource edits.
python3 -c "import xml.etree.ElementTree as ET, pathlib; [ET.parse(p) for p in pathlib.Path('android/app/src/main/res').rglob('*.xml')]"

# Deploy server/web to live service (only with approval; runs on host from this Flatpak shell).
flatpak-spawn --host bash -lc 'cd /home/viru/Desktop/phonedeck && PHONEDECK_FAN_HELPER=0 bash install.sh'
```

Android CI gate: `.github/workflows/android.yml` runs `./gradlew --no-daemon assembleDebug lintDebug` with JDK 17,
Android SDK 35 and the Gradle 8.9 wrapper. Local equivalent is
`cd android && ./gradlew --no-daemon assembleDebug lintDebug`, but this shell has no `java`/`ANDROID_HOME`/SDK;
treat Actions as the build gate and never claim local Android verification or install SDK/JDK tooling without
approval. Do not loosen `test_committed_gradle_wrapper_pins_gradle` to accept Dependabot's Gradle 9.9.3 branch;
the wrapper intentionally pins Gradle 8.9 unless a deliberate wrapper upgrade is approved.

## Skills / workflow routing

Load installed skills only when their trigger matches; do not load the whole library or overlapping variants.
- Bugs/security: `investigate-first`, `systematic-debugging`, `surgical-patch`, `verification-before-completion`.
- Features/refactors: `brainstorming` only for genuinely open design, `writing-plans`/`executing-plans` for
  multi-step work, `lean-build`, `test-driven-development` where useful, `safe-refactor`.
- Reviews: `requesting-code-review`, `receiving-code-review`.
- Frontend: `frontend-design`; `ui-ux-pro-max` when useful. `ui-styling` assumes Tailwind/Radix/shadcn — do not let
  it add those dependencies to this vanilla app.
- SEO/distribution (only for `origin/gh-pages` or launch docs): `on-page`, `google-search-console`,
  `seo-title-optimization`, `unslop-seo`. Many `ahrefs`/`dataforseo`/marketing/design skills need MCP servers or
  API keys not configured here; never run paid tools, backlink orders or external submissions without approval.
- `cavecrew` references subagents not available here; caveman variants overlap. Skip unless explicitly requested.
- Do not change global skills/MCP/OpenCode config without approval or break working integrations.

## Environment / pitfalls

- No `node` in PATH; never introduce an npm/bundler/build pipeline. Use `.venv/bin/python` for Python tests/smoke
  here (it has FastAPI + Playwright 1.65); system `python3` lacks FastAPI/Playwright and direct module commands fail
  (full `python3 -m unittest discover -s tests` passes only via test stubs, so don't rely on it). Ruff is at
  `/tmp/opencode/pw/bin/ruff`; `/tmp/opencode/pw/bin/python` also has Playwright. The smoke script sets
  `PHONEDECK_DISCOVERY_PORT=0`; keep test/demo servers (e.g. `marketing/record_demo.py`) off live UDP `8766`.
- Dependencies: `requirements.txt` has ranges, `requirements.lock` holds exact installer pins, and
  `requirements-dev.txt` adds Playwright 1.65 + ruff 0.17.6. Don't edit dependency ranges/lock without
  justification; refresh the lock in a clean Python 3.14 venv per `DEVELOPMENT.md` §4.1.
- OpenCode runs through Flatpak here: the active config is
  `~/.var/app/ai.opencode.opencode/config/opencode/opencode.jsonc`; `~/.config/opencode/opencode.json` is a
  separate host config. Check `XDG_CONFIG_HOME` before editing either one; preserve existing working MCP/skills
  and don't change global OpenCode settings without approval.
- `tests/browser/ui_suite.py` and `real_backend_e2e.py` target the pre-2.4 DOM; they refuse to run unless
  `PHONEDECK_RUN_LEGACY_UI=1`. Use `smoke_ui.py`.
- `install.sh` prefers `requirements.lock`, stages into `~/.local/share/phonedeck/app` and rolls back on service
  failure. The systemd user unit intentionally omits `NoNewPrivileges` so the narrow HP fan helper can use its
  sudoers rule; `PHONEDECK_FAN_HELPER=0` skips installing that helper. Do not change fan/thermal paths without
  reading `SECURITY.md`.
- Web assets are served `Cache-Control: no-cache`, but already-open phone pages do not hot-reload; redeploy and
  reload/reopen before asking for live verification.
- On-device checks always need the user/a fresh APK built by Actions; never claim an Android UI/native feature is
  verified from static tests alone.

## Current state (confirm with `git status` / `git log`; saved 2026-12-18)

- Branch `qr-discovery` from `main` (`ba519c2`): QR pairing + LAN discovery changes are uncommitted (Python
  encoder/URI/discovery, web `#pair=` prefill, Android scanner/discovery, docs/tests). No commit, push, tag,
  release, deploy or APK build yet. `AGENTS.md` and `docs/superpowers/` are also untracked; do not commit them
  without approval.
- Version remains `2.8.0`; existing `android-v0.1.0` APK predates the QR scanner and discovery and needs a fresh
  GitHub Actions APK. The `gh-pages` site still advertises v2.7.0 and calls QR/discovery planned; update it only
  after the branch work lands and with approval.
- On-device verification pending: Deck portrait, Focus landscape, Techno/haptics/keep-screen-on, Party beat
  haptics, icon upload, IME/`layout-w600dp`, and QR scan/LAN discovery/pairing with a fresh APK.
