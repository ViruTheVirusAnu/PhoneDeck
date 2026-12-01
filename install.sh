#!/usr/bin/env bash
# Installs or upgrades PhoneDeck for the current user only. No system packages; the optional HP fan helper
# is the only sudo step. Never touches PipeWire or Soundux.
#
# Upgrade safety: the new version is staged first and its dependencies installed BEFORE anything live is
# replaced. If the service then fails to enable or start, the previous app, service unit and helper are put
# back automatically. Your settings (~/.config/phonedeck) are never touched by this script.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_HOME="$HOME/.local/share/phonedeck"
UNIT_DIR="$HOME/.config/systemd/user"
BIN_DIR="$HOME/.local/bin"
STAMP="$(date +%Y%m%d-%H%M%S-%N)"
UNIT=phonedeck.service
FAN_HELPER=/usr/local/libexec/phonedeck-fan
FAN_SUDOERS=/etc/sudoers.d/phonedeck-fan
TARGET_USER="${SUDO_USER:-$(id -un)}"

# Dependencies: prefer requirements.lock (exact versions known to work on your machine), else requirements.txt.
# PHONEDECK_REQUIREMENTS overrides this (used by the installer self-test).
REQ_FILE="${PHONEDECK_REQUIREMENTS:-}"
if [ -z "$REQ_FILE" ]; then
  if [ -f "$SRC/requirements.lock" ]; then REQ_FILE="$SRC/requirements.lock"; else REQ_FILE="$SRC/requirements.txt"; fi
fi

die() { echo "ERROR: $*" >&2; exit 1; }

