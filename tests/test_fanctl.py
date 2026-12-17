#!/usr/bin/env python3
import importlib.machinery
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "files" / "usr" / "sbin" / "fanctl"


def load_fanctl():
    loader = importlib.machinery.SourceFileLoader("fanctl_module", str(SCRIPT))
    spec = importlib.util.spec_from_loader("fanctl_module", loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    loader.exec_module(module)
    return module


fanctl = load_fanctl()


class FakeSysfs:
    def __init__(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "sys"
        (self.root / "class" / "hwmon").mkdir(parents=True)
        (self.root / "class" / "thermal").mkdir(parents=True)

    def cleanup(self):
        self._tmp.cleanup()

    def hwmon(self, index, name, files):
        directory = self.root / "class" / "hwmon" / f"hwmon{index}"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "name").write_text(name + "\n")
        for filename, value in files.items():
            (directory / filename).write_text(f"{value}\n")
        return directory

    def thermal_zone(self, index, zone_type, temp):
        zone = self.root / "class" / "thermal" / f"thermal_zone{index}"
        zone.mkdir(parents=True, exist_ok=True)
        (zone / "type").write_text(zone_type + "\n")
        (zone / "temp").write_text(f"{temp}\n")
        return zone


class ConfigTests(unittest.TestCase):
    def test_defaults_and_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fanctl.conf"
            cfg = fanctl.load_conf(path)
            self.assertEqual(cfg["MODE"], "auto")
            self.assertEqual(cfg["FAN"], "auto")
            self.assertEqual(cfg["INTERVAL"], 5)

            cfg.update({
                "MODE": "manual",
                "PERCENT": 40,
                "FAN": "pwmfan/pwm1",
                "TEMP_SOURCE": "thermal:cpu-thermal",
                "TEMP_LOW": 40,
                "TEMP_HIGH": 80,
                "SPEED_LOW": 30,
                "SPEED_HIGH": 100,
                "INTERVAL": 7,
            })
            fanctl.save_conf(cfg, path)
            text = path.read_text()
            self.assertIn("FAN=pwmfan/pwm1", text)
            self.assertIn("TEMP_SOURCE=thermal:cpu-thermal", text)
            loaded = fanctl.load_conf(path)
            self.assertEqual(loaded["PERCENT"], 40)
            self.assertEqual(loaded["FAN"], "pwmfan/pwm1")
            self.assertEqual(loaded["INTERVAL"], 7)

    def test_legacy_file_without_new_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fanctl.conf"
            path.write_text(
                "MODE=auto\nPERCENT=100\nTEMP_LOW=40\nTEMP_HIGH=80\n"
                "SPEED_LOW=30\nSPEED_HIGH=100\nINTERVAL=5\n"
            )
            cfg = fanctl.load_conf(path)
            self.assertEqual(cfg["MODE"], "auto")
            self.assertEqual(cfg["TEMP_LOW"], 40)
            self.assertEqual(cfg["FAN"], "auto")
            self.assertEqual(cfg["TEMP_SOURCE"], "auto")

    def test_values_are_clamped_and_validated(self):
        cfg = fanctl.coerce_conf({
            "MODE": "bogus",
            "PERCENT": "150",
            "SPEED_LOW": "-5",
            "INTERVAL": "0",
            "FAN": " ",
        })
        self.assertEqual(cfg["MODE"], "auto")
        self.assertEqual(cfg["PERCENT"], 100)
        self.assertEqual(cfg["SPEED_LOW"], 0)
        self.assertEqual(cfg["INTERVAL"], 1)
        self.assertEqual(cfg["FAN"], "auto")


class CurveAndPwmTests(unittest.TestCase):
    def test_pwm_conversion(self):
        cases = {0: 0, 40: 102, 35: 89, 100: 255}
        for percent, raw in cases.items():
            self.assertEqual(fanctl.pwm_raw(percent), raw)
        for percent, raw in cases.items():
            self.assertEqual(fanctl.raw_to_pct(raw), percent)

    def test_curve(self):
        self.assertEqual(fanctl.calc_speed(40, 40, 80, 30, 100), 30)
        self.assertEqual(fanctl.calc_speed(80, 40, 80, 30, 100), 100)
        self.assertEqual(fanctl.calc_speed(60, 40, 80, 30, 100), 65)
        self.assertEqual(fanctl.calc_speed(42, 40, 80, 30, 100), 33)
        self.assertEqual(fanctl.round_to_5(33), 35)
        self.assertEqual(fanctl.calc_speed(50, 80, 80, 30, 100), 30)
        self.assertEqual(fanctl.calc_speed(90, 80, 80, 30, 100), 100)


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.fs = FakeSysfs()
        self.fs.hwmon(0, "pwmfan", {
            "pwm1": 89, "pwm1_enable": 1, "fan1_input": 3346,
        })
        self.fs.hwmon(1, "nct6775", {
            "pwm1": 128, "pwm2": 64, "pwm2_enable": 1,
            "fan1_input": 1000, "fan2_input": 2000,
            "temp1_input": 45000, "temp1_label": "System",
        })
        self.fs.hwmon(2, "cpu_thermal", {"temp1_input": 52000})
        self.fs.thermal_zone(0, "cpu-thermal", 42450)
        self.fs.thermal_zone(1, "nvme", 38000)

    def tearDown(self):
        self.fs.cleanup()

    def test_discovers_multiple_hwmon_fans(self):
        fans = fanctl.discover_fans(self.fs.root)
        self.assertEqual(
            [fan.id for fan in fans],
            ["pwmfan/pwm1", "nct6775/pwm1", "nct6775/pwm2"],
        )
        state = fans[0].read_state()
        self.assertEqual(state["rpm"], 3346)
        self.assertEqual(state["pwm_raw"], 89)
        self.assertEqual(state["pwm"], 35)
        self.assertEqual(fans[2].read_state()["rpm"], 2000)

    def test_auto_and_explicit_fan_selection(self):
        auto = fanctl.resolve_fan("auto", self.fs.root)
        self.assertEqual(auto.id, "pwmfan/pwm1")
        explicit = fanctl.resolve_fan("nct6775/pwm2", self.fs.root)
        self.assertEqual(explicit.id, "nct6775/pwm2")
        legacy = fanctl.resolve_fan("pwmfan:pwm1", self.fs.root)
        self.assertEqual(legacy.id, "pwmfan/pwm1")
        self.assertIsNone(fanctl.resolve_fan("missing/pwm1", self.fs.root))

    def test_discovers_sensors_and_prefers_cpu_thermal(self):
        sensors = fanctl.discover_sensors(self.fs.root)
        ids = [sensor.id for sensor in sensors]
        self.assertIn("thermal:cpu-thermal", ids)
        self.assertIn("thermal:nvme", ids)
        self.assertIn("hwmon:nct6775/temp1", ids)
        self.assertIn("hwmon:cpu_thermal/temp1", ids)
        auto = fanctl.resolve_sensor("auto", self.fs.root)
        self.assertEqual(auto.id, "thermal:cpu-thermal")
        self.assertEqual(auto.read_temp(), 42)
        explicit = fanctl.resolve_sensor("hwmon:cpu_thermal/temp1", self.fs.root)
        self.assertEqual(explicit.read_temp(), 52)
        self.assertIsNone(fanctl.resolve_sensor("missing", self.fs.root))

    def test_duplicate_hwmon_names_get_occurrence_ids(self):
        self.fs.hwmon(3, "nct6775", {"pwm1": 10, "fan1_input": 500})
        fans = fanctl.discover_fans(self.fs.root)
        ids = [fan.id for fan in fans if fan.name == "nct6775"]
        self.assertIn("nct6775#1/pwm1", ids)
        self.assertIn("nct6775#2/pwm1", ids)
        resolved = fanctl.resolve_fan("nct6775#2/pwm1", self.fs.root)
        self.assertEqual(resolved.occurrence, 2)
        self.assertEqual(resolved.read_state()["pwm_raw"], 10)

    def test_apply_pwm_sets_enable_and_raw_value(self):
        fan = fanctl.resolve_fan("pwmfan/pwm1", self.fs.root)
        self.assertTrue(fanctl.apply_pwm(fan, 40))
        self.assertEqual((fan.pwm_path).read_text().strip(), "102")
        self.assertEqual((fan.enable_path).read_text().strip(), "1")
        self.assertTrue(fanctl.apply_pwm(fan, 35))
        self.assertEqual((fan.pwm_path).read_text().strip(), "89")


class ThermalTests(unittest.TestCase):
    def setUp(self):
        self.fs = FakeSysfs()
        self.fs.hwmon(3, "pwmfan", {"pwm1": 89, "pwm1_enable": 1})
        self.zone = self.fs.thermal_zone(0, "cpu-thermal", 42000)
        cdev = self.fs.root / "devices" / "virtual" / "thermal" / "cooling_device0"
        cdev.mkdir(parents=True)
        (cdev / "type").write_text("pwm-fan\n")
        (self.zone / "cdev0").symlink_to(cdev)
        (self.zone / "cdev0_trip_point").write_text("1\n")
        for idx, kind, temp in [(0, "critical", 110000), (1, "active", 50000),
                                (2, "active", 60000)]:
            (self.zone / f"trip_point_{idx}_type").write_text(kind + "\n")
            (self.zone / f"trip_point_{idx}_temp").write_text(f"{temp}\n")
            (self.zone / f"trip_point_{idx}_hyst").write_text("5000\n")
        self.orig = Path(self.fs._tmp.name) / "fanctl.thermal.orig"
        self.fan = fanctl.resolve_fan("pwmfan/pwm1", self.fs.root)

    def tearDown(self):
        self.fs.cleanup()

    def test_suppresses_only_attached_active_trip_and_restores(self):
        modified = fanctl.disable_thermal_fan(
            self.fan, self.fs.root, self.orig)
        self.assertEqual(modified, 1)
        # Active trip 1 attached via cdev0 moved to the 95 C backstop.
        self.assertEqual(
            (self.zone / "trip_point_1_temp").read_text().strip(), "95000")
        # Trip 2 is not attached to the cdev and stays untouched.
        self.assertEqual(
            (self.zone / "trip_point_2_temp").read_text().strip(), "60000")
        # Critical shutdown trip is never changed.
        self.assertEqual(
            (self.zone / "trip_point_0_temp").read_text().strip(), "110000")
        self.assertTrue(self.orig.exists())
        self.assertEqual(len(self.orig.read_text().splitlines()), 1)

        # A second call must not duplicate saved originals.
        fanctl.disable_thermal_fan(self.fan, self.fs.root, self.orig)
        self.assertEqual(len(self.orig.read_text().splitlines()), 1)

        restored = fanctl.restore_thermal_fan(self.orig)
        self.assertEqual(restored, 1)
        self.assertEqual(
            (self.zone / "trip_point_1_temp").read_text().strip(), "50000")
        self.assertEqual(
            (self.zone / "trip_point_1_hyst").read_text().strip(), "5000")
        self.assertFalse(self.orig.exists())


if __name__ == "__main__":
    unittest.main()
