#!/usr/bin/env bash
# Read-only checks. Changes nothing on your system. Paste the output back if something looks off.
say() { printf '\n== %s\n' "$1"; }
say "Session"
echo "Desktop: ${XDG_CURRENT_DESKTOP:-unknown}   Session type: ${XDG_SESSION_TYPE:-unknown}   Wayland display: ${WAYLAND_DISPLAY:-none}"
say "Python"
python3 --version
python3 -c "import venv; print('venv module: ok')" 2>&1
say "Audio (PipeWire)"
command -v wpctl >/dev/null && { wpctl get-volume @DEFAULT_AUDIO_SINK@; } || echo "wpctl missing (package: wireplumber)"
say "Media players seen over MPRIS"
if command -v playerctl >/dev/null; then playerctl -l 2>&1 || true; else echo "playerctl missing -> sudo pacman -S playerctl"; fi
say "systemd user manager"
systemctl --user is-system-running 2>&1 || true
say "Programs the default buttons use"
for c in firefox code konsole dolphin steam discord spotify notify-send loginctl; do
  printf '%-12s %s\n' "$c" "$(command -v "$c" || echo 'not found (edit config.json later)')"
done
say "Soundux"
command -v soundux || echo "soundux not on PATH (fine for V1)"
say "Network"
echo "Laptop address: $(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src") print $(i+1)}')"
ss -ltn 2>/dev/null | awk '$4 ~ /:8765$/ {print "Port 8765 is already in use: " $0; f=1} END{if(!f) print "Port 8765 is free"}'
say "Firewall services"
for s in ufw firewalld nftables; do printf '%-10s %s\n' "$s" "$(systemctl is-active $s 2>/dev/null)"; done
