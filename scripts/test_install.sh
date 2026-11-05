#!/usr/bin/env bash
# Self-test for install.sh. Runs it in a throwaway HOME with fake systemctl/wpctl/playerctl, so nothing real
# is touched: no service, no files in your home. Run:  bash scripts/test_install.sh
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export HOME="$T/home"; mkdir -p "$HOME" "$T/bin" "$T/state"
export SHIM_STATE="$T/state" PHONEDECK_REQUIREMENTS="$T/empty-requirements.txt"
: > "$PHONEDECK_REQUIREMENTS"
for tool in wpctl playerctl; do printf '#!/bin/sh\nexit 0\n' > "$T/bin/$tool"; done
cat > "$T/bin/systemctl" <<'SH'
#!/bin/sh
# Fake systemd: "active" is a flag file. Starting fails only when the installed version is the one named
# in the fail_start file (a "bad release"); any other version starts fine.
case "$*" in
  *is-active*)  [ -f "$SHIM_STATE/active" ];;
  *enable*--now*|*" start "*)
    if [ "$(cat "$HOME/.local/share/phonedeck/app/phonedeck/MARK" 2>/dev/null)" = "$(cat "$SHIM_STATE/fail_start" 2>/dev/null)" ]; then
      rm -f "$SHIM_STATE/active"; else touch "$SHIM_STATE/active"; fi;;
  *stop*|*disable*) rm -f "$SHIM_STATE/active";;
  *) exit 0;;
esac
SH
chmod +x "$T/bin/"*
export PATH="$T/bin:$PATH"
fails=0
ok()   { echo "PASS $1"; }
bad()  { echo "FAIL $1"; fails=$((fails+1)); }
check(){ if eval "$2"; then ok "$1"; else bad "$1"; fi; }

make_src() { rm -rf "$T/src_$1"; mkdir -p "$T/src_$1"; cp -r "$REPO/phonedeck" "$REPO/systemd" "$REPO/requirements.txt" "$T/src_$1/"; echo "$1" > "$T/src_$1/phonedeck/MARK"; }
APP="$HOME/.local/share/phonedeck"
mark() { cat "$APP/app/phonedeck/MARK" 2>/dev/null; }
make_src A; make_src B

# install.sh reads its own directory, so run each version from its own copy:
cp "$REPO/install.sh" "$T/src_A/"; cp "$REPO/install.sh" "$T/src_B/"

bash "$T/src_A/install.sh" >/dev/null 2>&1;  check "fresh install succeeds and installs version A" '[ "$(mark)" = A ] && [ -f "$SHIM_STATE/active" ]'
check "helper command and service unit installed" '[ -x "$HOME/.local/bin/phonedeck" ] && [ -f "$HOME/.config/systemd/user/phonedeck.service" ]'
check "no leftover staging folders after success" '[ ! -e "$APP/app.new" ] && [ ! -e "$APP/app.old" ]'

echo B > "$SHIM_STATE/fail_start"      # version B is a "bad release"
bash "$T/src_B/install.sh" >/dev/null 2>&1; rc=$?
check "upgrade whose service will not start exits with an error" '[ $rc -ne 0 ]'
check "...and the previous version A is restored" '[ "$(mark)" = A ]'
check "...and the failed version is kept for inspection" '[ "$(cat "$APP/app.failed/phonedeck/MARK")" = B ]'
check "...and the service is running again" '[ -f "$SHIM_STATE/active" ]'
rm -f "$SHIM_STATE/fail_start"

bash "$T/src_B/install.sh" >/dev/null 2>&1
check "upgrade with a healthy service installs version B" '[ "$(mark)" = B ] && [ ! -e "$APP/app.old" ]'

echo "bogus-package-that-does-not-exist==0.0.0" > "$PHONEDECK_REQUIREMENTS"
PIP_NO_INDEX=1 bash "$T/src_A/install.sh" >/dev/null 2>&1; rc=$?
check "failing dependency install aborts before touching the live version" '[ $rc -ne 0 ] && [ "$(mark)" = B ] && [ ! -e "$APP/app.new" ]'

check "your settings folder was never created or touched by the installer" '[ ! -e "$HOME/.config/phonedeck" ]'
echo; [ $fails -eq 0 ] && echo "All installer checks passed." || { echo "$fails check(s) failed."; exit 1; }
