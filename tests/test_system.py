"""Tests for the expanded telemetry collector (V2.7 system monitor)."""

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phonedeck import system  # noqa: E402


NET_DEV = """Inter-|   Receive                                                |  Transmit
 face |bytes    packets errs drop fifo frame compressed multicast|bytes    packets errs drop fifo colls carrier compressed
    lo:    1000       5    0    0    0     0          0         0     1000       5    0    0    0     0       0          0
  eth0:    5000       9    0    0    0     0          0         0     3000       4    0    0    0     0       0          0
 wlan0:    2000       3    0    0    0     0          0         0     1000       2    0    0    0     0       0          0
"""

WIRELESS = """Inter-| sta-|   Quality        |   Discarded packets               | Missed | WE
 face | tus | link level noise |  nwid  crypt   frag  retry   misc | beacon | 22
 wlan0: 0000   49.  -61.  -256        0      0      0      0      0        0
 wlan1: 0000   30.  -85.  -256        0      0      0      0      0        0
"""

DISKSTATS = """   8       0 sda 100 0 2000 0 100 0 1000 0 0 0 0
   8       1 sda1 100 0 2000 0 100 0 1000 0 0 0 0
 259       0 nvme0n1 200 0 4000 0 200 0 2000 0 0 0 0
 259       1 nvme0n1p1 200 0 4000 0 200 0 2000 0 0 0 0
   7       0 loop0 1 0 8 0 1 0 8 0 0 0 0
 253       0 dm-0 1 0 8 0 1 0 8 0 0 0 0
"""


