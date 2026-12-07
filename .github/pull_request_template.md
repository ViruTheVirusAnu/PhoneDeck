## What changed

<!-- Describe the problem and the change. Link an issue if there is one. -->

## Verification

- [ ] `python3 -m unittest discover -s tests -v`
- [ ] `ruff check phonedeck tests scripts`
- [ ] `python3 tests/browser/smoke_ui.py` (for UI changes)
- [ ] `bash scripts/test_install.sh` (for installer changes)
- [ ] `cd android && ./gradlew assembleDebug lintDebug` (for Android changes)

Environment used for manual checks:

<!-- Distro, desktop/Wayland, phone and Android version, browser or app build. -->

## Security checklist

- [ ] No phone-supplied text reaches a shell; actions remain fixed descriptors over laptop-side allowlists.
- [ ] State-changing endpoints still require the bearer token; local endpoints still require loopback and `X-PhoneDeck-CLI: 1`.
- [ ] New capabilities are off by default, listed in the docs, and checked on every path (including macro steps).
- [ ] No arbitrary file, path, PipeWire node id, icon id or storage access is exposed.
- [ ] The LAN-only guard, CSP and Android WebView restrictions are unchanged or stricter.

## Docs

- [ ] `CHANGELOG.md` has an `[Unreleased]` entry.
- [ ] Relevant docs are updated.
