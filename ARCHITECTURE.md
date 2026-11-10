# PhoneDeck Architecture

## 1. Overview

PhoneDeck uses a client-server architecture.

The Android phone acts as the client.
The Linux computer runs the backend server.

Communication happens over the local network using HTTP and WebSockets.

## 2. System Architecture

    Android Phone
          |
          | HTTP / WebSocket
          |
          v
    FastAPI Backend
          |
          |-------------------|
          |         |         |
          v         v         v
        Media     System    Actions
          |         |         |
          v         v         v
      playerctl   wpctl   systemd-run

## 3. Backend Modules

- server.py: HTTP routes, WebSocket connections and message handling.
- auth.py: Pairing and authentication.
- config.py: Configuration storage and validation.
- media.py: Media-player integration.
- system.py: System volume and related controls.
- actions.py: Allowlisted application actions.
- cli.py: Command-line interface.

## 4. Frontend

Located in phonedeck/web/.

- index.html: Dashboard structure.
- style.css: Visual design.
- app.js: Client-side logic and communication.

## 5. Configuration and State

Configuration files are stored in:

    ~/.config/phonedeck/

Application files are stored in:

    ~/.local/share/phonedeck/

## 6. Service Management

PhoneDeck runs as a systemd user service:

    phonedeck.service

The service starts the FastAPI backend.

## 7. Security

PhoneDeck implements an access-control and execution-guard model detailed in `SECURITY.md`. Key pillars include:
- One-time pairing codes with timing-safe comparison (`hmac.compare_digest`).
- SHA-256 hashed authentication tokens stored with `0o600` permissions.
- Network guard rejecting any client outside private LAN/loopback ranges.
- Hardened HTTP security headers (`Content-Security-Policy`, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`).
- Rate limiting and pairing DoS protection.
- Action allowlisting (clients only send IDs, never arbitrary shell commands).
- Strict separation of device capabilities (`deck`, `manage`, `input`).
- Localhost-only administrative endpoints for CLI commands (`phonedeck pair`, `devices`, `revoke`).

For a full breakdown of invariants and threat model, see [SECURITY.md](SECURITY.md).

## 8. Future Architecture

Planned independent modules:

- Soundboard integration.
- Discord integration.
- Touchpad and input control.
- Macro execution.
- Plugin system.
- Cross-platform system adapters.
- Desktop application shell.
- Mobile application.