class TelemetryParserTests(unittest.TestCase):
    def test_net_totals_ignores_loopback(self):
        rx, tx = system._net_totals(NET_DEV)
        self.assertEqual(rx, 7000)
        self.assertEqual(tx, 4000)

    def test_net_totals_ignores_malformed_lines(self):
        rx, tx = system._net_totals("nonsense\neth0: 1 2 3\n")
        self.assertEqual((rx, tx), (0, 0))

    def test_wireless_table_parses_and_maps_signal(self):
        rows = system._parse_wireless_table(WIRELESS)
        self.assertEqual(rows["wlan0"]["link"], 49.0)
        self.assertEqual(rows["wlan0"]["level"], -61.0)
        # Linux reports -256 for "no noise reading"; it must not leak as a real value.
        self.assertIsNone(rows["wlan0"]["noise"])
        self.assertEqual(system._wifi_signal_percent(49.0, -61.0), 78)
        self.assertEqual(system._wifi_signal_percent(35.0, None), 50)
        self.assertIsNone(system._wifi_signal_percent(None, None))
        self.assertEqual(system._parse_wireless_table("junk\nheader\nbadline\n"), {})

    def test_wifi_info_reads_connected_interface(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            wlan = base / "wlan0"
            (wlan / "wireless").mkdir(parents=True)
            (wlan / "operstate").write_text("up\n", encoding="utf-8")
            (wlan / "carrier").write_text("1\n", encoding="utf-8")
            (wlan / "speed").write_text("433\n", encoding="utf-8")
            ethernet = base / "eno1"
            ethernet.mkdir()
            (ethernet / "operstate").write_text("up\n", encoding="utf-8")
            proc = base / "wireless"
            proc.write_text(WIRELESS, encoding="utf-8")
            info = system._wifi_info(base, proc_wireless=proc)
            self.assertEqual(info, {
                "interface": "wlan0", "connected": True, "quality": 78,
                "signal_dbm": -61, "noise_dbm": None, "speed_mbps": 433,
            })

    def test_wifi_info_prefers_connected_and_reports_down_adapter(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for name, state in (("wlan0", "down"), ("wlan1", "up")):
                iface = base / name
                (iface / "phy80211").mkdir(parents=True)
                (iface / "operstate").write_text(state + "\n", encoding="utf-8")
                (iface / "carrier").write_text("0\n" if state == "down" else "1\n", encoding="utf-8")
            proc = base / "wireless"
            proc.write_text(WIRELESS, encoding="utf-8")
            info = system._wifi_info(base, proc_wireless=proc)
            self.assertEqual(info["interface"], "wlan1")
            self.assertTrue(info["connected"])
            self.assertEqual(info["quality"], 30)
            down = base / "wlan1"
            (down / "operstate").write_text("down\n", encoding="utf-8")
            (down / "carrier").write_text("0\n", encoding="utf-8")
            info = system._wifi_info(base, proc_wireless=proc)
            self.assertEqual(info["interface"], "wlan0")
            self.assertFalse(info["connected"])
            self.assertIsNone(info["quality"])
            # A down adapter must not leak stale signal, noise or link-speed readings.
            self.assertIsNone(info["signal_dbm"])
            self.assertIsNone(info["noise_dbm"])
            self.assertNotIn("speed_mbps", info)

    def test_wifi_info_none_without_adapter(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            proc = base / "wireless"
            proc.write_text("", encoding="utf-8")
            (base / "lo").mkdir()
            self.assertIsNone(system._wifi_info(base, proc_wireless=proc))

    def test_rate_is_zero_on_first_sample_and_reset(self):
        self.assertEqual(system._rate(None, 100, 1), 0.0)
        self.assertEqual(system._rate(100, 200, 2), 50.0)
        self.assertEqual(system._rate(200, 100, 1), 0.0)
        self.assertEqual(system._rate(100, 200, 0), 0.0)

    def test_disk_totals_skips_partitions_and_virtual_disks(self):
        read, write = system._disk_totals(DISKSTATS)
        self.assertEqual(read, (2000 + 4000) * 512)
        self.assertEqual(write, (1000 + 2000) * 512)

    def test_hwmon_reads_temps_and_fans(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cpu = base / "hwmon0"
            cpu.mkdir()
            (cpu / "name").write_text("coretemp\n", encoding="utf-8")
            (cpu / "temp1_input").write_text("55000\n", encoding="utf-8")
            (cpu / "temp1_label").write_text("Package id 0\n", encoding="utf-8")
            (cpu / "fan1_input").write_text("1200\n", encoding="utf-8")
            (cpu / "fan1_label").write_text("CPU Fan\n", encoding="utf-8")
            gpu = base / "hwmon1"
            gpu.mkdir()
            (gpu / "name").write_text("amdgpu\n", encoding="utf-8")
            (gpu / "temp1_input").write_text("60000\n", encoding="utf-8")
            (gpu / "temp1_label").write_text("edge\n", encoding="utf-8")

            temps, fans = system._read_hwmon(base)
            self.assertEqual([t["label"] for t in temps], ["CPU Package id 0", "GPU edge"])
            self.assertEqual([t["c"] for t in temps], [55, 60])
            self.assertEqual(fans, [{"label": "CPU Fan", "rpm": 1200, "chip": "coretemp"}])

    def test_hwmon_names_unlabelled_fans(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            chip = base / "hwmon0"
            chip.mkdir()
            (chip / "name").write_text("hp\n", encoding="utf-8")
            (chip / "fan1_input").write_text("3200\n", encoding="utf-8")
            (chip / "fan2_input").write_text("2700\n", encoding="utf-8")

            _, fans = system._read_hwmon(base)
            self.assertEqual([f["label"] for f in fans], ["Fan 1", "Fan 2"])

    def test_battery_time_left_from_energy(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            bat = base / "BAT0"
            bat.mkdir()
            (bat / "capacity").write_text("80\n", encoding="utf-8")
            (bat / "status").write_text("Discharging\n", encoding="utf-8")
            (bat / "energy_now").write_text("24000000\n", encoding="utf-8")
            (bat / "power_now").write_text("10000000\n", encoding="utf-8")

            info = system._battery_info(base)
            self.assertEqual(info["pct"], 80)
            self.assertFalse(info["charging"])
            self.assertEqual(info["time_left"], 144)

    def test_battery_missing_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(system._battery_info(Path(tmp)))

    def test_stats_shape(self):
        stats = asyncio.run(system.get_system_stats())
        for key in ("cpu", "cpu_name", "cores", "load", "ram", "disk", "disk_io",
                    "net", "wifi", "temps", "fans", "fan_control", "cpu_temp", "gpu_temp", "gpu",
                    "battery", "uptime"):
            self.assertIn(key, stats)
        self.assertTrue(stats["wifi"] is None or isinstance(stats["wifi"], dict))
        self.assertIsInstance(stats["cpu"], int)
        self.assertIsInstance(stats["ram"]["pct"], int)
        self.assertIsInstance(stats["net"]["down"], float)
        self.assertIsInstance(stats["temps"], list)
        self.assertIsInstance(stats["fans"], list)
        self.assertIsInstance(stats["fan_control"], dict)
        self.assertTrue(stats["gpu"] is None or isinstance(stats["gpu"], dict))
        self.assertTrue(stats["battery"] is None or isinstance(stats["battery"], dict))


class NvidiaGpuTests(unittest.IsolatedAsyncioTestCase):
    async def test_na_temperature_keeps_gpu(self):
        async def fake_run(argv, timeout=3.0):
            return 0, "NVIDIA GeForce RTX 4060, 42, 2048, 8192, [N/A]\n", ""

        with mock.patch.object(system, "run", fake_run):
            gpu = await system._nvidia_gpu()
        self.assertEqual(gpu["name"], "NVIDIA GeForce RTX 4060")
        self.assertEqual(gpu["pct"], 42)
        self.assertEqual(gpu["vram_used"], 2.0)
        self.assertEqual(gpu["vram_total"], 8.0)
        self.assertIsNone(gpu["temp"])

    async def test_missing_tool_returns_none(self):
        async def fake_run(argv, timeout=3.0):
            raise system.ActionError("missing")

        with mock.patch.object(system, "run", fake_run):
            self.assertIsNone(await system._nvidia_gpu())


if __name__ == "__main__":
    unittest.main()
