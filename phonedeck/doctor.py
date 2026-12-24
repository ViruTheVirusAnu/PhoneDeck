"""`phonedeck doctor`: read-only health check. Never changes anything on your system."""
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

from . import __version__
from . import compat
from . import config as cfgmod
from .migrations import CURRENT_VERSION

OK, WARN, FAIL = "OK  ", "WARN", "FAIL"


def _run(argv):
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=4,
                              encoding="utf-8", errors="replace", **compat.no_window_kwargs())
        return done.returncode, done.stdout.strip()
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return 1, ""


def _get_json(url, headers=None):
    request = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(request, timeout=3) as response:
        return json.load(response)


def check_python():
    v = sys.version_info
    status = OK if v >= (3, 10) else FAIL
    return status, f"Python {v.major}.{v.minor}.{v.micro}" + ("" if status == OK else " (3.10 or newer is required)")


def check_tools():
    if compat.is_windows():
        return _check_tools_windows()
    if compat.is_macos():
        return _check_tools_macos()
    return _check_tools_linux()


def _check_tools_linux():
    results = []
    if shutil.which("wpctl"):
        rc, out = _run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
        results.append((OK, f"wpctl works ({out})") if rc == 0
                       else (WARN, "wpctl is installed but could not read the default output"))
    else:
        results.append((FAIL, "wpctl not found (package: wireplumber). Volume buttons will not work"))
    if shutil.which("playerctl"):
        rc, out = _run(["playerctl", "-l"])
        players = out.replace("\n", ", ") if rc == 0 and out else "none running right now"
        results.append((OK, f"playerctl found. Media players: {players}"))
    else:
        results.append((FAIL, "playerctl not found. Install it:  sudo pacman -S playerctl"))
    if not shutil.which("systemd-run"):
        results.append((WARN, "systemd-run not found: apps will launch without their own service scope"))
    if shutil.which("wl-copy") or shutil.which("xclip") or shutil.which("xsel"):
        results.append((OK, "clipboard tool found: the clipboard bridge is available"))
    else:
        results.append((FAIL, "no clipboard tool found (package: wl-clipboard). "
                              "Clipboard buttons will not work. Install it:  sudo pacman -S --needed wl-clipboard"))
    if shutil.which("pw-dump"):
        results.append((OK, "pw-dump found: the app volume mixer is available"))
    else:
        results.append((WARN, "pw-dump not found (package: pipewire): the app volume mixer will be unavailable"))
    if shutil.which("pw-cat"):
        results.append((OK, "pw-cat found: Party mode can listen to the output"))
    else:
        results.append((WARN, "pw-cat not found (package: pipewire): Party mode will be unavailable"))
    return results


def _check_tools_windows():
    results = []
    try:
        from . import winaudio
        volume = winaudio.get_volume()
        if isinstance(volume, dict):
            results.append((OK, f"Windows Core Audio works (volume {volume.get('level')}%)"))
        else:
            results.append((WARN, "Windows Core Audio did not report an output volume"))
    except Exception as e:
        results.append((WARN, f"Windows audio control is unavailable: {e}"))
    results.append((OK, "Windows media keys are available (play, pause, next, previous)"))
    if shutil.which("powershell.exe") or shutil.which("powershell") or shutil.which("pwsh"):
        results.append((OK, "PowerShell found: the clipboard bridge is available"))
    else:
        results.append((FAIL, "PowerShell not found: clipboard buttons need Windows PowerShell or PowerShell 7"))
    results.append((OK, "Windows sound playback is available (winsound and MCI)"))
    results.append((WARN, "fan control is only available on Linux laptops with an HP hwmon controller"))
    results.append((WARN, "the per-app volume mixer and Party mode audio reactivity require PipeWire on Linux"))
    return results


def _check_tools_macos():
    results = []
    if shutil.which("osascript"):
        rc, out = _run(["osascript", "-e", "get volume settings"])
        if rc == 0 and out:
            results.append((OK, f"osascript works ({out})"))
        else:
            results.append((WARN, "osascript is installed but could not read the output volume"))
        results.append((OK, "AppleScript media control is available for Spotify and Music"))
    else:
        results.append((FAIL, "osascript not found: volume and media buttons will not work"))
    if shutil.which("pbcopy") and shutil.which("pbpaste"):
        results.append((OK, "pbcopy/pbpaste found: the clipboard bridge is available"))
    else:
        results.append((FAIL, "pbcopy/pbpaste not found: clipboard buttons will not work"))
    if shutil.which("afplay"):
        results.append((OK, "afplay found: the soundboard is available"))
    else:
        results.append((WARN, "afplay not found: the soundboard will be unavailable"))
    results.append((WARN, "fan control is only available on Linux laptops with an HP hwmon controller"))
    results.append((WARN, "the per-app volume mixer and Party mode audio reactivity require PipeWire on Linux"))
    return results


