"""Simulated sensor readings, so AquaSave can be demoed without real hardware.

One reading per sensor every 3 hours, watering at 06:00, and (optionally)
two faults injected on purpose so the alerts report has something to find:
a night-time leak on one flow meter and a stuck soil sensor.
"""

import random
from datetime import datetime, timedelta

from aquasave import validators

STEP_HOURS = 3                  # one reading every 3 hours
WATERING_HOUR = 6               # the morning watering
LITERS_PER_M2_WATERING = 3.0    # what a sensor-based watering uses (the fixed schedule uses 5)
RAIN_CHANCE = 0.1               # chance of rain in any 3-hour slot
STUCK_REPEATS = 6               # same as reports.STUCK_WINDOW, so the stuck sensor is detected
LEAK_HOURS = (0, 3)             # night slots where the injected leak flows (leak window is 22:00-04:59)
FAULT_MIN_HOURS = 24            # a full day always has a night slot and >= STUCK_REPEATS readings


def _start_time(readings: list[dict]) -> datetime:
    """Continue right after the newest reading, or start at the current 3-hour slot."""
    if not readings:
        now = datetime.now().replace(minute=0, second=0, microsecond=0)
        return now - timedelta(hours=now.hour % STEP_HOURS)
    latest = max(validators.parse_timestamp(r["timestamp"]) for r in readings)
    return latest + timedelta(hours=STEP_HOURS)


def _last_value(readings: list[dict], sensor_id: str, default: float) -> float:
    """The most recent stored value of a sensor, so new readings continue from it."""
    values = [r["value"] for r in readings if r["sensor_id"] == sensor_id]
    return float(values[-1]) if values else default


def generate_readings(data: dict, hours: int = 24, faults: bool = True,
                      seed: int | None = None) -> list[dict]:
    """Return new readings for every sensor over the next `hours` hours."""
    readings, _ = simulate(data, hours, faults, seed)
    return readings


def simulate(data: dict, hours: int = 24, faults: bool = True,
             seed: int | None = None) -> tuple[list[dict], dict[str, str]]:
    """Return new readings and the faults injected into them.

    The faults dict maps the fault kind to the sensor it was injected on,
    e.g. {"leak": "FM-003", "stuck": "SM-002"}; it is empty with faults off.
    The same seed always gives the same readings and faults, for repeatable demos.

    With faults on, the run must cover at least FAULT_MIN_HOURS: a shorter run
    may contain no night slot for the leak and fewer than STUCK_REPEATS readings
    for the stuck sensor, so the faults would be injected but never detected.
    """
    if not 1 <= hours <= 24 * 30:
        raise ValueError("hours must be between 1 and 720")
    if faults and hours < FAULT_MIN_HOURS:
        raise ValueError(f"with faults on, hours must be at least {FAULT_MIN_HOURS} so the leak "
                         f"and the stuck sensor can be detected (use --no-faults for shorter runs)")
    if not data["sensors"]:
        raise ValueError("no sensors yet: add a field and a sensor first")

    rng = random.Random(seed)
    fields = {f["field_id"]: f for f in data["fields"]}           # dict used as a lookup
    start = _start_time(data["readings"])
    steps = max(1, hours // STEP_HOURS)
    times = [start + timedelta(hours=STEP_HOURS * i) for i in range(steps)]
    rain = {t: round(rng.uniform(2, 8), 1) if rng.random() < RAIN_CHANCE else 0.0 for t in times}

    flow_ids = [s["sensor_id"] for s in data["sensors"] if s["kind"] == "flow"]
    soil_ids = [s["sensor_id"] for s in data["sensors"] if s["kind"] == "soil"]
    leak_id = rng.choice(flow_ids) if faults and flow_ids else None
    stuck_id = rng.choice(soil_ids) if faults and soil_ids else None

    readings = []
    for sensor in data["sensors"]:
        sensor_id, kind = sensor["sensor_id"], sensor["kind"]
        field = fields.get(sensor["field_id"])
        low, high = (field["min_moisture"], field["max_moisture"]) if field else (20.0, 60.0)
        moisture = _last_value(data["readings"], sensor_id, (low + high) / 2)
        stuck_value = None

        for i, moment in enumerate(times):
            if kind == "weather":
                value = rain[moment]
            elif kind == "flow":
                area = field["area_m2"] if field else 0.0
                watering = moment.hour == WATERING_HOUR
                value = round(area * LITERS_PER_M2_WATERING * rng.uniform(0.9, 1.1), 1) if watering else 0.0
                if sensor_id == leak_id and moment.hour in LEAK_HOURS:
                    value = round(rng.uniform(300, 600), 1)          # fault: water flowing at night
            else:  # soil
                if moment.hour == WATERING_HOUR:
                    moisture += rng.uniform(5, 9)
                moisture += rain[moment] * 0.8 - rng.uniform(1.0, 2.5)
                moisture = min(100.0, max(0.0, moisture))
                value = round(moisture, 1)
                if sensor_id == stuck_id and i >= steps - STUCK_REPEATS:
                    stuck_value = value if stuck_value is None else stuck_value
                    value = stuck_value                               # fault: sensor stuck

            readings.append({
                "sensor_id": sensor_id,
                "timestamp": validators.format_timestamp(moment),
                "value": value,
            })

    injected = {}
    if leak_id and any(t.hour in LEAK_HOURS for t in times):
        injected["leak"] = leak_id
    if stuck_id and steps >= STUCK_REPEATS:
        injected["stuck"] = stuck_id
    return readings, injected
