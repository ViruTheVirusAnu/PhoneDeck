#!/usr/bin/env bash
# Removes the service, helper and app files. Your settings (~/.config/phonedeck) stay unless you pass --purge.
set -euo pipefail
systemctl --user disable --now phonedeck.service 2>/dev/null || true
rm -f "$HOME/.config/systemd/user/phonedeck.service" "$HOME/.local/bin/phonedeck"
rm -rf "$HOME/.local/share/phonedeck"
systemctl --user daemon-reload
if [ "${1:-}" = "--purge" ]; then rm -rf "$HOME/.config/phonedeck"; echo "Settings removed too."; else echo "Settings kept in ~/.config/phonedeck"; fi
echo "PhoneDeck removed."
