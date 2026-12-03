"""Input checks and cleaning for AquaSave.

Every value that comes from the user, the simulator or a file goes through
here before it is stored. Bad input raises ValueError with a clear message,
so main.py can catch it and print the message instead of crashing.
"""

import re
from datetime import datetime

# ID formats agreed in the JSON contract
SENSOR_ID_PATTERN = re.compile(r"^(SM|FM|WS)-\d{3}$")
FIELD_ID_PATTERN = re.compile(r"^F-\d{2}$")
TIMESTAMP_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")
TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M"

# Other ways a timestamp may be written in a messy CSV. They are converted to
# TIMESTAMP_FORMAT, and the row is counted as "fixed" in the cleaning report.
OTHER_TIMESTAMP_FORMATS = ["%Y/%m/%d %H:%M", "%d/%m/%Y %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S"]

# Weather stations cover the whole farm, so they use this instead of a field ID
ALL_FIELDS = "ALL"

# Each sensor kind has its own ID prefix
KIND_PREFIX = {"soil": "SM", "flow": "FM", "weather": "WS"}

# Highest value we accept per kind. Anything above is a spike, not a reading.
#   soil    -> moisture in %
#   flow    -> litres measured since the previous reading
#   weather -> rainfall in mm since the previous reading
MAX_VALUE = {"soil": 100.0, "flow": 50000.0, "weather": 300.0}


def clean_text(text: object) -> str:
    """Trim spaces and lower-case a piece of text."""
    if text is None:
        raise ValueError("text is missing")
    return str(text).strip().lower()


def clean_crop(crop: object) -> str:
    """Return a tidy crop name, e.g. '  CHERRY tomato ' -> 'Cherry Tomato'."""
    crop = clean_text(crop)
    if not crop:
        raise ValueError("crop name cannot be empty")
    if not re.fullmatch(r"[a-z ]+", crop):
        raise ValueError(f"crop name '{crop}' should only contain letters and spaces")
    return " ".join(crop.split()).title()


def clean_id(item_id: object) -> str:
    """Normalise an ID typed by the user: ' sm-001 ' -> 'SM-001'."""
    if item_id is None:
        raise ValueError("ID is missing")
    return str(item_id).strip().upper()


def is_valid_sensor_id(sensor_id: object) -> bool:
    """True if the text looks like SM-001, FM-001 or WS-001."""
    return bool(SENSOR_ID_PATTERN.match(str(sensor_id)))


def is_valid_field_id(field_id: object) -> bool:
    """True if the text looks like F-01."""
    return bool(FIELD_ID_PATTERN.match(str(field_id)))


def validate_kind(kind: object) -> str:
    """Return the cleaned sensor kind, or raise ValueError if it is not soil, flow or weather."""
    kind = clean_text(kind)
    if kind not in KIND_PREFIX:
        raise ValueError(f"unknown sensor kind '{kind}' (use soil, flow or weather)")
    return kind


def validate_sensor_id(sensor_id: object, kind: str | None = None) -> str:
    """Clean a sensor ID, check its format and (optionally) that the prefix fits the kind."""
    sensor_id = clean_id(sensor_id)
    if not is_valid_sensor_id(sensor_id):
        raise ValueError(f"invalid sensor ID '{sensor_id}' (expected SM-001, FM-001 or WS-001)")
    if kind is not None:
        kind = validate_kind(kind)
        prefix = KIND_PREFIX[kind]
        if not sensor_id.startswith(prefix + "-"):
            raise ValueError(f"a {kind} sensor ID must start with '{prefix}-', got '{sensor_id}'")
    return sensor_id


def validate_field_id(field_id: object, allow_all: bool = False) -> str:
    """Clean a field ID and check it looks like F-01. 'ALL' is allowed for weather stations."""
    field_id = clean_id(field_id)
    if allow_all and field_id == ALL_FIELDS:
        return field_id
    if not is_valid_field_id(field_id):
        raise ValueError(f"invalid field ID '{field_id}' (expected format F-01)")
    return field_id


