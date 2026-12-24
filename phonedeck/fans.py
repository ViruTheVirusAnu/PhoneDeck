"""HP fan status and the narrow Auto/Max helper.

The HP Victus ``hp-wmi`` driver exposes fan RPM and ``pwm1_enable`` but no
writable duty-cycle file on this model.  ``0`` means maximum and ``2`` means
automatic.  This module only reads those files and invokes an installed root
helper; it never writes sysfs itself.
"""
import asyncio
import os
import shutil
from pathlib import Path

from . import compat
from .errors import ActionError

HWMON_ROOT = Path(os.environ.get("PHONEDECK_FAN_HWMON", "/sys/class/hwmon"))
HELPER = Path(os.environ.get("PHONEDECK_FAN_HELPER", "/usr/local/libexec/phonedeck-fan"))
# The smoke test points PHONEDECK_FAN_HELPER at a fake executable.  In that
# mode it is called directly, so tests never need sudo or real hardware.
DIRECT = bool(os.environ.get("PHONEDECK_FAN_HELPER"))
SUDO = shutil.which("sudo") or next(
    (p for p in ("/usr/bin/sudo", "/bin/sudo") if Path(p).is_file()), None)

MODES = {0: "max", 1: "manual", 2: "auto"}
VALUES = {"auto": 2, "max": 0}


def _read(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def find_controller(base=None):
    """Return the HP hwmon directory, preferring one with a mode file."""
    try:
        chips = sorted(Path(base or HWMON_ROOT).glob("hwmon*"))
    except OSError:
        return None
    hp = [chip for chip in chips if _read(chip / "name") == "hp"]
    return next((chip for chip in hp if (chip / "pwm1_enable").exists()),
                hp[0] if hp else None)


def status(base=None, helper=None):
    """Read-only fan status for the phone.  Safe to call from the state poller."""
    base = Path(base or HWMON_ROOT)
    helper = Path(helper or HELPER)
    if not compat.is_linux():
        return {
            "supported": False,
            "control": False,
            "manual": False,
            "mode": None,
            "fans": [],
            "helper": False,
            "ready": False,
            "reason": "Fan control is only available on Linux laptops with an HP hwmon controller",
        }
    chip = find_controller(base)
    helper_ok = helper.is_file() and os.access(helper, os.X_OK)
    if chip is None:
        return {
            "supported": False,
            "control": False,
            "manual": False,
            "mode": None,
            "fans": [],
            "helper": helper_ok,
            "ready": False,
            "reason": "No HP fan controller found",
        }

    fans = []
    for i, path in enumerate(sorted(chip.glob("fan*_input")), 1):
        try:
            rpm = int(_read(path))
        except ValueError:
            continue
        if 0 < rpm <= 20000:
            fans.append({"label": f"Fan {i}", "rpm": rpm})

    raw = _read(chip / "pwm1_enable")
    try:
        mode = MODES.get(int(raw))
    except ValueError:
        mode = None

    control = (chip / "pwm1_enable").exists()
    manual = (chip / "pwm1").exists()
    ready = helper_ok and control and (DIRECT or bool(SUDO))
    if not control:
        reason = "This HP fan controller has no writable mode file"
    elif not helper_ok:
        reason = "Fan helper is not installed. Re-run install.sh on the laptop."
    elif not (DIRECT or SUDO):
        reason = "Fan control needs sudo, which is not installed"
    elif manual:
        reason = "This driver also exposes manual PWM; Auto and Max are the safe choices"
    else:
        reason = "This HP driver exposes Auto/Max only; no duty slider or fan direction"
    return {
        "supported": True,
        "control": control,
        "manual": manual,
        "mode": mode,
        "fans": fans,
        "helper": helper_ok,
        "ready": ready,
        "reason": reason,
    }


async def _run_helper(argv, timeout=4.0):
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    except (FileNotFoundError, PermissionError, OSError):
        raise ActionError("The fan helper could not be started")
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise ActionError("The fan helper did not respond")
    return proc.returncode, out.decode(errors="replace"), err.decode(errors="replace")


async def set_mode(mode):
    """Set only the two fixed, safe HP modes and confirm the kernel accepted it."""
    mode = str(mode or "").strip().lower()
    if mode not in VALUES:
        raise ActionError("Fan mode must be 'auto' or 'max'")
    if not compat.is_linux():
        raise ActionError("Fan control is only available on Linux laptops with an HP hwmon controller")
    chip = find_controller()
    if chip is None or not (chip / "pwm1_enable").exists():
        raise ActionError("This laptop does not expose an HP fan mode")
    if not HELPER.is_file() or not os.access(HELPER, os.X_OK):
        raise ActionError("Fan helper is not installed. Re-run install.sh on the laptop.")
    if DIRECT:
        argv = [str(HELPER), mode]
    else:
        if not SUDO:
            raise ActionError("Fan control needs sudo, which is not installed")
        argv = [SUDO, "-n", str(HELPER), mode]

    rc, out, err = await _run_helper(argv)
    if rc != 0:
        message = (err or out).strip()
        lower = message.lower()
        if "no new privileges" in lower:
            message = ("Fan control is blocked by the service's NoNewPrivileges setting. "
                       "Re-run install.sh on the laptop to update the service unit, then restart PhoneDeck.")
        elif "password is required" in lower:
            message = "The fan sudoers rule is missing or does not match. Re-run install.sh on the laptop."
        raise ActionError((message or "The fan helper could not change the fan mode")[:240])
    current = status()
    if current.get("mode") != mode:
        raise ActionError("The fan mode did not change. Check the fan helper and its sudoers rule.")
    return current
