"""Talking to the desktop: telemetry, subprocess helper, volume (wpctl) and app launching.

Volume uses `wpctl` (WirePlumber). It only changes the level/mute of the default output.
It never creates, moves or removes PipeWire links, so Soundux/virtual-mic routing is untouched.
"""
import asyncio
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import fans as fanctl
from .errors import ActionError  # noqa: F401  (re-exported: other modules import it from here)


async def run(argv, timeout=3.0):
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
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


async def get_volume():
    rc, out, _ = await run(["wpctl", "get-volume", SINK])
    return parse_volume(out) if rc == 0 else None


async def set_volume(level):
    try:
        pct = max(0, min(100, int(level)))
    except (TypeError, ValueError):
        raise ActionError("Volume must be a number from 0 to 100")
    await _wpctl(["set-volume", SINK, f"{pct / 100:.2f}"])


async def _wpctl(args):
    """Run wpctl and report a failure instead of ignoring it."""
    rc, _, err = await run(["wpctl", *args])
    if rc != 0:
        raise ActionError((err.strip() or "wpctl could not change the volume")[:120])


async def volume_action(value):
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

    `systemd-run --user` puts it in its own transient unit, so restarting PhoneDeck does not
    close your apps, and it inherits the Wayland environment Plasma gave the user session.
    """
    exe = shutil.which(argv[0])
    if not exe:
        raise ActionError(f"'{argv[0]}' was not found. Install it or fix the entry in config.json")
    if shutil.which("systemd-run"):
        rc, _, err = await run(
            ["systemd-run", "--user", "--collect", "--quiet", "--", exe, *argv[1:]], timeout=5)
        if rc != 0:
            raise ActionError((err.strip() or "Could not start the program")[:120])
    else:
        subprocess.Popen([exe, *argv[1:]], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


_prev_cpu = None
_prev_net = None
_prev_disk = None
_CPU_INFO = None
_gpu_cache = (-1e9, None)
_GPU_CACHE_SECONDS = 5.0

_CPU_CHIPS = ("coretemp", "k10temp", "zenpower", "cpu_thermal", "cpu")
_GPU_CHIPS = ("amdgpu", "nouveau", "nvidia", "radeon")


def _read(path):
    """Read a small /proc or /sys file without raising."""
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _cpu_info():
    """Static CPU name and thread count, cached for the life of the service."""
    global _CPU_INFO
    if _CPU_INFO is None:
        name, cores = "", 0
        for line in _read("/proc/cpuinfo").splitlines():
            if line.startswith("processor"):
                cores += 1
            elif line.startswith("model name") and not name:
                name = line.split(":", 1)[1].strip()
        _CPU_INFO = {"name": name or "CPU", "cores": cores}
    return _CPU_INFO


def _load_average():
    try:
        parts = _read("/proc/loadavg").split()
        return [round(float(parts[0]), 2), round(float(parts[1]), 2), round(float(parts[2]), 2)]
    except (ValueError, IndexError):
        return None


def _battery_info(base=Path("/sys/class/power_supply")):
    """Battery percentage, charging state and (when the kernel exposes it) time left."""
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


def _rate(previous, current, elapsed):
    """Bytes per second between two counters, tolerant of a counter reset."""
    if previous is None or elapsed <= 0 or current < previous:
        return 0.0
    return (current - previous) / elapsed


def _net_stats():
    global _prev_net
    rx, tx = _net_totals(_read("/proc/net/dev"))
    now = time.monotonic()
    down = up = 0.0
    if _prev_net is not None:
        elapsed = max(now - _prev_net[0], 0.1)
        down = _rate(_prev_net[1], rx, elapsed)
        up = _rate(_prev_net[2], tx, elapsed)
    _prev_net = (now, rx, tx)
    return {
        "down": round(down / 1024 / 1024, 2),
        "up": round(up / 1024 / 1024, 2),
        "total_down": round(rx / 1024**3, 1),
        "total_up": round(tx / 1024**3, 1),
    }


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


def _read_hwmon(base=Path("/sys/class/hwmon")):
    """Temperatures and fan speeds from the kernel's hwmon interface.

    No lm-sensors dependency: every value is a small file under /sys.  The
    result is capped and sorted so CPU sensors come before GPU/other chips.
    """
    temps, fans = [], []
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
    global _prev_cpu
    cpu_pct = 0
    try:
        fields = [int(x) for x in _read("/proc/stat").splitlines()[0].split()[1:]]
        total, idle = sum(fields), fields[3]
        if _prev_cpu is not None:
            d_total = total - _prev_cpu[0]
            d_idle = idle - _prev_cpu[1]
            if d_total > 0:
                cpu_pct = max(0, min(100, round(((d_total - d_idle) / d_total) * 100)))
        _prev_cpu = (total, idle)
    except (ValueError, IndexError):
        pass

    ram = {"pct": 0, "used": 0.0, "total": 0.0}
    try:
        m = {}
        for line in _read("/proc/meminfo").splitlines():
            key, _, rest = line.partition(":")
            if rest:
                m[key.strip()] = int(rest.strip().split()[0])
        total_kb = m.get("MemTotal", 1)
        avail_kb = m.get("MemAvailable", m.get("MemFree", 0))
        used_kb = total_kb - avail_kb
        ram = {
            "pct": max(0, min(100, round((used_kb / total_kb) * 100))),
            "used": round(used_kb / 1024 / 1024, 1),
            "total": round(total_kb / 1024 / 1024, 1),
        }
    except (ValueError, ZeroDivisionError):
        pass

    disk = {"pct": 0, "used": 0.0, "total": 0.0}
    try:
        st = os.statvfs("/")
        total_b = st.f_blocks * st.f_frsize
        free_b = st.f_bavail * st.f_frsize
        used_b = total_b - free_b
        disk = {
            "pct": max(0, min(100, round((used_b / total_b) * 100))),
            "used": round(used_b / 1024**3, 1),
            "total": round(total_b / 1024**3, 1),
        }
    except (OSError, ZeroDivisionError):
        pass

    uptime = 0
    try:
        uptime = int(float(_read("/proc/uptime").split()[0]))
    except (ValueError, IndexError):
        pass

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
        "temps": temps,
        "fans": fans,
        "fan_control": fanctl.status(),
        "cpu_temp": cpu_temp,
        "gpu_temp": gpu_temp,
        "gpu": gpu,
        "battery": _battery_info(),
        "uptime": uptime,
    }
