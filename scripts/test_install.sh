#!/usr/bin/env bash
# Self-test for install.sh / uninstall.sh. Runs them in a throwaway HOME with fake systemctl/wpctl/playerctl,
# so nothing real is touched: no service, no files in your home. Run:  bash scripts/test_install.sh
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export HOME="$T/home"; mkdir -p "$HOME" "$T/bin" "$T/state"
export SHIM_STATE="$T/state" PHONEDECK_REQUIREMENTS="$T/empty-requirements.txt"
# Never touch the real /usr/local helper or /etc/sudoers.d during a self-test.
export PHONEDECK_FAN_HELPER=0
: > "$PHONEDECK_REQUIREMENTS"
for tool in wpctl playerctl; do printf '#!/bin/sh\nexit 0\n' > "$T/bin/$tool"; done
cat > "$T/bin/systemctl" <<'SH'
#!/bin/sh
# Fake systemd: "active" is a flag file. start/enable fails when fail_enable exists, or when the installed
# version is the one named in fail_start (a "bad release"); any other version starts fine.
case "$*" in
  *is-active*)  [ -f "$SHIM_STATE/active" ];;
  *enable*--now*|*" start "*)
    if [ -f "$SHIM_STATE/fail_enable" ]; then rm -f "$SHIM_STATE/active"; exit 1; fi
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
cp "$REPO/install.sh" "$T/src_A/"; cp "$REPO/install.sh" "$T/src_B/"

bash "$T/src_A/install.sh" >/dev/null 2>&1;  check "fresh install succeeds and installs version A" '[ "$(mark)" = A ] && [ -f "$SHIM_STATE/active" ]'
check "helper command and service unit installed" '[ -x "$HOME/.local/bin/phonedeck" ] && [ -f "$HOME/.config/systemd/user/phonedeck.service" ]'
check "service unit permits the narrow fan helper" '! grep -q "^NoNewPrivileges=true" "$HOME/.config/systemd/user/phonedeck.service"'
check "no leftover staging folders after success" '[ ! -e "$APP/app.new" ] && [ ! -e "$APP/app.old" ]'

echo B > "$SHIM_STATE/fail_start"      # version B is a "bad release"
rc=0; bash "$T/src_B/install.sh" >/dev/null 2>&1 || rc=$?
check "upgrade whose service will not start exits with an error" '[ $rc -ne 0 ]'
check "...and the previous version A is restored" '[ "$(mark)" = A ]'
check "...and the failed version is kept for inspection" '[ "$(cat "$APP/app.failed/phonedeck/MARK")" = B ]'
check "...and the service is running again" '[ -f "$SHIM_STATE/active" ]'
rm -f "$SHIM_STATE/fail_start"

bash "$T/src_B/install.sh" >/dev/null 2>&1
check "upgrade with a healthy service installs version B" '[ "$(mark)" = B ] && [ ! -e "$APP/app.old" ]'

# enable --now itself fails (masked unit, user manager down): must also roll back, not leave a half-upgrade.
echo A > "$SHIM_STATE/fail_start"      # version A would start; force enable to fail instead
touch "$SHIM_STATE/fail_enable"
rc=0; bash "$T/src_A/install.sh" >/dev/null 2>&1 || rc=$?
check "enable --now failure exits with an error" '[ $rc -ne 0 ]'
check "...and the previous version B is still installed" '[ "$(mark)" = B ]'
check "...and the service unit/helper were restored" '[ -f "$HOME/.config/systemd/user/phonedeck.service" ] && [ -x "$HOME/.local/bin/phonedeck" ]'
rm -f "$SHIM_STATE/fail_start" "$SHIM_STATE/fail_enable"
bash "$T/src_B/install.sh" >/dev/null 2>&1

echo "bogus-package-that-does-not-exist==0.0.0" > "$PHONEDECK_REQUIREMENTS"
rc=0; PIP_NO_INDEX=1 bash "$T/src_A/install.sh" >/dev/null 2>&1 || rc=$?
check "failing dependency install aborts before touching the live version" '[ $rc -ne 0 ] && [ "$(mark)" = B ] && [ ! -e "$APP/app.new" ]'

mkdir -p "$HOME/.config/phonedeck"; echo '{"keep": true}' > "$HOME/.config/phonedeck/config.json"
bash "$REPO/uninstall.sh" --dry-run --purge --yes >/dev/null 2>&1
check "--dry-run changes nothing" '[ -d "$APP/app" ] && [ -f "$HOME/.config/phonedeck/config.json" ]'
bash "$REPO/uninstall.sh" >/dev/null 2>&1
check "uninstall removes the app but keeps settings" '[ ! -e "$APP" ] && [ -f "$HOME/.config/phonedeck/config.json" ]'
rc=0; bash "$REPO/uninstall.sh" --bogus >/dev/null 2>&1 || rc=$?
check "unknown uninstall option is rejected" '[ $rc -eq 2 ]'
bash "$REPO/uninstall.sh" --purge --yes >/dev/null 2>&1
check "--purge removes settings and leaves a backup" '[ ! -e "$HOME/.config/phonedeck" ] && ls "$HOME/.config"/phonedeck-settings-*.tar.gz >/dev/null 2>&1'

echo; [ $fails -eq 0 ] && echo "All installer checks passed." || { echo "$fails check(s) failed."; exit 1; }
