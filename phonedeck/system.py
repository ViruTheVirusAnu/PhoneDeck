"""Talking to the desktop: telemetry, subprocess helper, volume and app launching.

Linux volume uses `wpctl` (WirePlumber), Windows uses Core Audio through
`winaudio` and macOS uses `osascript`.  Volume control only changes the level
and mute of the default output; it never creates, moves or removes PipeWire
links, so Soundux/virtual-mic routing is untouched.
"""
import asyncio
import ctypes
import os
import platform
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import compat
from . import fans as fanctl
from .errors import ActionError  # noqa: F401  (re-exported: other modules import it from here)


async def run(argv, timeout=3.0):
    extra = compat.no_window_kwargs()
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, **extra)
    except (FileNotFoundError, PermissionError, OSError):
        raise ActionError(f"'{argv[0]}' is not installed or cannot be run")
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise ActionError(f"'{argv[0]}' did not respond")
    return proc.returncode, out.decode(errors="replace"), err.decode(errors="replace")


SINK = "@DEFAULT_AUDIO_SINK@"
STEP = "5%"


def parse_volume(text):
    """'Volume: 0.45 [MUTED]' -> {'level': 45, 'muted': True}"""
    m = re.search(r"Volume:\s*([0-9.]+)", text)
    if not m:
        return None
    return {"level": round(float(m.group(1)) * 100), "muted": "[MUTED]" in text}


def _parse_macos_volume(text):
    """Parse `osascript -e 'get volume settings'` output."""
    level = re.search(r"output volume:(\d+)", text or "")
    if not level:
        return None
    muted = re.search(r"output muted:(true|false)", text or "", re.IGNORECASE)
    return {
        "level": max(0, min(100, int(level.group(1)))),
        "muted": bool(muted and muted.group(1).lower() == "true"),
    }


async def _macos_volume_settings():
    try:
        rc, out, _ = await run(["osascript", "-e", "get volume settings"])
    except ActionError:
        return None
    return _parse_macos_volume(out) if rc == 0 else None


async def _macos_volume_set(level):
    try:
        rc, _, err = await run(["osascript", "-e", f"set volume output volume {int(level)}"])
    except ActionError:
        raise
    if rc != 0:
        raise ActionError((err.strip() or "osascript could not change the volume")[:120])


async def _windows_audio(action, *args):
    """Run the optional Windows Core Audio helper without touching other platforms."""
    try:
        from . import winaudio
    except Exception as e:
        raise ActionError(f"Windows audio control is unavailable: {e}"[:120])
    try:
        return await asyncio.to_thread(getattr(winaudio, action), *args)
    except ActionError:
        raise
    except Exception as e:
        raise ActionError(f"Windows audio control failed: {e}"[:120])


async def get_volume():
    if compat.is_windows():
        try:
            return await _windows_audio("get_volume")
        except ActionError:
            return None
    if compat.is_macos():
        return await _macos_volume_settings()
    rc, out, _ = await run(["wpctl", "get-volume", SINK])
    return parse_volume(out) if rc == 0 else None


async def set_volume(level):
    try:
        pct = max(0, min(100, int(level)))
    except (TypeError, ValueError):
        raise ActionError("Volume must be a number from 0 to 100")
    if compat.is_windows():
        await _windows_audio("set_volume", pct)
        return
    if compat.is_macos():
        await _macos_volume_set(pct)
        return
    await _wpctl(["set-volume", SINK, f"{pct / 100:.2f}"])


async def _wpctl(args):
    """Run wpctl and report a failure instead of ignoring it."""
    rc, _, err = await run(["wpctl", *args])
    if rc != 0:
        raise ActionError((err.strip() or "wpctl could not change the volume")[:120])


async def volume_action(value):
    if compat.is_windows():
        if value == "up":
            await _windows_audio("adjust_volume", 5)
        elif value == "down":
            await _windows_audio("adjust_volume", -5)
        elif value == "mute":
            await _windows_audio("toggle_mute")
        else:
            raise ActionError("Unknown volume action")
        return
    if compat.is_macos():
        current = await _macos_volume_settings()
        if current is None:
            raise ActionError("Could not read the macOS output volume")
        if value == "up":
            await _macos_volume_set(min(100, current["level"] + 5))
        elif value == "down":
            await _macos_volume_set(max(0, current["level"] - 5))
        elif value == "mute":
            wanted = "false" if current["muted"] else "true"
            rc, _, err = await run(["osascript", "-e", f"set volume output muted {wanted}"])
            if rc != 0:
                raise ActionError((err.strip() or "osascript could not change mute")[:120])
        else:
            raise ActionError("Unknown volume action")
        return
    if value == "up":
        await _wpctl(["set-volume", "-l", "1.0", SINK, f"{STEP}+"])
    elif value == "down":
        await _wpctl(["set-volume", SINK, f"{STEP}-"])
    elif value == "mute":
        await _wpctl(["set-mute", SINK, "toggle"])
    else:
        raise ActionError("Unknown volume action")


