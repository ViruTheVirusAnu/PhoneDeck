"""Cross-platform compatibility tests using mocked Windows/macOS platform checks.

These tests run on Linux but verify the Windows and macOS code paths, platform
defaults, parsers and explicit unavailable states without touching real hardware.
"""
import asyncio
import contextlib
import ctypes
import json
import os
import plistlib
import stat
import subprocess
import sys
import tempfile
import types
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck import (  # noqa: E402
    activewindow, clipboard, compat, config as cfgmod, discovery, doctor, fans,
    levels, media, mixer, outputs, soundboard, system, winaudio,
)
from phonedeck.errors import ActionError  # noqa: E402


@contextlib.contextmanager
def fake_platform(name):
    values = {
        "windows": (True, False, False),
        "macos": (False, True, False),
        "linux": (False, False, True),
    }[name]
    with mock.patch.object(compat, "is_windows", return_value=values[0]), \
            mock.patch.object(compat, "is_macos", return_value=values[1]), \
            mock.patch.object(compat, "is_linux", return_value=values[2]):
        yield


class CompatHelperTests(unittest.TestCase):
    def test_config_and_data_dirs_per_platform(self):
        with fake_platform("windows"), mock.patch.dict(os.environ, {"APPDATA": "/tmp/appdata"}, clear=False):
            self.assertEqual(compat.config_dir(), Path("/tmp/appdata/PhoneDeck"))
            self.assertEqual(compat.data_dir(), Path("/tmp/appdata/PhoneDeck"))
        with fake_platform("macos"):
            expected = Path.home() / "Library" / "Application Support" / "PhoneDeck"
            self.assertEqual(compat.config_dir(), expected)
            self.assertEqual(compat.data_dir(), expected)
        env = {"XDG_CONFIG_HOME": "/tmp/xdg-config", "XDG_DATA_HOME": "/tmp/xdg-data"}
        with fake_platform("linux"), mock.patch.dict(os.environ, env, clear=False):
            self.assertEqual(compat.config_dir(), Path("/tmp/xdg-config/phonedeck"))
            self.assertEqual(compat.data_dir(), Path("/tmp/xdg-data/phonedeck"))
            self.assertEqual(compat.default_config_dir(), compat.config_dir())

    def test_permissions_are_posix_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "secret"
            path.write_text("x")
            with fake_platform("windows"), mock.patch.object(os, "chmod") as chmod:
                compat.restrict_path(path)
                compat.restrict_file(0)
                chmod.assert_not_called()
            with fake_platform("linux"):
                compat.restrict_path(path)
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_restart_hints_and_service_error(self):
        with fake_platform("linux"):
            self.assertEqual(compat.restart_hint(), "systemctl --user status phonedeck")
            self.assertIn("systemctl --user status phonedeck", compat.service_error())
        with fake_platform("windows"):
            self.assertIn("py -m phonedeck", compat.restart_hint())
            self.assertNotIn("systemctl", compat.service_error())
        with fake_platform("macos"):
            self.assertIn("python3 -m phonedeck", compat.restart_hint())
            self.assertNotIn("systemctl", compat.service_error())

    def test_detached_and_no_window_kwargs(self):
        with mock.patch.object(subprocess, "DETACHED_PROCESS", 0x8, create=True), \
                mock.patch.object(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200, create=True), \
                mock.patch.object(subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True):
            with fake_platform("windows"):
                self.assertEqual(compat.detached_process_kwargs(),
                                 {"creationflags": 0x208, "close_fds": True})
                self.assertEqual(compat.no_window_kwargs(), {"creationflags": 0x08000000})
            with fake_platform("linux"):
                self.assertEqual(compat.detached_process_kwargs(), {"start_new_session": True})
                self.assertEqual(compat.no_window_kwargs(), {})

    def test_split_command_line_preserves_windows_paths(self):
        text = r'"C:\Program Files\My App\app.exe" --flag "a b"'
        with fake_platform("windows"):
            self.assertEqual(compat.split_command_line(text),
                             [r"C:\Program Files\My App\app.exe", "--flag", "a b"])
            self.assertEqual(compat.split_command_line(r'a\"b'), ['a"b'])
            with self.assertRaises(ValueError):
                compat.split_command_line('"unclosed')
            self.assertEqual(cfgmod._parse_argv(text),
                             [r"C:\Program Files\My App\app.exe", "--flag", "a b"])
        with fake_platform("linux"):
            self.assertEqual(compat.split_command_line("a 'b c'"), ["a", "b c"])


