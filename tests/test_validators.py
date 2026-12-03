import unittest

from aquasave import validators as v


class TestIds(unittest.TestCase):
    def test_sensor_ids(self):
        self.assertEqual(v.validate_sensor_id(" sm-001 "), "SM-001")
        self.assertEqual(v.validate_sensor_id("FM-123", "flow"), "FM-123")
        for bad in ["SM-1", "XX-001", "SM001", "", "SM-0011"]:
            with self.assertRaises(ValueError):
                v.validate_sensor_id(bad)

    def test_sensor_prefix_must_match_kind(self):
        with self.assertRaises(ValueError):
            v.validate_sensor_id("SM-001", "flow")

    def test_field_ids(self):
        self.assertEqual(v.validate_field_id("f-01"), "F-01")
        self.assertEqual(v.validate_field_id("all", allow_all=True), "ALL")
        for bad in ["F-1", "F-001", "ALL", "field1"]:
            with self.assertRaises(ValueError):
                v.validate_field_id(bad)

    def test_kind(self):
        self.assertEqual(v.validate_kind(" Soil "), "soil")
        with self.assertRaises(ValueError):
            v.validate_kind("water")


class TestText(unittest.TestCase):
    def test_clean_crop(self):
        self.assertEqual(v.clean_crop("  cherry   TOMATO "), "Cherry Tomato")
        for bad in ["", "   ", "tomato123", None]:
            with self.assertRaises(ValueError):
                v.clean_crop(bad)


class TestTimestamps(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(v.parse_timestamp("2026-12-01 08:00").hour, 8)

    def test_other_formats_are_converted(self):
        for text in ["2026/12/01 08:00", "01/12/2026 08:00", "2026-12-01T08:00", " 2026-12-01 08:00:00 "]:
            self.assertEqual(v.format_timestamp(v.parse_timestamp(text)), "2026-12-01 08:00")

    def test_invalid(self):
        for bad in ["2026-13-45 08:00", "yesterday", "2026-12-01", "2026-12-01 25:00", "", None]:
            with self.assertRaises(ValueError):
                v.parse_timestamp(bad)


class TestReadings(unittest.TestCase):
    def test_clean_reading(self):
        raw = {"sensor_id": " sm-001", "timestamp": "2026-12-01 08:00", "value": "22.456"}
        self.assertEqual(v.validate_reading(raw, "soil"),
                         {"sensor_id": "SM-001", "timestamp": "2026-12-01 08:00", "value": 22.46})

    def test_decimal_comma(self):
        self.assertEqual(v.validate_value("22,5", "soil"), 22.5)

    def test_rejects_bad_values(self):
        for bad in [None, "", "abc", -1, 101, float("nan"), True]:
            with self.assertRaises(ValueError):
                v.validate_value(bad, "soil")

    def test_missing_keys(self):
        with self.assertRaises(ValueError):
            v.validate_reading({"sensor_id": "SM-001", "value": 20}, "soil")
        with self.assertRaises(ValueError):
            v.validate_reading("not a dict", "soil")


class TestCleanReadings(unittest.TestCase):
    def test_cleaning_report(self):
        kinds = {"SM-001": "soil", "FM-001": "flow"}
        rows = [
            {"sensor_id": "SM-001", "timestamp": "2026-12-01 08:00", "value": "22.5"},   # clean
            {"sensor_id": " sm-001", "timestamp": "2026/12/01 11:00", "value": "21,0"},  # fixed
            {"sensor_id": "SM-001", "timestamp": "2026-12-01 08:00", "value": "22.5"},   # duplicate
            {"sensor_id": "SM-001", "timestamp": "2026-12-01 14:00", "value": ""},       # rejected
            {"sensor_id": "FM-001", "timestamp": "2026-12-01 14:00", "value": "-3"},     # rejected
            {"sensor_id": "XX-999", "timestamp": "2026-12-01 14:00", "value": "1"},      # rejected
            "not a row",                                                                  # rejected
        ]
        clean, report = v.clean_readings(rows, kinds)
        self.assertEqual(len(clean), 2)
        self.assertEqual(clean[1], {"sensor_id": "SM-001", "timestamp": "2026-12-01 11:00", "value": 21.0})
        self.assertEqual({k: report[k] for k in ("read", "fixed", "rejected", "duplicates")},
                         {"read": 7, "fixed": 1, "rejected": 4, "duplicates": 1})
        self.assertEqual(len(report["problems"]), 4)
        self.assertTrue(report["problems"][0].startswith("row 4:"))


if __name__ == "__main__":
    unittest.main()
