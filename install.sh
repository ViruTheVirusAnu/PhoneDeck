#!/usr/bin/env bash
# Installs PhoneDeck for the current user only. No sudo. Never touches PipeWire or Soundux.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_HOME="$HOME/.local/share/phonedeck"
UNIT_DIR="$HOME/.config/systemd/user"
BIN_DIR="$HOME/.local/bin"
STAMP="$(date +%Y%m%d-%H%M%S)"

die() { echo "ERROR: $*" >&2; exit 1; }
backup() { [ -e "$1" ] && cp -a "$1" "$1.bak-$STAMP" && echo "  backed up $1"; return 0; }

echo "1/6 Checking requirements"
command -v python3 >/dev/null || die "python3 not found"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' || die "Python 3.10 or newer is required"
python3 -c 'import venv' 2>/dev/null || die "Python venv module missing"
command -v systemctl >/dev/null || die "systemctl not found"
command -v wpctl >/dev/null || die "wpctl not found (install wireplumber)"
command -v playerctl >/dev/null || die "playerctl not found. Install it first:  sudo pacman -S playerctl"

echo "2/6 Copying app files to $APP_HOME/app"
mkdir -p "$APP_HOME" "$UNIT_DIR" "$BIN_DIR"
rm -rf "$APP_HOME/app"          # our own code only; your settings live in ~/.config/phonedeck
mkdir -p "$APP_HOME/app"
cp -r "$SRC/phonedeck" "$APP_HOME/app/"
find "$APP_HOME/app" -name '__pycache__' -prune -exec rm -rf {} +

echo "3/6 Creating private Python environment (nothing is installed system-wide)"
[ -d "$APP_HOME/venv" ] || python3 -m venv "$APP_HOME/venv"
"$APP_HOME/venv/bin/pip" install --quiet --upgrade pip
"$APP_HOME/venv/bin/pip" install --quiet -r "$SRC/requirements.txt"

echo "4/6 Installing the user service"
backup "$UNIT_DIR/phonedeck.service"
cp "$SRC/systemd/phonedeck.service" "$UNIT_DIR/phonedeck.service"

echo "5/6 Installing the 'phonedeck' helper command"
backup "$BIN_DIR/phonedeck"
cat > "$BIN_DIR/phonedeck" <<'WRAP'
#!/usr/bin/env bash
export PYTHONPATH="$HOME/.local/share/phonedeck/app${PYTHONPATH:+:$PYTHONPATH}"
exec "$HOME/.local/share/phonedeck/venv/bin/python" -m phonedeck.cli "$@"
WRAP
chmod +x "$BIN_DIR/phonedeck"

echo "6/6 Starting the service"
systemctl --user daemon-reload
systemctl --user enable --now phonedeck.service
sleep 2
if systemctl --user is-active --quiet phonedeck.service; then
  echo; echo "PhoneDeck is running."
else
  echo; echo "The service did not start. Look at:  journalctl --user -u phonedeck -n 30"; exit 1
fi
case ":$PATH:" in *":$BIN_DIR:"*) ;; *) echo "NOTE: $BIN_DIR is not on your PATH. In Fish run:  fish_add_path ~/.local/bin";; esac
echo "Next: run  phonedeck pair  and open the address it prints on your phone."