async def launch(argv):
    """Start a program detached from this service.

    On Linux, `systemd-run --user` puts it in its own transient unit, so restarting PhoneDeck does not
    close your apps, and it inherits the Wayland environment Plasma gave the user session. Windows
    uses ShellExecute for single-target entries not found on PATH (App Paths and registered URI
    handlers such as ``steam://`` or ``spotify:``); otherwise Windows and macOS launch a detached
    child process directly. No shell is involved on any platform.
    """
    exe = shutil.which(argv[0])
    if compat.is_windows() and not exe and not os.path.isabs(argv[0]) and len(argv) == 1:
        opener = getattr(os, "startfile", None)
        if opener is not None:
            try:
                opener(argv[0])
                return
            except OSError:
                pass
    if not exe and not os.path.isabs(argv[0]):
        raise ActionError(f"'{argv[0]}' was not found. Install it or fix the entry in config.json")
    if not exe:
        exe = argv[0]
    if shutil.which(argv[0]) is None and not os.path.exists(exe):
        raise ActionError(f"'{argv[0]}' was not found. Install it or fix the entry in config.json")
    if compat.is_linux() and shutil.which("systemd-run"):
        rc, _, err = await run(
            ["systemd-run", "--user", "--collect", "--quiet", "--", exe, *argv[1:]], timeout=5)
        if rc != 0:
            raise ActionError((err.strip() or "Could not start the program")[:120])
    else:
        try:
            subprocess.Popen([exe, *argv[1:]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             **compat.detached_process_kwargs())
        except OSError as e:
            raise ActionError(f"Could not start '{argv[0]}': {e}"[:120])


_prev_cpu = None
_prev_net = None
_prev_disk = None
_prev_windows_cpu = None
_prev_windows_net = None
_prev_macos_cpu = None
_prev_macos_net = None
_MAC_TOTAL_MEMORY = None
_MAC_BOOT_TIME = None
_CPU_INFO = None
_gpu_cache = (-1e9, None)
_GPU_CACHE_SECONDS = 5.0

_CPU_CHIPS = ("coretemp", "k10temp", "zenpower", "cpu_thermal", "cpu")
_GPU_CHIPS = ("amdgpu", "nouveau", "nvidia", "radeon")
WIFI_LINK_QUALITY_MAX = 70.0     # Linux wireless extensions' traditional 0..70 link scale


def _command_text(argv, timeout=1.5):
    """Run a fixed, read-only probing command and return stdout, or '' on failure."""
    env = None if compat.is_windows() else {**os.environ, "LC_ALL": "C"}
    extra = compat.no_window_kwargs()
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env,
                              encoding="utf-8", errors="replace", **extra)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return ""
    return done.stdout if done.returncode == 0 else ""


def _read(path):
    """Read a small /proc or /sys file without raising."""
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _cpu_delta_pct(previous, total, idle):
    if previous is None:
        return 0
    d_total = total - previous[0]
    d_idle = idle - previous[1]
    if d_total <= 0:
        return 0
    return max(0, min(100, round(((d_total - d_idle) / d_total) * 100)))


def _cpu_info():
    """Static CPU name and thread count, cached for the life of the service."""
    global _CPU_INFO
    if _CPU_INFO is None:
        name, cores = "", 0
        if compat.is_windows():
            name = platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER", "")
            cores = os.cpu_count() or 0
        elif compat.is_macos():
            name = _command_text(["sysctl", "-n", "machdep.cpu.brand_string"], 1.0).strip()
            name = name or platform.processor() or platform.machine()
            cores = os.cpu_count() or 0
        else:
            for line in _read("/proc/cpuinfo").splitlines():
                if line.startswith("processor"):
                    cores += 1
                elif line.startswith("model name") and not name:
                    name = line.split(":", 1)[1].strip()
        _CPU_INFO = {"name": name or "CPU", "cores": cores}
    return _CPU_INFO


