"""End-to-end tests for the command-line interface (main.py).

Each test runs `python -m aquasave.main ...` as a real subprocess inside a
temporary folder, exactly as a user would type it in the terminal, and checks
the output, the exit code and the files that were written.
"""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from aquasave.main import build_parser

SRC_DIR = Path(__file__).resolve().parent.parent / "src"


class CliTestCase(unittest.TestCase):
    """Run the CLI in a fresh temporary folder for every test."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.env = dict(os.environ)
        self.env["PYTHONPATH"] = os.pathsep.join(
            p for p in [str(SRC_DIR), self.env.get("PYTHONPATH", "")] if p
        )

    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-m", "aquasave.main", *args],
            cwd=self.root, env=self.env, capture_output=True, text=True, timeout=60,
        )

    def ok(self, *args: str) -> str:
        """Run a command that must succeed and return its output."""
        result = self.run_cli(*args)
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout

    def fails(self, *args: str) -> str:
        """Run a command that must fail cleanly (exit 1, no traceback) and return the error."""
        result = self.run_cli(*args)
        self.assertEqual(result.returncode, 1, msg=result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        self.assertTrue(result.stderr.startswith("Error:"), msg=result.stderr)
        return result.stderr

    def stored(self) -> dict:
        return json.loads((self.root / "data" / "records.json").read_text(encoding="utf-8"))

    def make_farm(self) -> None:
        """Two fields, a soil sensor and a flow meter on F-01, one weather station."""
        self.ok("add-field", "F-01", "--crop", "tomato", "--area", "500", "--min", "25", "--max", "40")
        self.ok("add-field", "F-02", "--crop", "lettuce", "--area", "300", "--min", "30", "--max", "45")
        self.ok("add-sensor", "SM-001", "--kind", "soil", "--field", "F-01")
        self.ok("add-sensor", "FM-001", "--kind", "flow", "--field", "F-01")
        self.ok("add-sensor", "WS-001", "--kind", "weather", "--field", "ALL")


class TestParser(unittest.TestCase):
    def test_at_least_five_subcommands(self):
        parser = build_parser()
        subparsers = parser._subparsers._group_actions[0].choices
        self.assertGreaterEqual(len(subparsers), 5)
        for name in ["add-field", "add-sensor", "list", "update", "delete", "backup", "export"]:
            self.assertIn(name, subparsers)

    def test_a_command_is_required(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            build_parser().parse_args([])

    def test_numbers_are_converted(self):
        args = build_parser().parse_args(
            ["add-field", "F-01", "--crop", "x", "--area", "12.5", "--min", "1", "--max", "2"])
        self.assertEqual(args.area, 12.5)
        self.assertIsInstance(args.min_moisture, float)

    def test_bad_sensor_kind_is_rejected(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            build_parser().parse_args(["add-sensor", "SM-001", "--kind", "laser", "--field", "F-01"])


class TestCreateAndList(CliTestCase):
    def test_add_field_is_saved_cleaned(self):
        out = self.ok("add-field", "f-01", "--crop", "  TOMATO ", "--area", "500",
                      "--min", "25", "--max", "40")
        self.assertIn("Added field", out)
        field = self.stored()["fields"][0]
        self.assertEqual(field["field_id"], "F-01")
        self.assertEqual(field["crop"], "Tomato")

    def test_list_filters_sensors_by_kind(self):
        self.make_farm()
        out = self.ok("list", "sensors", "--kind", "soil")
        self.assertIn("SM-001", out)
        self.assertNotIn("FM-001", out)

    def test_list_on_empty_data(self):
        self.assertIn("Nothing to show", self.ok("list", "fields"))


class TestErrorsAreFriendly(CliTestCase):
    def test_duplicate_field(self):
        self.make_farm()
        self.assertIn("already exists",
                      self.fails("add-field", "F-01", "--crop", "x", "--area", "1", "--min", "1", "--max", "2"))

    def test_invalid_field_id(self):
        self.fails("add-field", "F-9", "--crop", "x", "--area", "1", "--min", "1", "--max", "2")
        self.assertFalse((self.root / "data" / "records.json").exists())

    def test_sensor_on_unknown_field(self):
        self.make_farm()
        self.assertIn("F-99", self.fails("add-sensor", "SM-009", "--kind", "soil", "--field", "F-99"))

    def test_cannot_delete_field_with_sensors(self):
        self.make_farm()
        self.assertIn("still has sensors", self.fails("delete", "F-01"))
        self.assertEqual(len(self.stored()["fields"]), 2)

    def test_update_unknown_id_format(self):
        self.fails("update", "XX-1", "--crop", "corn")

    def test_corrupted_data_file(self):
        (self.root / "data").mkdir()
        (self.root / "data" / "records.json").write_text("{broken", encoding="utf-8")
        result = self.run_cli("list", "fields")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("corrupted", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


class TestUpdateAndDelete(CliTestCase):
    def test_update_field(self):
        self.make_farm()
        self.ok("update", "F-02", "--crop", "corn")
        crops = {f["field_id"]: f["crop"] for f in self.stored()["fields"]}
        self.assertEqual(crops["F-02"], "Corn")

    def test_move_sensor(self):
        self.make_farm()
        self.ok("update", "SM-001", "--field", "F-02")
        sensors = {s["sensor_id"]: s["field_id"] for s in self.stored()["sensors"]}
        self.assertEqual(sensors["SM-001"], "F-02")

    def test_delete_sensor_removes_its_readings(self):
        self.make_farm()
        self.ok("simulate", "--hours", "24")
        self.ok("delete", "SM-001")
        data = self.stored()
        self.assertNotIn("SM-001", {s["sensor_id"] for s in data["sensors"]})
        self.assertNotIn("SM-001", {r["sensor_id"] for r in data["readings"]})

    def test_delete_empty_field(self):
        self.make_farm()
        self.ok("delete", "F-02")
        self.assertEqual([f["field_id"] for f in self.stored()["fields"]], ["F-01"])


class TestFullWorkflow(CliTestCase):
    def test_simulate_then_reports(self):
        self.make_farm()
        self.assertIn("Added", self.ok("simulate", "--hours", "24"))
        self.assertGreater(len(self.stored()["readings"]), 0)
        for command in ["dashboard", "recommend", "alerts", "savings"]:
            with self.subTest(command=command):
                self.assertIn("F-01", self.ok(command))

    def test_export_and_backup_write_files(self):
        self.make_farm()
        self.ok("simulate", "--hours", "24")
        self.ok("export", "readings")
        self.ok("backup")
        self.assertEqual(len(list((self.root / "exports").glob("readings_*.csv"))), 1)
        self.assertEqual(len(list((self.root / "data" / "backups").glob("records_*.json"))), 1)

    def test_export_with_no_readings_fails_cleanly(self):
        self.make_farm()
        self.assertIn("Nothing to export", self.fails("export", "readings"))

    def test_backup_before_any_data_fails_cleanly(self):
        self.assertIn("Nothing to back up", self.fails("backup"))


if __name__ == "__main__":
    unittest.main()
