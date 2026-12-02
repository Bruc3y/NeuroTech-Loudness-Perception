"""The standard file naming: sub-<participant>_ses-<NN>_run-<NN> (see README "File naming")."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pilot = load("psychopy_pilot", "psychopy_pilot.py")
station = load("station_naming", "server.py")


class PsychoPyNamingTests(unittest.TestCase):
    def test_session_comes_from_web_session_or_defaults_to_01(self):
        self.assertEqual(pilot.parse_args([]).session, "01")
        args = pilot.parse_args(["--study-id", "P001", "--web-session-id", "sub-P001_ses-03"])
        self.assertEqual(args.session, "03")
        self.assertEqual(pilot.parse_args(["--study-id", "P001", "--session", "7"]).session, "07")

    def test_rejects_ids_that_break_the_pattern(self):
        for argv in (["--study-id", "P_001"], ["--study-id", "P-001"],
                     ["--web-session-id", "20261118T023036-80dd2bba35b5"], ["--session", "0"]):
            with self.assertRaises(ValueError, msg=argv):
                pilot.parse_args(argv)

    def test_runs_are_numbered_in_order_per_participant_and_session(self):
        with tempfile.TemporaryDirectory() as folder:
            recordings = Path(folder)
            self.assertEqual(pilot.next_run_id(recordings, "P001", "01"), "sub-P001_ses-01_run-01")
            for name in ("sub-P001_ses-01_run-01", "sub-P001_ses-01_run-02", "sub-P001_ses-02_run-05",
                         "sub-P0011_ses-01_run-09", "P001_20261117_194036_379187"):
                (recordings / name).mkdir()
            self.assertEqual(pilot.next_run_id(recordings, "P001", "01"), "sub-P001_ses-01_run-03")
            self.assertEqual(pilot.next_run_id(recordings, "P001", "02"), "sub-P001_ses-02_run-06")
            self.assertEqual(pilot.next_run_id(recordings, "P002", "01"), "sub-P002_ses-01_run-01")


class LegacySessionTests(unittest.TestCase):
    """Sessions saved before the convention (ses-<timestamp>-<hex>) still open; new runs need a new session."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.saved = station.DATA
        station.DATA = Path(self.directory.name)
        self.legacy_id = "20261118T023036-80dd2bba35b5"
        folder = station.DATA / "sub-bruce_004" / ("ses-" + self.legacy_id)
        folder.mkdir(parents=True)
        self.session = {"id": self.legacy_id, "participant": "bruce_004", "state": {"phase": "review"}}
        (folder / "session.json").write_text(json.dumps(self.session))

    def tearDown(self):
        station.DATA = self.saved
        self.directory.cleanup()

    def test_legacy_session_is_found_but_not_launched(self):
        path = station.locate(self.legacy_id)
        self.assertEqual(path.parent.name, "ses-" + self.legacy_id)
        with self.assertRaises(PermissionError):
            station.launch_task(path, self.session)

    def test_legacy_folders_do_not_affect_numbering(self):
        self.assertEqual(station.next_session_number("bruce_004"), 1)


if __name__ == "__main__":
    unittest.main()
