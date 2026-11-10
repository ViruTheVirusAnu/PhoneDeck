# PhoneDeck Security Architecture & Audit Record

This document outlines the security model of PhoneDeck, records security improvements made to the codebase, and provides explicit design constraints for future developers and AI agents working on this project.

---

## 1. Threat Model & Why Authentication is Mandatory

Unlike web applications that store personal user records (emails, passwords, databases), PhoneDeck's primary security objective is **Execution Control & Hardware Protection**.

### The Protected Assets
1. **Operating System Execution**: PhoneDeck invokes `systemd-run --user` to spawn detached desktop processes (terminals, browsers, tools).
2. **Session & System State**: Allowlisted actions can execute commands such as locking the desktop session (`loginctl lock-session`).
3. **Audio Routing**: WirePlumber/PipeWire mixer commands (`wpctl`) directly manipulate system sink volumes and mute states.
4. **Configuration Integrity**: The dashboard allows saving deck layouts, button bindings, and visual elements to `~/.config/phonedeck/config.json`.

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
  Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; connect-src 'self' ws: wss:; font-src 'self'
  ```
  Prevents cross-site scripting (XSS), inline script injection, and unauthorized outbound connections.
- **Clickjacking Protection**: Added `X-Frame-Options: DENY` to prevent dashboard embedding in malicious iframes.
- **MIME Sniffing Prevention**: Enforced `X-Content-Type-Options: nosniff`.
- **Privacy Preservation**: Added `Referrer-Policy: no-referrer` to avoid leaking internal network addresses.

### B. Pairing Hardening & Denial-of-Service Mitigation (`phonedeck/auth.py`)
- **Separation of IP Throttling vs. Global Code Burning**:
  - `MAX_BAD_PER_IP = 5`: Blocks and throttles an individual attacking IP with HTTP `429 Too Many Requests`.
  - `MAX_BAD_PER_CODE = 15`: Raised threshold before globally invalidating an active pairing code. This prevents a single rogue device on a shared Wi-Fi network from immediately burning the user's legitimate pairing code before they can type it in.
- **Timing-Safe Digest Comparisons**:
  All pairing code validations and token lookups utilize `hmac.compare_digest` to prevent side-channel timing attacks.
- **One-Way Token Hashing**:
  Raw tokens are never written to disk. Only SHA-256 hashes are stored in `devices.json`.

---

## 3. Core Security Invariants (Rules for Developers & AI Agents)

When adding features, refactoring, or generating code for PhoneDeck, **all future developers and AI models must preserve the following invariants**:

1. **Never Remove or Bypass Token Verification**:
   Endpoints in `server.py` that modify state or layout (`/api/layout`, `/api/devices/*`) MUST call `require_token(request)`. WebSocket connections in `session.py` MUST require an initial `auth` handshake message.
2. **Never Execute Arbitrary Shell Strings**:
   PhoneDeck relies on fixed allowlists (`cfg["apps"]` and `cfg["commands"]`). Commands must always be represented as tokenized argument lists (`argv: list[str]`) and resolved via `shutil.which`. The client phone sends only entry IDs, never shell commands.
3. **Preserve Capability Checks (`has_cap`)**:
   Action execution in `session.py` must verify device permissions (`deck`, `manage`, `input`) against `auth.has_cap(device_id, cap)` before invocation.
4. **Maintain Localhost Restriction for Administrative Endpoints**:
   Local endpoints (`/api/local/*`) must enforce loopback origin (`127.0.0.1` or `::1`) and the internal `X-PhoneDeck-CLI: 1` header via `require_local()`.
5. **Atomic File Operations**:
   All configuration and device writes must use atomic write patterns (`atomic_write_json`) and preserve file permissions (`0o600`).

---

## 4. Recommended Deployment Hardening

For users seeking maximum security:
- **Encrypted Transport**: For remote access outside trusted home networks, use an encrypted overlay mesh like **Tailscale** or **WireGuard** rather than port-forwarding.
- **Firewall Isolation**: Ensure your local firewall (e.g. `ufw` or `firewalld`) permits traffic on port `8765` only from known LAN subnets (`192.168.0.0/16` or `10.0.0.0/8`).
