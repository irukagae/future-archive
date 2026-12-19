import json
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from src.core.archive_history import ArchiveHistory
from src.core.event_bus import EventTypes
from src.replay import replay, replay_incident_session


class IncidentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "archive.sqlite3"

    def history(self, day):
        return ArchiveHistory(self.path, today=lambda: date(2026, 1, day))

    def test_story_survives_process_restarts_and_erase(self):
        script = """
import json, sys
from datetime import date
from src.core.archive_history import ArchiveHistory
from src.replay import replay_incident_session
history = ArchiveHistory(sys.argv[1], today=lambda: date(2026, 1, int(sys.argv[2])))
fragments = []
replay_incident_session(history, sys.argv[3], fragments.append)
print(json.dumps(fragments))
"""
        steps = [(6, "stay", None), (7, "on-time", "Intake"), (7, "on-time", None),
                 (7, "stay", None), (8, "on-time", "Carbon copy"), (9, "stay", "Release order"),
                 (10, "stay", None), (11, "on-time", "Intake")]
        for day, scenario, expected in steps:
            with self.subTest(day=day, scenario=scenario):
                if day == 11:
                    self.history(day).erase()
                proc = subprocess.run([sys.executable, "-B", "-c", script, str(self.path), str(day), scenario],
                                      capture_output=True, text=True, check=True, timeout=30)
                fragments = json.loads(proc.stdout)
                if expected is None:
                    self.assertEqual(fragments, [])
                else:
                    fragment, = fragments
                    self.assertIn(expected, fragment)
                    if expected == "Carbon copy":
                        self.assertIn("2026-01-07", fragment)

    def test_old_forecast_history_cannot_stand_in_for_a_scene(self):
        replay("on-time", history=self.history(7))
        shown = []
        replay_incident_session(self.history(8), "stay", shown.append)
        self.assertEqual(shown, [])
        replay_incident_session(self.history(8), "on-time", shown.append)
        self.assertEqual(len(shown), 1)
        self.assertIn("Intake", shown[0])

    def test_interrupted_presentation_rolls_back_and_concurrent_retries_show_once(self):
        history = self.history(7)
        verdicts = []
        replay("on-time", lambda _, tx: verdicts.append(tx.observation)
               if tx.observation.event_type == EventTypes.PREDICTION_VERIFIED else None, history=history)
        def fail(_):
            raise RuntimeError("interrupted")

        with self.assertRaises(RuntimeError):
            history.present_incident(verdicts[0], fail)
        shown = []
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: history.present_incident(verdicts[0], shown.append), range(6)))
        self.assertEqual(len(shown), 1)
        self.assertIn("Intake", shown[0])
