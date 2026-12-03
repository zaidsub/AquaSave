"""Everything AquaSave computes: the three reports, the dashboard and searches.

Each function takes the loaded data dict
    {"fields": [...], "sensors": [...], "readings": [...]}
and returns a list of flat dicts (same keys in every row), so main.py only
has to print them or pass them to csv.DictWriter. main.py never computes.

Readings are cleaned with validators.clean_readings before use: readings from
unknown sensors, readings that fail validation and duplicates are skipped.
"""

import statistics
from datetime import datetime, timedelta

from aquasave import validators
from aquasave.models import Field, Sensor

LITERS_PER_M2_PER_DAY = 5.0  # what the fixed watering schedule uses every day
STUCK_WINDOW = 6             # this many identical soil readings in a row = stuck sensor
RAIN_LOOKBACK_HOURS = 24     # rain in the last 24 h counts as "rain expected / just rained"
CHART_WIDTH = 30             # width of the longest bar in savings_chart

SEVERITY_ORDER = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}


# ---------- helpers shared by every report ----------

def _prepare(data: dict) -> tuple[list[Field], dict[str, Sensor], dict[str, list[dict]]]:
    """Turn the raw dict into objects and group clean readings by sensor (oldest first)."""
    if not isinstance(data, dict):
        raise ValueError("data must be a dict with fields, sensors and readings")
    fields = [Field.from_dict(d) for d in data.get("fields", [])]
    sensors = {s.sensor_id: s for s in (Sensor.from_dict(d) for d in data.get("sensors", []))}
    kinds = {sensor_id: sensor.kind for sensor_id, sensor in sensors.items()}

    clean, _report = validators.clean_readings(data.get("readings", []), kinds)
    by_sensor = {}
    for reading in sorted(clean, key=lambda r: r["timestamp"]):
        by_sensor.setdefault(reading["sensor_id"], []).append(reading)
    return fields, sensors, by_sensor


def _sensors_in(field_id: str, sensors: dict[str, Sensor], kind: str) -> list[Sensor]:
    """Sensors of one kind in a field. Weather stations marked ALL cover every field."""
    return [s for s in sensors.values()
            if s.kind == kind and s.field_id in (field_id, validators.ALL_FIELDS)]


def _hour(reading: dict) -> int:
    """Hour of the day of a reading, used by the leak check."""
    return validators.parse_timestamp(reading["timestamp"]).hour


def _stuck_run(readings: list[dict]) -> int:
    """How many readings at the end of the list have exactly the same value."""
    values = [r["value"] for r in readings]
    run = 0
    for value in reversed(values):
        if value != values[-1]:
            break
        run += 1
    return run


def _stuck_sensors(sensors: dict[str, Sensor], by_sensor: dict[str, list[dict]]) -> set[str]:
    """Soil sensors whose last STUCK_WINDOW readings contain only one unique value."""
    stuck = set()
    for sensor_id, readings in by_sensor.items():
        if sensors[sensor_id].kind != "soil" or len(readings) < STUCK_WINDOW:
            continue
        if len({r["value"] for r in readings[-STUCK_WINDOW:]}) == 1:
            stuck.add(sensor_id)
    return stuck


def _latest_time(by_sensor: dict[str, list[dict]]) -> datetime | None:
    """The newest timestamp in the data, used as 'now' for the reports."""
    latest = [readings[-1]["timestamp"] for readings in by_sensor.values() if readings]
    return validators.parse_timestamp(max(latest)) if latest else None


# ---------- report 1: water or skip ----------

