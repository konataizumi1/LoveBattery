import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest import mock


loader = importlib.machinery.SourceFileLoader("lovebattery", os.path.join(os.path.dirname(__file__), "LoveBattery"))
spec = importlib.util.spec_from_loader(loader.name, loader)
lovebattery = importlib.util.module_from_spec(spec)
sys.modules[loader.name] = lovebattery
loader.exec_module(lovebattery)


class BatteryTests(unittest.TestCase):
    def test_energy_based_battery(self):
        with tempfile.TemporaryDirectory() as root:
            bat = os.path.join(root, "BAT0")
            os.mkdir(bat)
            values = {"type": "Battery", "status": "Discharging", "capacity": "50",
                      "energy_now": "30000000", "energy_full": "60000000",
                      "energy_full_design": "75000000", "power_now": "10000000",
                      "voltage_now": "12000000", "cycle_count": "123"}
            for name, value in values.items():
                with open(os.path.join(bat, name), "w", encoding="utf-8") as handle:
                    handle.write(value)
            result = lovebattery.batteries(root)[0]
            self.assertEqual(result.power_w, 10)
            self.assertEqual(result.health, 80)
            self.assertEqual(result.time_seconds, 10800)

    def test_charge_based_battery(self):
        with tempfile.TemporaryDirectory() as root:
            bat = os.path.join(root, "BAT1")
            os.mkdir(bat)
            for name, value in {"status": "Discharging", "charge_now": "2000000",
                                "charge_full": "4000000", "current_now": "1000000",
                                "voltage_now": "12000000"}.items():
                with open(os.path.join(bat, name), "w", encoding="utf-8") as handle:
                    handle.write(value)
            result = lovebattery.battery_from_sysfs(bat)
            self.assertEqual(result.energy_now_wh, 24)
            self.assertEqual(result.power_w, 12)
            self.assertEqual(result.time_seconds, 7200)

    def test_runtime_is_unknown_without_discharge_rate(self):
        with tempfile.TemporaryDirectory() as root:
            bat = os.path.join(root, "BAT0")
            os.mkdir(bat)
            for name, value in {"type": "Battery", "status": "Discharging",
                                "energy_now": "20000000"}.items():
                with open(os.path.join(bat, name), "w", encoding="utf-8") as handle:
                    handle.write(value)
            self.assertIsNone(lovebattery.battery_from_sysfs(bat).time_seconds)

    def test_ac_detection(self):
        with tempfile.TemporaryDirectory() as root:
            ac = os.path.join(root, "AC0")
            os.mkdir(ac)
            for name, value in {"type": "Mains", "online": "0"}.items():
                with open(os.path.join(ac, name), "w", encoding="utf-8") as handle:
                    handle.write(value)
            self.assertFalse(lovebattery.ac_connected(root))


class SnapshotTests(unittest.TestCase):
    def snapshot(self, watts):
        return {"timestamp": "2026-08-19T20:31:00+02:00",
                "battery": {"discharge_w": watts},
                "cpu": {"activity_percent": 7.2},
                "memory": {"percent": 30.0},
                "peak_temperature_c": 58.0,
                "gpus": [{"power_w": 3.9}]}

    def test_save_list_load_and_compare(self):
        with tempfile.TemporaryDirectory() as root, mock.patch.dict(os.environ, {"XDG_STATE_HOME": root}):
            lovebattery.save_snapshot("performance", self.snapshot(15.8))
            lovebattery.save_snapshot("powersave", self.snapshot(10.7))
            self.assertEqual(lovebattery.load_snapshot("performance")["battery"]["discharge_w"], 15.8)
            output = StringIO()
            with redirect_stdout(output):
                lovebattery.list_saves()
                lovebattery.compare_snapshots("performance", "powersave", no_color=True)
            text = output.getvalue()
            self.assertIn("performance", text)
            self.assertIn("powersave", text)
            self.assertIn("-32.3%", text)
            self.assertIn("powersave used less", text)

    def test_rejects_unsafe_snapshot_name(self):
        with self.assertRaises(ValueError):
            lovebattery.save_snapshot("../outside", self.snapshot(10))

    def test_recommendations_require_evidence(self):
        data = {"usb_devices": [], "gpus": [], "top_processes": []}
        self.assertEqual(lovebattery.recommendations(data),
                         ["Nothing suspicious was detected in this sample."])


