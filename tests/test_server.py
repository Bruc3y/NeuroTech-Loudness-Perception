import copy
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile

spec = importlib.util.spec_from_file_location("station", Path(__file__).resolve().parents[1] / "server.py")
station = importlib.util.module_from_spec(spec)
spec.loader.exec_module(station)


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        station.DATA = Path(self.directory.name)
        self.server = station.ThreadingHTTPServer(("127.0.0.1", 0), station.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:" + str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.directory.cleanup()

    def call(self, route, body=None):
        request = urllib.request.Request(self.url + route,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json"})
        try:
            response = urllib.request.urlopen(request)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            value = response.read()
            return response.status, json.loads(value) if "application/json" in response.headers.get("Content-Type", "") else value

    def test_unique_session_and_restricted_participant_path(self):
        status, first = self.call("/api/sessions", {"participant": "DEMO01"})
        self.assertEqual(status, 201)
        _, second = self.call("/api/sessions", {"participant": "DEMO01"})
        self.assertNotEqual(first["id"], second["id"])
        # Standard names: sub-<participant>_ses-<NN>, numbered in order per participant.
        self.assertEqual((first["id"], first["session"]), ("sub-DEMO01_ses-01", "01"))
        self.assertEqual(second["id"], "sub-DEMO01_ses-02")
        self.assertEqual(self.call("/api/sessions", {"participant": "OTHER"})[1]["id"], "sub-OTHER_ses-01")
        self.assertTrue((Path(self.directory.name) / "sub-DEMO01" / "ses-02" / "session.json").is_file())
        self.assertEqual(self.call("/api/sessions/sub-DEMO01_ses-02")[1]["id"], "sub-DEMO01_ses-02")
        self.assertEqual(self.call("/api/sessions/sub-DEMO01_ses-09")[0], 404)
        with urllib.request.urlopen(self.url + "/api/sessions/sub-DEMO01_ses-01/export") as response:
            self.assertIn('filename="sub-DEMO01_ses-01.zip"', response.headers.get("Content-Disposition"))
        # "_" and "-" separate the parts of a name, so they are not allowed inside a participant ID.
        for bad in ("../escape", "P_001", "P-001", "has space"):
            self.assertEqual(self.call("/api/sessions", {"participant": bad})[0], 400, bad)
        self.assertEqual(self.call("/api/sessions", {"participant": None})[0], 400)
        self.assertEqual(self.call("/api/sessions", ["DEMO"])[0], 400)
        self.assertEqual(self.call("/data/anything")[0], 404)

    def test_checkpoint_conflict_and_zip_match(self):
        _, session = self.call("/api/sessions", {"participant": "DEMO02"})
        route = "/api/sessions/" + session["id"]
        state = copy.deepcopy(session["state"])
        state["phase"] = "screening"
        state["screening"] = {"difficulty": "No"}
        status, saved = self.call(route, {"revision": 0, "state": state})
        self.assertEqual(status, 200)
        self.assertEqual(self.call(route, {"revision": 0, "state": state})[0], 409)
        self.assertEqual(self.call(route)[1]["state"]["screening"], state["screening"])
        status, body = self.call(route + "/export")
        self.assertEqual(status, 200)
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            manifest = next(name for name in archive.namelist() if name.endswith("manifest.json"))
            checkpoint = next(name for name in archive.namelist() if name.endswith("/session.json"))
            self.assertFalse(json.loads(archive.read(manifest))["eeg_recorded"])
            self.assertEqual(json.loads(archive.read(checkpoint))["revision"], saved["revision"])

    def test_finished_sessions_are_preserved(self):
        _, session = self.call("/api/sessions", {"participant": "DEMO03"})
        route = "/api/sessions/" + session["id"]
        state = session["state"]
        state["phase"] = "aborted"
        self.assertEqual(self.call(route, {"revision": 0, "state": state})[0], 200)
        state["phase"] = "setup"
        self.assertEqual(self.call(route, {"revision": 1, "state": state})[0], 409)
        self.assertEqual(self.call(route)[1]["state"]["phase"], "aborted")

    def test_assets_with_spaces_and_data_boundary(self):
        from urllib.parse import quote
        status, stimuli = self.call("/api/stimuli")
        self.assertEqual(status, 200)
        self.assertEqual(len(stimuli["images"]), 75)
        self.assertEqual(sorted(stimuli["audio"]), ["70", "75", "80", "85", "90"])
        for image in stimuli["images"]:
            status, body = self.call(quote(image["path"]))
            self.assertEqual(status, 200)
            self.assertTrue(body.startswith(b"\xff\xd8"))
        for audio in stimuli["audio"].values():
            status, body = self.call(audio)
            self.assertEqual(status, 200)
            self.assertTrue(body.startswith(b"RIFF"))
        for route in ("/assets/../server.py", "/assets/%2e%2e/server.py", "/assets/audio/verification.json", "/data/session.json"):
            self.assertEqual(self.call(route)[0], 404)
        _, session = self.call("/api/sessions", {"participant": "ASSETTEST"})
        self.assertEqual(session["protocol"]["tone_seconds"], 1.0)
        self.assertFalse(session["protocol"]["acoustic_calibration_verified"])
        self.assertEqual(session["protocol"]["main_trials"], 75)
        self.assertEqual(session["protocol"]["level_labels"], ["70", "75", "80", "85", "90"])
        rows = session["state"]["schedule"]
        self.assertEqual(len({row["image_id"] for row in rows}), 75)
        levels = [row["level"] for row in rows]
        self.assertEqual(set(levels), {"70", "75", "80", "85", "90"})
        self.assertTrue(all(len(set(levels[i:i+3])) > 1 for i in range(73)))
        self.assertEqual(self.call('/api/sessions/' + session['id'])[1]['state']['schedule'], rows)

    def test_shared_dashboard_files_served(self):
        original = station.SHARED
        with tempfile.TemporaryDirectory() as folder:
            station.SHARED = Path(folder)
            try:
                (station.SHARED / "eeg_dashboard.js").write_text("window.EEGDashboard = {};")
                (station.SHARED / "eeg_dashboard.css").write_text(".dash {}")
                (station.SHARED / "tokens.css").write_text(":root {}")
                status, body = self.call("/shared/eeg_dashboard.js")
                self.assertEqual((status, body), (200, b"window.EEGDashboard = {};"))
                self.assertEqual(self.call("/shared/eeg_dashboard.css")[0], 200)
                self.assertEqual(self.call("/shared/tokens.css")[0], 200)
                # eeg_data.js is written by make_dashboard.py; before that the route says how to make it.
                status, body = self.call("/shared/eeg_data.js?t=1")
                self.assertEqual(status, 404)
                self.assertIn("Refresh", body["error"])
                (station.SHARED / "eeg_data.js").write_text("window.EEG_DATA = {};")
                self.assertEqual(self.call("/shared/eeg_data.js?t=2"), (200, b"window.EEG_DATA = {};"))
                # Nothing else from shared/ or the preprocessing folder is served.
                for route in ("/shared/", "/shared/README.md", "/shared/../server.py", "/dashboard/app.js",
                              "/dashboard/data.js", "/tokens.css"):
                    self.assertEqual(self.call(route)[0], 404)
            finally:
                station.SHARED = original

    def refresh_in(self, folder, fail_script=None):
        """Point the server at a fake preprocessing folder whose venv Python logs each script it runs."""
        station.PREPROCESSING = Path(folder)
        python = station.PREPROCESSING / ".venv" / "bin" / "python"
        python.parent.mkdir(parents=True)
        fail = 'if [ "$1" = "%s" ]; then echo "Traceback: boom"; exit 3; fi\n' % fail_script if fail_script else ""
        python.write_text("#!/bin/sh\n" + fail + 'echo "$1" >> ran.txt\necho "ran $1"\n')
        python.chmod(0o755)
        station.REFRESH.clear()
        station.REFRESH["state"] = "idle"

    def wait_for_refresh(self):
        for _ in range(100):
            status = self.call("/api/dashboard/refresh")[1]
            if status["state"] != "running":
                return status
            threading.Event().wait(0.05)
        self.fail("refresh did not finish")

    def test_dashboard_refresh_runs_pipeline_then_make_dashboard(self):
        original = station.PREPROCESSING
        with tempfile.TemporaryDirectory() as folder:
            try:
                station.PREPROCESSING = Path(folder)
                status, body = self.call("/api/dashboard/refresh", {})
                self.assertEqual(status, 404)  # no preprocessing/.venv yet
                self.assertIn(".venv", body["error"])
                self.refresh_in(folder)
                self.assertEqual(self.call("/api/dashboard/refresh")[1]["state"], "idle")
                status, body = self.call("/api/dashboard/refresh", {})
                self.assertEqual((status, body["state"], body["steps"]), (202, "running", 2))
                done = self.wait_for_refresh()
                self.assertEqual((done["state"], done["error"]), ("done", None))
                self.assertEqual((Path(folder) / "ran.txt").read_text().split(), ["pipeline.py", "make_dashboard.py"])
                self.assertIn("ran make_dashboard.py", (Path(folder) / "output" / "dashboard_refresh.log").read_text())
            finally:
                station.PREPROCESSING = original

    def test_dashboard_refresh_uses_pilot_script_while_it_exists(self):
        original = station.PREPROCESSING
        with tempfile.TemporaryDirectory() as folder:
            try:
                self.refresh_in(folder)
                (Path(folder) / "pilot.py").write_text("# pilot settings")
                status, body = self.call("/api/dashboard/refresh", {})
                self.assertEqual(status, 202)
                done = self.wait_for_refresh()
                self.assertEqual(done["state"], "done")
                self.assertEqual((Path(folder) / "ran.txt").read_text().split(), ["pipeline.py", "pilot.py"])
            finally:
                station.PREPROCESSING = original

    def test_dashboard_refresh_stops_at_failed_step(self):
        original = station.PREPROCESSING
        with tempfile.TemporaryDirectory() as folder:
            try:
                self.refresh_in(folder, fail_script="pipeline.py")
                self.assertEqual(self.call("/api/dashboard/refresh", {})[0], 202)
                done = self.wait_for_refresh()
                self.assertEqual(done["state"], "failed")
                self.assertIn("pipeline.py", done["error"])
                self.assertIn("Traceback: boom", done["log_tail"])
                self.assertFalse((Path(folder) / "ran.txt").exists())  # make_dashboard.py never ran
            finally:
                station.PREPROCESSING = original

    def test_dashboard_freshness_follows_data_dir(self):
        original = (station.PREPROCESSING, station.SHARED)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            try:
                station.PREPROCESSING, station.SHARED = root, root / "shared"
                (root / "config.py").write_text("from pathlib import Path\nROOT = Path(__file__).resolve().parent\n"
                                                "DATA_DIR = ROOT / 'data' / 'raw'\nOUT_DIR = ROOT / 'output'\n")
                for sub in ("data/raw", "output", "shared"):
                    (root / sub).mkdir(parents=True)
                (root / "data/raw/P001.edf").write_bytes(b"x")
                fresh = lambda: self.call("/api/dashboard/refresh")[1]["freshness"]
                self.assertEqual((fresh()["up_to_date"], fresh()["new"], fresh()["unbuilt"]), (False, ["P001"], True))
                (root / "output/run_summary.csv").write_text("file,status\nP001,OK\n")
                (root / "shared/eeg_data.js").write_text("window.EEG_DATA = {};")
                self.assertTrue(fresh()["up_to_date"])
                (root / "data/raw/P002.edf").write_bytes(b"x")             # a new recording is saved
                self.assertEqual((fresh()["up_to_date"], fresh()["new"]), (False, ["P002"]))
                (root / "output/run_summary.csv").write_text("file,status\nP001,OK\nP002,OK\n")
                built = (root / "shared/eeg_data.js").stat().st_mtime
                import os
                os.utime(root / "output/run_summary.csv", (built - 10, built - 10))
                os.utime(root / "data/raw/P002.edf", (built - 10, built - 10))
                os.utime(root / "data/raw/P001.edf", (built + 10, built + 10))  # re-exported after the build
                self.assertEqual((fresh()["up_to_date"], fresh()["changed"]), (False, ["P001"]))
            finally:
                station.PREPROCESSING, station.SHARED = original

    def test_full_72_trial_export_and_saved_order(self):
        _, session = self.call('/api/sessions', {'participant': 'FULL72'})
        state = session['state']
        rows = state['schedule']
        state['phase'] = 'complete'
        state['ratings'] = [dict(row, attempt_id='qa-' + str(i), rating=4, rt_ms=500)
                            for i, row in enumerate(rows)]
        # Include the complete trial metadata in event logs, as the browser does.
        state['events'] = [{'utc': '2026-11-14T00:00:00Z', 'browser_ms': i,
                            'event': label, 'detail': json.dumps(row)}
                           for i, row in enumerate(rows)
                           for label in ('tone_scheduled', 'rating_saved')]
        route = '/api/sessions/' + session['id']
        self.assertEqual(self.call(route, {'revision': 0, 'state': state})[0], 200)
        self.assertEqual(self.call(route)[1]['state']['schedule'], rows)
        status, body = self.call(route + '/export')
        self.assertEqual(status, 200)
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            import csv
            path = next(n for n in archive.namelist() if n.endswith('behavior/trials.csv'))
            exported = list(csv.DictReader(io.StringIO(archive.read(path).decode('utf-8-sig'))))
            self.assertEqual(len(exported), 75)
            self.assertEqual([r['image_id'] for r in exported], [r['image_id'] for r in rows])

    def test_three_strike_discrimination_exported(self):
        _, session = self.call('/api/sessions', {'participant': 'DISC01'})
        rule = session['protocol']['discrimination_staircase']
        self.assertEqual((rule['rule'], rule['up_down'], rule['start_db'], rule['strikes_to_stop']), ('three_strike', '1-down until the first error, then 2-down/1-up', 6, 3))
        # Mirrors discDelta in web/app.js: 0.5 dB steps from 6 dB, 1-down until the first error, then
        # 2-down/1-up; a step down from 0.5 dB goes to 0.25 dB, and an error at 0.25 dB returns to 0.5 dB.
        answers = [True] * 12 + [False, True, False, True, True, True, True, False]
        deltas, delta, run, erred, strikes, trials = [], 6.0, 0, False, 0, []
        for number, correct in enumerate(answers, 1):
            deltas.append(delta)
            strikes += not correct
            trials.append({'trial': number, 'attempt_id': 'a%d' % number, 'delta_db': delta, 'louder_interval': 1,
                           'plays': 1, 'response': 1 if correct else 2, 'correct': correct, 'strikes': strikes, 'rt_ms': 500})
            if not correct:
                delta, run, erred = (0.5 if delta < 0.5 else delta + 0.5), 0, True
            else:
                run += 1
                if run == (2 if erred else 1):
                    delta, run = (delta - 0.5 if delta > 0.5 else 0.25), 0
        self.assertEqual(deltas[10:], [1.0, 0.5, 0.25, 0.5, 0.5, 1.0, 1.0, 0.5, 0.5, 0.25])
        state = copy.deepcopy(session['state'])
        state.update(phase='ranking', discrimination=trials, threshold=0.25)
        route = '/api/sessions/' + session['id']
        self.assertEqual(self.call(route, {'revision': 0, 'state': state})[0], 200)
        status, body = self.call(route + '/export')
        self.assertEqual(status, 200)
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            import csv
            name = lambda suffix: next(n for n in archive.namelist() if n.endswith(suffix))
            threshold = json.loads(archive.read(name('screening/threshold.json')))
            rows = list(csv.DictReader(io.StringIO(archive.read(name('screening/discrimination_trials.csv')).decode('utf-8-sig'))))
        self.assertEqual(threshold['strike_deltas_db'], [0.25, 0.5, 0.25])
        self.assertEqual(threshold['estimate_delta_db'], 0.25)
        self.assertAlmostEqual(threshold['mean_strike_delta_db'], 1 / 3)
        self.assertEqual(threshold['comparisons'], 20)
        self.assertEqual([r['strikes'] for r in rows[-3:]], ['2', '2', '3'])

    def test_loudness_ranking_saved_and_exported(self):
        _, session = self.call('/api/sessions', {'participant': 'RANK01'})
        self.assertEqual(session['protocol']['loudness_ranking']['levels_db'], [70, 75, 80, 85, 90])
        assignment = session['state']['ranking']['assignment']
        self.assertEqual(sorted(assignment), list('ABCDE'))
        self.assertEqual(sorted(assignment.values()), [70, 75, 80, 85, 90])
        seed = session['protocol']['schedule_seed']
        self.assertEqual(station.ranking_assignment(seed), assignment)
        mappings = {tuple(station.ranking_assignment(s).values()) for s in range(50)}
        self.assertGreater(len(mappings), 10)
        levels = dict(sorted(assignment.items()))
        route = '/api/sessions/' + session['id']
        state = copy.deepcopy(session['state'])
        state['phase'] = 'ranking'
        self.assertEqual(self.call(route, {'revision': 0, 'state': state})[0], 200)
        bad = dict(state, ranking=['A'])
        self.assertEqual(self.call(route, {'revision': 1, 'state': bad})[0], 400)
        legacy = {key: value for key, value in state.items() if key != 'ranking'}
        self.assertEqual(self.call(route, {'revision': 1, 'state': legacy})[0], 200)
        given = {'A': 1, 'B': 3, 'C': 2, 'D': 4, 'E': 5}
        results = [{'label': label, 'level_db': db, 'gain': round(0.1 * 10 ** ((db - 70) / 20), 6),
                    'audio_path': '/assets/audio/tone_target_70dbSPL_1s.wav', 'expected_rank': (db - 65) // 5,
                    'rank': given[label], 'correct': given[label] == (db - 65) // 5, 'plays': 1}
                   for label, db in levels.items()]
        state['phase'] = 'review'
        state['ranking'] = {'ranks': given, 'plays': {k: 1 for k in given}, 'results': results,
                            'exact_matches': 3, 'spearman_rho': 0.9}
        self.assertEqual(self.call(route, {'revision': 2, 'state': state})[0], 200)
        status, body = self.call(route + '/export')
        self.assertEqual(status, 200)
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            import csv
            path = next(n for n in archive.namelist() if n.endswith('screening/loudness_ranking.csv'))
            rows = list(csv.DictReader(io.StringIO(archive.read(path).decode('utf-8-sig'))))
        self.assertEqual([r['label'] for r in rows], list('ABCDE'))
        self.assertEqual([r['rank'] for r in rows], ['1', '3', '2', '4', '5'])
        self.assertEqual([int(r['level_db']) for r in rows], [levels[label] for label in 'ABCDE'])


FAKE_PSYCHOPY = """
import json, os, sys, time
from pathlib import Path
args = dict(zip(sys.argv[1::2], sys.argv[2::2]))
time.sleep(0.6)
folder = Path(os.environ["FAKE_RECORDINGS"]) / (args["--study-id"] + "_run")
folder.mkdir(parents=True)
(folder / "trials.csv").write_text("trial,rating\\n1,4\\n2,5\\n")
(folder / "run.json").write_text(json.dumps({"run_id": folder.name, "status": "completed",
    "web_session_id": args["--web-session-id"], "created_utc": "2026-11-17T00:00:00+00:00",
    "schedule": [{}] * 6, "fullscreen": True, "timing_warnings": [],
    "audio_device_used": {"name": "Test Speaker"}}))
print("fake task done", sys.argv[1:])
"""


class LauncherTests(SessionTests):
    def setUp(self):
        super().setUp()
        import os, sys
        self.recordings = Path(self.directory.name) / "recordings"
        self.recordings.mkdir()
        script = Path(self.directory.name) / "fake_psychopy.py"
        script.write_text(FAKE_PSYCHOPY)
        env = dict(os.environ, FAKE_RECORDINGS=str(self.recordings))
        self.saved = (station.RECORDINGS, station.TASK_SCRIPT, station.psychopy_command)
        station.RECORDINGS, station.TASK_SCRIPT = self.recordings, script
        station.psychopy_command = lambda: ([sys.executable], env)
        station.TASK.clear()

    def tearDown(self):
        if station.TASK:
            station.TASK["process"].wait(10)
        station.RECORDINGS, station.TASK_SCRIPT, station.psychopy_command = self.saved
        station.TASK.clear()
        super().tearDown()

    def wait_for_exit(self, route):
        import time
        for _ in range(100):
            status = self.call(route)[1]
            if status["launcher"]["state"] == "exited":
                return status
            time.sleep(0.1)
        self.fail("fake PsychoPy did not exit")

    def test_launch_links_run_and_blocks_second_launch(self):
        _, session = self.call("/api/sessions", {"participant": "EEG01"})
        _, other = self.call("/api/sessions", {"participant": "EEG02"})
        route = "/api/sessions/" + session["id"] + "/task"
        status, before = self.call(route)
        self.assertEqual((status, before["runs"], before["launcher"]), (200, [], None))
        status, launched = self.call(route, {})
        self.assertEqual(status, 202)
        self.assertEqual(launched["launcher"]["state"], "running")
        self.assertEqual(self.call(route, {})[0], 409)
        self.assertTrue(self.call("/api/sessions/" + other["id"] + "/task")[1]["other_session_running"])
        done = self.wait_for_exit(route)
        self.assertEqual(done["launcher"]["exit_code"], 0)
        self.assertEqual(len(done["runs"]), 1)
        run = done["runs"][0]
        self.assertEqual((run["status"], run["trials_done"], run["trials_total"], run["audio_device"]),
                         ("completed", 2, 6, "Test Speaker"))
        self.assertEqual(Path(done["launcher"]["log"]).name, "sub-EEG01_ses-01_launch-01.log")
        log = Path(done["launcher"]["log"]).read_text()
        self.assertIn("--web-session-id", log)
        self.assertIn(session["id"], log)
        # Runs belonging to another session are not reported here.
        self.assertEqual(self.call("/api/sessions/" + other["id"] + "/task")[1]["runs"], [])

    def test_run_left_running_by_dead_task_reports_interrupted(self):
        import json
        _, session = self.call("/api/sessions", {"participant": "EEG04"})
        folder = self.recordings / "EEG04_crashed"
        folder.mkdir()
        (folder / "trials.csv").write_text("trial,rating\n1,4\n")
        (folder / "run.json").write_text(json.dumps({"run_id": folder.name, "status": "running",
            "web_session_id": session["id"], "created_utc": "2026-11-18T00:00:00+00:00",
            "schedule": [{}] * 72}))
        run = self.call("/api/sessions/" + session["id"] + "/task")[1]["runs"][0]
        self.assertEqual((run["status"], run["trials_done"]), ("interrupted", 1))
        self.assertIn("launch log", run["error"])

    def test_launch_refused_without_psychopy_or_after_session_end(self):
        _, session = self.call("/api/sessions", {"participant": "EEG03"})
        route = "/api/sessions/" + session["id"]
        station.psychopy_command = lambda: None
        self.assertEqual(self.call(route + "/task", {})[0], 404)
        self.assertFalse(self.call(route + "/task")[1]["psychopy_available"])
        state = session["state"]
        state["phase"] = "aborted"
        self.assertEqual(self.call(route, {"revision": 0, "state": state})[0], 200)
        self.assertEqual(self.call(route + "/task", {})[0], 409)
        self.assertEqual(self.call("/api/sessions/not-a-session/task", {})[0], 400)


if __name__ == "__main__":
    unittest.main()
