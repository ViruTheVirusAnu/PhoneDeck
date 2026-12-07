# PhoneDeck Development Guide

## 1. Project Overview

PhoneDeck is a local-network PC remote-control dashboard.

Backend:
- Python
- FastAPI
- Uvicorn

Frontend:
- HTML
- CSS
- JavaScript

System integrations:
- PipeWire / WirePlumber
- playerctl / MPRIS
- systemd user services

## 2. Development Environment

Requirements:
- Python 3.10+
- Python venv
- Git
- playerctl
- WirePlumber

## 3. Project Structure

- phonedeck/       Backend application
- phonedeck/web/   Frontend files
- android/         Android companion app (Kotlin WebView shell)
- .github/         CI workflows for tests, server releases and Android releases
- docs/            README screenshots, captured from the fake-data browser smoke
- scripts/         Utility scripts
- systemd/         User service
- tests/           Automated tests

## 4. Run Tests

From the project root:

    python -m unittest discover -s tests -v
    ruff check phonedeck tests scripts
    python tests/browser/smoke_ui.py

CI (`.github/workflows/ci.yml`) runs ruff, the full unit suite on Python 3.10–3.14, the installer self-test and the
browser smoke test on every push. The browser job uploads its screenshots as an artifact. See `TESTING.md` for the
manual checklist and test coverage.

The Android scaffolding has its own guardrail tests (`tests/test_android_shell.py`). To build the actual APK you
need JDK 17 and Android SDK 35; the committed Gradle wrapper pins Gradle 8.9 (`cd android && ./gradlew assembleDebug lintDebug`).
The full steps, signing keys and release flow are in `android/README.md`. CI
(`.github/workflows/android.yml`) is the normal build gate.

## 4.1 Dependencies

`requirements.txt` holds the supported ranges. `requirements.lock` holds the exact versions verified on Python 3.14
and is what `install.sh` prefers. Refresh the lock in a clean Python 3.14 venv after changing the ranges:

    python3 -m venv /tmp/phonedeck-lock
    /tmp/phonedeck-lock/bin/pip install -r requirements.txt
    /tmp/phonedeck-lock/bin/pip freeze > requirements.lock

Keep the explanatory header comment at the top of `requirements.lock`. `requirements-dev.txt` adds Playwright and
ruff on top of the lock.

## 5. Git Workflow

Check current changes:

    git status

Review differences:

    git diff

Stage changes:

    git add .

Commit changes:

    git commit -m "Describe your changes"

## 6. Development Rules

- Work on one feature at a time.
- Test before committing.
- Preserve existing functionality.
- Document configuration changes.
- Back up configuration before migrations.
- Never expose the local service publicly by default.
- Avoid unnecessary system-wide modifications.
- Read `SECURITY.md` before touching actions, capabilities, tokens or the Android bridge.

## 7. Releases

Server/web releases use `vX.Y.Z` tags and do not require an APK:

1. Move the `[Unreleased]` entries in `CHANGELOG.md` under `## [X.Y.Z] - YYYY-MM-DD`.
2. Set the same version in `phonedeck/__init__.py` and `pyproject.toml`. `tests/test_release_metadata.py` fails if
   they disagree or the changelog entry is missing.
3. Run the tests, commit, then tag and push:

       git tag vX.Y.Z
       git push origin vX.Y.Z

4. `.github/workflows/release.yml` checks the tag against both version files, builds
   `phonedeck-X.Y.Z.tar.gz` from the tag, writes `SHA256SUMS.txt`, and publishes both to the GitHub Release.

Android releases are independent: bump `versionCode`/`versionName` in `android/app/build.gradle.kts`, then use an
`android-vX.Y.Z` tag. The Android workflow verifies that the APK's `versionName` matches the tag.
