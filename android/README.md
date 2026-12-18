# PhoneDeck for Android (beta)

This is the installable companion for the PhoneDeck laptop service. It is a thin Kotlin shell around the same
web UI, so the laptop remains the single source of truth and nothing is sent to a cloud service.

Status: **0.1.0 beta**. LAN-only. Android 8.0 (API 26) or newer.

> QR pairing and LAN discovery are in this source tree. The published `0.1.0` APK predates them, so build a fresh
> APK through GitHub Actions (or locally) to use **Scan QR** and **Find laptops**. Manual entry still works on
> older APKs.

## What the app does

- Saves multiple laptop addresses and reconnects to the last one at launch.
- Pairs by scanning the QR code printed by `phonedeck pair` (**Scan QR**) or by choosing a laptop that answers on
  the local network (**Find laptops**); manual address and code entry remain available.
- Opens the existing PhoneDeck UI in a locked-down WebView.
- Keeps the pairing token in the **Android Keystore** (AES-GCM), not in plain app data.
- Blocks navigation away from the paired laptop and opens external links in the browser.
- Has a remembered **Keep screen on** switch in the overflow menu while the deck is open. It uses
  `FLAG_KEEP_SCREEN_ON` (no wake-lock permission) and clears when the app is paused or returns to the connect
  screen.
- Has no analytics, accounts, cloud relay, or location, microphone or storage permissions. The only extra
  permission is `CAMERA`, requested at runtime for optional QR scanning; frames are decoded on-device and never
  saved or uploaded, and the camera hardware is declared optional in the manifest.

## Install (no store)

1. Install and start PhoneDeck on the laptop (see the top-level README).
2. Download the latest APK from the repository's **Releases** page.
3. Allow installing unknown apps for your browser/file manager when Android asks.
4. Open the app and either tap **Scan QR** to scan the code printed by `phonedeck pair`, tap **Find laptops** to
   pick a laptop that answers on your Wi-Fi, or enter the laptop address (`192.168.0.42:8765`) by hand.
5. Confirm the laptop when scanning or discovering, then enter or check the 6-digit code and tap **Pair**.
   Scanning or discovering never pairs on its own.

The app needs a fresh build for the scanner and discovery; the published `0.1.0` APK only has manual entry.

### Updates with Obtainium

1. Install [Obtainium](https://github.com/ImranR98/Obtainium).
2. Add `https://github.com/ViruTheVirusAnu/PhoneDeck`.
3. Obtainium watches GitHub Releases and offers each new APK.

### IzzyOnDroid

IzzyOnDroid is an F-Droid-compatible repository for free and open-source Android apps. PhoneDeck is MIT-licensed,
so it qualifies. Open an issue at <https://gitlab.com/IzzyOnDroid/repo> with the repository URL and the APK
release. Users then add `https://apt.izzysoft.de/fdroid/repo` to Droid-ify or F-Droid.

## Build locally

You need JDK 17 and Android SDK 35. The Gradle wrapper is committed and pins Gradle 8.9, so you do not need a
separate Gradle install (Android Studio can also import the `android/` folder directly).

```bash
# Install the SDK command-line tools first if you do not have Android Studio.
export ANDROID_HOME="$HOME/Android/Sdk"
export PATH="$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"

cd android
./gradlew assembleDebug
# APK: app/build/outputs/apk/debug/app-debug.apk
```

The debug build uses the `.debug` application id, so it can be installed next to a release build.

## Release signing

Create the keystore **once** and keep it safe. Android only accepts an update signed with the same key. Losing
the keystore means users have to uninstall and reinstall.

```bash
keytool -genkeypair -v \
  -keystore phonedeck-release.jks \
  -alias phonedeck \
  -keyalg RSA -keysize 4096 -validity 10000
```

Back up `phonedeck-release.jks` and its passwords offline. Never commit them.

Add these GitHub Actions secrets (Settings → Secrets and variables → Actions):

| Secret | Value |
|---|---|
| `PHONEDECK_KEYSTORE_BASE64` | `base64 -w0 phonedeck-release.jks` |
| `PHONEDECK_KEYSTORE_PASSWORD` | keystore password |
| `PHONEDECK_KEY_ALIAS` | `phonedeck` |
| `PHONEDECK_KEY_PASSWORD` | key password |

The release workflow refuses to publish if any of them is missing.

## Release checklist

1. Update `versionCode` (always increase) and `versionName` in `app/build.gradle.kts`.
2. Update `CHANGELOG.md`.
3. Run the Python suite and the Android workflow.
4. Commit, tag `android-vX.Y.Z`, and push the tag.
5. CI builds a signed APK and AAB, writes `SHA256SUMS.txt`, and attaches them to the GitHub Release.
6. Verify the APK installs and can pair before announcing it.

Android releases use their own `android-v*` tag prefix so they do not collide with laptop-service releases. The
workflow also refuses to publish if `versionName` does not match the tag.

## Current limitations

- QR scanning needs a camera and the `CAMERA` permission; if either is unavailable, use **Find laptops** or
  manual entry. Discovery needs UDP port 8766 reachable on the local network.
- Plain HTTP on the LAN, so the app is for trusted home networks. There is no cloud/remote mode.
- No demo mode yet. Store reviewers need one; Obtainium and IzzyOnDroid users do not.
- The Android app version is independent of the laptop service version.

## Next milestones

1. Demo mode with bundled sample data.
2. Screenshots and store metadata (the MIT license and privacy policy are already in the repository).
3. Google Play closed testing only if mainstream reach becomes the goal.

For the full public-release path, see [`../LAUNCH.md`](../LAUNCH.md). The data policy is in
[`../PRIVACY.md`](../PRIVACY.md).
