r"""Desktop application discovery and command template provider.

Linux discovers XDG .desktop files and Flatpak/Snap/Nix applications without a shell.
Windows lists Start menu apps through PowerShell and launches them through
``explorer.exe shell:AppsFolder\...``; macOS scans installed ``.app`` bundles.
"""

import hashlib
import json
import logging
import os
import plistlib
import re
import shlex
import shutil
import subprocess
from pathlib import Path

from . import compat


log = logging.getLogger("phonedeck.discovery")

ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def get_xdg_application_dirs():
    """Return standard XDG, Flatpak, Snap and Nix application directories in priority order."""
    dirs = []
    home = Path.home()

    # 1. User applications (~/.local/share/applications)
    data_home = os.environ.get("XDG_DATA_HOME")
    if data_home:
        dirs.append(Path(data_home) / "applications")
    dirs.append(home / ".local" / "share" / "applications")

    # 2. User Flatpak exports
    dirs.append(home / ".local" / "share" / "flatpak" / "exports" / "share" / "applications")

    # 3. System Flatpak exports
    dirs.append(Path("/var/lib/flatpak/exports/share/applications"))

    # 4. Snap applications
    dirs.append(Path("/var/lib/snapd/desktop/applications"))

    # 5. Nix profiles (single-user and NixOS)
    dirs.append(home / ".nix-profile" / "share" / "applications")
    dirs.append(Path("/nix/var/nix/profiles/default/share/applications"))
    user_profile = Path("/etc/profiles/per-user") / os.environ.get("USER", "") / "share" / "applications"
    if os.environ.get("USER"):
        dirs.append(user_profile)
    dirs.append(Path("/run/current-system/sw/share/applications"))

    # 6. XDG_DATA_DIRS and standard system directories
    data_dirs = os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share")
    for d in data_dirs.split(":"):
        clean = d.strip()
        if clean:
            dirs.append(Path(clean) / "applications")

    dirs.append(Path("/usr/local/share/applications"))
    dirs.append(Path("/usr/share/applications"))

    # Deduplicate while preserving order and filter existing directories
    seen = set()
    result = []
    for d in dirs:
        resolved = d.resolve() if d.exists() else d
        if str(resolved) not in seen and d.is_dir():
            seen.add(str(resolved))
            result.append(d)
    return result


def map_icon(icon_name="", categories="", name="", exe=""):
    """Heuristically maps application metadata to a recognizable mobile emoji icon."""
    combined = f"{icon_name} {categories} {name} {exe}".lower()
    words = set(re.findall(r"[a-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", f"{icon_name} {categories} {name} {exe}").lower()))

    if "firefox" in combined:
        return "🦊"
    if any(k in words for k in ["chrome", "chromium", "brave", "edge", "opera", "browser", "webbrowser", "safari"]):
        return "🌐"
    if any(k in words for k in ["spotify", "rhythmbox", "audacious", "music"]) or ("audio" in words and "video" not in words):
        return "🎧"
    if any(k in words for k in ["vlc", "mpv", "video", "movie", "tv"]):
        return "🎬"
    if "audio" in words:
        return "🎧"
    if any(k in words for k in ["terminal", "konsole", "kitty", "alacritty", "xterm", "console", "foot", "iterm"]):
        return "⌨️"
    if any(k in words for k in ["code", "vsc", "sublime", "editor", "kate", "gedit", "nvim", "vim", "development", "ide"]):
        return "💻"
    if any(k in words for k in ["discord", "slack", "telegram", "signal", "chat", "messenger", "element"]):
        return "💬"
    if any(k in words for k in ["steam", "game", "gaming", "lutris", "heroic", "retroarch"]):
        return "🎮"
    if any(k in words for k in ["dolphin", "nautilus", "thunar", "file", "files", "folder", "nemo", "filemanager", "finder"]):
        return "📁"
    if any(k in words for k in ["gimp", "inkscape", "krita", "paint", "drawing"]):
        return "🎨"
    if any(k in words for k in ["camera", "obs", "studio", "cheese", "recorder", "spectacle", "screenshot"]):
        return "📷"
    if any(k in words for k in ["mail", "email", "thunderbird", "geary", "kmail"]):
        return "✉️"
    if any(k in words for k in ["calc", "calculator", "math"]):
        return "🔢"
    if any(k in words for k in ["setting", "settings", "preference", "control"]):
        return "⚙️"
    if any(k in words for k in ["lock", "security", "pass", "keepass", "vault", "1password"]):
        return "🔒"

    return "🚀"


FIELD_CODE_RE = re.compile(r"%[fFuUdDnNickvm]")