def parse_timestamp(text: object) -> datetime:
    """Turn '2026-12-01 08:00' into a datetime.

    A few other common formats (2026/12/01 08:00, 01/12/2026 08:00, ...) are
    accepted too. Wrong formats and impossible dates raise ValueError.
    """
    if text is None:
        raise ValueError("timestamp is missing")
    text = str(text).strip()
    if TIMESTAMP_PATTERN.match(text):
        try:
            return datetime.strptime(text, TIMESTAMP_FORMAT)
        except ValueError:
            # the regex lets through things like 2026-13-45, strptime catches them
            raise ValueError(f"'{text}' is not a real date/time") from None
    for fmt in OTHER_TIMESTAMP_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise ValueError(f"invalid timestamp '{text}' (expected YYYY-MM-DD HH:MM)")


def format_timestamp(moment: datetime) -> str:
    """Write a datetime in the format used everywhere in the data file."""
    return moment.strftime(TIMESTAMP_FORMAT)


def validate_number(value: object, name: str, minimum: float = 0.0, maximum: float | None = None) -> float:
    """Convert to float and check the range. Used for areas, moisture limits and readings.

    A decimal comma ('22,5') is accepted, since it is common in Spanish CSV files.
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ValueError(f"{name} is missing")
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a number")
    if isinstance(value, str):
        value = value.strip().replace(",", ".")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number, got '{value}'") from None
    if number != number or number in (float("inf"), float("-inf")):
        raise ValueError(f"{name} must be a real number")
    if number < minimum:
        raise ValueError(f"{name} cannot be below {minimum:g} (got {number:g})")
    if maximum is not None and number > maximum:
        raise ValueError(f"{name} cannot be above {maximum:g} (got {number:g})")
    return number


def validate_value(value: object, kind: str) -> float:
    """Reject missing, negative or spiking sensor values for this kind of sensor."""
    kind = validate_kind(kind)
    return validate_number(value, f"{kind} reading", 0.0, MAX_VALUE[kind])


def validate_reading(reading: object, kind: str) -> dict:
    """Check one reading dict and return a cleaned copy.

    {"sensor_id": " sm-001", "timestamp": "2026/12/01 08:00", "value": "22,5"}
    -> {"sensor_id": "SM-001", "timestamp": "2026-12-01 08:00", "value": 22.5}
    """
    if not isinstance(reading, dict):
        raise ValueError("a reading must be a dict with sensor_id, timestamp and value")
    sensor_id = validate_sensor_id(reading.get("sensor_id"), kind)
    timestamp = format_timestamp(parse_timestamp(reading.get("timestamp")))
    value = validate_value(reading.get("value"), kind)
    return {"sensor_id": sensor_id, "timestamp": timestamp, "value": round(value, 2)}


def _was_fixed(raw: dict, clean: dict) -> bool:
    """True if cleaning had to change the text of the row (ID, timestamp or number format)."""
    raw_value = str(raw.get("value"))
    return (str(raw.get("sensor_id")) != clean["sensor_id"]
            or str(raw.get("timestamp")) != clean["timestamp"]
            or raw_value != raw_value.strip()
            or "," in raw_value)


def clean_readings(rows: list, kinds: dict[str, str]) -> tuple[list[dict], dict]:
    """Clean a batch of readings, e.g. the rows of an imported CSV.

    kinds maps each known sensor_id to its kind ("soil", "flow" or "weather").
    Returns the clean readings (first copy kept when a sensor has two readings
    at the same time) and a cleaning report:
        {"read": 216, "fixed": 3, "rejected": 2, "duplicates": 1, "problems": [...]}
    """
    report = {"read": 0, "fixed": 0, "rejected": 0, "duplicates": 0, "problems": []}
    seen = set()  # (sensor_id, timestamp) pairs already kept
    clean = []

    for row_number, raw in enumerate(rows, start=1):
        report["read"] += 1
        try:
            if not isinstance(raw, dict):
                raise ValueError("not a reading record")
            sensor_id = clean_id(raw.get("sensor_id"))
            if sensor_id not in kinds:
                raise ValueError(f"unknown sensor '{sensor_id}'")
            reading = validate_reading(raw, kinds[sensor_id])
        except ValueError as error:
            report["rejected"] += 1
            report["problems"].append(f"row {row_number}: {error}")
            continue

        key = (reading["sensor_id"], reading["timestamp"])
        if key in seen:
            report["duplicates"] += 1
            continue
        seen.add(key)
        if _was_fixed(raw, reading):
            report["fixed"] += 1
        clean.append(reading)

    return clean, report