class ConfigPlatformTests(unittest.TestCase):
    def test_platform_defaults(self):
        with fake_platform("windows"):
            apps = {a["id"]: a for a in cfgmod._default_apps()}
            self.assertEqual(apps["terminal"]["argv"], ["powershell.exe"])
            self.assertEqual(apps["files"]["argv"], ["explorer.exe"])
            self.assertEqual(apps["firefox"]["argv"], ["firefox"])
            self.assertEqual(apps["vscode"]["argv"], ["code"])
            self.assertEqual(apps["steam"]["argv"], ["steam://open/main"])
            self.assertEqual(apps["discord"]["argv"], ["discord://"])
            self.assertEqual(apps["spotify"]["argv"], ["spotify:"])
            commands = {c["id"]: c for c in cfgmod._default_commands()}
            self.assertEqual(commands["lock"]["argv"], ["rundll32.exe", "user32.dll,LockWorkStation"])
            self.assertIn("powershell.exe", commands["hello"]["argv"][0])
        with fake_platform("macos"):
            apps = {a["id"]: a for a in cfgmod._default_apps()}
            self.assertEqual(apps["terminal"]["argv"], ["open", "-a", "Terminal"])
            self.assertEqual(apps["files"]["argv"][0], "open")
            self.assertEqual(apps["firefox"]["argv"], ["open", "-a", "Firefox"])
            self.assertEqual(apps["vscode"]["argv"], ["open", "-a", "Visual Studio Code"])
            for app_id, name in (("steam", "Steam"), ("discord", "Discord"), ("spotify", "Spotify")):
                self.assertEqual(apps[app_id]["argv"], ["open", "-a", name])
            commands = {c["id"]: c for c in cfgmod._default_commands()}
            self.assertEqual(commands["lock"]["argv"][0], "osascript")
        with fake_platform("linux"):
            apps = {a["id"]: a for a in cfgmod._default_apps()}
            self.assertEqual(apps["terminal"]["argv"], ["konsole"])
            self.assertEqual(apps["firefox"]["argv"], ["firefox"])
            self.assertEqual(apps["steam"]["argv"], ["steam"])
            commands = {c["id"]: c for c in cfgmod._default_commands()}
            self.assertEqual(commands["lock"]["argv"], ["loginctl", "lock-session"])

    def test_atomic_write_and_backup_work_on_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            data = {"version": 1, "apps": [], "commands": [], "pages": [{"id": "main", "name": "Main"}],
                    "buttons": []}
            with fake_platform("windows"), mock.patch.object(os, "chmod") as chmod, \
                    mock.patch("phonedeck.config.os.fsync") as fsync:
                cfgmod.atomic_write_json(path, data)
                cfgmod._backup(path)
                chmod.assert_not_called()
                self.assertEqual(fsync.call_count, 1)   # file only; no directory fsync on Windows
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), data)
            self.assertTrue(list(Path(tmp).glob("config.json.bak-*")))


