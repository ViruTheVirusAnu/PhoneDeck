# Public Launch Checklist

This is the shortest path from the current private repository to a real, installable PhoneDeck app. Nothing here
has to be done in one day, and nothing should be committed or pushed until you choose to.

## 1. License (decided: MIT)

PhoneDeck is MIT-licensed; `LICENSE` is at the repository root and `pyproject.toml` declares the same identifier.
Keep the copyright notice in copies. If the copyright holder should be a legal name rather than the GitHub handle,
update `LICENSE` before the first public release.

MIT is permissive and OSI-approved, so IzzyOnDroid and F-Droid can list the app. Apache-2.0 (explicit patent grant)
or GPL-3.0 (copyleft) would also work but are not required.

## 2. Make the repository public

1. Confirm `LICENSE` is present (already added) and no secrets or personal paths are tracked (`git status`,
   `git grep`).
2. Commit the 2.4–2.7 work in logical pieces (service, web UI, tests, docs, Android, CI).
3. Merge to `main` and make the repository public.
4. Enable Issues and add the issue/PR templates if you want them.

## 3. Create the Android signing key (once)

Follow `android/README.md`. Keep the keystore and passwords offline. Add the four GitHub Actions secrets:

- `PHONEDECK_KEYSTORE_BASE64`
- `PHONEDECK_KEYSTORE_PASSWORD`
- `PHONEDECK_KEY_ALIAS`
- `PHONEDECK_KEY_PASSWORD`

The release workflow refuses to publish without them.

## 4. Build and verify

1. Push a commit that touches `android/**`; the **Android** workflow builds a debug APK artifact.
2. Download the artifact and install it on a real phone.
3. Pair with the laptop, restart the app, and confirm it reconnects; check that the token survives a reboot.
4. Test a few deck buttons, audio, and the landscape focus deck.

## 5. Publish the first Android release

1. Set `versionCode` (increase by one) and `versionName` in `android/app/build.gradle.kts`.
2. Update `CHANGELOG.md`.
3. Commit, then tag and push:

```bash
git tag android-v0.1.0
git push origin android-v0.1.0
```

4. CI publishes a signed APK, AAB and `SHA256SUMS.txt` to the GitHub Release. The workflow also refuses to
   publish if the APK's `versionName` does not match the tag.
5. The release APK uses the production application id. The debug APK uses `.debug`, so both can coexist;
   uninstall the debug build when you are done testing.

## 6. Obtainium

1. Install Obtainium.
2. Add `https://github.com/ViruTheVirusAnu/PhoneDeck`.
3. If it offers a release filter, use the `android-v` tag prefix or the `.apk` asset filter.
4. New `android-v*` releases then appear as updates.

## 7. IzzyOnDroid / F-Droid

1. Make sure `LICENSE`, `PRIVACY.md`, and a signed APK release exist.
2. Open an issue at <https://gitlab.com/IzzyOnDroid/repo> with the repository URL, the package id
   (`io.github.viruthevirusanu.phonedeck`), and the APK release.
3. IzzyOnDroid builds or verifies the APK and adds it to its F-Droid-compatible repository.
4. Official F-Droid is a later, slower step; it needs reproducible builds and metadata.

## 8. Google Play (only if you need mainstream reach)

- $25 one-time developer fee.
- New personal accounts must run a closed test with 12 testers for 14 days before production.
- Add a demo mode; reviewers do not have your laptop on their Wi-Fi.
- Provide a privacy policy URL (`PRIVACY.md` is a good start), Data Safety form, screenshots, feature graphic,
  and a 512×512 icon.
- Do not ship a thin "website in a WebView" wrapper without native pairing, saved laptops, and demo mode.

## 9. Slow, predictable releases

- `main` is always stable. Releases are tags, not a moving branch.
- Feature releases every 6–8 weeks; patch releases only for fixes and security.
- Freeze features during release week.
- Never break the phone protocol or config schema without a migration.
- Keep the `Unreleased` changelog section current.
- Document support tiers: supported (CachyOS/Arch + KDE Wayland), works with caveats, experimental.

## Current blockers before a public launch

- Git history: the 2.4–2.7 work is still uncommitted on `feature/v2.3`.
- One real install test on the laptop and phone.
- No QR pairing, LAN discovery, or demo mode yet (not blockers for Obtainium, but they are for a polished store
  listing).