def _strip_field_codes(token):
    """Remove XDG field codes (%f, %U, ...) from an Exec token, keeping literal %%.

    Field codes may stand alone or be embedded (for example ``--file=%f``).
    """
    token = token.replace("%%", "\x00PERCENT\x00")
    token = FIELD_CODE_RE.sub("", token)
    return token.replace("\x00PERCENT\x00", "%")


def _clean_exec_tokens(exec_str):
    """Splits an Exec string into an argument list and strips field codes (%f, %u, etc.)."""
    try:
        raw_tokens = shlex.split(exec_str)
    except ValueError:
        return []

    tokens = []
    for t in raw_tokens:
        cleaned = _strip_field_codes(t)
        if cleaned:
            tokens.append(cleaned)
    return tokens


def _desktop_file_id(path, applications_dir=None):
    """Return the XDG desktop file ID.

    The spec joins subdirectories with dashes, so ``kde4/foo.desktop`` becomes
    ``kde4-foo``.  Flatpak and most system entries live at the top level and keep
    their plain filename.
    """
    rel = Path(path.name)
    if applications_dir is not None:
        try:
            rel = path.relative_to(applications_dir)
        except ValueError:
            pass
    parts = list(rel.parts)
    name = parts[-1]
    if name.endswith(".desktop"):
        name = name[: -len(".desktop")]
    return "-".join(parts[:-1] + [name]) if len(parts) > 1 else name


def _executable_available(exe):
    if not exe:
        return False
    if os.path.isabs(exe):
        return os.path.isfile(exe) and os.access(exe, os.X_OK)
    return shutil.which(exe) is not None


def parse_desktop_file(path: Path, applications_dir=None, include_hidden=False, require_executable=True):
    """Parse one ``.desktop`` file into a clean app dict, or return None if unusable.

    Defaults preserve the original strict behaviour (hide NoDisplay/Hidden entries
    and entries whose program is missing).  Discovery passes ``include_hidden`` and
    ``require_executable=False`` so the phone can see—and add—everything installed,
    even when the executable is not currently on the server's PATH.
    """
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        log.debug("Could not read desktop file %s: %s", path, e)
        return None

    in_entry = False
    fields = {}
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            in_entry = (line == "[Desktop Entry]")
            continue
        if in_entry and "=" in line:
            key, val = line.split("=", 1)
            key = key.strip()
            if key not in fields:
                fields[key] = val.strip()

    if fields.get("Type") != "Application":
        return None

    hidden = (fields.get("NoDisplay", "").lower() == "true"
              or fields.get("Hidden", "").lower() == "true")
    if hidden and not include_hidden:
        return None

    name = fields.get("Name")
    if not name or not name.strip():
        name = path.stem

    exec_str = fields.get("Exec")
    if not exec_str:
        return None

    tokens = _clean_exec_tokens(exec_str)
    if not tokens:
        return None

    exe = tokens[0]
    try_exec = fields.get("TryExec", "").strip()
    available = _executable_available(try_exec or exe)
    if require_executable and not available:
        return None

    icon_raw = fields.get("Icon", "")
    categories = fields.get("Categories", "")
    comment = fields.get("Comment", "")

    desktop_id = _desktop_file_id(path, applications_dir)
    # Sanitize identifier
    clean_id = re.sub(r"[^A-Za-z0-9_-]", "_", desktop_id)[:40]
    if not clean_id or not ID_RE.match(clean_id):
        clean_id = f"app_{abs(hash(desktop_id)) % 1000000}"

    icon_emoji = map_icon(icon_raw, categories, name, exe)

    return {
        "id": clean_id,
        "desktop_id": desktop_id,
        "name": name.strip(),
        "icon": icon_emoji,
        "icon_raw": icon_raw,
        "argv": tokens,
        "comment": comment.strip(),
        "categories": [c.strip() for c in categories.split(";") if c.strip()],
        "available": available,
        "hidden": hidden,
        "terminal": fields.get("Terminal", "").lower() == "true",
    }


_WIN_START_APPS_SCRIPT = (
    "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
    "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress"
)


def _capture(argv, timeout=4.0):
    """Run a fixed probing command and return stdout as UTF-8, or '' on failure."""
    try:
        done = subprocess.run(argv, capture_output=True, timeout=timeout,
                              encoding="utf-8", errors="replace", **compat.no_window_kwargs())
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return ""
    return done.stdout if done.returncode == 0 else ""


def _windows_powershell():
    return shutil.which("powershell.exe") or shutil.which("powershell") or shutil.which("pwsh")


