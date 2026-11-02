# PhoneDeck V1

Your Android phone as a touchscreen control panel for a Linux PC (built for CachyOS, KDE Plasma, Wayland, PipeWire).

V1 includes: phone pairing, a dark glass dashboard, media control for Spotify and any MPRIS player, master volume,
an app launcher, and a custom button deck with several pages. Soundux, Discord, touchpad and shutdown controls are V2.

## How it fits together

```
Phone browser  <--- HTTP + WebSocket (LAN only) --->  FastAPI service on the laptop
 (dashboard)                                              |-- playerctl  -> MPRIS (Spotify, Firefox, VLC...)
                                                          |-- wpctl      -> PipeWire volume (level/mute only)
                                                          |-- systemd-run --user -> launches apps
                                                          `-- ~/.config/phonedeck/config.json
```

The phone never sends commands. It sends button IDs and a few fixed actions; the laptop looks them up in its own allowlist.

## Install

Run each command in a terminal in this folder. Fish is fine; the scripts run under bash on their own.

| Command | What it does | Why we use it | Expected result |
|---|---|---|---|
| `bash scripts/preflight.sh` | Prints facts about your system. Changes nothing. | Confirms Wayland, PipeWire, playerctl and the port before installing. | A report. Missing tools are named. |
| `sudo pacman -S --needed playerctl` | Installs the MPRIS control tool, skips it if already installed. | Music buttons and now-playing use it. | "there is nothing to do" or a short install. |
| `bash install.sh` | Copies the app, builds a private Python venv, installs a user service, starts it. | One repeatable step. No root. Existing service/helper files are backed up first. | "PhoneDeck is running." |
| `phonedeck pair` | Asks the running service for a one-time 6-digit code. | Authorises your phone. | A code and the address to open on the phone. |

If `phonedeck` is not found in Fish: `fish_add_path ~/.local/bin`

## Pair the phone

1. Phone and laptop on the same Wi-Fi.
2. On the laptop run `phonedeck pair`.
3. On the phone open the address it prints (for example `http://192.168.1.23:8765`) in Chrome.
4. Enter the code. The phone stays paired until you unpair it.

Tip: Chrome menu, then "Add to Home screen". Settings in the dashboard has a full-screen toggle.

## Customise

* Deck: tap the pencil, then any button to edit it, or "Add button". Pages are the chips at the top.
* Apps and commands the phone may use live in `~/.config/phonedeck/config.json` under `"apps"` and `"commands"`.
  Add an entry like `{"id": "obs", "name": "OBS", "icon": "🎥", "argv": ["obs"]}`, then `systemctl --user restart phonedeck`.
* Port: change `server.port` in that file and restart. Every save from the phone creates `config.json.bak-<time>` (last 5 kept).
* Preferred player: `media.preferred_player` (default `spotify`; others are used when it is not running).

## Security model

* Only private-network addresses are served. Anything else gets 403.
* Pairing: one-time code, 5-minute expiry, rate limited, burned after 5 wrong guesses. Only a hash of each token is stored.
* The phone can only trigger media/volume actions and entries that are in your allowlists. It cannot add shell commands.
* Buttons can be marked "Ask before running"; the laptop refuses to run them without the confirmation flag. V2 shutdown uses this.
* Traffic is plain HTTP on your home Wi-Fi. Do not port-forward this service. Use only on networks you trust.

## Firewall (only if the phone cannot connect)

Check which one is active: `systemctl is-active ufw firewalld`

* ufw: `sudo ufw allow from 192.168.0.0/16 to any port 8765 proto tcp` (adjust the range to your router's network)
* firewalld: `sudo firewall-cmd --add-port=8765/tcp` to try it, add `--permanent` to keep it

## Troubleshooting

| Symptom | Check |
|---|---|
| Service will not start | `journalctl --user -u phonedeck -n 40`. A config error names the file and the problem. |
| Phone cannot open the page | Same Wi-Fi? Router "client isolation" off? Firewall step above. `phonedeck url` shows the address. |
| "Not paired" or pairing code rejected | Run `phonedeck pair` again; codes work once and expire in 5 minutes. |
| Music buttons say no player | Start Spotify first. `playerctl -l` should list it. |
| Volume does nothing | `wpctl get-volume @DEFAULT_AUDIO_SINK@` should print a number. |
| App button fails | `which <program>`. Fix the name in config.json (for example `code` vs `code-oss`). |
| App opens but not on screen | `systemctl --user show-environment \| grep WAYLAND`. It should list WAYLAND_DISPLAY. |

## Uninstall

`bash uninstall.sh` removes the service and app. Your settings stay; add `--purge` to remove them too.

## Tests

`python3 -m unittest discover -s tests -v` (no network needed).