class TelemetryParserTests(unittest.TestCase):
    def test_windows_power_status(self):
        self.assertEqual(system._parse_windows_power(1, 0, 80, 0),
                         {"pct": 80, "charging": False, "status": "Plugged in"})
        self.assertEqual(system._parse_windows_power(0, 0, 75, 5400),
                         {"pct": 75, "charging": False, "status": "Discharging", "time_left": 90})
        self.assertEqual(system._parse_windows_power(0, 8, 50, 0xFFFFFFFF),
                         {"pct": 50, "charging": True, "status": "Charging"})
        self.assertIsNone(system._parse_windows_power(255, 128, 255, 0xFFFFFFFF))

    def test_pmset_battery_parser(self):
        discharging = ("-InternalBattery-0 (id=1)\t75%; discharging; 4:05 remaining present: true\n")
        self.assertEqual(system._parse_pmset_battery(discharging),
                         {"pct": 75, "charging": False, "status": "Discharging", "time_left": 245})
        charging = "-InternalBattery-0 (id=1)\t55%; charging; 1:20 remaining present: true\n"
        info = system._parse_pmset_battery(charging)
        self.assertTrue(info["charging"])
        self.assertEqual(info["status"], "Charging")
        self.assertNotIn("time_left", info)
        charged = "-InternalBattery-0 (id=1)\t100%; charged; 0:00 remaining present: true\n"
        self.assertEqual(system._parse_pmset_battery(charged)["status"], "Plugged in")
        self.assertIsNone(system._parse_pmset_battery(""))
        self.assertIsNone(system._parse_pmset_battery("not a battery line"))

    def test_windows_netstat_parser(self):
        text = ("Interface Statistics\n\n"
                "                           Received            Sent\n\n"
                "Bytes                    1000000          2500000\n"
                "Unicast packets             10                20\n")
        self.assertEqual(system._parse_netstat_e(text), (1000000, 2500000))
        self.assertIsNone(system._parse_netstat_e(""))

    def test_macos_netstat_parser(self):
        text = (
            "Name  Mtu   Network       Address            Ipkts Ierrs     Ibytes    Opkts Oerrs     Obytes  Coll\n"
            "lo0   16384 <Link#1>                         100     0       9999      100     0       8888     0\n"
            "en0   1500  <Link#4>      aa:bb:cc:dd:ee:ff  200     0      10000      300     0      20000     0\n"
            "en0   1500  192.168.1.5   aa:bb:cc:dd:ee:ff  200     0      10000      300     0      20000     0\n"
            "utun0 1380  <Link#8>                          10     0        500       10     0        600     0\n"
        )
        self.assertEqual(system._parse_mac_netstat(text), (10500, 20600))
        self.assertIsNone(system._parse_mac_netstat("no header"))

    def test_macos_vm_stat_parser(self):
        text = (
            "Mach Virtual Memory Statistics: (page size of 16384 bytes)\n"
            "Pages free:                                100.\n"
            "Pages active:                             1000.\n"
            "Pages inactive:                            500.\n"
            "Pages wired down:                          200.\n"
            "Pages occupied by compressor:              100.\n"
        )
        self.assertEqual(system._parse_vm_stat(text), (1000 + 200 + 100) * 16384)
        self.assertIsNone(system._parse_vm_stat(""))
        self.assertIsNone(system._parse_vm_stat("page size of 4096 bytes\nPages free: 1.\n"))

    def test_windows_audio_clamps_and_reports(self):
        self.assertEqual(system._parse_macos_volume("output volume:42, input volume:50, output muted:true"),
                         {"level": 42, "muted": True})
        self.assertEqual(system._parse_macos_volume("output volume:150, output muted:false"),
                         {"level": 100, "muted": False})
        self.assertIsNone(system._parse_macos_volume("nonsense"))

    def test_non_linux_telemetry_fallbacks_are_explicit(self):
        with fake_platform("windows"):
            self.assertIsNone(system._load_average())
            self.assertIsNone(system._wifi_info())
            self.assertIsNone(system._disk_io())
            self.assertIsNone(system._amd_gpu())
            self.assertEqual(system._read_hwmon(), ([], []))
        with fake_platform("macos"):
            self.assertIsNone(system._wifi_info())
            self.assertIsNone(system._disk_io())
            self.assertEqual(system._read_hwmon(), ([], []))

    def test_default_battery_uses_platform_backends_on_non_linux(self):
        with fake_platform("windows"), \
                mock.patch.object(system, "_windows_battery", return_value={"pct": 70}) as win, \
                mock.patch.object(system, "_macos_battery", side_effect=AssertionError("mac")):
            self.assertEqual(system._battery_info(), {"pct": 70})
            win.assert_called_once_with()
        with fake_platform("macos"), \
                mock.patch.object(system, "_macos_battery", return_value={"pct": 60}) as mac, \
                mock.patch.object(system, "_windows_battery", side_effect=AssertionError("win")):
            self.assertEqual(system._battery_info(), {"pct": 60})
            mac.assert_called_once_with()

    def test_stats_snapshot_on_mocked_windows(self):
        usage = mock.Mock(total=500 * 1024**3, used=200 * 1024**3, free=300 * 1024**3)
        with fake_platform("windows"), \
                mock.patch.object(system, "_cpu_usage", return_value=12), \
                mock.patch.object(system, "_memory_info", return_value={"pct": 40, "used": 6.4, "total": 16.0}), \
                mock.patch.object(system, "_disk_space", return_value={"pct": 40, "used": 200.0, "total": 500.0}), \
                mock.patch.object(system, "_uptime_seconds", return_value=3600), \
                mock.patch.object(system, "_cpu_info", return_value={"name": "Test CPU", "cores": 8}), \
                mock.patch.object(system, "_read_hwmon", return_value=([], [])), \
                mock.patch.object(system, "_gpu_info", new=mock.AsyncMock(return_value=None)), \
                mock.patch.object(system, "_windows_battery", return_value={"pct": 80, "charging": True,
                                                                            "status": "Charging"}), \
                mock.patch.object(system.shutil, "disk_usage", return_value=usage):
            stats = asyncio.run(system.get_system_stats())
        self.assertEqual(stats["cpu"], 12)
        self.assertEqual(stats["ram"]["total"], 16.0)
        self.assertEqual(stats["disk"]["total"], 500.0)
        self.assertEqual(stats["uptime"], 3600)
        self.assertIsNone(stats["wifi"])
        self.assertIsNone(stats["disk_io"])
        self.assertIsNone(stats["load"])
        self.assertEqual(stats["battery"]["status"], "Charging")
        self.assertFalse(stats["fan_control"]["supported"])


class MacCpuPortTests(unittest.TestCase):
    def test_macos_cpu_times_deallocates_host_port(self):
        calls = []

        class FakeUInt(ctypes.c_uint):
            @classmethod
            def in_dll(cls, lib, name):
                return ctypes.c_uint(77)

        class FakeFunc:
            def __init__(self, fn):
                self.fn = fn
                self.restype = None
                self.argtypes = None

            def __call__(self, *args):
                return self.fn(*args)

        class FakeLib:
            def __init__(self):
                self.mach_host_self = FakeFunc(lambda: 42)
                self.host_processor_info = FakeFunc(self._processor_info)
                self.vm_deallocate = FakeFunc(
                    lambda task, address, size: calls.append(("vm", task, size)) or 0)
                self.mach_port_deallocate = FakeFunc(
                    lambda task, port: calls.append(("port", task, port)) or 0)
                self._values = (ctypes.c_uint32 * 4)(100, 20, 70, 0)

            def _processor_info(self, host, flavor, count_ref, info_ref, info_count_ref):
                calls.append(("host", host, flavor))
                count_ref._obj.value = 1
                info_count_ref._obj.value = 4
                ptr = ctypes.cast(self._values, ctypes.POINTER(ctypes.c_uint32))
                ctypes.cast(info_ref, ctypes.POINTER(ctypes.POINTER(ctypes.c_uint32)))[0] = ptr
                return 0

        lib = FakeLib()
        fake_ctypes = types.SimpleNamespace(
            CDLL=lambda path: lib, c_uint=FakeUInt, c_int=ctypes.c_int,
            c_uint32=ctypes.c_uint32, c_void_p=ctypes.c_void_p, c_size_t=ctypes.c_size_t,
            POINTER=ctypes.POINTER, byref=ctypes.byref, cast=ctypes.cast, sizeof=ctypes.sizeof)
        with mock.patch.object(system, "ctypes", fake_ctypes):
            self.assertEqual(system._macos_cpu_times(), (190, 70))
        self.assertIn(("port", 77, 42), calls)
        self.assertIn(("vm", 77, 16), calls)


