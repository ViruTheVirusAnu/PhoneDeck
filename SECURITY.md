# PhoneDeck Security Architecture & Audit Record

This document outlines the security model of PhoneDeck, records security improvements made to the codebase, and provides explicit design constraints for future developers and AI agents working on this project.

---

## 1. Threat Model & Why Authentication is Mandatory

Unlike web applications that store personal user records (emails, passwords, databases), PhoneDeck's primary security objective is **Execution Control & Hardware Protection**.

### The Protected Assets
1. **Operating System Execution**: PhoneDeck spawns allowlisted desktop processes detached from the service (`systemd-run --user` on Linux, ShellExecute for single-target entries on Windows, `open`/detached children on macOS).
2. **Session & System State**: Allowlisted actions can execute fixed commands such as locking the desktop session (`loginctl lock-session` on Linux, `rundll32`/PowerShell on Windows, `osascript` on macOS).
3. **Audio Control**: Platform volume and mixer backends directly manipulate output volume and mute states (`wpctl`/PipeWire on Linux, Core Audio on Windows, `osascript` on macOS).
4. **Configuration Integrity**: The dashboard allows saving deck layouts, button bindings, and visual elements to `config.json` in the per-user config directory (`~/.config/phonedeck` on Linux, `%APPDATA%\PhoneDeck` on Windows, `~/Library/Application Support/PhoneDeck` on macOS).
5. **Thermal / Fan Hardware**: On supported Linux laptops the optional HP fan helper can switch between the driver's automatic and maximum fan modes. It is isolated behind a separate `thermal` capability and accepts only fixed arguments.

### The Boundary: Local Area Network (LAN)
PhoneDeck runs on port `8765`. On any shared network (home Wi-Fi with IoT devices, dormitories, coffee shops, or guest networks), the local subnet is **not a trusted security perimeter**. Without cryptographic pairing and capability checks:
- Any unauthorized device or rogue script on the same Wi-Fi could discover the port, blast audio, spam session locks, or launch applications.
- Any client could send `PUT /api/layout` requests and alter the PC's configuration.

---

## 2. Security Improvements Log

The following security enhancements have been applied to PhoneDeck:

### A. HTTP Security & Content Isolation (`phonedeck/server.py`)
- **Strict Content Security Policy (`CSP`)**:
  ```http
  Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' ws://<this-host>; font-src 'self'
  ```
  Prevents cross-site scripting (XSS), inline script injection, and unauthorized outbound connections.
- **Clickjacking Protection**: Added `X-Frame-Options: DENY` to prevent dashboard embedding in malicious iframes.
- **MIME Sniffing Prevention**: Enforced `X-Content-Type-Options: nosniff`.
- **Privacy Preservation**: Added `Referrer-Policy: no-referrer` to avoid leaking internal network addresses.
- **Icon delivery**: `/api/icons/<id>` is LAN-only and intentionally does not require a bearer token because `<img>`
  requests cannot attach one. It accepts only a 24-character content-derived id, serves only files previously
  resolved from an icon theme or an explicit local image path, rejects non-image extensions and files over 8 MiB,
  and sends `nosniff`. The caller can never supply a filesystem path.
- **Active-window context**: the focused window's app/class/title is broadcast only over the authenticated WebSocket
  (after pairing) and is truncated to 180 characters. It is used solely to switch deck pages; no window contents are
  read or captured.

### B. Pairing Hardening & Denial-of-Service Mitigation (`phonedeck/auth.py`)
- **Separation of IP Throttling vs. Global Code Burning**:
  - `MAX_BAD_PER_IP = 5`: Blocks and throttles an individual attacking IP with HTTP `429 Too Many Requests`.
  - `MAX_BAD_PER_CODE = 15`: Raised threshold before globally invalidating an active pairing code. This prevents a single rogue device on a shared Wi-Fi network from immediately burning the user's legitimate pairing code before they can type it in.
- **Timing-Safe Digest Comparisons**:
  All pairing code validations and token lookups utilize `hmac.compare_digest` to prevent side-channel timing attacks.
