#!/usr/bin/env bash
# Removes the service, helper and app files. Your settings (~/.config/phonedeck) stay unless you pass --purge.
# --purge backs the settings up first; --yes skips the prompt; --dry-run prints what would happen.
set -euo pipefail

PURGE=0; YES=0; DRY=0
FAN_HELPER=/usr/local/libexec/phonedeck-fan
FAN_SUDOERS=/etc/sudoers.d/phonedeck-fan
for arg in "$@"; do
  case "$arg" in
    --purge) PURGE=1 ;;
    --yes|-y) YES=1 ;;
    --dry-run) DRY=1 ;;
    *) echo "ERROR: unknown option: $arg" >&2; echo "Usage: uninstall.sh [--purge] [--yes] [--dry-run]" >&2; exit 2 ;;
  esac
done

run() {
  if [ "$DRY" = 1 ]; then echo "would: $*"; else "$@"; fi
}

if [ "$PURGE" = 1 ] && [ "$YES" = 0 ]; then
  if [ ! -t 0 ]; then
    echo "ERROR: --purge in a non-interactive shell needs --yes" >&2
    exit 1
  fi
  read -r -p "Delete all settings and paired phones? [y/N] " answer
  case "$answer" in y|Y|yes|YES) ;; *) echo "Cancelled. Nothing was removed."; exit 0 ;; esac
fi

run systemctl --user disable --now phonedeck.service 2>/dev/null || true
run rm -f "$HOME/.config/systemd/user/phonedeck.service" "$HOME/.local/bin/phonedeck"
run rm -rf "$HOME/.local/share/phonedeck"
run systemctl --user daemon-reload 2>/dev/null || true

if [ "${PHONEDECK_FAN_HELPER:-auto}" != "0" ] \
   && { [ -e "$FAN_HELPER" ] || [ -e "$FAN_SUDOERS" ]; }; then
  echo "Removing the fan helper (sudo required)…"
  run sudo rm -f "$FAN_HELPER" "$FAN_SUDOERS" \
    || echo "WARNING: could not remove the fan helper; remove it manually." >&2
fi

if [ "$PURGE" = 1 ]; then
  SETTINGS="$HOME/.config/phonedeck"
  if [ -d "$SETTINGS" ]; then
    SAVE="$HOME/.config/phonedeck-settings-$(date +%Y%m%d-%H%M%S).tar.gz"
    run tar -czf "$SAVE" -C "$HOME/.config" phonedeck
    echo "Settings backed up to $SAVE"
  fi
  run rm -rf "$SETTINGS"
  echo "Settings removed too."
else
  echo "Settings kept in ~/.config/phonedeck"
fi
echo "PhoneDeck removed."
