"""Storage layer: the only module that reads or writes files.

Data shape (agreed with Person A):
{"fields": [...], "sensors": [...], "readings": [...]}
"""

import csv
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

DATA_FILE = Path("data/records.json")
BACKUP_DIR = Path("data/backups")
EXPORT_DIR = Path("exports")
SECTIONS = ("fields", "sensors", "readings")


def empty_data() -> dict:
    """Return a fresh, empty data structure."""
    return {section: [] for section in SECTIONS}


def load() -> dict:
    """Load all data; a missing file just means nothing has been added yet."""
    if not DATA_FILE.exists():
        return empty_data()
    try:
        data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        # stop instead of overwriting the user's data with an empty file
        sys.exit(f"Error: {DATA_FILE} is corrupted. Restore a copy from {BACKUP_DIR}/.")
    if not isinstance(data, dict):
        sys.exit(f"Error: {DATA_FILE} has the wrong format (expected an object).")
    for section in SECTIONS:          # tolerate a file that is missing a section
        data.setdefault(section, [])
    return data


def save(data: dict) -> None:
    """Write all data to the JSON file (called after every change)."""
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def backup() -> Path:
    """Copy the data file to data/backups/ with a timestamp in its name."""
    if not DATA_FILE.exists():
        raise FileNotFoundError("Nothing to back up yet: add a field first.")
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = BACKUP_DIR / f"records_{stamp}.json"
    shutil.copy2(DATA_FILE, target)
    return target


def export_csv(rows: list[dict], name: str) -> Path:
    """Write a list of dicts to exports/<name>_<timestamp>.csv and return the path."""
    if not rows:
        raise ValueError(f"Nothing to export for '{name}'.")
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = EXPORT_DIR / f"{name}_{stamp}.csv"
    with target.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return target