def recommend(data: dict) -> list[dict]:
    """One row per field: current moisture and a WATER / SKIP decision with the reason.

    Moisture is the mean of the latest reading of every working soil sensor in
    the field (stuck sensors are ignored). A dry field is skipped anyway if it
    rained at least 2 mm in the last 24 hours.
    """
    fields, sensors, by_sensor = _prepare(data)
    stuck = _stuck_sensors(sensors, by_sensor)
    now = _latest_time(by_sensor)
    rows = []

    for field in sorted(fields, key=lambda f: f.field_id):
        soil = _sensors_in(field.field_id, sensors, "soil")
        working = [s for s in soil if s.sensor_id not in stuck and by_sensor.get(s.sensor_id)]
        latest = [by_sensor[s.sensor_id][-1] for s in working]
        moisture = round(statistics.mean(r["value"] for r in latest), 1) if latest else None
        last_reading = max((r["timestamp"] for r in latest), default="")

        # rain total per station over the lookback window; the wettest station decides
        stations = _sensors_in(field.field_id, sensors, "weather")
        rain_mm = 0.0
        if now is not None:
            since = now - timedelta(hours=RAIN_LOOKBACK_HOURS)
            for station in stations:
                total = sum(r["value"] for r in by_sensor.get(station.sensor_id, [])
                            if validators.parse_timestamp(r["timestamp"]) > since)
                rain_mm = max(rain_mm, total)
        rain = bool(stations) and stations[0].check(rain_mm) == "rain"

        if moisture is None:
            if not soil:
                decision, reason = "NO DATA", "no soil sensor in this field"
            elif any(s.sensor_id in stuck for s in soil):
                decision, reason = "CHECK SENSOR", "soil sensor is stuck, reading cannot be trusted"
            else:
                decision, reason = "NO DATA", "no readings yet, run simulate first"
        else:
            status = working[0].check(moisture, field=field)  # same rule for every soil sensor
            if status == "dry" and rain:
                decision, reason = "SKIP", f"dry but {rain_mm:g} mm rain in the last {RAIN_LOOKBACK_HOURS} h"
            elif status == "dry":
                decision, reason = "WATER", f"moisture {moisture:g}% is below minimum {field.min_moisture:g}%"
            elif status == "wet":
                decision, reason = "SKIP", f"moisture {moisture:g}% is above maximum {field.max_moisture:g}%"
            else:
                decision, reason = "SKIP", "moisture within range"

        rows.append({
            "field_id": field.field_id,
            "crop": field.crop,
            "moisture": moisture,
            "min_moisture": field.min_moisture,
            "max_moisture": field.max_moisture,
            "rain_mm": round(rain_mm, 1),
            "decision": decision,
            "water_l": round(field.area_m2 * LITERS_PER_M2_PER_DAY, 1) if decision == "WATER" else 0.0,
            "reason": reason,
            "last_reading": last_reading,
        })
    return rows


# ---------- report 2: leaks, stuck sensors, dry and wet fields ----------

def _alert(severity: str, kind: str, sensor: Sensor, since: str, last_seen: str,
           value: float, message: str) -> dict:
    """Build one alert row. Every alert has the same keys, so the CSV export works."""
    return {
        "severity": severity,
        "type": kind,
        "field_id": sensor.field_id,
        "sensor_id": sensor.sensor_id,
        "since": since,
        "last_seen": last_seen,
        "value": value,
        "message": message,
    }


def alerts(data: dict) -> list[dict]:
    """Every active problem, most serious first: leaks, stuck sensors, dry and wet soil."""
    fields, sensors, by_sensor = _prepare(data)
    field_lookup = {f.field_id: f for f in fields}
    stuck = _stuck_sensors(sensors, by_sensor)
    found = []

    for sensor_id, sensor in sensors.items():
        readings = by_sensor.get(sensor_id, [])
        if not readings:
            continue
        field = field_lookup.get(sensor.field_id)

        if sensor.kind == "flow":
            leaks = [r for r in readings if sensor.check(r["value"], hour=_hour(r)) == "leak"]
            if leaks:
                lost = round(sum(r["value"] for r in leaks), 1)
                found.append(_alert(
                    "HIGH", "leak", sensor, leaks[0]["timestamp"], leaks[-1]["timestamp"], lost,
                    f"water flowing at night: {len(leaks)} reading(s), {lost:g} L lost",
                ))

        elif sensor.kind == "soil":
            if sensor_id in stuck:
                run = _stuck_run(readings)
                value = readings[-1]["value"]
                found.append(_alert(
                    "MEDIUM", "stuck", sensor, readings[-run]["timestamp"], readings[-1]["timestamp"], value,
                    f"same value {value:g}% for the last {run} readings, check the sensor",
                ))
                continue  # a stuck value says nothing about the soil, so no dry/wet alert
            latest = readings[-1]
            status = sensor.check(latest["value"], field=field)
            if status == "dry":
                limit = field.min_moisture if field else None
                found.append(_alert(
                    "MEDIUM", "dry", sensor, latest["timestamp"], latest["timestamp"], latest["value"],
                    f"soil at {latest['value']:g}%, below minimum {limit:g}%" if limit is not None
                    else f"soil at {latest['value']:g}%, very dry",
                ))
            elif status == "wet":
                found.append(_alert(
                    "LOW", "wet", sensor, latest["timestamp"], latest["timestamp"], latest["value"],
                    f"soil at {latest['value']:g}%, above maximum, possible overwatering",
                ))

    return sorted(found, key=lambda a: (SEVERITY_ORDER[a["severity"]], a["field_id"], a["sensor_id"]))


# ---------- report 3: litres saved against a fixed schedule ----------