- **One-Way Token Hashing**:
  Raw tokens are never written to disk. Only SHA-256 hashes are stored in `devices.json`.

### C. Android Companion (`android/`)
- **Keystore-backed tokens**: each laptop's pairing token is encrypted with AES-GCM under a key generated in the
  Android Keystore. The bridge exposes only the currently loaded laptop's token; the web UI still falls back to
  localStorage in a normal browser.
- **Locked-down WebView**: JavaScript and DOM storage are enabled for the app, while file/content access is
  disabled, mixed content is refused, and navigation away from the paired laptop opens in the browser instead of
  the shell. The only additional permission is `CAMERA`, requested at runtime for optional QR scanning; camera
  frames are decoded on-device with ZXing core and never saved or uploaded, and the camera hardware is marked
  optional in the manifest. There is no location, microphone, storage, analytics, account or cloud permission.
- **Strict QR pairing**: the Android scanner accepts only a `phonedeck://pair` v1 payload with exact fields
  `v=1`, a valid host, a port in `1..65535` and a six-ASCII-digit code; unknown schemes, paths, parameters,
  duplicate query values and malformed fields are rejected. The parsed target must normalize to the same HTTP
  host and port, the app shows a confirmation dialog naming the laptop, and only then loads the normalized
  laptop origin with `#pair=<6 digits>`. The web pairing screen consumes only that exact fragment, fills the
  existing `#pair-code` input, removes the fragment with `history.replaceState` before connecting, and never
  auto-submits; an already-paired phone ignores the fragment. The pairing fragment is never sent in HTTP
  requests, and QR payloads/pairing codes are not logged.
- **Secret-free LAN discovery**: the laptop's UDP responder listens on port `8766` (overridden by
  `PHONEDECK_DISCOVERY_PORT`; `0` disables it) in a daemon thread. It ignores malformed, oversized,
  wrong-version and extra-field probes as well as non-private/non-loopback/non-link-local peers. Replies contain
  only `phonedeck`, `v`, cleaned `name`, `port`, `protocol` and `version` — never pairing codes, tokens, device
  lists, configuration, paths or usernames beyond the configured display name. Discovery never pairs, connects or
  changes state, and a bind failure logs a warning without stopping the HTTP service.
- **LAN-only transport**: the app serves the laptop over private-network HTTP, so cleartext is enabled. It is not
  a remote-access client; use WireGuard or Tailscale separately if you need that.
- **Release signing**: CI signs release builds from GitHub Actions secrets. The keystore and passwords must never
  be committed; losing them prevents in-place updates.

---

## 3. Core Security Invariants (Rules for Developers & AI Agents)

When adding features, refactoring, or generating code for PhoneDeck, **all future developers and AI models must preserve the following invariants**:

1. **Never Remove or Bypass Token Verification**:
   Endpoints in `server.py` that modify state or layout (`/api/layout`, `/api/devices/*`) MUST call `require_token(request)`. WebSocket connections in `session.py` MUST require an initial `auth` handshake message.
2. **Never Execute Arbitrary Shell Strings**:
   PhoneDeck relies on fixed allowlists (`cfg["apps"]` and `cfg["commands"]`). Commands must always be represented as tokenized argument lists (`argv: list[str]`) and resolved via `shutil.which` (on Windows, a single-target entry not found on `PATH` may use `os.startfile` for App Paths or registered URI handlers). The client phone sends only entry IDs, never shell commands.
3. **Preserve Capability Checks (`has_cap`)**:
   Action execution in `session.py` must verify device permissions (`deck`, `manage`, `input`, `thermal`) against `auth.has_cap(device_id, cap)` before invocation. `thermal` is off by default and only covers the two fixed fan modes below. Multi-action buttons are validated step by step: nested macros are refused, and every step's capability is collected and checked before the first step runs, so a sequence cannot escalate beyond its individual actions.
