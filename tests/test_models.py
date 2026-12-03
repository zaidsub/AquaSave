import unittest

from aquasave.models import Field, FlowMeter, Sensor, SoilMoistureSensor, WeatherStation


class TestField(unittest.TestCase):
    def setUp(self):
        self.field = Field("f-01", "tomato", 500, 25, 40)

    def test_cleaned_on_create(self):
        self.assertEqual(self.field.field_id, "F-01")
        self.assertEqual(self.field.crop, "Tomato")

    def test_round_trip(self):
        d = self.field.to_dict()
        self.assertEqual(d, {"field_id": "F-01", "crop": "Tomato", "area_m2": 500.0,
                             "min_moisture": 25.0, "max_moisture": 40.0})
        self.assertEqual(Field.from_dict(d).to_dict(), d)

    def test_bad_values(self):
        with self.assertRaises(ValueError):
            Field("F-01", "tomato", -5, 25, 40)
        with self.assertRaises(ValueError):
            Field("F-01", "tomato", 500, 40, 25)  # min above max
        with self.assertRaises(ValueError):
            Field.from_dict({"field_id": "F-01", "crop": "tomato"})

    def test_needs_water(self):
        self.assertTrue(self.field.needs_water(20))
        self.assertFalse(self.field.needs_water(30))

    def test_update_is_all_or_nothing(self):
        self.field.update(crop="olive", area_m2=800)
        self.assertEqual((self.field.crop, self.field.area_m2), ("Olive", 800.0))
        with self.assertRaises(ValueError):
            self.field.update(crop="maize", min_moisture=50)  # 50 > max 40
        self.assertEqual(self.field.crop, "Olive")  # unchanged


class TestSensors(unittest.TestCase):
    def test_from_dict_picks_subclass(self):
        cases = {"soil": ("SM-001", SoilMoistureSensor),
                 "flow": ("FM-001", FlowMeter),
                 "weather": ("WS-001", WeatherStation)}
        for kind, (sensor_id, cls) in cases.items():
            field_id = "ALL" if kind == "weather" else "F-01"
            s = Sensor.from_dict({"kind": kind, "sensor_id": sensor_id, "field_id": field_id})
            self.assertIsInstance(s, cls)
            self.assertEqual(s.to_dict(), {"kind": kind, "sensor_id": sensor_id, "field_id": field_id})

    def test_from_dict_rejects_bad_records(self):
        with self.assertRaises(ValueError):
            Sensor.from_dict({"kind": "water", "sensor_id": "SM-001", "field_id": "F-01"})
        with self.assertRaises(ValueError):
            Sensor.from_dict({"kind": "soil", "sensor_id": "FM-001", "field_id": "F-01"})
        with self.assertRaises(ValueError):
            Sensor.from_dict({"kind": "soil", "field_id": "F-01"})
        with self.assertRaises(ValueError):
            Sensor.from_dict({"kind": "soil", "sensor_id": "SM-001", "field_id": "ALL"})

    def test_base_check_not_implemented(self):
        s = SoilMoistureSensor("SM-001", "F-01")
        with self.assertRaises(NotImplementedError):
            Sensor.check(s, 10)

    def test_polymorphic_check(self):
        field = Field("F-01", "tomato", 500, 25, 40)
        self.assertEqual(SoilMoistureSensor("SM-001", "F-01").check(20, field=field), "dry")
        self.assertEqual(SoilMoistureSensor("SM-001", "F-01").check(45, field=field), "wet")
        self.assertEqual(SoilMoistureSensor("SM-001", "F-01").check(30, field=field), "ok")
        self.assertEqual(FlowMeter("FM-001", "F-01").check(40, hour=2), "leak")
        self.assertEqual(FlowMeter("FM-001", "F-01").check(40, hour=6), "ok")
        self.assertEqual(WeatherStation("WS-001").check(5), "rain")
        self.assertEqual(WeatherStation("WS-001").check(0), "ok")

    def test_static_id_check(self):
        self.assertTrue(Sensor.is_valid_id("WS-001"))
        self.assertFalse(Sensor.is_valid_id("WS-1"))


if __name__ == "__main__":
    unittest.main()
