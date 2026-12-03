"""Small data set used by the tests. It copies the shape of our synthetic CSV:
4 fields, 9 sensors, one reading every 3 hours from 28 to 30 November 2026,
watering at 06:00, and three problems built in on purpose:
  - FM-002 (Olive) shows flow at 00:00 and 03:00 on 30 Nov -> leak
  - SM-003 (Lettuce) reads 31.0 from 29 Nov onwards       -> stuck sensor
  - WS-001 records rain around midday on 29 Nov            -> rain
"""

from datetime import datetime, timedelta

FIELDS = [
    {"field_id": "F-01", "crop": "Tomato", "area_m2": 500, "min_moisture": 25, "max_moisture": 40},
    {"field_id": "F-02", "crop": "Olive", "area_m2": 800, "min_moisture": 15, "max_moisture": 30},
    {"field_id": "F-03", "crop": "Lettuce", "area_m2": 300, "min_moisture": 30, "max_moisture": 45},
    {"field_id": "F-04", "crop": "Maize", "area_m2": 600, "min_moisture": 20, "max_moisture": 35},
]

SENSORS = (
    [{"kind": "soil", "sensor_id": f"SM-00{i}", "field_id": f"F-0{i}"} for i in range(1, 5)]
    + [{"kind": "flow", "sensor_id": f"FM-00{i}", "field_id": f"F-0{i}"} for i in range(1, 5)]
    + [{"kind": "weather", "sensor_id": "WS-001", "field_id": "ALL"}]
)

# moisture at the start, loss per 3 h, gain after the 06:00 watering, litres per watering
SOIL_PLAN = {
    "F-01": (34.0, 2.0, 9.0, 1500),   # tomato dries fast and ends up below 25 -> WATER
    "F-02": (24.0, 0.8, 4.0, 2400),   # olive stays inside 15-30
    "F-03": (38.0, 1.0, 6.0, 900),    # lettuce, but its sensor gets stuck
    "F-04": (30.0, 1.0, 5.0, 1800),   # maize stays inside 20-35
}


def timestamps():
    start = datetime(2026, 11, 28, 0, 0)
    return [start + timedelta(hours=3 * i) for i in range(24)]


def make_data() -> dict:
    readings = []
    for field_id, (moisture, loss, gain, litres) in SOIL_PLAN.items():
        n = field_id[-1]
        for t in timestamps():
            stamp = t.strftime("%Y-%m-%d %H:%M")
            watering = t.hour == 6
            moisture = moisture + gain if watering else moisture - loss
            soil_value = round(moisture, 1)
            if field_id == "F-03" and t.day >= 29:
                soil_value = 31.0  # stuck sensor
            readings.append({"sensor_id": f"SM-00{n}", "timestamp": stamp, "value": soil_value})

            flow = litres if watering else 0.0
            if field_id == "F-02" and t.day == 30 and t.hour in (0, 3):
                flow = 45.0 if t.hour == 0 else 40.0  # leak at night
            readings.append({"sensor_id": f"FM-00{n}", "timestamp": stamp, "value": flow})

    for t in timestamps():
        rain = {12: 6.5, 15: 3.0}.get(t.hour, 0.0) if t.day == 29 else 0.0
        readings.append({"sensor_id": "WS-001", "timestamp": t.strftime("%Y-%m-%d %H:%M"), "value": rain})

    return {"fields": [dict(f) for f in FIELDS], "sensors": [dict(s) for s in SENSORS], "readings": readings}