class WinAudioTests(unittest.TestCase):
    def test_guid_layout_and_validation(self):
        guid = winaudio._guid("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
        self.assertEqual(guid.Data1, 0xBCDE0395)
        self.assertEqual(guid.Data2, 0xE52F)
        self.assertEqual(guid.Data3, 0x467C)
        self.assertEqual(bytes(guid.Data4), bytes.fromhex("8E3DC4579291692E"))
        with self.assertRaises(ValueError):
            winaudio._guid("not-a-guid")

    def test_check_and_non_windows_fallback(self):
        with self.assertRaises(OSError):
            winaudio._check(-1, "failed")
        winaudio._check(0, "ok")
        if os.name != "nt":
            with self.assertRaises(ActionError):
                winaudio.get_volume()

    def test_volume_functions_use_endpoint_contract(self):
        class FakeEndpoint:
            def __init__(self):
                self.level = 0.4
                self.is_muted = True
                self.calls = []

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def scalar(self):
                return self.level

            def set_scalar(self, value):
                self.calls.append(("scalar", value))
                self.level = value

            def muted(self):
                return self.is_muted

            def set_muted(self, value):
                self.calls.append(("mute", value))
                self.is_muted = value

        endpoint = FakeEndpoint()
        with mock.patch.object(winaudio, "_EndpointVolume", return_value=endpoint):
            self.assertEqual(winaudio.get_volume(), {"level": 40, "muted": True})
            winaudio.set_volume(150)
            self.assertEqual(endpoint.level, 1.0)
            endpoint.level = 0.4
            winaudio.adjust_volume(10)
            self.assertAlmostEqual(endpoint.level, 0.5)
            winaudio.toggle_mute()
            self.assertFalse(endpoint.is_muted)

        class Broken:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def scalar(self):
                raise RuntimeError("no device")

        with mock.patch.object(winaudio, "_EndpointVolume", return_value=Broken()):
            with self.assertRaises(ActionError):
                winaudio.get_volume()


class MediaPlatformTests(unittest.IsolatedAsyncioTestCase):
    def test_parse_macos_now_playing_and_stopped(self):
        np = media._parse_macos_now_playing("playing\tDaft Punk\tAround\thttps://art/x.jpg", "Spotify")
        self.assertEqual(np, {"status": "Playing", "artist": "Daft Punk", "title": "Around",
                              "art": "https://art/x.jpg", "player": "Spotify"})
        self.assertEqual(media._parse_macos_now_playing("stopped\t\t\t", "Music"), media.STOPPED)

    async def test_windows_media_platform(self):
        with fake_platform("windows"):
            np = await media.now_playing({})
            self.assertEqual(np, media.WINDOWS_IDLE)
            self.assertTrue(np["controllable"])
            self.assertEqual(np["player"], "")
            with mock.patch.object(media, "_windows_media_control") as control:
                await media.control({}, "play-pause")
                control.assert_called_once_with("play-pause")
        with self.assertRaises(ActionError):
            media._windows_media_control("bogus")

    def test_windows_media_key_events(self):
        calls = []

        class FakeUser32:
            keybd_event = staticmethod(lambda vk, scan, flags, extra: calls.append((vk, flags)))

        with mock.patch.object(ctypes, "WinDLL", mock.Mock(return_value=FakeUser32), create=True):
            media._windows_media_control("play-pause")
        self.assertEqual(calls, [(0xB3, 0), (0xB3, 2)])

    async def test_macos_player_detection_and_control(self):
        with fake_platform("macos"):
            async def no_pgrep(argv, timeout=3.0):
                return 1, "", ""

            with mock.patch.object(media.shutil, "which", return_value=None):
                self.assertEqual(await media.now_playing({}), media.STOPPED)
                with self.assertRaises(ActionError):
                    await media.control({}, "pause")

            calls = []

            async def fake_run(argv, timeout=3.0):
                calls.append(argv)
                if argv[0] == "pgrep":
                    return 0, "", ""
                return 0, "playing\tArtist\tTitle\thttps://art\tSpotify\n", ""

            with mock.patch.object(media.shutil, "which", return_value="/usr/bin/pgrep"), \
                    mock.patch.object(media, "run", fake_run):
                np = await media.now_playing({})
                await media.control({}, "play-pause")
            self.assertEqual(np["title"], "Title")
            self.assertIn("tell application \"Spotify\" to playpause", calls[-1][2])
            with mock.patch.object(media.shutil, "which", return_value="/usr/bin/pgrep"), \
                    mock.patch.object(media, "run", no_pgrep):
                with self.assertRaises(ActionError):
                    await media.control({}, "pause")


class SystemControlPlatformTests(unittest.IsolatedAsyncioTestCase):
    async def test_windows_volume_actions(self):
        with fake_platform("windows"), \
                mock.patch.object(system, "_windows_audio",
                                  new=mock.AsyncMock(return_value={"level": 40, "muted": False})) as audio:
            self.assertEqual(await system.get_volume(), {"level": 40, "muted": False})
            await system.set_volume(150)
            await system.volume_action("up")
            await system.volume_action("down")
            await system.volume_action("mute")
        self.assertEqual(audio.call_args_list, [
            mock.call("get_volume"),
            mock.call("set_volume", 100),
            mock.call("adjust_volume", 5),
            mock.call("adjust_volume", -5),
            mock.call("toggle_mute"),
        ])

    async def test_windows_volume_failure_is_none(self):
        with fake_platform("windows"), \
                mock.patch.object(system, "_windows_audio", new=mock.AsyncMock(side_effect=ActionError("nope"))):
            self.assertIsNone(await system.get_volume())

    async def test_macos_volume_actions(self):
        calls = []

        async def fake_run(argv, timeout=3.0):
            calls.append(argv)
            if argv[-1] == "get volume settings":
                return 0, "output volume:40, output muted:false", ""
            return 0, "", ""

        with fake_platform("macos"), mock.patch.object(system, "run", fake_run):
            self.assertEqual(await system.get_volume(), {"level": 40, "muted": False})
            await system.set_volume(55)
            await system.volume_action("up")
            await system.volume_action("down")
            await system.volume_action("mute")
        self.assertIn(["osascript", "-e", "set volume output volume 55"], calls)
        self.assertIn(["osascript", "-e", "set volume output muted true"], calls)

    async def test_windows_launch_is_detached_without_systemd(self):
        with fake_platform("windows"), \
                mock.patch.object(system.shutil, "which", side_effect=lambda name: r"C:\Apps\app.exe"), \
                mock.patch.object(system.compat, "detached_process_kwargs",
                                  return_value={"creationflags": 0x10, "close_fds": True}), \
                mock.patch.object(system, "run", new=mock.AsyncMock()) as run, \
                mock.patch.object(system.subprocess, "Popen") as popen:
            await system.launch(["app.exe", "--flag"])
        run.assert_not_called()
        popen.assert_called_once_with(
            [r"C:\Apps\app.exe", "--flag"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=0x10, close_fds=True)

    async def test_windows_launch_shell_open_fallback_and_error(self):
        with fake_platform("windows"), \
                mock.patch.object(system.shutil, "which", return_value=None), \
                mock.patch.object(system.os, "startfile", create=True) as startfile:
            await system.launch(["steam://open/main"])
        startfile.assert_called_once_with("steam://open/main")
        with fake_platform("windows"), \
                mock.patch.object(system.shutil, "which", return_value=None), \
                mock.patch.object(system.os, "startfile", side_effect=OSError("missing"), create=True):
            with self.assertRaises(ActionError):
                await system.launch(["firefox"])


class ActiveWindowPlatformTests(unittest.IsolatedAsyncioTestCase):
    def test_windows_metadata_and_lsappinfo_parser(self):
        result = activewindow._windows_window_result(
            "Chrome_WidgetWin_1", "Docs", r"C:\Program Files\Google\Chrome\chrome.exe")
        self.assertEqual(result, {"app": "chrome", "class": "Chrome_WidgetWin_1", "title": "Docs"})
        self.assertEqual(activewindow._parse_lsappinfo_name('"LSDisplayName"="Safari"'), "Safari")
        self.assertEqual(activewindow._parse_lsappinfo_name('"name" = "Finder"'), "Finder")
        self.assertEqual(activewindow._parse_lsappinfo_name(""), "")

    async def test_macos_uses_lsappinfo_without_shell(self):
        calls = []

        async def fake_command(args):
            calls.append(args)
            return "ASN:0x0-0x1:" if args[-1] == "front" else '"name"="Safari"'

        with fake_platform("macos"), \
                mock.patch.object(activewindow.shutil, "which", return_value="/usr/bin/lsappinfo"), \
                mock.patch.object(activewindow, "_command", fake_command):
            result = await activewindow.get_active_window()
        self.assertEqual(result, {"app": "Safari", "class": "", "title": ""})
        self.assertEqual(calls, [["lsappinfo", "front"], ["lsappinfo", "info", "-only", "name", "ASN:0x0-0x1:"]])
        with fake_platform("macos"), mock.patch.object(activewindow.shutil, "which", return_value=None):
            self.assertIsNone(await activewindow.get_active_window())

    async def test_windows_uses_foreground_api(self):
        with fake_platform("windows"), \
                mock.patch.object(activewindow, "_windows_active_window",
                                  return_value={"app": "notepad", "class": "Notepad", "title": "x"}):
            self.assertEqual((await activewindow.get_active_window())["app"], "notepad")


class DiscoveryPlatformTests(unittest.TestCase):
    def test_windows_start_apps_parser(self):
        payload = json.dumps([
            {"Name": "Calculator", "AppID": "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"},
            {"Name": "Calculator duplicate", "AppID": "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"},
            {"Name": "", "AppID": "ignored"},
        ])
        apps = discovery._parse_windows_start_apps(payload + "\n", explorer=r"C:\Windows\explorer.exe")
        self.assertEqual(len(apps), 1)
        self.assertEqual(apps[0]["name"], "Calculator")
        self.assertEqual(apps[0]["argv"],
                         [r"C:\Windows\explorer.exe",
                          "shell:AppsFolder\\Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"])
        self.assertTrue(apps[0]["available"])
        single = discovery._parse_windows_start_apps('{"Name": "Notepad", "AppID": "notepad.exe"}')
        self.assertEqual(single[0]["name"], "Notepad")
        self.assertEqual(discovery._parse_windows_start_apps("not json"), [])

    def test_macos_app_bundle_parser(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "Safari.app"
            contents = bundle / "Contents"
            contents.mkdir(parents=True)
            with (contents / "Info.plist").open("wb") as f:
                plistlib.dump({
                    "CFBundleIdentifier": "com.apple.Safari",
                    "CFBundleName": "Safari",
                    "CFBundleExecutable": "Safari",
                }, f)
            app = discovery.parse_macos_app(bundle, open_exe="/usr/bin/open")
            self.assertEqual(app["name"], "Safari")
            self.assertEqual(app["argv"], ["/usr/bin/open", str(bundle)])
            self.assertEqual(app["comment"], "com.apple.Safari")
            self.assertTrue(app["available"])
            self.assertTrue(app["id"].startswith("mac_"))
            self.assertIsNone(discovery.parse_macos_app(Path(tmp), open_exe="/usr/bin/open"))
            plain = Path(tmp) / "plain.txt"
            plain.write_text("x")
            self.assertIsNone(discovery.parse_macos_app(plain, open_exe="/usr/bin/open"))

    def test_platform_command_templates(self):
        with fake_platform("windows"), \
                mock.patch.object(discovery.shutil, "which", return_value="/bin/tool"), \
                mock.patch.object(discovery, "_windows_powershell", return_value="powershell.exe"):
            templates = {t["id"]: t for t in discovery.get_command_templates()}
        self.assertIn("lock", templates)
        self.assertEqual(templates["lock"]["argv"], ["rundll32.exe", "user32.dll,LockWorkStation"])
        self.assertEqual(templates["files"]["argv"], ["explorer.exe"])

        with fake_platform("macos"), mock.patch.object(discovery.shutil, "which", return_value="/usr/bin/tool"):
            templates = {t["id"]: t for t in discovery.get_command_templates()}
        self.assertEqual(templates["lock"]["argv"][0], "osascript")
        self.assertIn("Accessibility", templates["lock"]["description"])
        self.assertEqual(templates["terminal"]["argv"], ["open", "-a", "Terminal"])
        self.assertIn("pmset", templates["suspend"]["argv"])

        with fake_platform("windows"), mock.patch.object(discovery.shutil, "which", return_value=None):
            self.assertEqual(discovery.get_command_templates(), [])

    def test_scan_applications_dispatches_by_platform(self):
        with fake_platform("windows"), \
                mock.patch.object(discovery, "_scan_windows_apps", return_value=[{"name": "Win"}] ) as win, \
                mock.patch.object(discovery, "get_xdg_application_dirs", side_effect=AssertionError("xdg")):
            self.assertEqual(discovery._scan_applications(), [{"name": "Win"}])
            win.assert_called_once()
        with fake_platform("macos"), \
                mock.patch.object(discovery, "_scan_macos_apps", return_value=[{"name": "Mac"}]) as mac, \
                mock.patch.object(discovery, "get_xdg_application_dirs", side_effect=AssertionError("xdg")):
            self.assertEqual(discovery._scan_applications(), [{"name": "Mac"}])
            mac.assert_called_once()


class ClipboardPlatformTests(unittest.TestCase):
    def test_windows_powershell_commands(self):
        ps = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
        with fake_platform("windows"), \
                mock.patch.object(clipboard.shutil, "which",
                                  side_effect=lambda name: ps if name in ("powershell.exe", "powershell") else None):
            self.assertEqual(clipboard.writer_commands(),
                             [[ps, "-NoProfile", "-NonInteractive", "-Command", clipboard._WIN_WRITE]])
            self.assertEqual(clipboard.reader_commands(),
                             [[ps, "-NoProfile", "-NonInteractive", "-Command", clipboard._WIN_READ]])
            self.assertIn("UTF8Encoding", clipboard._WIN_WRITE)
            self.assertIn("OpenStandardInput", clipboard._WIN_WRITE)
            self.assertIn("UTF8Encoding", clipboard._WIN_READ)
            self.assertIn("OpenStandardOutput", clipboard._WIN_READ)
            self.assertNotIn("Console]::OutputEncoding", clipboard._WIN_READ)
        with fake_platform("windows"), mock.patch.object(clipboard.shutil, "which", return_value=None):
            self.assertEqual(clipboard.writer_commands(), [])
            with self.assertRaises(ActionError) as cm:
                asyncio.run(clipboard.set_text("hello"))
            self.assertEqual(cm.exception.code, "unavailable")
            self.assertIn("PowerShell", str(cm.exception))

    def test_macos_pbcopy_pbpaste(self):
        with fake_platform("macos"), mock.patch.object(clipboard.shutil, "which", return_value="/usr/bin/tool"):
            self.assertEqual(clipboard.writer_commands(), [["pbcopy"]])
            self.assertEqual(clipboard.reader_commands(), [["pbpaste"]])
        with fake_platform("macos"), mock.patch.object(clipboard.shutil, "which", return_value=None):
            self.assertIn("pbcopy and pbpaste", clipboard._unavailable(True))


class SoundboardPlatformTests(unittest.IsolatedAsyncioTestCase):
    def test_sound_dirs_per_platform(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            apdata = root / "appdata"
            windir = root / "windows"
            (apdata / "PhoneDeck" / "sounds").mkdir(parents=True)
            (windir / "Media").mkdir(parents=True)
            with fake_platform("windows"), \
                    mock.patch.dict(os.environ, {"APPDATA": str(apdata), "WINDIR": str(windir)}, clear=False):
                dirs = soundboard.get_sound_dirs()
            self.assertIn(apdata / "PhoneDeck" / "sounds", dirs)
            self.assertIn(windir / "Media", dirs)

            home = root / "home"
            data = home / "Library" / "Application Support" / "PhoneDeck"
            (home / "Library" / "Sounds").mkdir(parents=True)
            (data / "sounds").mkdir(parents=True)
            with fake_platform("macos"), \
                    mock.patch.object(soundboard.Path, "home", return_value=home), \
                    mock.patch.object(compat, "data_dir", return_value=data):
                dirs = soundboard.get_sound_dirs()
            self.assertIn(home / "Library" / "Sounds", dirs)
            self.assertIn(data / "sounds", dirs)

    async def test_windows_wav_and_mci_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "beep.wav"
            mp3 = Path(tmp) / "song.mp3"
            wav.write_bytes(b"RIFF")
            mp3.write_bytes(b"ID3")
            with fake_platform("windows"), \
                    mock.patch.object(soundboard, "get_sound", return_value={"path": str(wav)}), \
                    mock.patch.object(soundboard, "_play_windows_wav") as play_wav, \
                    mock.patch.object(soundboard.asyncio, "to_thread",
                                      new=mock.AsyncMock(side_effect=lambda fn, *a: fn(*a))):
                await soundboard.play_sound("beep")
                play_wav.assert_called_once_with(str(wav))
            with fake_platform("windows"), \
                    mock.patch.object(soundboard, "get_sound", return_value={"path": str(mp3)}), \
                    mock.patch.object(soundboard, "_play_windows_mci") as play_mci, \
                    mock.patch.object(soundboard.asyncio, "to_thread",
                                      new=mock.AsyncMock(side_effect=lambda fn, *a: fn(*a))):
                await soundboard.play_sound("song")
                play_mci.assert_called_once_with(str(mp3))

    async def test_macos_missing_afplay_is_explicit(self):
        with tempfile.TemporaryDirectory() as tmp:
            sound = Path(tmp) / "clink.wav"
            sound.write_bytes(b"RIFF")
            with fake_platform("macos"), \
                    mock.patch.object(soundboard, "get_sound", return_value={"path": str(sound)}), \
                    mock.patch.object(soundboard.shutil, "which", return_value=None):
                with self.assertRaises(ActionError) as cm:
                    await soundboard.play_sound("clink")
            self.assertIn("afplay", str(cm.exception))


class UnavailableStateTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        mixer.reset_cache()

    async def test_mixer_is_explicitly_unavailable_off_linux(self):
        for platform_name, label in (("windows", "Windows"), ("macos", "macOS")):
            with fake_platform(platform_name):
                self.assertFalse(mixer.available())
                reason = mixer.availability_reason()
                self.assertIn(label, reason)
                self.assertNotIn("pacman", reason)
                self.assertNotIn("package:", reason)
                self.assertEqual(mixer.tool_status(), {"pw-dump": False, "wpctl": False})
                self.assertEqual(await mixer.list_streams(), [])
                for call in (mixer.set_stream_volume("68", 50),
                             mixer.set_stream_mute("68", True),
                             mixer.set_all_muted(True),
                             mixer.solo_stream("68"),
                             mixer.apply_preset({"volumes": {"mpv": {"volume": 50}}})):
                    with self.assertRaises(ActionError) as cm:
                        await call
                    self.assertEqual(cm.exception.code, "unavailable")

    async def test_outputs_are_explicitly_unavailable_off_linux(self):
        for platform_name, label in (("windows", "Windows"), ("macos", "macOS")):
            with fake_platform(platform_name):
                self.assertFalse(outputs.available())
                reason = outputs.availability_reason()
                self.assertIn(label, reason)
                self.assertNotIn("package:", reason)
                self.assertEqual(outputs.tool_status(), {"wpctl": False})
                self.assertEqual(await outputs.list_outputs(), [])
                state = await outputs.status()
                self.assertFalse(state["available"])
                self.assertEqual(state["outputs"], [])
                self.assertEqual(state["reason"], reason)
                with self.assertRaises(ActionError) as cm:
                    await outputs.set_default("48")
                self.assertEqual(cm.exception.code, "unavailable")

    async def test_party_mode_unavailable_off_linux(self):
        for platform_name, label in (("windows", "Windows"), ("macos", "macOS")):
            with fake_platform(platform_name):
                with self.assertRaises(levels.LevelsError) as cm:
                    await levels.monitor_target()
                self.assertIn(label, str(cm.exception))
                self.assertIn("Linux", str(cm.exception))
                source = levels.LevelSource()
                source.acquire()
                for _ in range(50):
                    await asyncio.sleep(0.005)
                    if source.snapshot()["reason"]:
                        break
                snapshot = source.snapshot()
                await source.stop()
                self.assertFalse(snapshot["available"])
                self.assertIn(label, snapshot["reason"])
                self.assertIn("Linux", snapshot["reason"])

    async def test_fan_control_unavailable_off_linux(self):
        for platform_name in ("windows", "macos"):
            with fake_platform(platform_name):
                state = fans.status()
                self.assertFalse(state["supported"])
                self.assertFalse(state["control"])
                self.assertIn("Linux", state["reason"])
                with self.assertRaises(ActionError):
                    await fans.set_mode("auto")


class DoctorPlatformTests(unittest.TestCase):
    def test_windows_tool_checks_do_not_mention_linux_packages(self):
        with fake_platform("windows"), \
                mock.patch.object(doctor.shutil, "which",
                                  side_effect=lambda name: "/x" if name == "powershell.exe" else None), \
                mock.patch.object(winaudio, "get_volume", return_value={"level": 55, "muted": False}):
            results = doctor.check_tools()
        text = " | ".join(t for _, t in results)
        self.assertIn("Windows Core Audio works", text)
        self.assertIn("media keys", text)
        self.assertIn("PowerShell found", text)
        self.assertIn("sound playback", text)
        self.assertNotIn("pacman", text)
        self.assertNotIn("wpctl", text)
        self.assertNotIn("wl-clipboard", text)
        self.assertNotIn(doctor.FAIL, [s for s, _ in results])

    def test_windows_missing_powershell_is_reported(self):
        with fake_platform("windows"), mock.patch.object(doctor.shutil, "which", return_value=None), \
                mock.patch.object(winaudio, "get_volume", return_value=None):
            results = doctor.check_tools()
        status, message = next((s, t) for s, t in results if "PowerShell not found" in t)
        self.assertEqual(status, doctor.FAIL)
        self.assertNotIn("pacman", message)

    def test_macos_tool_checks(self):
        def which(name):
            return "/usr/bin/tool" if name in ("osascript", "pbcopy", "pbpaste", "afplay") else None

        with fake_platform("macos"), mock.patch.object(doctor.shutil, "which", side_effect=which), \
                mock.patch.object(doctor, "_run", return_value=(0, "output volume:50, output muted:false")):
            results = doctor.check_tools()
        text = " | ".join(t for _, t in results)
        self.assertIn("osascript works", text)
        self.assertIn("pbcopy/pbpaste found", text)
        self.assertIn("afplay found", text)
        self.assertNotIn("pacman", text)
        self.assertNotIn("wpctl", text)

    def test_service_hint_and_active_window_and_firewall_per_platform(self):
        with fake_platform("windows"):
            with mock.patch.object(doctor, "_get_json", side_effect=urllib.error.URLError("refused")):
                [(status, text)] = doctor.check_service(8765)
            self.assertEqual(status, doctor.FAIL)
            self.assertIn("py -m phonedeck", text)
            self.assertNotIn("systemctl", text)
            self.assertIn("Windows", doctor.check_active_window()[1])
            status, text = doctor.check_firewall(8765)
            self.assertEqual(status, doctor.WARN)
            self.assertIn("8765", text)
        with fake_platform("macos"):
            with mock.patch.object(doctor, "_get_json", side_effect=urllib.error.URLError("refused")):
                _, text = doctor.check_service(8765)[0]
            self.assertIn("python3 -m phonedeck", text)
            self.assertNotIn("systemctl", text)
            with mock.patch.object(doctor.shutil, "which", return_value="/usr/bin/lsappinfo"):
                self.assertIn("lsappinfo", doctor.check_active_window()[1])
            with mock.patch.object(doctor.shutil, "which", return_value=None):
                self.assertEqual(doctor.check_active_window()[0], doctor.WARN)
            self.assertEqual(doctor.check_firewall(8765)[0], doctor.WARN)


class FrontendPlatformTextTests(unittest.TestCase):
    def test_media_controls_follow_controllable_and_text_is_platform_neutral(self):
        web = Path(__file__).resolve().parents[1] / "phonedeck" / "web" / "js"
        core = (web / "core.js").read_text(encoding="utf-8")
        widgets = (web / "widgets.js").read_text(encoding="utf-8")
        audio = (web / "audio.js").read_text(encoding="utf-8")
        tools = (web / "tools.js").read_text(encoding="utf-8")
        apps = (web / "apps.js").read_text(encoding="utf-8")
        self.assertIn("S.np.controllable", core)
        self.assertIn("System media keys", widgets)
        self.assertNotIn("WirePlumber", audio + tools)
        self.assertNotIn("PipeWire tools", audio + tools)
        self.assertNotIn("XDG .desktop", apps)


class CliPlatformTests(unittest.TestCase):
    def test_cli_service_error_uses_platform_hint(self):
        from phonedeck import cli
        with fake_platform("windows"), \
                mock.patch.object(cli.urllib.request, "urlopen", side_effect=urllib.error.URLError("down")):
            with self.assertRaises(SystemExit) as cm:
                cli._call("GET", "/api/health")
        self.assertIn("py -m phonedeck", str(cm.exception))
        self.assertNotIn("systemctl", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
