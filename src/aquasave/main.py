"""AquaSave command-line entry point.

main.py only coordinates: parse the command, call the right layer, print the result.
No calculations happen here.
"""

import argparse

SENSOR_KINDS = ["soil", "flow", "water", "weather"]
REPORTS = ["recommend", "alerts", "savings"]

def build_parser() -> argparse.ArgumentParser:

    """Declare every subcommand, its arguments and its help text."""

    parser = argparse.ArgumentParser(

        prog="aquasave", description="AquaSave command-line interface, Water only when the soil needs it, and catch leaks early."
    ) 

    sub =  parser.add_subparsers(dest="subcommand", required=True)

    #create subcommands and their arguments

    add_field = sub.add_parser("add-field", help="add a field (crop, area, moisture limits)")
    add_field.add_argument("field_id", help="field ID, e.g. F-01")
    add_field.add_argument("--crop", required=True, help="crop name, (ex) tomato")
    add_field.add_argument("--area", type=float, required=True, help="area in m2")
    add_field.add_argument("--min", type=float, required=True, dest="min_moisture",
                           help="minimum soil moisture in %%")
    add_field.add_argument("--max", type=float, required=True, dest="max_moisture",
                           help="maximum soil moisture in %%")

    add_sensor = sub.add_parser("add-sensor", help="add a sensor to a field")
    add_sensor.add_argument("sensor_id", help="sensor ID, e.g. SM-001, FM-001, WS-001")
    add_sensor.add_argument("--kind", choices=SENSOR_KINDS, required=True, help="type of sensor")
    add_sensor.add_argument("--field", required=True, help="field ID it belongs to (ALL for weather)")

    #list and search

    list_cmd = sub.add_parser("list", help="list fields or sensors, with optional filters")
    list_cmd.add_argument("what", choices=["fields", "sensors"], help="what to list")
    list_cmd.add_argument("--kind", choices=SENSOR_KINDS, help="only sensors of this kind")
    list_cmd.add_argument("--field", help="only items in this field")

    #update and delete

    update = sub.add_parser("update", help="change a field or a sensor")
    update.add_argument("item_id", help="ID of the field or sensor to change")
    update.add_argument("--crop", help="new crop (fields)")
    update.add_argument("--area", type=float, help="new area in m2 (fields)")
    update.add_argument("--min", type=float, dest="min_moisture", help="new minimum moisture (fields)")
    update.add_argument("--max", type=float, dest="max_moisture", help="new maximum moisture (fields)")
    update.add_argument("--field", help="move the sensor to another field (sensors)")

    delete = sub.add_parser("delete", help="delete a field or a sensor")
    delete.add_argument("item_id", help="ID of the field or sensor to delete")

    #readings and reports

    simulate = sub.add_parser("simulate", help="generate sensor readings (with injected faults)")
    simulate.add_argument("--hours", type=int, default=24, help="hours of readings to generate (default 24)")

    sub.add_parser("dashboard", help="one row per field: moisture, water/skip, alerts, liters saved")
    sub.add_parser("recommend", help="water or skip, for each field")
    sub.add_parser("alerts", help="leaks, stuck sensors and dry fields")
    sub.add_parser("savings", help="liters saved against a fixed watering schedule")

    #files

    export = sub.add_parser("export", help="export readings or a report to CSV")
    export.add_argument("what", choices=["readings", *REPORTS], help="what to export")

    sub.add_parser("backup", help="copy the data file with a timestamp")

    return parser


def main() -> None:
    """Parse the command line and run the matching command."""
    args = build_parser().parse_args()

    # load data with storage.load(), call the right layer, save, print.
    print(f"TODO: '{args.command}' is not implemented yet. Arguments: {vars(args)}")


if __name__ == "__main__":
    main()