def _parse_windows_start_apps(text, explorer=None):
    """Turn `Get-StartApps | ConvertTo-Json` output into app entries."""
    text = (text or "").lstrip("\ufeff").strip()
    if not text:
        return []
    try:
        data = json.loads(text)
    except ValueError:
        return []
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        return []
    if explorer is None:
        explorer = shutil.which("explorer.exe") or shutil.which("explorer")
    available = bool(explorer)
    exe = explorer or "explorer.exe"
    apps, seen = [], set()
    for item in data:
        if not isinstance(item, dict):
            continue
        appid = str(item.get("AppID") or item.get("appid") or "").strip()
        name = " ".join(str(item.get("Name") or item.get("name") or "").replace("\x00", " ").split())
        if not appid or not name or appid in seen:
            continue
        seen.add(appid)
        app_id = "win_" + hashlib.sha1(appid.encode("utf-8")).hexdigest()[:12]
        apps.append({
            "id": app_id,
            "desktop_id": app_id,
            "name": name[:80],
            "icon": map_icon(appid, "", name, appid),
            "icon_raw": "",
            "argv": [exe, f"shell:AppsFolder\\{appid}"],
            "comment": "Start menu app",
            "categories": [],
            "available": available,
            "hidden": False,
            "terminal": False,
        })
    apps.sort(key=lambda a: (a["name"].lower(), a["desktop_id"]))
    return apps


def _scan_windows_apps():
    powershell = _windows_powershell()
    if not powershell:
        return []
    out = _capture([powershell, "-NoProfile", "-NonInteractive", "-Command", _WIN_START_APPS_SCRIPT],
                   timeout=8.0)
    return _parse_windows_start_apps(out)


def get_macos_application_dirs():
    """Return the usual macOS application folders that exist on this Mac."""
    home = Path.home()
    candidates = [
        Path("/Applications"),
        home / "Applications",
        Path("/System/Applications"),
        Path("/System/Applications/Utilities"),
        Path("/Applications/Utilities"),
    ]
    seen, result = set(), []
    for path in candidates:
        try:
            key = str(path.resolve()) if path.exists() else str(path)
        except OSError:
            key = str(path)
        if key in seen or not path.is_dir():
            continue
        seen.add(key)
        result.append(path)
    return result


def parse_macos_app(path, open_exe=None):
    """Build a discovered-app entry from an ``.app`` bundle, or None when unreadable."""
    path = Path(path)
    if not path.is_dir() or path.suffix.lower() != ".app":
        return None
    info = {}
    plist = path / "Contents" / "Info.plist"
    if plist.is_file():
        try:
            with plist.open("rb") as f:
                loaded = plistlib.load(f)
            if isinstance(loaded, dict):
                info = loaded
        except Exception as e:
            log.debug("Could not read macOS Info.plist %s: %s", plist, e)
    bundle = str(info.get("CFBundleIdentifier") or "")
    name = str(info.get("CFBundleDisplayName") or info.get("CFBundleName") or path.stem).strip()
    if not name:
        name = path.stem
    exe = str(info.get("CFBundleExecutable") or path.stem)
    if open_exe is None:
        open_exe = shutil.which("open")
    available = bool(open_exe)
    exe_name = open_exe or "open"
    try:
        key = str(path.resolve())
    except OSError:
        key = str(path)
    app_id = "mac_" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
    return {
        "id": app_id,
        "desktop_id": app_id,
        "name": name[:80],
        "icon": map_icon(bundle, "", name, exe),
        "icon_raw": "",
        "argv": [exe_name, str(path)],
        "comment": bundle or "macOS application",
        "categories": [],
        "available": available,
        "hidden": False,
        "terminal": False,
    }


