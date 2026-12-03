"""Build data/sample.json from the synthetic CSVs in data/raw/.

Run once:  uv run python scripts/make_sample.py
"""

import csv
import json
from pathlib import Path

RAW_DIR = Path("data/raw")
SAMPLE_FILE = Path("data/sample.json")
FLOW_MINUTES = 60  # CSV flow is in L/min; the app stores litres per reading


def read_csv(path: Path) -> list[dict]:
    """Read a CSV file into a list of dicts."""
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def build_sample() -> dict:
    """Turn the two CSVs into the {fields, sensors, readings} structure."""
    field_rows = read_csv(RAW_DIR / "aquasave_fields.csv")
    reading_rows = read_csv(RAW_DIR / "aquasave_readings.csv")

    fields = [
        {
            "field_id": row["field_id"],
            "crop": row["crop"],
            "area_m2": float(row["area_m2"]),
            "min_moisture": float(row["min_moisture"]),
            "max_moisture": float(row["max_moisture"]),
        }
        for row in field_rows
    ]

    # a set removes duplicates: each sensor appears in many readings
    unique_sensors = {(r["sensor_id"], r["sensor_kind"], r["field_id"]) for r in reading_rows}
    sensors = [
        {"kind": kind, "sensor_id": sensor_id, "field_id": field_id}
        for sensor_id, kind, field_id in sorted(unique_sensors)
    ]

    readings = []
    for row in reading_rows:
        value = float(row["value"])
        if row["sensor_kind"] == "flow":
            value = round(value * FLOW_MINUTES, 1)  # L/min -> litres in this reading
        readings.append({"sensor_id": row["sensor_id"], "timestamp": row["timestamp"], "value": value})

    return {"fields": fields, "sensors": sensors, "readings": readings}


def main() -> None:
    """Build the sample and write it to data/sample.json."""
    data = build_sample()
    SAMPLE_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"Wrote {SAMPLE_FILE}: {len(data['fields'])} fields, "
          f"{len(data['sensors'])} sensors, {len(data['readings'])} readings")


if __name__ == "__main__":
    main()
