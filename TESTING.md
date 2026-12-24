# Testing Guide

## 1. Python unit / integration suite

PhoneDeck uses Python's standard `unittest` framework. No server, network or real desktop tools are required: the
suite installs tiny fake `wpctl`, `playerctl` and `loginctl` programs on `PATH` and uses temporary config files.
`tests/test_compat.py` additionally mocks Windows and macOS platform checks on Linux to exercise their paths, parsers,
defaults and unavailable states; this is not an on-device test.

From the project root:

```bash
python3 -m unittest discover -s tests -v
```

Expected: **435 tests, OK**. To run a single file directly, use `.venv/bin/python -m unittest tests.test_hardening -v`
(or `python3 -m unittest tests.test_hardening -v` in an environment with `requirements.txt` installed). Cross-platform
regression coverage runs with `.venv/bin/python -m unittest tests.test_compat -v`.

What is covered:

| Area | Tests |
|---|---|
| Config defaults, validation, migrations, backups | `test_config.py`, `test_migrations.py` |
| Pairing, throttling, capabilities, revocation | `test_core.py`, `test_device_management.py` |
| Protocol v2 session, acks, confirmations, macro caps, serialized long actions | `test_session.py` |
| Action allowlist, macro step validation/delays and execution order | `test_registry.py` |
| HTTP glue, headers, sounds, telemetry, backups | `test_server_glue.py`, `test_hardening.py` |
| Apps/commands manager, clipboard, discovered apps | `test_app_command_manager.py`, `test_hardening.py`, `test_stage2_discovery.py` |
| Icon theme resolution, safe icon serving, fallbacks | `test_icons.py` |
| Mocked Windows/macOS paths, parsers, native branches and unavailable states | `test_compat.py` |
| Context-page triggers and active-window adapters | `test_profiles.py`, `test_activewindow.py` |
| HP fan status and the fixed Auto/Max helper | `test_fans.py` |
| Audio output parsing/validation and the narrow `wpctl set-default` path | `test_outputs.py` |
| Frontend module/wiring guardrails | `test_stage1_navigation.py` |
| Android shell manifest, Keystore bridge and CI wiring | `test_android_shell.py` |
| Package, pyproject and changelog versions agree | `test_release_metadata.py` |

CI also runs `ruff check phonedeck tests scripts` on every push. The configured rules only cover syntax errors,
undefined names and dead imports; the project is not auto-formatted.

The Android APK itself is built in CI (`.github/workflows/android.yml`) with JDK 17 and Android SDK 35. That
workflow runs `assembleDebug` and `lintDebug` on `android/**` changes and publishes a signed APK, AAB and
`SHA256SUMS.txt` on `android-v*` tags. Local APK builds are optional and need the Android SDK; see
`android/README.md`.

## 2. Installer self-test

```bash
bash scripts/test_install.sh
```

It uses a fake `systemctl` to verify install, upgrade and rollback into a temporary `HOME`. No real service is touched.

## 3. Browser smoke test (CI and local)

`tests/browser/smoke_ui.py` starts a temporary server with a throwaway config, pairs a device, grants `manage`,
`input` and `thermal`, and drives Chromium through all five screens (including Tools, fan Auto/Max, audio output
switching, the Dashboard mixer/scenes, multi-action buttons and Party mode). It uses a fake HP hwmon tree, helper and
PipeWire state, so it never touches real fans or audio. It also long-press drags a deck button, builds and runs a
two-step multi-action button, checks that a real icon decodes, and verifies there are no browser errors. It is not
part of `unittest discover`.

CI runs this test on every push with Python 3.14 and keeps `/tmp/phonedeck-*.png` as the
`phonedeck-ui-screenshots` artifact. The README screenshots are taken from the same fake-data run, so they never
contain a real laptop name, telemetry, app list or audio state. The smoke harness currently exercises the Linux
fake-tool environment; Windows/macOS runtime compatibility still needs a manual run on those hosts (the mocked suite
only verifies the code branches).

```bash
python3 -m pip install -r requirements-dev.txt
python3 -m playwright install chromium
python3 tests/browser/smoke_ui.py
```

Expected: `UI smoke OK — five screens, live telemetry + graphs, fan Auto/Max, audio output/mixer/scenes, multi-action buttons, real icons, drag reorder, context triggers, landscape focus deck, live capabilities, app mixer + scenes, Party mode audio levels, Add app/command, Tools, no browser errors`.

`tests/browser/ui_suite.py` and `real_backend_e2e.py` are **legacy** suites for the pre-2.4 DOM. They exit with a
pointer to `smoke_ui.py` unless `PHONEDECK_RUN_LEGACY_UI=1` is set.

## 4. Manual smoke test

1. `bash install.sh`, then `phonedeck pair` and open the printed address on the phone.
2. Dashboard: media controls, the **Audio** card (master volume, output pill, mixer and scenes), telemetry badge
   shows "Live". Switch the output pill to another sink and back; play audio in an app and confirm the card's
   **Mixer** changes only that app's level.
3. Deck: edit a button, add a page, long-press and drag a button to a new position, press a confirmed button
   (confirmation sheet must appear). Real icons should load; media/volume buttons should show their live state.
   Create a **Multi-action sequence** with two volume or media steps, confirm the tile shows its step count, and
   press it; the steps must run in order and the tile must flash its ack. Add a trigger, focus that app, and confirm
   the page switches; selecting another page manually must still work.
   **The desktop mouse pointer must stay a normal arrow and clicking must work normally while the phone is
   connected** — context detection is a read-only query and must never take over the pointer.
4. Apps (with `manage`): one-click Add a discovered app, use Rescan, toggle hidden apps, add a template command,
   edit an app and a command, then open a discovered app.
5. Tools: with `input` granted, send text to the laptop clipboard and read it back; play a sound. With audio
   playing in an app, move that app's slider and mute it; other apps and the master volume must not change.
   The slider must stay where you released it. **Solo** must mute the other apps, **Mute all** must silence
   everything, and **Save scene** then applying the chip must restore the saved levels.
6. Party mode: on the Dashboard tap **Party mode** while music is playing. The phone must go full-screen and the
   bars must move with the beat; **Glow** must change the look; tapping the background (or ×) must return and
   stop the show. If it says `pw-cat` is missing, install PipeWire; if it stays silent, check the default output.
7. Settings: unpair the phone — no modal should remain over the pairing screen; re-pair and confirm stale data is gone.

## 5. Regression rule

Any change to an action type, capability, validation path or config schema must add a test to `tests/`. Security fixes
must include a test that demonstrates the previously broken behavior is refused.