def savings(data: dict) -> list[dict]:
    """Litres used per field against the fixed daily schedule, best saver first.

    baseline = area x 5 L/m2 x number of days in the data
    saved    = baseline - litres measured by the field's flow meters (leaks included)
    """
    fields, sensors, by_sensor = _prepare(data)
    all_readings = [r for readings in by_sensor.values() for r in readings]
    dates = sorted({r["timestamp"][:10] for r in all_readings})  # distinct days in the data
    days = len(dates)
    rows = []

    for field in fields:
        meters = _sensors_in(field.field_id, sensors, "flow")
        flow = [r for m in meters for r in by_sensor.get(m.sensor_id, [])]
        used = round(sum((r["value"] for r in flow), 0.0), 1)
        leaked = round(sum((r["value"] for m in meters for r in by_sensor.get(m.sensor_id, [])
                            if m.check(r["value"], hour=_hour(r)) == "leak"), 0.0), 1)
        baseline = round(field.area_m2 * LITERS_PER_M2_PER_DAY * days, 1)

        if not meters:
            saved, saved_pct, avg_day = None, None, None
            note = "no flow meter, usage unknown"
        else:
            saved = round(baseline - used, 1)
            saved_pct = round(saved / baseline * 100, 1) if baseline else 0.0
            daily_totals = [sum(r["value"] for r in flow if r["timestamp"].startswith(day)) for day in dates]
            avg_day = round(statistics.mean(daily_totals), 1) if daily_totals else 0.0
            note = "used more than the schedule" if saved < 0 else ""

        rows.append({
            "rank": 0,
            "field_id": field.field_id,
            "crop": field.crop,
            "days": days,
            "baseline_l": baseline,
            "used_l": used,
            "avg_day_l": avg_day,
            "leaked_l": leaked,
            "saved_l": saved,
            "saved_pct": saved_pct,
            "note": note,
        })

    # fields without a flow meter go last; the rest by litres saved, highest first
    rows.sort(key=lambda r: (r["saved_l"] is None, -(r["saved_l"] or 0)))
    for position, row in enumerate(rows, start=1):
        row["rank"] = position
    return rows


def savings_chart(data: dict) -> list[str]:
    """Savings as terminal bar chart lines, longest bar = most litres saved.

    e.g. 'F-02 Olive        ██████████████████████████████   4715 L  (39.3%)'
    """
    rows = savings(data)
    best = max((r["saved_l"] for r in rows if r["saved_l"] is not None), default=0)
    lines = []
    for row in rows:
        label = f"{row['field_id']} {row['crop']:<12}"
        if row["saved_l"] is None:
            lines.append(f"{label} (no flow meter)")
        elif row["saved_l"] <= 0:
            lines.append(f"{label} {'':<{CHART_WIDTH}} {row['saved_l']:>8g} L  over schedule")
        else:
            bar = "█" * max(1, round(row["saved_l"] / best * CHART_WIDTH))
            lines.append(f"{label} {bar:<{CHART_WIDTH}} {row['saved_l']:>8g} L  ({row['saved_pct']:g}%)")
    return lines


# ---------- dashboard and search (so main.py does not compute) ----------

def dashboard(data: dict) -> list[dict]:
    """One numbered row per field: moisture, water/skip, number of alerts, litres saved."""
    advice = recommend(data)
    alert_count = {}
    for alert in alerts(data):
        alert_count[alert["field_id"]] = alert_count.get(alert["field_id"], 0) + 1
    saved = {row["field_id"]: row["saved_l"] for row in savings(data)}

    return [
        {
            "no": number,
            "field_id": row["field_id"],
            "crop": row["crop"],
            "moisture": row["moisture"],
            "decision": row["decision"],
            "alerts": alert_count.get(row["field_id"], 0),
            "saved_l": saved.get(row["field_id"]),
        }
        for number, row in enumerate(advice, start=1)
    ]


def search(data: dict, what: str, kind: str | None = None, field_id: str | None = None) -> list[dict]:
    """Fields or sensors that match the filters, used by the list command.

    what is "fields" or "sensors"; kind (soil / flow / weather) only applies to
    sensors; field_id keeps items in that field (weather stations marked ALL
    are included for every field).
    """
    fields, sensors, _ = _prepare(data)
    kind = validators.validate_kind(kind) if kind else None
    field_id = validators.validate_field_id(field_id) if field_id else None

    if what == "fields":
        return [f.to_dict() for f in sorted(fields, key=lambda f: f.field_id)
                if field_id is None or f.field_id == field_id]
    if what == "sensors":
        return [s.to_dict() for s in sorted(sensors.values(), key=lambda s: s.sensor_id)
                if (kind is None or s.kind == kind)
                and (field_id is None or s.field_id in (field_id, validators.ALL_FIELDS))]
    raise ValueError(f"cannot list '{what}' (use fields or sensors)")
