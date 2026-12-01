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
- .github/         CI workflows for Python tests and Android releases
- scripts/         Utility scripts
- systemd/         User service
- tests/           Automated tests

## 4. Run Tests

From the project root:

    python -m unittest discover -s tests -v

The Android scaffolding has its own guardrail tests (`tests/test_android_shell.py`). To build the actual APK you
need JDK 17 and Android SDK 35; the committed Gradle wrapper pins Gradle 8.9 (`cd android && ./gradlew assembleDebug`).
The full steps, signing keys and release flow are in `android/README.md`. CI
(`.github/workflows/android.yml`) is the normal build gate.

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