def _load_average():
    if compat.is_windows():
        return None
    if compat.is_macos():
        try:
            return [round(v, 2) for v in os.getloadavg()]
        except (OSError, ValueError):
            return None
    try:
        parts = _read("/proc/loadavg").split()
        return [round(float(parts[0]), 2), round(float(parts[1]), 2), round(float(parts[2]), 2)]
    except (ValueError, IndexError):
        return None


def _parse_windows_power(ac_line, battery_flag, pct, life_time):
    """Map Win32 SYSTEM_POWER_STATUS fields into the phone's battery shape."""
    if (battery_flag & 128) or pct > 100:
        return None
    charging = bool(battery_flag & 8)
    if charging:
        status = "Charging"
    elif ac_line == 1:
        status = "Plugged in"
    else:
        status = "Discharging"
    info = {"pct": pct, "charging": charging, "status": status}
    if not charging and ac_line == 0 and life_time not in (0, 0xFFFFFFFF):
        minutes = int(life_time) // 60
        if 0 < minutes < 60_000:
            info["time_left"] = minutes
    return info


def _windows_battery():
    try:
        from ctypes import wintypes

        class SYSTEM_POWER_STATUS(ctypes.Structure):
            _fields_ = [
                ("ACLineStatus", wintypes.BYTE),
                ("BatteryFlag", wintypes.BYTE),
                ("BatteryLifePercent", wintypes.BYTE),
                ("SystemStatusFlag", wintypes.BYTE),
                ("BatteryLifeTime", wintypes.DWORD),
                ("BatteryFullLifeTime", wintypes.DWORD),
            ]

        status = SYSTEM_POWER_STATUS()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
            return None
        return _parse_windows_power(status.ACLineStatus, status.BatteryFlag,
                                    status.BatteryLifePercent, status.BatteryLifeTime)
    except Exception:
        return None


def _parse_pmset_battery(text):
    """Parse the battery line from `pmset -g batt`."""
    if not text:
        return None
    m = re.search(r"(\d+)%;\s*([^;\n]+)(?:;\s*([0-9:]+)\s+remaining)?", text)
    if not m:
        return None
    pct = max(0, min(100, int(m.group(1))))
    raw_status = m.group(2).strip().lower()
    if raw_status == "charging" or raw_status.startswith("charging "):
        charging, status = True, "Charging"
    elif raw_status in ("discharging", "finishing charge"):
        charging, status = False, "Discharging" if raw_status == "discharging" else "Finishing charge"
    elif "charged" in raw_status or "ac attached" in raw_status:
        charging, status = False, "Plugged in"
    else:
        charging, status = False, m.group(2).strip() or "Battery"
    info = {"pct": pct, "charging": charging, "status": status}
    if not charging and m.group(3):
        try:
            hrs, mins = (int(part) for part in m.group(3).split(":", 1))
            total = hrs * 60 + mins
            if 0 < total < 60_000:
                info["time_left"] = total
        except ValueError:
            pass
    return info


def _macos_battery():
    return _parse_pmset_battery(_command_text(["pmset", "-g", "batt"], 2.0))


def _battery_info(base=None):
    """Battery percentage, charging state and (when the kernel exposes it) time left."""
    if base is None:
        base = Path("/sys/class/power_supply")
        if compat.is_windows():
            return _windows_battery()
        if compat.is_macos():
            return _macos_battery()
    try:
        batteries = sorted(Path(base).glob("BAT*"))
        if not batteries:
            return None
        b = batteries[0]
        cap = int(_read(b / "capacity").strip())
        status = _read(b / "status").strip() or "Unknown"
        info = {"pct": max(0, min(100, cap)), "charging": status.lower() == "charging", "status": status}

        def number(name):
            try:
                return float(_read(b / name).strip())
            except ValueError:
                return None

        hours = None
        energy, power = number("energy_now"), number("power_now")
        charge, current = number("charge_now"), number("current_now")
        if energy and power and power > 0:
            hours = energy / power
        elif charge and current and current > 0:
            hours = charge / current
        if hours and 0 < hours < 1000:
            info["time_left"] = round(hours * 60)
        return info
    except (OSError, ValueError):
        return None


def _net_totals(text):
    """Sum rx/tx bytes from /proc/net/dev, ignoring loopback."""
    rx = tx = 0
    for line in text.splitlines():
        if ":" not in line:
            continue
        iface, data = line.split(":", 1)
        if iface.strip() == "lo":
            continue
        fields = data.split()
        if len(fields) < 16:
            continue
        try:
            rx += int(fields[0])
            tx += int(fields[8])
        except ValueError:
            continue
    return rx, tx


