"""Resolve desktop icons to files the phone can display.

The phone only receives opaque icon ids.  A file is registered here after it has
been resolved from a ``.desktop`` entry (or from an explicit ``icon_ref`` in the
config), so the HTTP endpoint can never be asked to read an arbitrary path.

Resolution is deliberately dependency-free: it follows the XDG icon theme
layout (theme/size/context/name.ext) and understands the ``Directories=`` list
in ``index.theme``.  SVG is preferred because it stays sharp on high-DPI phone
screens; PNG/WebP/JPEG/GIF are supported as fallbacks.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import stat
import struct
import tempfile
import threading
import zlib
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import compat

log = logging.getLogger("phonedeck.icons")

ICON_ID_RE = re.compile(r"^[0-9a-f]{24}$")
ICON_NAME_RE = re.compile(r"^[A-Za-z0-9_.+-]{1,160}$")
CUSTOM_REF_RE = re.compile(r"^custom:([0-9a-f]{24})$")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_CUSTOM_ICON_BYTES = 512 * 1024
MAX_CUSTOM_ICON_DIMENSION = 1024

EXTENSIONS = (".svg", ".png", ".webp", ".jpg", ".jpeg", ".gif")
MEDIA_TYPES = {
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".webp": "image/webp",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
}
MAX_ICON_BYTES = 8 * 1024 * 1024

SIZES = ("scalable", "512x512", "256x256", "128x128", "96x96", "64x64", "48x48", "32x32", "24x24", "22x22", "16x16")
CONTEXTS = (
    "apps", "applications", "places", "devices", "status", "actions", "categories",
    "mimetypes", "panel", "notifications", "preferences", "hardware",
)
COMMON_THEMES = (
    "breeze", "breeze-dark", "Papirus", "Papirus-Dark", "Adwaita", "Adwaita-dark",
    "Yaru", "Yaru-dark", "oxygen", "elementary", "Numix", "Tango", "hicolor",
)

# When an app has no explicit icon_ref, its id is tried first.  These aliases make
# the stock PhoneDeck apps pick up their system icons even though their ids are
# friendlier than the icon theme names.
APP_ICON_ALIASES = {
    "terminal": ("utilities-terminal", "terminal"),
    "files": ("system-file-manager", "folder"),
    "vscode": ("vscode", "code", "com.visualstudio.code"),
    "code": ("vscode", "code"),
    "browser": ("web-browser", "firefox"),
    "settings": ("preferences-system", "systemsettings"),
}

# Default emoji -> themed icon.  Only applied when the button still has the stock
# emoji, so a deliberately chosen emoji is never silently replaced.
ACTION_ICONS = {
    ("media", "play-pause"): ("⏯️", "media-playback-start"),
    ("media", "previous"): ("⏮️", "media-skip-backward"),
    ("media", "next"): ("⏭️", "media-skip-forward"),
    ("media", "stop"): ("⏹️", "media-playback-stop"),
    ("volume", "up"): ("🔊", "audio-volume-high"),
    ("volume", "down"): ("🔉", "audio-volume-low"),
    ("volume", "mute"): ("🔇", "audio-volume-muted"),
    ("command", "lock"): ("🔒", "system-lock-screen"),
}

_FILES: dict[str, tuple[Path, str]] = {}
_FILES_LOCK = threading.Lock()


def _data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))


def _data_dirs() -> list[Path]:
    raw = os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share")
    return [Path(p) for p in raw.split(":") if p.strip()]


def get_icon_roots() -> list[Path]:
    """Return icon-theme roots in search order (user first, system last)."""
    home = Path.home()
    roots = [
        _data_home() / "icons",
        home / ".icons",
        home / ".local" / "share" / "flatpak" / "exports" / "share" / "icons",
        Path("/var/lib/flatpak/exports/share/icons"),
        Path("/var/lib/snapd/desktop/icons"),
        home / ".nix-profile" / "share" / "icons",
        Path("/nix/var/nix/profiles/default/share/icons"),
        Path("/run/current-system/sw/share/icons"),
    ]
    roots += [d / "icons" for d in _data_dirs()]
    roots += [Path("/usr/local/share/icons"), Path("/usr/share/icons")]
    return _unique_existing_dirs(roots)


def get_pixmap_roots() -> list[Path]:
    """Legacy themes and app launchers often put icons directly in share/pixmaps."""
    home = Path.home()
    roots = [
        _data_home() / "pixmaps",
        home / ".local" / "share" / "pixmaps",
        home / ".local" / "share" / "flatpak" / "exports" / "share" / "pixmaps",
        Path("/var/lib/flatpak/exports/share/pixmaps"),
        Path("/var/lib/snapd/desktop/icons"),
        home / ".nix-profile" / "share" / "pixmaps",
        Path("/nix/var/nix/profiles/default/share/pixmaps"),
        Path("/run/current-system/sw/share/pixmaps"),
    ]
    roots += [d / "pixmaps" for d in _data_dirs()]
    roots += [Path("/usr/local/share/pixmaps"), Path("/usr/share/pixmaps")]
    return _unique_existing_dirs(roots)


def _unique_existing_dirs(paths):
    seen, result = set(), []
    for p in paths:
        try:
            key = str(p.resolve()) if p.exists() else str(p)
        except OSError:
            key = str(p)
        if key in seen or not p.is_dir():
            continue
        seen.add(key)
        result.append(p)
    return result


def _read_config_value(path: Path, section: str, key: str) -> str:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    in_section = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_section = stripped == f"[{section}]"
            continue
        if in_section and "=" in stripped:
            k, v = stripped.split("=", 1)
            if k.strip() == key:
                return v.strip()
    return ""


def get_current_theme() -> str:
    """Best-effort desktop icon theme, without running any subprocesses."""
    override = os.environ.get("PHONEDECK_ICON_THEME", "").strip()
    if override and ICON_NAME_RE.match(override):
        return override
    home = Path.home()
    config = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
    for path, section, key in (
        (config / "kdeglobals", "Icons", "Theme"),
        (config / "gtk-3.0" / "settings.ini", "Settings", "gtk-icon-theme-name"),
        (config / "gtk-4.0" / "settings.ini", "Settings", "gtk-icon-theme-name"),
        (home / ".gtkrc-2.0", "Settings", "gtk-icon-theme-name"),
    ):
        value = _read_config_value(path, section, key)
        if value and ICON_NAME_RE.match(value):
            return value
    return "hicolor"


def _theme_names(root: Path) -> list[str]:
    """Themes to search, most likely first.

    Deliberately bounded to the current theme and the usual fallbacks.  Scanning
    *every* installed theme makes the first connection pay for large icon packs
    the user never asked for (some themes contain tens of thousands of files),
    which showed up as several seconds of "Connecting…" on the phone.
    """
    try:
        available = {p.name for p in root.iterdir() if p.is_dir()}
    except OSError:
        return []
    preferred = [get_current_theme(), *COMMON_THEMES]
    ordered = []
    for name in preferred:
        if name in available and name not in ordered:
            ordered.append(name)
    return ordered


@lru_cache(maxsize=512)
def _theme_subdirs(theme_dir: str) -> tuple[str, ...]:
    """Directories listed by index.theme, sorted to put the best icon first."""
    base = Path(theme_dir)
    index = base / "index.theme"
    dirs = []
    if index.is_file():
        try:
            lines = index.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            lines = []
        in_icon_theme = False
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                in_icon_theme = stripped == "[Icon Theme]"
                continue
            if in_icon_theme and "=" in stripped:
                key, value = stripped.split("=", 1)
                if key.strip() in ("Directories", "ScaledDirectories"):
                    dirs += [d.strip() for d in value.split(",") if d.strip()]
    if not dirs:
        try:
            sizes = {p.name for p in base.iterdir() if p.is_dir()}
        except OSError:
            sizes = set()
        for size in SIZES:
            if size in sizes:
                for context in CONTEXTS:
                    dirs.append(f"{size}/{context}")
    # Only keep real directories; this also filters stale index.theme entries.
    dirs = [d for d in dict.fromkeys(dirs) if (base / d).is_dir()]

    def sort_key(d: str):
        parts = d.split("/")
        size = parts[0]
        if size == "scalable":
            size_rank = (0, 0)
        else:
            try:
                pixels = int(size.lower().split("x", 1)[0])
            except ValueError:
                pixels = 0
            size_rank = (1, -pixels)
        context = parts[-1]
        context_rank = CONTEXTS.index(context) if context in CONTEXTS else len(CONTEXTS)
        return (context_rank, size_rank, d)

    dirs.sort(key=sort_key)
    return tuple(dirs)


@lru_cache(maxsize=48)
def _theme_index(theme_dir: str) -> dict[str, Path]:
    """Map icon names to files once per theme.

    Scanning each theme's app/place/status directories is considerably faster
    than probing thousands of candidate paths for every icon, especially when a
    deck contains many apps.
    """
    base = Path(theme_dir)
    result: dict[str, Path] = {}
    for subdir in _theme_subdirs(theme_dir):
        directory = base / subdir
        try:
            entries = os.scandir(directory)
        except OSError:
            continue
        with entries:
            for entry in entries:
                try:
                    if not entry.is_file(follow_symlinks=True):
                        continue
                except OSError:
                    continue
                suffix = Path(entry.name).suffix.lower()
                if suffix not in EXTENSIONS:
                    continue
                result.setdefault(entry.name[: -len(suffix)], Path(entry.path))
    # Loose files at the theme root (rare, but some app icon packs do this).
    try:
        entries = os.scandir(base)
    except OSError:
        entries = None
    if entries is not None:
        with entries:
            for entry in entries:
                try:
                    if not entry.is_file(follow_symlinks=True):
                        continue
                except OSError:
                    continue
                suffix = Path(entry.name).suffix.lower()
                if suffix in EXTENSIONS:
                    result.setdefault(entry.name[: -len(suffix)], Path(entry.path))
    return result


@lru_cache(maxsize=16)
def _pixmap_index(root: str) -> dict[str, Path]:
    result: dict[str, Path] = {}
    try:
        entries = os.scandir(root)
    except OSError:
        return result
    with entries:
        for entry in entries:
            try:
                if not entry.is_file(follow_symlinks=True):
                    continue
            except OSError:
                continue
            suffix = Path(entry.name).suffix.lower()
            if suffix in EXTENSIONS:
                result.setdefault(entry.name[: -len(suffix)], Path(entry.path))
    return result


def _is_absolute_ref(ref: str) -> bool:
    if ref.startswith("/") or ref.startswith("file://"):
        return True
    if len(ref) >= 3 and ref[0].isalpha() and ref[1] == ":" and ref[2] in ("\\", "/"):
        return True
    try:
        return Path(ref).is_absolute()
    except (OSError, ValueError):
        return False


def _from_absolute(ref: str) -> Path | None:
    if ref.startswith("file://"):
        try:
            ref = unquote(urlparse(ref).path)
        except ValueError:
            return None
        if compat.is_windows() and len(ref) >= 3 and ref[0] == "/" and ref[2] == ":":
            ref = ref[1:]
    path = Path(ref).expanduser()
    if not path.is_absolute():
        return None
    try:
        info = path.stat()
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_size <= 0 or info.st_size > MAX_ICON_BYTES:
        return None
    if path.suffix.lower() not in EXTENSIONS:
        return None
    return path


def _custom_icon_dir() -> Path:
    """Where phone-uploaded icons live. Kept beside config.json so backups/tests isolate it."""
    from . import config as cfgmod
    return Path(cfgmod.CONFIG_FILE).parent / "icons"


def _custom_path(ref: str) -> Path | None:
    match = CUSTOM_REF_RE.match(ref) if isinstance(ref, str) else None
    if not match:
        return None
    path = _custom_icon_dir() / f"{match.group(1)}.png"
    try:
        info = path.stat()
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_size <= 0 \
            or info.st_size > MAX_CUSTOM_ICON_BYTES:
        return None
    return path


def _png_size(data: bytes) -> tuple[int, int] | None:
    """Validate a PNG's structure/CRCs and return (width, height), or None."""
    if not data.startswith(PNG_SIGNATURE) or len(data) < 33:
        return None
    pos, first, size = len(PNG_SIGNATURE), True, None
    saw_iend = False
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        chunk_type = data[pos + 4:pos + 8]
        start, end = pos + 8, pos + 8 + length
        if end + 4 > len(data):
            return None
        chunk = data[start:end]
        expected = struct.unpack(">I", data[end:end + 4])[0]
        if zlib.crc32(chunk_type + chunk) & 0xffffffff != expected:
            return None
        if first:
            if chunk_type != b"IHDR" or length != 13:
                return None
            width, height = struct.unpack(">II", chunk[:8])
            if not (1 <= width <= MAX_CUSTOM_ICON_DIMENSION and 1 <= height <= MAX_CUSTOM_ICON_DIMENSION):
                return None
            size = (width, height)
            first = False
        if chunk_type == b"IEND":
            saw_iend = True
            pos = end + 4
            break
        pos = end + 4
    if first or not saw_iend or pos != len(data):
        return None
    return size


