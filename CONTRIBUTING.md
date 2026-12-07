# Contributing to PhoneDeck

Thanks for helping. PhoneDeck is a small, security-sensitive LAN tool, so the rules below matter more than style.

## Before you start

- Read [`SECURITY.md`](SECURITY.md). Its execution, capability, token, audio-capture and fan-write invariants are
  requirements, not suggestions.
- Check the [open issues](https://github.com/ViruTheVirusAnu/PhoneDeck/issues) and the [roadmap](ROADMAP.md).
- Report vulnerabilities privately through GitHub Security Advisories. Do not open a public issue.

## Development setup

```bash
git clone https://github.com/ViruTheVirusAnu/PhoneDeck.git
cd PhoneDeck
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/ruff check phonedeck tests scripts
```

The unit suite needs no server, desktop session or network. It uses temporary configs and fake `wpctl`,
`playerctl` and `loginctl` programs.

For UI changes, run the maintained browser smoke test. It starts a throwaway server with fake telemetry, audio and
fan data, then drives all five screens in Chromium:

```bash
.venv/bin/python -m playwright install chromium
.venv/bin/python tests/browser/smoke_ui.py
```

For installer changes, run `bash scripts/test_install.sh`. For Android changes, build and lint from `android/` with
JDK 17 and Android SDK 35 (`./gradlew assembleDebug lintDebug`); see [`android/README.md`](android/README.md).

## What a good change includes

- **Tests.** Any change to an action type, capability, validation path, config schema or installer behaviour needs
  a test in `tests/`. Security fixes need a test that proves the old behaviour is refused.
- **A changelog entry** under `## [Unreleased]` in [`CHANGELOG.md`](CHANGELOG.md), using the existing
  Added / Changed / Fixed sections.
- **Documentation** when setup, configuration, capabilities or the public API change.
- **A focused commit.** Keep unrelated refactors out of a bug fix; the maintainer reviews logically separated work.

## Security rules for code

- Never pass phone-supplied text to a shell. Commands are tokenized argument lists and come from laptop-side
  allowlists; the phone only sends fixed descriptors and entry ids.
- Every state-changing endpoint requires the bearer token; `/api/local/*` also requires loopback and
  `X-PhoneDeck-CLI: 1`.
- New capabilities are off by default and checked for every path, including each step of a multi-action sequence.
- Never call KWin's interactive `org.kde.KWin.queryWindowInfo`; it hijacks the pointer. Read-only adapters only.
- Never expose arbitrary files, paths, PipeWire node ids, icon ids or origin storage to the phone.
- Do not weaken the LAN-only guard, CSP or the Android WebView restrictions.

## Submitting

1. Fork the repository and create a topic branch.
2. Make the change, add tests and run the checks above.
3. Fill in the pull request template, including what you verified and on which environment.
4. Keep the pull request description factual; screenshots or a short recording help for UI changes.

The maintainer may ask for changes before merging. By contributing, you agree that your contribution is licensed
under the project's [MIT License](LICENSE).