def _parse_wireless_table(text):
    """Parse /proc/net/wireless (two header lines, then one row per interface)."""
    rows = {}
    for line in text.splitlines()[2:]:
        if ":" not in line:
            continue
        iface, data = line.split(":", 1)
        fields = data.split()
        if len(fields) < 4:
            continue

        def number(raw):
            try:
                return float(raw.rstrip("."))
            except ValueError:
                return None

        link, level, noise = number(fields[1]), number(fields[2]), number(fields[3])
        rows[iface.strip()] = {
            "status": fields[0],
            "link": link,
            "level": level if level is not None and -120 <= level <= 0 else None,
            "noise": noise if noise is not None and -200 < noise < 0 else None,
        }
    return rows


def _wifi_signal_percent(link, level):
    """Derive a 0..100 signal indicator from the driver's dBm or link-quality value."""
    if level is not None:
        # -100 dBm maps to 0% and -50 dBm to 100%, the common Wi-Fi utility scale.
        return max(0, min(100, round((level + 100) * 2)))
    if link is not None and link > 0:
        return max(0, min(100, round((link / WIFI_LINK_QUALITY_MAX) * 100)))
    return None


def _wifi_info(net_base=Path("/sys/class/net"), proc_wireless="/proc/net/wireless"):
    """Read real Wi-Fi link telemetry from /sys and /proc without external tools.

    Returns None when the laptop has no Wi-Fi adapter, or one interface record with
    connected=False when the adapter is present but down. No scanning, credentials,
    SSIDs or network calls are involved; drivers that omit signal values stay null.
    """
    if not compat.is_linux():
        return None
    table = _parse_wireless_table(_read(proc_wireless))
    try:
        names = {p.name for p in Path(net_base).iterdir()
                 if (p / "wireless").exists() or (p / "phy80211").exists()}
    except OSError:
        names = set()
    names |= set(table)
    if not names:
        return None

    def read_interface(name):
        base = Path(net_base) / name
        state = _read(base / "operstate").strip().lower()
        carrier = _read(base / "carrier").strip()
        connected = (state == "up" and carrier != "0") or (state == "unknown" and carrier == "1")
        row = table.get(name, {})
        level = row.get("level")
        noise = row.get("noise")
        info = {
            "interface": name,
            "connected": connected,
            "quality": _wifi_signal_percent(row.get("link"), level) if connected else None,
            "signal_dbm": round(level) if connected and level is not None else None,
            "noise_dbm": round(noise) if connected and noise is not None else None,
        }
        if connected:
            try:
                speed = int(_read(base / "speed").strip())
                if 0 < speed <= 100000:
                    info["speed_mbps"] = speed
            except ValueError:
                pass
        return info

    candidates = [read_interface(name) for name in sorted(names)]
    candidates.sort(key=lambda item: (not item["connected"], item["interface"]))
    return candidates[0]


def _rate(previous, current, elapsed):
    """Bytes per second between two counters, tolerant of a counter reset."""
    if previous is None or elapsed <= 0 or current < previous:
        return 0.0
    return (current - previous) / elapsed


def _parse_netstat_e(text):
    """Parse the Bytes row from Windows `netstat -e` (labels may be localised)."""
    for line in (text or "").splitlines():
        match = re.match(r"^\s*\S.*?\s+(\d+)\s+(\d+)\s*$", line)
        if match:
            return int(match.group(1)), int(match.group(2))
    return None


def _parse_mac_netstat(text):
    """Sum Ibytes/Obytes from `netstat -ib`, counting each interface once."""
    lines = (text or "").splitlines()
    header = None
    for i, line in enumerate(lines):
        cols = line.split()
        if "Name" in cols and "Ibytes" in cols and "Obytes" in cols:
            header = (i, cols.index("Ibytes"), cols.index("Obytes"), len(cols))
            break
    if header is None:
        return None
    start, in_idx, out_idx, expected = header
    rx = tx = 0
    seen = set()
    for line in lines[start + 1:]:
        fields = line.split()
        if not fields or fields[0] == "lo0" or fields[0] in seen:
            continue
        # Rows with no Address column (for example utun link rows) have one
        # fewer token; realign the byte columns to the right edge of the header.
        shift = min(0, len(fields) - expected)
        idx_in, idx_out = in_idx + shift, out_idx + shift
        if idx_in < 2 or len(fields) <= max(idx_in, idx_out):
            continue
        try:
            got_rx, got_tx = int(fields[idx_in]), int(fields[idx_out])
        except ValueError:
            continue
        seen.add(fields[0])
        rx += got_rx
        tx += got_tx
    return rx, tx


