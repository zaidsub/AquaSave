import unittest

from aquasave import reports
from sample_data import make_data


def by_field(rows):
    return {r["field_id"]: r for r in rows}


class TestBadData(unittest.TestCase):
    def test_bad_records_raise_value_error(self):
        for data in ["not a dict",
                     {"fields": [{"field_id": "F-01"}]},
                     {"sensors": [{"kind": "water", "sensor_id": "SM-001", "field_id": "F-01"}]},
                     {"fields": ["oops"]}]:
            with self.assertRaises(ValueError):
                reports.recommend(data)


class TestRecommend(unittest.TestCase):
    def test_decisions(self):
        rows = by_field(reports.recommend(make_data()))
        self.assertEqual(rows["F-01"]["decision"], "WATER")         # tomato dried out
        self.assertEqual(rows["F-02"]["decision"], "SKIP")          # olive in range
        self.assertEqual(rows["F-03"]["decision"], "CHECK SENSOR")  # stuck sensor ignored
        self.assertEqual(rows["F-04"]["decision"], "SKIP")

    def test_recent_rain_means_skip(self):
        data = make_data()
        data["readings"].append({"sensor_id": "WS-001", "timestamp": "2026-11-30 18:00", "value": 8})
        data["readings"] = [r for r in data["readings"]
                            if not (r["sensor_id"] == "WS-001" and r["timestamp"] == "2026-11-30 18:00"
                                    and r["value"] == 0.0)]
        rows = by_field(reports.recommend(data))
        self.assertEqual(rows["F-01"]["decision"], "SKIP")
        self.assertIn("rain", rows["F-01"]["reason"])

    def test_no_readings(self):
        data = make_data()
        data["readings"] = []
        rows = reports.recommend(data)
        self.assertTrue(all(r["decision"] == "NO DATA" for r in rows))

    def test_empty_data(self):
        self.assertEqual(reports.recommend({"fields": [], "sensors": [], "readings": []}), [])
        self.assertEqual(reports.alerts({}), [])
        self.assertEqual(reports.savings({}), [])


class TestAlerts(unittest.TestCase):
    def test_finds_injected_faults(self):
        found = {(a["type"], a["sensor_id"]) for a in reports.alerts(make_data())}
        self.assertIn(("leak", "FM-002"), found)
        self.assertIn(("stuck", "SM-003"), found)
        self.assertIn(("dry", "SM-001"), found)
        self.assertNotIn(("dry", "SM-003"), found)  # stuck sensors don't raise dry/wet

    def test_leak_first(self):
        rows = reports.alerts(make_data())
        self.assertEqual(rows[0]["type"], "leak")
        self.assertEqual(rows[0]["value"], 85.0)

    def test_same_keys_for_csv(self):
        rows = reports.alerts(make_data())
        self.assertEqual(len({tuple(r) for r in rows}), 1)


class TestSavings(unittest.TestCase):
    def test_numbers(self):
        rows = by_field(reports.savings(make_data()))
        tomato = rows["F-01"]
        self.assertEqual(tomato["days"], 3)
        self.assertEqual(tomato["baseline_l"], 500 * 5.0 * 3)
        self.assertEqual(tomato["used_l"], 1500 * 3)
        self.assertEqual(tomato["saved_l"], 7500 - 4500)
        self.assertEqual(tomato["avg_day_l"], 1500.0)
        self.assertEqual(rows["F-02"]["leaked_l"], 85.0)

    def test_ranked_best_first(self):
        rows = reports.savings(make_data())
        self.assertEqual([r["rank"] for r in rows], [1, 2, 3, 4])
        saved = [r["saved_l"] for r in rows]
        self.assertEqual(saved, sorted(saved, reverse=True))

    def test_field_without_flow_meter(self):
        data = make_data()
        data["sensors"] = [s for s in data["sensors"] if s["sensor_id"] != "FM-004"]
        rows = reports.savings(data)
        self.assertIsNone(rows[-1]["saved_l"])
        self.assertEqual(rows[-1]["field_id"], "F-04")


class TestDashboardAndSearch(unittest.TestCase):
    def test_dashboard(self):
        rows = by_field(reports.dashboard(make_data()))
        self.assertEqual(rows["F-01"]["decision"], "WATER")
        self.assertEqual(rows["F-02"]["alerts"], 1)        # the leak
        self.assertEqual(rows["F-03"]["alerts"], 1)        # the stuck sensor
        self.assertEqual(rows["F-01"]["saved_l"], 3000.0)
        self.assertEqual([r["no"] for r in reports.dashboard(make_data())], [1, 2, 3, 4])

    def test_search_filters(self):
        data = make_data()
        self.assertEqual(len(reports.search(data, "fields")), 4)
        soil = reports.search(data, "sensors", kind="soil")
        self.assertEqual({s["sensor_id"] for s in soil}, {"SM-001", "SM-002", "SM-003", "SM-004"})
        in_f01 = {s["sensor_id"] for s in reports.search(data, "sensors", field_id="f-01")}
        self.assertEqual(in_f01, {"SM-001", "FM-001", "WS-001"})
        with self.assertRaises(ValueError):
            reports.search(data, "sensors", kind="water")
        with self.assertRaises(ValueError):
            reports.search(data, "readings")

    def test_chart(self):
        lines = reports.savings_chart(make_data())
        self.assertEqual(len(lines), 4)
        self.assertIn("█", lines[0])


class TestMessyReadings(unittest.TestCase):
    def test_bad_and_duplicate_readings_are_skipped(self):
        clean = reports.savings(make_data())
        data = make_data()
        data["readings"] += [
            {"sensor_id": "FM-001", "timestamp": "2026-11-28 06:00", "value": 1500.0},  # duplicate
            {"sensor_id": "FM-001", "timestamp": "2026-11-28 07:00", "value": None},
            {"sensor_id": "FM-001", "timestamp": "bad date", "value": 10},
            {"sensor_id": "FM-001", "timestamp": "2026-11-28 08:00", "value": -50},
            {"sensor_id": "SM-001", "timestamp": "2026-11-28 08:00", "value": 250},  # spike
            {"sensor_id": "FM-999", "timestamp": "2026-11-28 08:00", "value": 10},   # unknown sensor
            {"timestamp": "2026-11-28 08:00", "value": 10},
        ]
        self.assertEqual(reports.savings(data), clean)
        self.assertEqual(reports.recommend(data), reports.recommend(make_data()))


if __name__ == "__main__":
    unittest.main()