class GpuTests(unittest.TestCase):
    def add_gpu(self, root, address, vendor, device, runtime="active",
                control="auto", busy=None, power_microwatts=None):
        path = os.path.join(root, address)
        os.makedirs(os.path.join(path, "power"))
        values = {"vendor": vendor, "device": device, "class": "0x030000",
                  "power/runtime_status": runtime, "power/control": control}
        if busy is not None:
            values["gpu_busy_percent"] = str(busy)
        for name, value in values.items():
            with open(os.path.join(path, name), "w", encoding="utf-8") as handle:
                handle.write(value)
        if power_microwatts is not None:
            hwmon = os.path.join(path, "hwmon", "hwmon0")
            os.makedirs(hwmon)
            with open(os.path.join(hwmon, "power1_average"), "w", encoding="utf-8") as handle:
                handle.write(str(power_microwatts))
        return path

    def fake_run(self, command, timeout=2.5):
        if command[0] == "nvidia-smi":
            return "00000000:01:00.0, GeForce Test, 12.5, 20, 512"
        if command[0] == "lspci":
            address = command[-1]
            names = {"0000:01:00.0": "NVIDIA Corporation GeForce Test",
                     "0000:02:00.0": "AMD Radeon Test",
                     "0000:00:02.0": "Intel Corporation Integrated Graphics"}
            return f"{address} VGA compatible controller: {names.get(address, 'Test GPU')}"
        return ""

    def test_nvidia_uses_optional_smi_telemetry(self):
        with tempfile.TemporaryDirectory() as root:
            self.add_gpu(root, "0000:01:00.0", "0x10de", "0x1234")
            with mock.patch.object(lovebattery, "run", side_effect=self.fake_run):
                gpu = lovebattery.gpus(root)[0]
            self.assertEqual(gpu["vendor"], "NVIDIA")
            self.assertEqual(gpu["name"], "GeForce Test")
            self.assertEqual(gpu["power_w"], 12.5)
            self.assertEqual(gpu["state"], "active")

    def test_amd_uses_sysfs_hwmon_power(self):
        with tempfile.TemporaryDirectory() as root:
            self.add_gpu(root, "0000:02:00.0", "0x1002", "0xabcd",
                         busy=35, power_microwatts=7_500_000)
            with mock.patch.object(lovebattery, "run", side_effect=self.fake_run):
                gpu = lovebattery.gpus(root)[0]
            self.assertEqual((gpu["vendor"], gpu["state"], gpu["power_w"]),
                             ("AMD", "active", 7.5))

    def test_intel_integrated_gpu_without_power_telemetry(self):
        with tempfile.TemporaryDirectory() as root:
            self.add_gpu(root, "0000:00:02.0", "0x8086", "0x9abc", busy=0)
            with mock.patch.object(lovebattery, "run", side_effect=self.fake_run):
                gpu = lovebattery.gpus(root)[0]
            self.assertEqual(gpu["vendor"], "Intel")
            self.assertEqual(gpu["state"], "idle")
            self.assertIsNone(gpu["power_w"])

    def test_hybrid_gpu_and_suspended_discrete_gpu(self):
        with tempfile.TemporaryDirectory() as root:
            self.add_gpu(root, "0000:00:02.0", "0x8086", "0x1111", busy=4)
            self.add_gpu(root, "0000:01:00.0", "0x10de", "0x2222",
                         runtime="suspended")
            calls = []
            def no_wake_run(command, timeout=2.5):
                calls.append(command[0])
                return self.fake_run(command, timeout)
            with mock.patch.object(lovebattery, "run", side_effect=no_wake_run):
                result = lovebattery.gpus(root)
            self.assertEqual([gpu["vendor"] for gpu in result], ["Intel", "NVIDIA"])
            self.assertEqual(result[1]["state"], "suspended")
            self.assertNotIn("nvidia-smi", calls)

    def test_unavailable_runtime_and_power_telemetry(self):
        with tempfile.TemporaryDirectory() as root:
            self.add_gpu(root, "0000:02:00.0", "0x1002", "0xffff",
                         runtime="unknown", control="unknown")
            with mock.patch.object(lovebattery, "run", return_value=""):
                gpu = lovebattery.gpus(root)[0]
            self.assertEqual(gpu["state"], "unavailable")
            self.assertIsNone(gpu["power_w"])


if __name__ == "__main__":
    unittest.main()
