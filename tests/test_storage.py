"""Tests for storage.py: loading, saving, backups and CSV export.

Every test works in its own temporary folder, so the real data/ and exports/
folders of the project are never touched.
"""

import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aquasave import storage


class StorageTestCase(unittest.TestCase):
    """Point DATA_FILE, BACKUP_DIR and EXPORT_DIR at a temporary folder."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.data_file = self.root / "data" / "records.json"
        self.backup_dir = self.root / "data" / "backups"
        self.export_dir = self.root / "exports"
        patches = [
            mock.patch.object(storage, "DATA_FILE", self.data_file),
            mock.patch.object(storage, "BACKUP_DIR", self.backup_dir),
            mock.patch.object(storage, "EXPORT_DIR", self.export_dir),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self._tmp.cleanup)

    def write_raw(self, text: str) -> None:
        self.data_file.parent.mkdir(parents=True, exist_ok=True)
        self.data_file.write_text(text, encoding="utf-8")


class TestEmptyData(unittest.TestCase):
    def test_has_every_section(self):
        self.assertEqual(storage.empty_data(), {"fields": [], "sensors": [], "readings": []})

    def test_returns_a_new_object_each_time(self):
        first = storage.empty_data()
        first["fields"].append({"field_id": "F-01"})
        self.assertEqual(storage.empty_data()["fields"], [])


class TestLoad(StorageTestCase):
    def test_missing_file_gives_empty_data(self):
        self.assertFalse(self.data_file.exists())
        self.assertEqual(storage.load(), storage.empty_data())

    def test_missing_file_is_not_created_by_load(self):
        storage.load()
        self.assertFalse(self.data_file.exists())

    def test_corrupted_file_stops_with_a_message(self):
        self.write_raw("{this is not json")
        with self.assertRaises(SystemExit) as ctx:
            storage.load()
        self.assertIn("corrupted", str(ctx.exception.code))

    def test_corrupted_file_is_left_untouched(self):
        self.write_raw("{this is not json")
        with self.assertRaises(SystemExit):
            storage.load()
        self.assertEqual(self.data_file.read_text(encoding="utf-8"), "{this is not json")

    def test_wrong_top_level_type_stops_with_a_message(self):
        self.write_raw("[1, 2, 3]")
        with self.assertRaises(SystemExit) as ctx:
            storage.load()
        self.assertIn("wrong format", str(ctx.exception.code))

    def test_missing_sections_are_filled_in(self):
        self.write_raw(json.dumps({"fields": [{"field_id": "F-01"}]}))
        data = storage.load()
        self.assertEqual(data["fields"], [{"field_id": "F-01"}])
        self.assertEqual(data["sensors"], [])
        self.assertEqual(data["readings"], [])


class TestSave(StorageTestCase):
    def test_round_trip(self):
        data = {
            "fields": [{"field_id": "F-01", "crop": "Tomato", "area_m2": 500,
                        "min_moisture": 25, "max_moisture": 40}],
            "sensors": [{"kind": "soil", "sensor_id": "SM-001", "field_id": "F-01"}],
            "readings": [{"sensor_id": "SM-001", "timestamp": "2026-12-01 08:00", "value": 22.5}],
        }
        storage.save(data)
        self.assertEqual(storage.load(), data)

    def test_creates_the_data_folder(self):
        self.assertFalse(self.data_file.parent.exists())
        storage.save(storage.empty_data())
        self.assertTrue(self.data_file.exists())

    def test_file_is_readable_json(self):
        storage.save(storage.empty_data())
        parsed = json.loads(self.data_file.read_text(encoding="utf-8"))
        self.assertEqual(parsed, storage.empty_data())


class TestBackup(StorageTestCase):
    def test_nothing_to_back_up(self):
        with self.assertRaises(FileNotFoundError):
            storage.backup()

    def test_copy_has_the_same_content(self):
        storage.save({"fields": [{"field_id": "F-01"}], "sensors": [], "readings": []})
        target = storage.backup()
        self.assertTrue(target.exists())
        self.assertEqual(target.parent, self.backup_dir)
        self.assertEqual(target.read_text(encoding="utf-8"),
                         self.data_file.read_text(encoding="utf-8"))

    def test_name_has_a_timestamp(self):
        storage.save(storage.empty_data())
        target = storage.backup()
        self.assertRegex(target.name, r"^records_\d{8}_\d{6}\.json$")

    def test_original_file_is_kept(self):
        storage.save(storage.empty_data())
        storage.backup()
        self.assertTrue(self.data_file.exists())


class TestExportCsv(StorageTestCase):
    ROWS = [
        {"sensor_id": "SM-001", "timestamp": "2026-12-01 08:00", "value": 22.5},
        {"sensor_id": "SM-001", "timestamp": "2026-12-01 11:00", "value": 21.0},
    ]

    def test_empty_rows_raise_value_error(self):
        with self.assertRaises(ValueError):
            storage.export_csv([], "readings")
        self.assertFalse(self.export_dir.exists())

    def test_writes_header_and_rows(self):
        target = storage.export_csv(self.ROWS, "readings")
        with target.open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 2)
        self.assertEqual(list(rows[0].keys()), ["sensor_id", "timestamp", "value"])
        self.assertEqual(rows[1]["value"], "21.0")

    def test_name_and_folder(self):
        target = storage.export_csv(self.ROWS, "alerts")
        self.assertEqual(target.parent, self.export_dir)
        self.assertRegex(target.name, r"^alerts_\d{8}_\d{6}\.csv$")

    def test_none_is_written_as_empty_cell(self):
        target = storage.export_csv([{"field_id": "F-02", "saved_l": None}], "savings")
        with target.open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(rows[0]["saved_l"], "")


if __name__ == "__main__":
    unittest.main()
