# AquaSave

For small farmers who water on a fixed schedule and waste water as a result, AquaSave reads sensor data for each field and decides whether to water or skip, so they can save water and catch leaks early without guessing.

## Team

- Zaid AbdelQader: project setup, storage, command-line interface, simulator, sample data
- Akshay Iyer: models, validators, reports, tests

## Data contract (shared by all layers)

```json
{
  "fields":   [{"field_id": "F-01", "crop": "Tomato", "area_m2": 500, "min_moisture": 25, "max_moisture": 40}],
  "sensors":  [{"kind": "soil", "sensor_id": "SM-001", "field_id": "F-01"}],
  "readings": [{"sensor_id": "SM-001", "timestamp": "2026-12-01 08:00", "value": 22.5}]
}
```

| Sensor kind | ID format | field_id | Reading value |
|---|---|---|---|
| soil | SM-001 | F-01 | soil moisture in % (0 to 100) |
| flow | FM-001 | F-01 | litres measured since the previous reading |
| weather | WS-001 | ALL or F-01 | rainfall in mm since the previous reading |

Timestamps use `YYYY-MM-DD HH:MM`. Watering is scheduled in the morning, so any flow above 1 L between 22:00 and 04:59 is treated as a leak. A soil sensor that repeats the same value 6 times in a row is treated as stuck. The fixed schedule we compare against uses 5 L per m2 per day.

## Running the tests

```bash
uv run python -m unittest discover -s tests
```

## Requirements map

| Requirement | Where |
|---|---|
| Type hints and docstrings | every function in `models.py`, `validators.py`, `reports.py` |
| Never crashes on bad input, specific exceptions | `validators.py` raises `ValueError` with a clear message (`validate_number()`, `validate_reading()`, ...); `reports.py` → `_prepare()` skips bad readings |
| Dict used as a lookup | `models.py` → `SENSOR_CLASSES` used by `Sensor.from_dict()`; `reports.py` → `alerts()` (`field_lookup`) |
| Set | `reports.py` → `_stuck_sensors()` (one unique value = stuck); `validators.py` → `clean_readings()` (duplicate readings) |
| Nested structure | the data file (dict of lists of dicts); `reports.py` → `_prepare()` builds a dict of lists of readings per sensor |
| Comprehension | `reports.py` → `dashboard()`, `search()`, `_sensors_in()` |
| `sorted(..., key=lambda ...)` | `reports.py` → `alerts()` (by severity), `recommend()` (by field) |
| `enumerate()` | `reports.py` → `savings()` (rank), `dashboard()` (row number); `validators.py` → `clean_readings()` (row number) |
| Regular expressions | `validators.py` → `validate_sensor_id()`, `validate_field_id()`, `parse_timestamp()`, `clean_crop()` |
| String normalisation | `validators.py` → `clean_text()` (strip, lower), `clean_crop()` (title), `clean_id()` (upper) |
| Two classes with `__init__`, `__str__`, `to_dict()` / `from_dict()` | `models.py` → `Field`, `Sensor` |
| Base class and subclasses, `super()` | `models.py` → `SoilMoistureSensor`, `FlowMeter`, `WeatherStation` extend `Sensor` |
| Overridden method called polymorphically | `models.py` → `check()` in each subclass; called the same way in `reports.py` → `recommend()` and `alerts()` |
| `@classmethod` / `@staticmethod` | `models.py` → `Sensor.from_dict()` picks the subclass from `kind`; `Sensor.is_valid_id()` |
| Reports (at least two) | `reports.py` → `recommend()`, `alerts()`, `savings()` |
| List and search with a filter | `reports.py` → `search()` (by kind and field) |
| JSON store, missing or corrupted file | `storage.py` → (Part B) |
| CSV export with `csv.DictWriter` | `storage.py` → (Part B) |
| argparse, at least 5 subcommands, pathlib | `main.py` → `build_parser()` (Part B) |
| Timestamped backup | `storage.py` → (Part B) |
| Separate layers, main does not compute | `main.py` only calls `storage` and `reports`; all calculations live in `reports.py` |

### Extra credit

| Item | Where |
|---|---|
| Unit tests | `tests/` → 38 `unittest` tests for validators, models and reports |
| Messy data cleaning report | `validators.py` → `clean_readings()` returns rows read, fixed, rejected and duplicates removed |
| `statistics` module | `reports.py` → `recommend()` (mean moisture), `savings()` (mean litres per day) |
| ASCII chart | `reports.py` → `savings_chart()` |

## Use of AI tools

We used Claude (Anthropic) as a coding assistant to plan the structure, review our code and suggest test cases. Every line was reviewed by the team and we can explain all of it.