prune_backups() {          # keep the five newest backups, drop the rest
  local files=() old total i
  for old in "$1".bak-*; do [ -e "$old" ] && files+=("$old"); done
  total=${#files[@]}
  if [ "$total" -gt 5 ]; then
    for ((i = 0; i < total - 5; i++)); do rm -f "${files[$i]}"; done
  fi
}

backup() {                 # never proceed silently when a promised backup failed
  if [ -e "$1" ]; then
    cp -a "$1" "$1.bak-$STAMP" || die "backup failed: $1"
    echo "  backed up $1"
    prune_backups "$1"
  fi
}

restore_backup() {
  local saved="$1.bak-$STAMP"
  if [ -e "$saved" ]; then
    cp -a "$saved" "$1" || echo "WARNING: could not restore $1" >&2
  fi
}

wait_active() {   # wait up to ~8 s for the service to report active
  for _ in 1 2 3 4 5 6 7 8; do
    systemctl --user is-active --quiet "$UNIT" && return 0
    sleep 1
  done
  return 1
}

rollback() {
  echo; echo "The new version did not start."
  systemctl --user stop "$UNIT" 2>/dev/null || true
  if [ -d "$APP_HOME/app.old" ]; then
    rm -rf "$APP_HOME/app.failed"
    mv "$APP_HOME/app" "$APP_HOME/app.failed"
    mv "$APP_HOME/app.old" "$APP_HOME/app"
    # A new release can also change the unit or the wrapper: restore all three, not just the app.
    restore_backup "$UNIT_DIR/$UNIT"
    restore_backup "$BIN_DIR/phonedeck"
    systemctl --user daemon-reload 2>/dev/null || true
    systemctl --user start "$UNIT" 2>/dev/null || true
    echo "Rolled back: the previous version was restored. The failed one is kept in $APP_HOME/app.failed"
  else
    rm -f "$UNIT_DIR/$UNIT" "$BIN_DIR/phonedeck"
    systemctl --user daemon-reload 2>/dev/null || true
    systemctl --user disable "$UNIT" 2>/dev/null || true
    echo "This was a first install, so there is nothing to roll back to."
  fi
  echo "See why:  journalctl --user -u phonedeck -n 40"
  exit 1
}

install_fan_helper() {
  if [ "${PHONEDECK_FAN_HELPER:-auto}" = "0" ]; then
    echo "  fan helper skipped (PHONEDECK_FAN_HELPER=0)"
    return 0
  fi
  local found="" name
  for name in /sys/class/hwmon/hwmon*/name; do
    [ -r "$name" ] || continue
    if [ "$(cat "$name" 2>/dev/null)" = "hp" ]; then found=1; break; fi
  done
  if [ -z "$found" ]; then
    echo "  no HP fan controller detected; fan boost helper not installed"
    return 0
  fi
  if [ ! -f "$SRC/scripts/phonedeck-fan" ]; then
    echo "WARNING: fan helper source is missing; fan control will stay unavailable." >&2
    return 0
  fi
  echo "  installing $FAN_HELPER (sudo required)"
  if ! sudo install -D -m 0755 -o root -g root "$SRC/scripts/phonedeck-fan" "$FAN_HELPER"; then
    echo "WARNING: could not install the fan helper. Fan control will stay unavailable." >&2
    return 0
  fi
  local tmp
  tmp="$(mktemp)"
  printf '%s ALL=(root) NOPASSWD: %s auto, %s max\n' \
    "$TARGET_USER" "$FAN_HELPER" "$FAN_HELPER" > "$tmp"
  if sudo visudo -cf "$tmp" >/dev/null 2>&1 \
     && sudo install -D -m 0440 -o root -g root "$tmp" "$FAN_SUDOERS"; then
    echo "  fan boost helper installed for $TARGET_USER"
  else
    echo "WARNING: could not install the fan sudoers rule; removing the helper." >&2
    sudo rm -f "$FAN_HELPER" "$FAN_SUDOERS" 2>/dev/null || true
  fi
  rm -f "$tmp"
}

echo "1/7 Checking requirements"
command -v python3 >/dev/null || die "python3 not found"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' || die "Python 3.10 or newer is required"
python3 -c 'import venv' 2>/dev/null || die "Python venv module missing"
command -v systemctl >/dev/null || die "systemctl not found"
command -v wpctl >/dev/null || die "wpctl not found (install wireplumber)"
command -v playerctl >/dev/null || die "playerctl not found. Install it first:  sudo pacman -S playerctl"
[ -f "$REQ_FILE" ] || die "requirements file not found: $REQ_FILE"
echo "  dependencies from: $REQ_FILE"

echo "2/7 Staging the new version in $APP_HOME/app.new (the running version is untouched)"
mkdir -p "$APP_HOME" "$UNIT_DIR" "$BIN_DIR"
rm -rf "$APP_HOME/app.new"
mkdir -p "$APP_HOME/app.new"
cp -r "$SRC/phonedeck" "$APP_HOME/app.new/"
find "$APP_HOME/app.new" -name '__pycache__' -prune -exec rm -rf {} +

echo "3/7 Installing dependencies into a private Python environment (nothing is installed system-wide)"
[ -d "$APP_HOME/venv" ] || python3 -m venv "$APP_HOME/venv"
if ! "$APP_HOME/venv/bin/pip" install --quiet -r "$REQ_FILE"; then
  rm -rf "$APP_HOME/app.new"
  die "Installing dependencies failed (internet connection?). The installed version was not changed."
fi

echo "4/7 Installing the user service and the 'phonedeck' helper command"
backup "$UNIT_DIR/$UNIT"
cp "$SRC/systemd/$UNIT" "$UNIT_DIR/$UNIT"
backup "$BIN_DIR/phonedeck"
cat > "$BIN_DIR/phonedeck" <<'WRAP'
#!/usr/bin/env bash
export PYTHONPATH="$HOME/.local/share/phonedeck/app${PYTHONPATH:+:$PYTHONPATH}"
exec "$HOME/.local/share/phonedeck/venv/bin/python" -m phonedeck.cli "$@"
WRAP
chmod +x "$BIN_DIR/phonedeck"

echo "5/7 Switching to the new version"
systemctl --user daemon-reload
systemctl --user stop "$UNIT" 2>/dev/null || true
rm -rf "$APP_HOME/app.old"
[ -d "$APP_HOME/app" ] && mv "$APP_HOME/app" "$APP_HOME/app.old"
mv "$APP_HOME/app.new" "$APP_HOME/app"

echo "6/7 Starting the service"
if ! systemctl --user enable --now "$UNIT"; then rollback; fi
if wait_active; then
  rm -rf "$APP_HOME/app.old"
  echo; echo "PhoneDeck is running."
else
  rollback
fi
echo "7/7 Installing the optional fan boost helper"
install_fan_helper
case ":$PATH:" in *":$BIN_DIR:"*) ;; *) echo "NOTE: $BIN_DIR is not on your PATH. In Fish run:  fish_add_path ~/.local/bin";; esac
echo "Next: run  phonedeck pair  and open the address it prints on your phone.  Health check:  phonedeck doctor"
