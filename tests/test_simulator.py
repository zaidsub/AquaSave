"""Tests for simulator.py: generated readings, faults and their detection."""

import unittest

from aquasave import reports, simulator, validators


def make_farm() -> dict:
    """Two fields with a soil sensor and a flow meter each, plus a weather station."""
    return {
        "fields": [
            {"field_id": "F-01", "crop": "Tomato", "area_m2": 500, "min_moisture": 25, "max_moisture": 40},
            {"field_id": "F-02", "crop": "Lettuce", "area_m2": 300, "min_moisture": 30, "max_moisture": 45},
        ],
        "sensors": [
            {"kind": "soil", "sensor_id": "SM-001", "field_id": "F-01"},
            {"kind": "flow", "sensor_id": "FM-001", "field_id": "F-01"},
            {"kind": "soil", "sensor_id": "SM-002", "field_id": "F-02"},
            {"kind": "flow", "sensor_id": "FM-002", "field_id": "F-02"},
            {"kind": "weather", "sensor_id": "WS-001", "field_id": "ALL"},
        ],
        "readings": [],
    }


class TestInputChecks(unittest.TestCase):
    def test_hours_out_of_range(self):
        for hours in [0, -5, 721]:
            with self.subTest(hours=hours):
                with self.assertRaises(ValueError):
                    simulator.generate_readings(make_farm(), hours)

    def test_no_sensors(self):
        data = make_farm()
        data["sensors"] = []
        with self.assertRaises(ValueError):
            simulator.generate_readings(data, 24)


class TestGeneratedReadings(unittest.TestCase):
    def setUp(self):
        self.data = make_farm()
        self.readings = simulator.generate_readings(self.data, 24, faults=False)

    def test_one_reading_every_three_hours_per_sensor(self):
        per_sensor = 24 // simulator.STEP_HOURS
        self.assertEqual(len(self.readings), per_sensor * len(self.data["sensors"]))

    def test_follow_the_data_contract(self):
        for reading in self.readings:
            self.assertEqual(set(reading), {"sensor_id", "timestamp", "value"})
            validators.parse_timestamp(reading["timestamp"])   # raises if the format is wrong

    def test_values_are_in_range(self):
        kinds = {s["sensor_id"]: s["kind"] for s in self.data["sensors"]}
        for reading in self.readings:
            if kinds[reading["sensor_id"]] == "soil":
                self.assertTrue(0 <= reading["value"] <= 100)
            else:
                self.assertGreaterEqual(reading["value"], 0)

    def test_no_night_flow_without_faults(self):
        for reading in self.readings:
            if reading["sensor_id"].startswith("FM-"):
                hour = validators.parse_timestamp(reading["timestamp"]).hour
                if hour >= 22 or hour < 5:
                    self.assertLessEqual(reading["value"], 1)

    def test_continues_after_the_last_reading(self):
        self.data["readings"].extend(self.readings)
        more = simulator.generate_readings(self.data, 24, faults=False)
        last_old = max(validators.parse_timestamp(r["timestamp"]) for r in self.readings)
        first_new = min(validators.parse_timestamp(r["timestamp"]) for r in more)
        self.assertGreater(first_new, last_old)


class TestSeed(unittest.TestCase):
    def test_same_seed_same_readings(self):
        first = simulator.generate_readings(make_farm(), 24, seed=7)
        second = simulator.generate_readings(make_farm(), 24, seed=7)
        self.assertEqual(first, second)


class TestFaultsAreDetected(unittest.TestCase):
    def test_injected_leak_and_stuck_sensor_show_up_in_alerts(self):
        data = make_farm()
        data["readings"] = simulator.generate_readings(data, 48, faults=True, seed=1)
        types = {alert["type"] for alert in reports.alerts(data)}
        self.assertIn("leak", types)
        self.assertIn("stuck", types)

    def test_no_leak_alert_without_faults(self):
        data = make_farm()
        data["readings"] = simulator.generate_readings(data, 48, faults=False, seed=1)
        types = {alert["type"] for alert in reports.alerts(data)}
        self.assertNotIn("leak", types)
        self.assertNotIn("stuck", types)


if __name__ == "__main__":
    unittest.main()