def save_custom_icon(data: bytes) -> str:
    """Validate a phone-cropped PNG and store it content-addressed; return its custom ref."""
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("Icon image must be PNG bytes")
    data = bytes(data)
    if not data or len(data) > MAX_CUSTOM_ICON_BYTES:
        raise ValueError(f"Icon image must be {MAX_CUSTOM_ICON_BYTES // 1024} KB or smaller")
    if _png_size(data) is None:
        raise ValueError("Icon must be a valid PNG image up to 1024 px")
    digest = hashlib.sha256(data).hexdigest()[:24]
    directory = _custom_icon_dir()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = directory / f"{digest}.png"
    if not path.exists():
        fd, tmp_name = tempfile.mkstemp(prefix=".icon-", suffix=".tmp", dir=directory)
        try:
            compat.restrict_file(fd)
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_name, path)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
    resolve_icon.cache_clear()
    return f"custom:{digest}"


@lru_cache(maxsize=2048)
def resolve_icon(ref: str) -> Path | None:
    """Return the file for an icon name or absolute path, or None.

    Names are looked up in the user's current theme, hicolor and the usual
    fallback themes.  Absolute paths are accepted only for supported image
    types and regular files.  Directory traversal is impossible for names
    because the name grammar forbids ``/``.  Phone uploads use opaque
    ``custom:<hash>`` refs resolved only inside the config icons directory.
    """
    if not isinstance(ref, str):
        return None
    ref = ref.strip()
    if not ref:
        return None
    if ref.startswith("custom:"):
        return _custom_path(ref)
    if _is_absolute_ref(ref):
        return _from_absolute(ref)
    if not ICON_NAME_RE.match(ref):
        return None

    names = [ref]
    suffix = Path(ref).suffix.lower()
    if suffix in EXTENSIONS:
        names.insert(0, Path(ref).stem)

    for name in dict.fromkeys(names):
        for root in get_icon_roots():
            for theme in _theme_names(root):
                theme_dir = root / theme
                if not theme_dir.is_dir():
                    continue
                path = _theme_index(str(theme_dir)).get(name)
                if path is not None:
                    try:
                        if 0 < path.stat().st_size <= MAX_ICON_BYTES:
                            return path
                    except OSError:
                        continue

    # Loose icons in share/pixmaps.
    for name in dict.fromkeys(names):
        for root in get_pixmap_roots():
            path = _pixmap_index(str(root)).get(name)
            if path is not None:
                try:
                    if 0 < path.stat().st_size <= MAX_ICON_BYTES:
                        return path
                except OSError:
                    continue
    return None


