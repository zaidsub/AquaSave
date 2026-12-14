"""AquaSave command-line entry point.

main.py only coordinates: parse the command, load the data, call the right
layer (models, reports, simulator, storage), save, and print the result.
"""

import argparse
import sys

from aquasave import reports, simulator, storage, validators, weather
from aquasave.models import Field, Sensor

SENSOR_KINDS = ["soil", "flow", "weather"]
REPORTS = {"recommend": reports.recommend, "alerts": reports.alerts, "savings": reports.savings}


def build_parser() -> argparse.ArgumentParser:
    """Declare every subcommand, its arguments and its help text."""
    parser = argparse.ArgumentParser(
        prog="aquasave",
        description="Water only when the soil needs it, and catch leaks early.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # --- Create -------------------------------------------------------
    add_field = sub.add_parser("add-field", help="add a field (crop, area, moisture limits)")
    add_field.add_argument("field_id", help="field ID, e.g. F-01")
    add_field.add_argument("--crop", required=True, help="crop name, e.g. tomato")
    add_field.add_argument("--area", type=float, required=True, help="area in m2")
    add_field.add_argument("--min", type=float, required=True, dest="min_moisture",
                           help="minimum soil moisture in %%")
    add_field.add_argument("--max", type=float, required=True, dest="max_moisture",
                           help="maximum soil moisture in %%")

    add_sensor = sub.add_parser("add-sensor", help="add a sensor to a field")
    add_sensor.add_argument("sensor_id", help="sensor ID, e.g. SM-001, FM-001, WS-001")
    add_sensor.add_argument("--kind", choices=SENSOR_KINDS, required=True, help="type of sensor")
    add_sensor.add_argument("--field", required=True, help="field ID it belongs to (ALL for weather)")

    # --- List / search ------------------------------------------------
    list_cmd = sub.add_parser("list", help="list fields or sensors, with optional filters")
    list_cmd.add_argument("what", choices=["fields", "sensors"], help="what to list")
    list_cmd.add_argument("--kind", choices=SENSOR_KINDS, help="only sensors of this kind")
    list_cmd.add_argument("--field", help="only items in this field")

    # --- Update / delete ----------------------------------------------
    update = sub.add_parser("update", help="change a field or a sensor")
    update.add_argument("item_id", help="ID of the field or sensor to change")
    update.add_argument("--crop", help="new crop (fields)")
    update.add_argument("--area", type=float, help="new area in m2 (fields)")
    update.add_argument("--min", type=float, dest="min_moisture", help="new minimum moisture (fields)")
    update.add_argument("--max", type=float, dest="max_moisture", help="new maximum moisture (fields)")
    update.add_argument("--field", help="move the sensor to another field (sensors)")

    delete = sub.add_parser("delete", help="delete a field or a sensor")
    delete.add_argument("item_id", help="ID of the field or sensor to delete")

    # --- Readings and reports -----------------------------------------
    simulate = sub.add_parser("simulate", help="generate sensor readings (with injected faults)")
    simulate.add_argument("--hours", type=int, default=24,
                          help="hours of readings to generate (default 24, at least 24 unless --no-faults)")
    simulate.add_argument("--no-faults", action="store_true", help="do not inject a leak or a stuck sensor")
    simulate.add_argument("--seed", type=int, help="random seed: the same seed gives the same readings and faults")

    sub.add_parser("dashboard", help="one row per field: moisture, water/skip, alerts, liters saved")
    sub.add_parser("recommend", help="water or skip, for each field")
    sub.add_parser("alerts", help="leaks, stuck sensors and dry fields")
    sub.add_parser("savings", help="liters saved against a fixed watering schedule")

    live = sub.add_parser("weather", help="live rain from the Open-Meteo API (needs internet)")
    live.add_argument("--lat", type=float, default=weather.DEFAULT_LAT, help="farm latitude (default Madrid)")
    live.add_argument("--lon", type=float, default=weather.DEFAULT_LON, help="farm longitude (default Madrid)")
    live.add_argument("--save", action="store_true", help="store the last 24 h of rain as weather-station readings")

    # --- Files --------------------------------------------------------
    export = sub.add_parser("export", help="export readings or a report to CSV")
    export.add_argument("what", choices=["readings", *REPORTS], help="what to export")

    sub.add_parser("backup", help="copy the data file with a timestamp")

    return parser


# ---------- printing helpers ----------

def print_table(rows: list[dict]) -> None:
    """Print a list of dicts as an aligned table (None is shown as '-')."""
    if not rows:
        print("Nothing to show.")
        return
    headers = list(rows[0].keys())
    cells = [["-" if row[h] is None else str(row[h]) for h in headers] for row in rows]
    widths = [max(len(h), *(len(line[i]) for line in cells)) for i, h in enumerate(headers)]
    print("  ".join(h.upper().ljust(w) for h, w in zip(headers, widths)))
    print("  ".join("-" * w for w in widths))
    for line in cells:
        print("  ".join(cell.ljust(w) for cell, w in zip(line, widths)))


def index_of(records: list[dict], key: str, item_id: str) -> int:
    """Position of the record whose `key` equals item_id. Raises KeyError if missing."""
    positions = {record[key]: i for i, record in enumerate(records)}   # dict used as a lookup
    if item_id not in positions:
        raise KeyError(f"'{item_id}' does not exist")
    return positions[item_id]


# ---------- one function per command ----------

def cmd_add_field(data: dict, args: argparse.Namespace) -> None:
    """Validate a new field (Field does the checks) and save it."""
    field = Field(args.field_id, args.crop, args.area, args.min_moisture, args.max_moisture)
    if field.field_id in {f["field_id"] for f in data["fields"]}:
        raise ValueError(f"field {field.field_id} already exists")
    data["fields"].append(field.to_dict())
    storage.save(data)
    print(f"Added field: {field}")


def cmd_add_sensor(data: dict, args: argparse.Namespace) -> None:
    """Validate a new sensor (Sensor.from_dict picks the subclass) and save it."""
    sensor = Sensor.from_dict({"kind": args.kind, "sensor_id": args.sensor_id, "field_id": args.field})
    if sensor.sensor_id in {s["sensor_id"] for s in data["sensors"]}:
        raise ValueError(f"sensor {sensor.sensor_id} already exists")
    if sensor.field_id != validators.ALL_FIELDS:
        index_of(data["fields"], "field_id", sensor.field_id)   # the field must exist
    data["sensors"].append(sensor.to_dict())
    storage.save(data)
    print(f"Added sensor: {sensor}")


def cmd_list(data: dict, args: argparse.Namespace) -> None:
    """List fields or sensors with the optional filters."""
    print_table(reports.search(data, args.what, args.kind, args.field))


def cmd_update(data: dict, args: argparse.Namespace) -> None:
    """Change a field (crop, area, limits) or move a sensor to another field."""
    item_id = validators.clean_id(args.item_id)
    if validators.is_valid_field_id(item_id):
        i = index_of(data["fields"], "field_id", item_id)
        field = Field.from_dict(data["fields"][i])
        field.update(args.crop, args.area, args.min_moisture, args.max_moisture)
        data["fields"][i] = field.to_dict()
        print(f"Updated field: {field}")
    elif validators.is_valid_sensor_id(item_id):
        if args.field is None:
            raise ValueError("use --field to move a sensor to another field")
        i = index_of(data["sensors"], "sensor_id", item_id)
        sensor = Sensor.from_dict({**data["sensors"][i], "field_id": args.field})
        if sensor.field_id != validators.ALL_FIELDS:
            index_of(data["fields"], "field_id", sensor.field_id)
        data["sensors"][i] = sensor.to_dict()
        print(f"Updated sensor: {sensor}")
    else:
        raise ValueError(f"'{item_id}' is not a field ID (F-01) or a sensor ID (SM-001)")
    storage.save(data)


def cmd_delete(data: dict, args: argparse.Namespace) -> None:
    """Delete a field (only if it has no sensors) or a sensor and its readings."""
    item_id = validators.clean_id(args.item_id)
    if validators.is_valid_field_id(item_id):
        i = index_of(data["fields"], "field_id", item_id)
        if any(s["field_id"] == item_id for s in data["sensors"]):
            raise ValueError(f"field {item_id} still has sensors: delete them first")
        data["fields"].pop(i)
    else:
        i = index_of(data["sensors"], "sensor_id", item_id)
        data["sensors"].pop(i)
        data["readings"] = [r for r in data["readings"] if r["sensor_id"] != item_id]
    storage.save(data)
    print(f"Deleted {item_id}.")


def cmd_simulate(data: dict, args: argparse.Namespace) -> None:
    """Generate new readings and add them to the data file."""
    new_readings, faults = simulator.simulate(data, args.hours, faults=not args.no_faults, seed=args.seed)
    data["readings"].extend(new_readings)
    storage.save(data)
    print(f"Added {len(new_readings)} readings "
          f"({new_readings[0]['timestamp']} to {new_readings[-1]['timestamp']}).")
    if faults:
        injected = ", ".join(f"{kind} on {sensor_id}" for kind, sensor_id in faults.items())
        print(f"Injected faults: {injected}. Run `aquasave alerts` to see them detected.")


def cmd_dashboard(data: dict, args: argparse.Namespace) -> None:
    """One row per field, then the savings chart."""
    print_table(reports.dashboard(data))
    print()
    print("\n".join(reports.savings_chart(data)))


def cmd_report(data: dict, args: argparse.Namespace) -> None:
    """Print recommend, alerts or savings (the report is chosen by the command name)."""
    print_table(REPORTS[args.command](data))

def cmd_weather(data: dict, args: argparse.Namespace) -> None:
    """Show live rain from the API and, with --save, store it as weather-station readings."""
    hourly = weather.fetch_hourly_rain(args.lat, args.lon)
    print_table([weather.rain_summary(hourly)])
    if not args.save:
        return
    stations = [s["sensor_id"] for s in data["sensors"] if s["kind"] == "weather"]
    if not stations:
        raise ValueError("add a weather station first: aquasave add-sensor WS-001 --kind weather --field ALL")
    existing = {(r["sensor_id"], r["timestamp"]) for r in data["readings"]}
    new_readings = [r for r in weather.to_readings(hourly, stations[0])
                    if (r["sensor_id"], r["timestamp"]) not in existing]
    data["readings"].extend(new_readings)
    storage.save(data)
    print(f"Saved {len(new_readings)} live rain readings for {stations[0]}.")    


def cmd_export(data: dict, args: argparse.Namespace) -> None:
    """Export the readings or a report to a CSV file."""
    rows = data["readings"] if args.what == "readings" else REPORTS[args.what](data)
    print(f"Exported to {storage.export_csv(rows, args.what)}")


def cmd_backup(data: dict, args: argparse.Namespace) -> None:
    """Copy the data file with a timestamp."""
    print(f"Backup saved to {storage.backup()}")


COMMANDS = {
    "add-field": cmd_add_field,
    "add-sensor": cmd_add_sensor,
    "list": cmd_list,
    "update": cmd_update,
    "delete": cmd_delete,
    "simulate": cmd_simulate,
    "dashboard": cmd_dashboard,
    "recommend": cmd_report,
    "alerts": cmd_report,
    "savings": cmd_report,
    "export": cmd_export,
    "backup": cmd_backup,
    "weather": cmd_weather,
}


def main() -> None:
    """Parse the command line, run the matching command, and turn errors into messages."""
    args = build_parser().parse_args()
    data = storage.load()
    try:
        COMMANDS[args.command](data, args)
    except (ValueError, KeyError, FileNotFoundError, ConnectionError) as error:
        message = error.args[0] if error.args else str(error)
        sys.exit(f"Error: {message}")


if __name__ == "__main__":
    main()
