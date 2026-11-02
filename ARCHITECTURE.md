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

- One-time pairing codes.
- Hashed authentication tokens.
- LAN access restrictions.
- Rate limiting.
- Action allowlisting.
- Private configuration file permissions.
- No public exposure by default.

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