def _register(path: Path) -> str:
    info = path.stat()
    media_type = MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream")
    digest = hashlib.sha256(
        f"{path.resolve()}\0{info.st_mtime_ns}\0{info.st_size}".encode("utf-8", "replace")
    ).hexdigest()[:24]
    with _FILES_LOCK:
        _FILES[digest] = (path, media_type)
    return digest


def icon_url(ref: str | None) -> str | None:
    """Resolve an icon reference and return a same-origin URL, or None."""
    path = resolve_icon(ref) if ref else None
    if path is None:
        return None
    try:
        return f"/api/icons/{_register(path)}"
    except OSError as e:
        log.debug("Could not register icon %s: %s", path, e)
        return None


def get_icon(icon_id: str) -> tuple[Path, str] | None:
    """Return (path, media_type) for an opaque icon id registered earlier."""
    if not isinstance(icon_id, str) or not ICON_ID_RE.match(icon_id):
        return None
    with _FILES_LOCK:
        entry = _FILES.get(icon_id)
    if entry is None:
        return None
    path, media_type = entry
    try:
        if not path.is_file() or path.stat().st_size > MAX_ICON_BYTES:
            return None
    except OSError:
        return None
    return path, media_type


def icon_url_for_app(app: dict) -> str | None:
    """Pick a real icon for a configured/discovered app, with friendly aliases."""
    refs = [app.get("icon_ref"), app.get("icon_raw"), app.get("id")]
    refs += list(APP_ICON_ALIASES.get(str(app.get("id", "")), ()))
    for ref in refs:
        url = icon_url(ref)
        if url:
            return url
    return None


def button_icon_url(button: dict, apps_by_id: dict | None = None) -> str | None:
    """Resolve a deck button's explicit or implicit icon."""
    ref = button.get("icon_ref")
    if ref:
        return icon_url(ref)

    action = button.get("action") or {}
    atype, value = action.get("type"), action.get("value")
    if atype == "app":
        app = (apps_by_id or {}).get(value)
        if isinstance(app, dict):
            return icon_url_for_app(app)
        return icon_url(value)

    mapped = ACTION_ICONS.get((atype, value))
    if mapped and button.get("icon") == mapped[0]:
        return icon_url(mapped[1])
    return None


def clear_cache():
    """Drop resolution and registration caches (tests and explicit rescans)."""
    resolve_icon.cache_clear()
    _theme_subdirs.cache_clear()
    _theme_index.cache_clear()
    _pixmap_index.cache_clear()
    with _FILES_LOCK:
        _FILES.clear()