4. **Maintain Localhost Restriction for Administrative Endpoints**:
   Local endpoints (`/api/local/*`) must enforce loopback origin (`127.0.0.1` or `::1`) and the internal `X-PhoneDeck-CLI: 1` header via `require_local()`.
5. **Atomic File Operations**:
   All configuration and device writes must use atomic write patterns (`atomic_write_json`) and preserve private permissions where the platform supports POSIX modes (`0o600` files / `0o700` config directories on Linux and macOS via `compat.restrict_file`/`compat.restrict_path`). Windows stores files under the user-profile `%APPDATA%\PhoneDeck` directory and relies on its ACLs; do not weaken those paths or add world-readable locations.
6. **Never Address Raw System IDs from the Phone**:
   Identifiers that map to live system objects (PipeWire stream/node ids, icon ids) must be validated server-side
   against a list or registry before use. A phone must never be able to name an arbitrary system object.
7. **Audio Capture Is Output-Only and Opt-In**:
   Party mode audio capture is available only on Linux PipeWire and may only record the monitor of the default output
   (`pw-cat --record --target <sink>.monitor`), never a microphone or an arbitrary source. Capture starts only when a
   paired phone with `deck` explicitly sends `{"type":"levels","on":true}` and must stop when the last such phone
   leaves. On Windows/macOS the levels path must return an explicit unavailable state without attempting microphone
   access.
8. **Fan Writes Stay Behind Fixed Descriptors**:
   The phone may only ask for `auto` or `max`; it can never supply a duty cycle, fan index or shell text. The
   installed `/usr/local/libexec/phonedeck-fan` helper validates that one argument, finds the HP hwmon chip,
   writes `pwm1_enable` (`2` or `0`), and confirms the kernel accepted it. The sudoers rule permits only those
   two exact command lines. The Python service never writes sysfs directly.

   The user service intentionally does **not** set `NoNewPrivileges=true`: that flag prevents the helper from
   crossing the sudo boundary. If you do not use fan control, you can re-enable it in the unit and remove the
   helper plus `/etc/sudoers.d/phonedeck-fan`.
9. **The Android Bridge Stays Origin-Scoped**:
   `PhoneDeckNative` may only read, write or clear the token for the laptop origin currently loaded in the
   WebView. Never add bridge methods that expose arbitrary storage, files, other origins, or shell access.
10. **QR and Discovery Stay Confirmation-Only and Secret-Free**:
    A scanned QR or discovered laptop may only offer an address and (for QR) prefill the one-time code; the user
    must still confirm the laptop and tap **Pair** in the web pairing screen. Discovery responses never include
    pairing codes, tokens, device lists, configuration or paths, and the web screen must remove the `#pair=`
    fragment with `history.replaceState` before connecting without ever auto-submitting.

---

## 4. Recommended Deployment Hardening

For users seeking maximum security:
- **Encrypted Transport**: For remote access outside trusted home networks, use an encrypted overlay mesh like **Tailscale** or **WireGuard** rather than port-forwarding.
- **Firewall Isolation**: Ensure your local firewall (e.g. `ufw` or `firewalld` on Linux, Windows Firewall, or the macOS Application Firewall) permits traffic on TCP `8765` (and UDP `8766` for optional LAN discovery) only from known LAN subnets (`192.168.0.0/16` or `10.0.0.0/8`).

---

## 5. Reporting a Vulnerability

Please do **not** open a public issue for a security problem. Use GitHub's private vulnerability reporting:

<https://github.com/ViruTheVirusAnu/PhoneDeck/security/advisories/new>

Include the affected version, the environment, a minimal reproduction, and the impact you believe is possible.
Remove pairing tokens, device files, usernames and internal addresses from logs. If private reporting is unavailable,
contact the maintainer through the GitHub profile linked from the repository.

PhoneDeck is a LAN-only hobby project maintained on a best-effort basis. There is no bounty program, but valid
reports are acknowledged and fixed as quickly as possible. Please give the maintainer a reasonable chance to ship a
fix before publishing details.