def _windows_cpu_times():
    try:
        from ctypes import wintypes

        class FILETIME(ctypes.Structure):
            _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

        idle, kernel, user = FILETIME(), FILETIME(), FILETIME()
        if not ctypes.windll.kernel32.GetSystemTimes(
                ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            return None

        def value(ft):
            return (ft.dwHighDateTime << 32) | ft.dwLowDateTime

        return value(kernel) + value(user), value(idle)
    except Exception:
        return None


def _macos_cpu_times():
    try:
        lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
        lib.mach_host_self.restype = ctypes.c_uint
        lib.host_processor_info.argtypes = [
            ctypes.c_uint, ctypes.c_int, ctypes.POINTER(ctypes.c_uint),
            ctypes.POINTER(ctypes.POINTER(ctypes.c_uint32)), ctypes.POINTER(ctypes.c_uint),
        ]
        lib.host_processor_info.restype = ctypes.c_int
        lib.vm_deallocate.argtypes = [ctypes.c_uint, ctypes.c_void_p, ctypes.c_size_t]
        lib.vm_deallocate.restype = ctypes.c_int
        lib.mach_port_deallocate.argtypes = [ctypes.c_uint, ctypes.c_uint]
        lib.mach_port_deallocate.restype = ctypes.c_int
        task = ctypes.c_uint.in_dll(lib, "mach_task_self_").value
        host = lib.mach_host_self()
        try:
            count = ctypes.c_uint(0)
            info = ctypes.POINTER(ctypes.c_uint32)()
            info_count = ctypes.c_uint(0)
            kr = lib.host_processor_info(
                host, 2, ctypes.byref(count), ctypes.byref(info), ctypes.byref(info_count))
            if kr != 0 or not info:
                return None
            try:
                values = [info[i] for i in range(info_count.value)]
            finally:
                lib.vm_deallocate(task, ctypes.cast(info, ctypes.c_void_p),
                                  info_count.value * ctypes.sizeof(ctypes.c_uint32))
        finally:
            lib.mach_port_deallocate(task, host)
        total = idle = 0
        for cpu in range(count.value):
            base = cpu * 4
            if base + 3 >= len(values):
                break
            total += values[base] + values[base + 1] + values[base + 2] + values[base + 3]
            idle += values[base + 2]
        return (total, idle) if total else None
    except Exception:
        return None


def _cpu_usage():
    global _prev_cpu, _prev_windows_cpu, _prev_macos_cpu
    if compat.is_windows():
        current = _windows_cpu_times()
        if current is None:
            return 0
        pct = _cpu_delta_pct(_prev_windows_cpu, current[0], current[1])
        _prev_windows_cpu = current
        return pct
    if compat.is_macos():
        current = _macos_cpu_times()
        if current is None:
            return 0
        pct = _cpu_delta_pct(_prev_macos_cpu, current[0], current[1])
        _prev_macos_cpu = current
        return pct
    try:
        fields = [int(x) for x in _read("/proc/stat").splitlines()[0].split()[1:]]
        total, idle = sum(fields), fields[3]
        pct = _cpu_delta_pct(_prev_cpu, total, idle)
        _prev_cpu = (total, idle)
        return pct
    except (ValueError, IndexError):
        return 0


def _parse_vm_stat(text):
    """Return used bytes from macOS `vm_stat` output, or None if unreadable."""
    if not text:
        return None
    page_size = 4096
    size_match = re.search(r"page size of (\d+) bytes", text)
    if size_match:
        page_size = int(size_match.group(1))
    wanted = ("Pages active", "Pages wired down", "Pages occupied by compressor")
    pages = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, rest = line.split(":", 1)
        key = key.strip()
        if key in wanted:
            try:
                pages[key] = int(rest.strip().split()[0].rstrip("."))
            except (ValueError, IndexError):
                continue
    if "Pages active" not in pages:
        return None
    return sum(pages.get(key, 0) for key in wanted) * page_size


def _windows_memory():
    try:
        from ctypes import wintypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", wintypes.DWORD),
                ("dwMemoryLoad", wintypes.DWORD),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = MEMORYSTATUSEX()
        status.dwLength = ctypes.sizeof(status)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
        total = int(status.ullTotalPhys)
        if total <= 0:
            return None
        used = max(0, total - int(status.ullAvailPhys))
        return {
            "pct": max(0, min(100, round((used / total) * 100))),
            "used": round(used / 1024**3, 1),
            "total": round(total / 1024**3, 1),
        }
    except Exception:
        return None


def _macos_memory():
    global _MAC_TOTAL_MEMORY
    if _MAC_TOTAL_MEMORY is None:
        raw = _command_text(["sysctl", "-n", "hw.memsize"], 1.0).strip()
        try:
            _MAC_TOTAL_MEMORY = int(raw)
        except ValueError:
            _MAC_TOTAL_MEMORY = 0
    total = _MAC_TOTAL_MEMORY
    if total <= 0:
        return None
    used = _parse_vm_stat(_command_text(["vm_stat"], 1.5))
    if used is None:
        return None
    used = max(0, min(total, used))
    return {
        "pct": max(0, min(100, round((used / total) * 100))),
        "used": round(used / 1024**3, 1),
        "total": round(total / 1024**3, 1),
    }


def _memory_info():
    if compat.is_windows():
        return _windows_memory()
    if compat.is_macos():
        return _macos_memory()
    result = {"pct": 0, "used": 0.0, "total": 0.0}
    try:
        m = {}
        for line in _read("/proc/meminfo").splitlines():
            key, _, rest = line.partition(":")
            if rest:
                m[key.strip()] = int(rest.strip().split()[0])
        total_kb = m.get("MemTotal", 1)
        avail_kb = m.get("MemAvailable", m.get("MemFree", 0))
        used_kb = total_kb - avail_kb
        result = {
            "pct": max(0, min(100, round((used_kb / total_kb) * 100))),
            "used": round(used_kb / 1024 / 1024, 1),
            "total": round(total_kb / 1024 / 1024, 1),
        }
    except (ValueError, ZeroDivisionError):
        pass
    return result


def _disk_space():
    if not compat.is_linux():
        try:
            anchor = Path.home().anchor or os.path.abspath(os.sep)
            usage = shutil.disk_usage(anchor)
            total_b = usage.total
            if total_b <= 0:
                return None
            used_b = max(0, min(total_b, usage.used))
            return {
                "pct": max(0, min(100, round((used_b / total_b) * 100))),
                "used": round(used_b / 1024**3, 1),
                "total": round(total_b / 1024**3, 1),
            }
        except OSError:
            return None
    result = {"pct": 0, "used": 0.0, "total": 0.0}
    try:
        st = os.statvfs("/")
        total_b = st.f_blocks * st.f_frsize
        free_b = st.f_bavail * st.f_frsize
        used_b = total_b - free_b
        result = {
            "pct": max(0, min(100, round((used_b / total_b) * 100))),
            "used": round(used_b / 1024**3, 1),
            "total": round(total_b / 1024**3, 1),
        }
    except (OSError, ZeroDivisionError):
        pass
    return result


def _windows_uptime():
    try:
        fn = ctypes.windll.kernel32.GetTickCount64
        fn.restype = ctypes.c_ulonglong
        return int(fn() // 1000)
    except Exception:
        return 0


def _macos_uptime():
    global _MAC_BOOT_TIME
    if _MAC_BOOT_TIME is None:
        match = re.search(r"sec\s*=\s*(\d+)", _command_text(["sysctl", "-n", "kern.boottime"], 1.0))
        _MAC_BOOT_TIME = int(match.group(1)) if match else 0
    if not _MAC_BOOT_TIME:
        return 0
    return max(0, int(time.time() - _MAC_BOOT_TIME))


def _uptime_seconds():
    if compat.is_windows():
        return _windows_uptime()
    if compat.is_macos():
        return _macos_uptime()
    try:
        return int(float(_read("/proc/uptime").split()[0]))
    except (ValueError, IndexError):
        return 0


def _net_payload(previous, rx, tx, now):
    down = up = 0.0
    if previous is not None:
        elapsed = max(now - previous[0], 0.1)
        down = _rate(previous[1], rx, elapsed)
        up = _rate(previous[2], tx, elapsed)
    return {
        "down": round(down / 1024 / 1024, 2),
        "up": round(up / 1024 / 1024, 2),
        "total_down": round(rx / 1024**3, 1),
        "total_up": round(tx / 1024**3, 1),
    }, (now, rx, tx)


def _net_stats():
    global _prev_net, _prev_windows_net, _prev_macos_net
    now = time.monotonic()
    if compat.is_windows():
        totals = _parse_netstat_e(_command_text(["netstat", "-e"], 2.0))
        if totals is None:
            return None
        payload, _prev_windows_net = _net_payload(_prev_windows_net, totals[0], totals[1], now)
        return payload
    if compat.is_macos():
        totals = _parse_mac_netstat(_command_text(["netstat", "-ib"], 2.0))
        if totals is None:
            return None
        payload, _prev_macos_net = _net_payload(_prev_macos_net, totals[0], totals[1], now)
        return payload
    rx, tx = _net_totals(_read("/proc/net/dev"))
    payload, _prev_net = _net_payload(_prev_net, rx, tx, now)
    return payload


def _disk_totals(text):
    """Sum read/written bytes from /proc/diskstats, skipping partitions and virtual disks."""
    read = write = 0
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 10:
            continue
        name = fields[2]
        if name.startswith(("loop", "ram", "zram", "dm-", "sr", "fd", "md", "nbd")):
            continue
        if (name.startswith("nvme") or name.startswith("mmcblk")) and "p" in name:
            continue
        if name.startswith(("sd", "vd", "hd")) and name[-1:].isdigit():
            continue
        try:
            read += int(fields[5]) * 512
            write += int(fields[9]) * 512
        except ValueError:
            continue
    return read, write


def _disk_io():
    global _prev_disk
    if not compat.is_linux():
        return None
    read, write = _disk_totals(_read("/proc/diskstats"))
    now = time.monotonic()
    r = w = 0.0
    if _prev_disk is not None:
        elapsed = max(now - _prev_disk[0], 0.1)
        r = _rate(_prev_disk[1], read, elapsed)
        w = _rate(_prev_disk[2], write, elapsed)
    _prev_disk = (now, read, write)
    return {"read": round(r / 1024 / 1024, 2), "write": round(w / 1024 / 1024, 2)}


def _pretty_sensor(chip, label):
    chip = (chip or "").lower()
    label = (label or "").strip()
    if label.lower() in ("temp1", "fan1"):
        label = ""
    if chip in _CPU_CHIPS or "cpu" in chip:
        return "CPU" if not label else (label if label.lower().startswith("cpu") else f"CPU {label}")
    if chip in _GPU_CHIPS or "gpu" in chip:
        return "GPU" if not label else (label if label.lower().startswith("gpu") else f"GPU {label}")
    if "nvme" in chip:
        return "NVMe" if not label else f"NVMe {label}"
    return label or chip or "Sensor"


def _read_hwmon(base=None):
    """Temperatures and fan speeds from the kernel's hwmon interface.

    No lm-sensors dependency: every value is a small file under /sys.  The
    result is capped and sorted so CPU sensors come before GPU/other chips.
    """
    temps, fans = [], []
    if base is None:
        base = Path("/sys/class/hwmon")
        if not compat.is_linux():
            return temps, fans
    try:
        chips = sorted(Path(base).glob("hwmon*"))
    except OSError:
        return temps, fans
    for chip in chips:
        name = _read(chip / "name").strip()
        for p in sorted(chip.glob("temp*_input")):
            try:
                c = round(int(_read(p).strip()) / 1000)
            except ValueError:
                continue
            if not 0 < c <= 150:
                continue
            label = _read(p.with_name(p.name.replace("_input", "_label"))).strip()
            temps.append({"label": _pretty_sensor(name, label), "c": c, "chip": name})
        fan_files = sorted(chip.glob("fan*_input"))
        for i, p in enumerate(fan_files, 1):
            try:
                rpm = int(_read(p).strip())
            except ValueError:
                continue
            if not 0 < rpm <= 20000:
                continue
            label = _read(p.with_name(p.name.replace("_input", "_label"))).strip()
            pretty = _pretty_sensor(name, label)
            if not label or label.lower() == name.lower():
                pretty = f"Fan {i}"
            fans.append({"label": pretty, "rpm": rpm, "chip": name})

    def rank(item):
        chip = (item.get("chip") or "").lower()
        label = item["label"].lower()
        if chip in _CPU_CHIPS or "cpu" in chip:
            return (0, 0 if any(w in label for w in ("package", "tctl", "tdie")) else 1)
        if chip in _GPU_CHIPS or "gpu" in chip:
            return (1, 0)
        return (2, 0)

    def unique(items, limit):
        out, seen = [], set()
        for item in sorted(items, key=rank):
            key = (item["label"], item.get("c", item.get("rpm")))
            if key in seen:
                continue
            seen.add(key)
            out.append(item)
            if len(out) >= limit:
                break
        return out

    return unique(temps, 6), unique(fans, 4)


async def _nvidia_gpu():
    try:
        rc, out, _ = await run([
            "nvidia-smi",
            "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
            "--format=csv,noheader,nounits",
        ], timeout=2.0)
    except ActionError:
        return None
    if rc != 0:
        return None
    line = next((ln for ln in out.splitlines() if ln.strip()), "")
    parts = [p.strip() for p in line.split(",")]
    if len(parts) < 5:
        return None

    def num(text, default=None):
        try:
            return float(text)
        except ValueError:
            return default

    pct = num(parts[1], 0)
    used = num(parts[2], 0)
    total = num(parts[3], 0)
    temp = num(parts[4])
    return {
        "name": parts[0],
        "pct": max(0, min(100, int(pct))),
        "vram_used": round(used / 1024, 1),
        "vram_total": round(total / 1024, 1),
        "temp": round(temp) if temp is not None else None,
    }


def _amd_gpu():
    """AMD GPU usage/VRAM from amdgpu's sysfs files."""
    if not compat.is_linux():
        return None
    try:
        cards = sorted(Path("/sys/class/drm").glob("card[0-9]*"))
    except OSError:
        return None
    for card in cards:
        device = card / "device"
        if _read(device / "vendor").strip() != "0x1002":
            continue
        busy = _read(device / "gpu_busy_percent").strip()
        used = _read(device / "mem_info_vram_used").strip()
        total = _read(device / "mem_info_vram_total").strip()
        temp = ""
        hwmons = sorted(device.glob("hwmon/hwmon*"))
        if hwmons:
            temp = _read(hwmons[0] / "temp1_input").strip()
        if not busy and not used:
            continue
        try:
            return {
                "name": "AMD GPU",
                "pct": max(0, min(100, int(busy))) if busy else 0,
                "vram_used": round(int(used) / 1024**3, 1) if used else 0,
                "vram_total": round(int(total) / 1024**3, 1) if total else 0,
                "temp": round(int(temp) / 1000) if temp else None,
            }
        except ValueError:
            continue
    return None


async def _gpu_info():
    global _gpu_cache
    now = time.monotonic()
    if now - _gpu_cache[0] < _GPU_CACHE_SECONDS:
        return _gpu_cache[1]
    gpu = await _nvidia_gpu()
    if gpu is None:
        gpu = _amd_gpu()
    _gpu_cache = (now, gpu)
    return gpu


async def get_system_stats():
    """Return real-time hardware telemetry (CPU, RAM, GPU, temps, disk, network, battery).

    Every field is best-effort: a missing sensor, driver or tool simply omits
    that value instead of failing the whole snapshot.  GPU queries are cached
    for a few seconds because nvidia-smi is comparatively expensive.
    """
    cpu_pct = _cpu_usage()
    ram = _memory_info() or {"pct": 0, "used": 0.0, "total": 0.0}
    disk = _disk_space() or {"pct": 0, "used": 0.0, "total": 0.0}
    uptime = _uptime_seconds()

    info = _cpu_info()
    temps, fans = _read_hwmon()
    gpu = await _gpu_info()

    def pick_temp(chips, preferred, extra):
        candidates = [t for t in temps
                      if (t.get("chip") or "").lower() in chips or extra in (t.get("chip") or "").lower()]
        for word in preferred:
            for t in candidates:
                if word in t["label"].lower():
                    return t["c"]
        return candidates[0]["c"] if candidates else None

    cpu_temp = pick_temp(_CPU_CHIPS, ("package", "tctl", "tdie", "cpu"), "cpu")
    gpu_temp = gpu.get("temp") if gpu else None
    if gpu_temp is None:
        gpu_temp = pick_temp(_GPU_CHIPS, ("edge", "junction", "gpu"), "gpu")

    return {
        "cpu": cpu_pct,
        "cpu_name": info["name"],
        "cores": info["cores"],
        "load": _load_average(),
        "ram": ram,
        "disk": disk,
        "disk_io": _disk_io(),
        "net": _net_stats(),
        "wifi": _wifi_info(),
        "temps": temps,
        "fans": fans,
        "fan_control": fanctl.status(),
        "cpu_temp": cpu_temp,
        "gpu_temp": gpu_temp,
        "gpu": gpu,
        "battery": _battery_info(),
        "uptime": uptime,
    }