def _scan_macos_apps():
    apps = []
    for directory in get_macos_application_dirs():
        try:
            bundles = sorted(directory.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for bundle in bundles:
            if bundle.suffix.lower() != ".app":
                continue
            app = parse_macos_app(bundle)
            if app:
                apps.append(app)
    apps.sort(key=lambda a: (a["name"].lower(), a["desktop_id"]))
    return apps[:250]


_CACHE = None


def _scan_applications():
    """Scan every application directory and cache the complete result set."""
    if compat.is_windows():
        return _scan_windows_apps()
    if compat.is_macos():
        return _scan_macos_apps()
    seen_desktop_ids = set()
    seen_ids = set()
    discovered = []

    for d in get_xdg_application_dirs():
        try:
            entries = sorted(d.rglob("*.desktop"), key=lambda p: str(p))
        except Exception:
            continue

        for p in entries:
            desktop_id = _desktop_file_id(p, d)
            if desktop_id in seen_desktop_ids:
                # Higher-priority directory already supplied this desktop entry
                continue
            seen_desktop_ids.add(desktop_id)

            app = parse_desktop_file(
                p, applications_dir=d, include_hidden=True, require_executable=False
            )
            if not app:
                continue

            # Ensure unique id (nested paths and long names can collide after sanitising)
            base_id = app["id"]
            candidate_id = base_id
            counter = 1
            while candidate_id in seen_ids:
                suffix = f"_{counter}"
                candidate_id = f"{base_id[:40 - len(suffix)]}{suffix}"
                counter += 1
            app["id"] = candidate_id
            seen_ids.add(candidate_id)
            discovered.append(app)

    discovered.sort(key=lambda a: (a["name"].lower(), a["desktop_id"]))
    return discovered


def _copy_app(app):
    return {**app, "argv": list(app["argv"]), "categories": list(app["categories"])}


def discover_applications(force_refresh=False, include_hidden=False, include_unavailable=False):
    """Return discovered applications sorted by name.

    By default hidden entries and entries with a missing program are filtered out,
    matching the original strict behaviour.  Pass the include flags to expose the
    full list (the phone uses them and lets the user filter in the UI).
    """
    global _CACHE
    if _CACHE is None or force_refresh:
        _CACHE = _scan_applications()

    apps = _CACHE
    if not include_hidden:
        apps = [a for a in apps if not a["hidden"]]
    if not include_unavailable:
        apps = [a for a in apps if a["available"]]
    return [_copy_app(a) for a in apps]


def get_discovered_app(app_id: str):
    """Retrieve a discovered application by id or desktop_id."""
    for a in discover_applications(include_hidden=True, include_unavailable=True):
        if a["id"] == app_id or a.get("desktop_id") == app_id:
            return a
    return None


_MAC_LOCK_SCRIPT = 'tell application "System Events" to keystroke "q" using {command down, control down}'
_MAC_HELLO_SCRIPT = 'display notification "Hello from your phone!" with title "PhoneDeck"'
_WIN_HELLO_SCRIPT = (
    "Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; "
    "$n = New-Object System.Windows.Forms.NotifyIcon; "
    "$n.Icon = [System.Drawing.SystemIcons]::Information; $n.Visible = $true; "
    "$n.ShowBalloonTip(3000, 'PhoneDeck', 'Hello from your phone!', "
    "[System.Windows.Forms.ToolTipIcon]::Info); Start-Sleep -Seconds 3; $n.Dispose()"
)
_WIN_SUSPEND_SCRIPT = (
    "Add-Type -AssemblyName System.Windows.Forms; "
    "[System.Windows.Forms.Application]::SetSuspendState('Suspend', $false, $false)"
)


def _linux_command_templates():
    return [
        {
            "id": "lock",
            "name": "Lock screen",
            "icon": "🔒",
            "argv": ["loginctl", "lock-session"],
            "description": "Lock the current desktop session via loginctl",
        },
        {
            "id": "lock_xdg",
            "name": "Lock screen (XDG)",
            "icon": "🔒",
            "argv": ["xdg-screensaver", "lock"],
            "description": "Lock the screen using xdg-screensaver",
        },
        {
            "id": "browser",
            "name": "Open web browser",
            "icon": "🌐",
            "argv": ["xdg-open", "https://www.google.com"],
            "description": "Open default web browser via xdg-open",
        },
        {
            "id": "terminal_konsole",
            "name": "Open terminal (Konsole)",
            "icon": "⌨️",
            "argv": ["konsole"],
            "description": "Launch Konsole terminal emulator",
        },
        {
            "id": "terminal_gnome",
            "name": "Open terminal (GNOME)",
            "icon": "⌨️",
            "argv": ["gnome-terminal"],
            "description": "Launch GNOME Terminal",
        },
        {
            "id": "terminal_kitty",
            "name": "Open terminal (Kitty)",
            "icon": "⌨️",
            "argv": ["kitty"],
            "description": "Launch Kitty terminal",
        },
        {
            "id": "terminal_alacritty",
            "name": "Open terminal (Alacritty)",
            "icon": "⌨️",
            "argv": ["alacritty"],
            "description": "Launch Alacritty terminal",
        },
        {
            "id": "terminal_xterm",
            "name": "Open terminal (XTerm)",
            "icon": "⌨️",
            "argv": ["xterm"],
            "description": "Launch XTerm",
        },
        {
            "id": "terminal_default",
            "name": "Open terminal",
            "icon": "⌨️",
            "argv": ["x-terminal-emulator"],
            "description": "Launch default system terminal emulator",
        },
        {
            "id": "notification",
            "name": "Send notification",
            "icon": "🔔",
            "argv": ["notify-send", "PhoneDeck", "Hello from your phone!"],
            "description": "Send a desktop notification via notify-send",
        },
        {
            "id": "screenshot",
            "name": "Take screenshot",
            "icon": "📸",
            "argv": ["spectacle"],
            "description": "Open Spectacle screenshot tool",
        },
        {
            "id": "screenshot_gnome",
            "name": "Take screenshot (GNOME)",
            "icon": "📸",
            "argv": ["gnome-screenshot"],
            "description": "Take a screenshot via gnome-screenshot",
        },
        {
            "id": "suspend",
            "name": "Suspend laptop",
            "icon": "💤",
            "argv": ["systemctl", "suspend"],
            "description": "Put system to sleep via systemctl",
        },
        {
            "id": "mute_mic",
            "name": "Mute / unmute microphone",
            "icon": "🎙️",
            "argv": ["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle"],
            "description": "Toggle microphone mute via wpctl",
        },
    ]


def _macos_command_templates():
    return [
        {
            "id": "lock",
            "name": "Lock screen",
            "icon": "🔒",
            "argv": ["osascript", "-e", _MAC_LOCK_SCRIPT],
            "description": "Lock the screen with System Events (macOS may ask for Accessibility/Automation permission)",
        },
        {
            "id": "browser",
            "name": "Open web browser",
            "icon": "🌐",
            "argv": ["open", "https://www.google.com"],
            "description": "Open the default browser",
        },
        {
            "id": "terminal",
            "name": "Open terminal",
            "icon": "⌨️",
            "argv": ["open", "-a", "Terminal"],
            "description": "Open Terminal",
        },
        {
            "id": "files",
            "name": "Open Finder",
            "icon": "📁",
            "argv": ["open", str(Path.home())],
            "description": "Open your home folder in Finder",
        },
        {
            "id": "notification",
            "name": "Send notification",
            "icon": "🔔",
            "argv": ["osascript", "-e", _MAC_HELLO_SCRIPT],
            "description": "Send a desktop notification via osascript",
        },
        {
            "id": "screenshot",
            "name": "Take screenshot",
            "icon": "📸",
            "argv": ["screencapture", "-i", "/tmp/phonedeck-screenshot.png"],
            "description": "Capture part of the screen to /tmp/phonedeck-screenshot.png",
        },
        {
            "id": "suspend",
            "name": "Sleep laptop",
            "icon": "💤",
            "argv": ["pmset", "sleepnow"],
            "description": "Put the Mac to sleep via pmset",
        },
    ]


def _windows_command_templates():
    powershell = _windows_powershell() or "powershell.exe"
    return [
        {
            "id": "lock",
            "name": "Lock screen",
            "icon": "🔒",
            "argv": ["rundll32.exe", "user32.dll,LockWorkStation"],
            "description": "Lock the current Windows session",
        },
        {
            "id": "browser",
            "name": "Open web browser",
            "icon": "🌐",
            "argv": [powershell, "-NoProfile", "-NonInteractive", "-Command",
                     "Start-Process 'https://www.google.com'"],
            "description": "Open the default browser",
        },
        {
            "id": "terminal",
            "name": "Open terminal",
            "icon": "⌨️",
            "argv": [powershell],
            "description": "Open Windows PowerShell",
        },
        {
            "id": "files",
            "name": "Open File Explorer",
            "icon": "📁",
            "argv": ["explorer.exe"],
            "description": "Open File Explorer",
        },
        {
            "id": "notification",
            "name": "Send notification",
            "icon": "🔔",
            "argv": [powershell, "-NoProfile", "-NonInteractive", "-Command", _WIN_HELLO_SCRIPT],
            "description": "Show a Windows notification balloon",
        },
        {
            "id": "screenshot",
            "name": "Take screenshot",
            "icon": "📸",
            "argv": ["explorer.exe", "ms-screenclip:"],
            "description": "Open the Windows screen snipping overlay",
        },
        {
            "id": "suspend",
            "name": "Suspend laptop",
            "icon": "💤",
            "argv": [powershell, "-NoProfile", "-NonInteractive", "-Command", _WIN_SUSPEND_SCRIPT],
            "description": "Put Windows to sleep",
        },
    ]


def get_command_templates():
    """Return command templates supported on the host system, verified by executable check."""
    if compat.is_windows():
        candidates = _windows_command_templates()
    elif compat.is_macos():
        candidates = _macos_command_templates()
    else:
        candidates = _linux_command_templates()

    supported = []
    for c in candidates:
        exe = c["argv"][0]
        if shutil.which(exe) is not None:
            supported.append(c)
    return supported
