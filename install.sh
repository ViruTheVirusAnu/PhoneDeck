#!/usr/bin/env bash
# Installs or upgrades PhoneDeck for the current user only. No sudo. Never touches PipeWire or Soundux.
#
# Upgrade safety: the new version is staged first and its dependencies installed BEFORE anything live is
# replaced. If the service then fails to start, the previous version is put back automatically.
# Your settings (~/.config/phonedeck) are never touched by this script.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_HOME="$HOME/.local/share/phonedeck"
UNIT_DIR="$HOME/.config/systemd/user"
BIN_DIR="$HOME/.local/bin"
STAMP="$(date +%Y%m%d-%H%M%S)"
UNIT=phonedeck.service

# Dependencies: prefer requirements.lock (exact versions known to work on your machine), else requirements.txt.
# PHONEDECK_REQUIREMENTS overrides this (used by the installer self-test).
REQ_FILE="${PHONEDECK_REQUIREMENTS:-}"
if [ -z "$REQ_FILE" ]; then
  if [ -f "$SRC/requirements.lock" ]; then REQ_FILE="$SRC/requirements.lock"; else REQ_FILE="$SRC/requirements.txt"; fi
fi

die() { echo "ERROR: $*" >&2; exit 1; }
backup() { [ -e "$1" ] && cp -a "$1" "$1.bak-$STAMP" && echo "  backed up $1"; return 0; }
wait_active() {   # wait up to ~8 s for the service to report active
  for _ in 1 2 3 4 5 6 7 8; do
    systemctl --user is-active --quiet "$UNIT" && return 0
    sleep 1
  done
  return 1
}

echo "1/6 Checking requirements"
command -v python3 >/dev/null || die "python3 not found"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' || die "Python 3.10 or newer is required"
python3 -c 'import venv' 2>/dev/null || die "Python venv module missing"
command -v systemctl >/dev/null || die "systemctl not found"
command -v wpctl >/dev/null || die "wpctl not found (install wireplumber)"
command -v playerctl >/dev/null || die "playerctl not found. Install it first:  sudo pacman -S playerctl"
[ -f "$REQ_FILE" ] || die "requirements file not found: $REQ_FILE"
echo "  dependencies from: $REQ_FILE"

echo "2/6 Staging the new version in $APP_HOME/app.new (the running version is untouched)"
mkdir -p "$APP_HOME" "$UNIT_DIR" "$BIN_DIR"
rm -rf "$APP_HOME/app.new"
mkdir -p "$APP_HOME/app.new"
cp -r "$SRC/phonedeck" "$APP_HOME/app.new/"
find "$APP_HOME/app.new" -name '__pycache__' -prune -exec rm -rf {} +

echo "3/6 Installing dependencies into a private Python environment (nothing is installed system-wide)"
[ -d "$APP_HOME/venv" ] || python3 -m venv "$APP_HOME/venv"
if ! "$APP_HOME/venv/bin/pip" install --quiet -r "$REQ_FILE"; then
  rm -rf "$APP_HOME/app.new"
  die "Installing dependencies failed (internet connection?). The installed version was not changed."
fi

echo "4/6 Installing the user service and the 'phonedeck' helper command"
backup "$UNIT_DIR/$UNIT"
cp "$SRC/systemd/$UNIT" "$UNIT_DIR/$UNIT"
backup "$BIN_DIR/phonedeck"
cat > "$BIN_DIR/phonedeck" <<'WRAP'
#!/usr/bin/env bash
export PYTHONPATH="$HOME/.local/share/phonedeck/app${PYTHONPATH:+:$PYTHONPATH}"
exec "$HOME/.local/share/phonedeck/venv/bin/python" -m phonedeck.cli "$@"
WRAP
chmod +x "$BIN_DIR/phonedeck"

echo "5/6 Switching to the new version"
systemctl --user daemon-reload
systemctl --user stop "$UNIT" 2>/dev/null || true
rm -rf "$APP_HOME/app.old"
[ -d "$APP_HOME/app" ] && mv "$APP_HOME/app" "$APP_HOME/app.old"
mv "$APP_HOME/app.new" "$APP_HOME/app"

echo "6/6 Starting the service"
systemctl --user enable --now "$UNIT"
if wait_active; then
  rm -rf "$APP_HOME/app.old"
  echo; echo "PhoneDeck is running."
else
  echo; echo "The new version did not start."
  systemctl --user stop "$UNIT" 2>/dev/null || true
  if [ -d "$APP_HOME/app.old" ]; then
    rm -rf "$APP_HOME/app.failed"
    mv "$APP_HOME/app" "$APP_HOME/app.failed"
    mv "$APP_HOME/app.old" "$APP_HOME/app"
    systemctl --user start "$UNIT" || true
    echo "Rolled back: the previous version was restored. The failed one is kept in $APP_HOME/app.failed"
  else
    systemctl --user disable "$UNIT" 2>/dev/null || true
    echo "This was a first install, so there is nothing to roll back to."
  fi
  echo "See why:  journalctl --user -u phonedeck -n 40"
  exit 1
fi
case ":$PATH:" in *":$BIN_DIR:"*) ;; *) echo "NOTE: $BIN_DIR is not on your PATH. In Fish run:  fish_add_path ~/.local/bin";; esac
echo "Next: run  phonedeck pair  and open the address it prints on your phone.  Health check:  phonedeck doctor"