def check_config():
    path = cfgmod.CONFIG_FILE
    if not path.exists():
        return WARN, f"{path} does not exist yet (it is created the first time the service starts)"
    try:
        cfg = cfgmod.load_config(path, upgrade=False)     # upgrade=False: never writes
    except cfgmod.ConfigError as e:
        return FAIL, str(e)
    raw_version = json.loads(path.read_text(encoding="utf-8")).get("version", 1)
    note = "" if raw_version == CURRENT_VERSION else f" (file is version {raw_version}; it is upgraded with a backup on next start)"
    return OK, f"config is valid: {len(cfg['buttons'])} buttons, {len(cfg['apps'])} apps{note}"


def check_service(port):
    base = f"http://127.0.0.1:{port}"
    try:
        health = _get_json(base + "/api/health")
    except (urllib.error.URLError, OSError, ValueError):
        return [(FAIL, f"PhoneDeck is not answering on port {port}. Try:  {compat.restart_hint()}")]
    results = [(OK, f"service is running (protocol {health.get('protocol')})")]
    try:
        devices = _get_json(base + "/api/local/devices", {"X-PhoneDeck-CLI": "1"})["devices"]
        results.append((OK, f"{len(devices)} phone(s) paired") if devices
                       else (WARN, "no phones paired yet. Run:  phonedeck pair"))
    except (urllib.error.URLError, OSError, ValueError, KeyError):
        results.append((WARN, "could not read the paired devices list"))
    return results


def check_active_window():
    """Context pages need a non-interactive active-window source.

    KWin's D-Bus ``queryWindowInfo`` is deliberately never used: despite the name
    it starts an interactive window selection and takes over the pointer.
    """
    if compat.is_windows():
        return OK, "Windows: context pages use the foreground-window API"
    if compat.is_macos():
        if shutil.which("lsappinfo"):
            return OK, "macOS: context pages use the frontmost application via lsappinfo"
        return WARN, "macOS: lsappinfo not found, context pages will not auto-switch"
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    session = os.environ.get("XDG_SESSION_TYPE", "").lower()
    if "kde" in desktop or "plasma" in desktop:
        if session == "wayland":
            if shutil.which("kdotool"):
                return OK, "KDE Wayland: kdotool found, context pages can auto-switch"
            return (WARN, "KDE Wayland without kdotool: context pages will not auto-switch. "
                          "Install kdotool to enable them (KWin's queryWindowInfo is not used "
                          "because it takes over the mouse pointer)")
        return OK, "KDE X11: context pages use xprop/xdotool when installed"
    if shutil.which("hyprctl"):
        return OK, "Hyprland detected: context pages can auto-switch"
    if shutil.which("swaymsg"):
        return OK, "Sway detected: context pages can auto-switch"
    return OK, "context pages use the generic X11 adapter when DISPLAY is available"


def check_firewall(port):
    if compat.is_windows():
        return WARN, (f"Windows Firewall was not inspected. If the phone cannot connect, "
                      f"allow port {port} on your private network")
    if compat.is_macos():
        return WARN, (f"The macOS Application Firewall was not inspected. If the phone cannot connect, "
                      f"allow port {port} on your local network")
    for name in ("ufw", "firewalld"):
        if shutil.which("systemctl") and _run(["systemctl", "is-active", name])[1] == "active":
            return WARN, f"{name} is active. If the phone cannot connect, allow port {port} from your home network"
    return OK, "no active firewall service detected"


def run_checks():
    try:
        port = int(cfgmod.load_config(upgrade=False)["server"]["port"])
    except Exception:
        port = 8765
    results = [check_python(), *check_tools(), check_config(), *check_service(port),
               check_active_window(), check_firewall(port)]
    return results


def main():
    print(f"PhoneDeck {__version__} doctor (read-only)\n")
    results = run_checks()
    for status, text in results:
        print(f"  {status}  {text}")
    failed = sum(1 for status, _ in results if status == FAIL)
    print(f"\n{failed} problem(s) found." if failed else "\nEverything essential looks fine.")
    return 1 if failed else 0
