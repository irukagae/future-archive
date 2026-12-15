import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
from pathlib import Path

from src.core.archive_history import ArchiveHistory
from src.core.event_bus import EventTypes
from src.replay import replay


class ArchiveHistoryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "archive.sqlite3"

    def history(self, day):
        return ArchiveHistory(self.path, today=lambda: date(2026, 1, day))

    def test_history_across_processes_and_after_erasure(self):
        script = """
import json, sys
from datetime import date
from src.core.archive_history import ArchiveHistory
from src.replay import replay
history = ArchiveHistory(sys.argv[1], lambda: date(2026, 1, int(sys.argv[2])))
cards = replay("on-time", history=history)
print(json.dumps([card["behavior"] for _, card in cards if card["header"] == "PREDICTION VERIFIED"]))
"""
        for day, expected_date in [(7, None), (7, None), (8, "2026-01-07"), (8, None), (9, None)]:
            with self.subTest(day=day, expected=expected_date):
                if day == 9:
                    self.history(day).erase()
                result = subprocess.run([sys.executable, "-B", "-c", script, str(self.path), str(day)],
                                        capture_output=True, text=True, check=True, timeout=30)
                verdict, = json.loads(result.stdout)
                self.assertIn(expected_date or "Subject settled", verdict)

    def test_only_resolved_forecast_counts_reach_disk(self):
        first = self.history(7)
        replay("quick-return", history=first)
        first.record(EventTypes.PREDICTION_VERIFIED, "media_return")
        first.record(EventTypes.PREDICTION_VERIFIED, "private-file-name")
        first.record(EventTypes.PREDICTION_REGISTERED, "browser_research")
        cards = replay("on-time", history=self.history(8))
        self.assertFalse(any("earlier match" in card["behavior"] for _, card in cards))
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT * FROM daily_forecasts ORDER BY day, kind").fetchall(), [
                ("2026-01-07", "browser_research", "averted", 1),
                ("2026-01-07", "media_return", "verified", 1),
                ("2026-01-08", "browser_research", "verified", 1),
            ])

    def test_concurrent_first_matches_and_clock_rollback(self):
        verified = EventTypes.PREDICTION_VERIFIED
        self.history(7).record(verified, "browser_research")
        self.assertIsNone(self.history(5).record(verified, "browser_research"))
        history = self.history(8)
        with ThreadPoolExecutor(max_workers=4) as workers:
            matches = list(workers.map(lambda _: history.record(verified, "browser_research"), range(8)))
        self.assertEqual(matches.count("2026-01-07"), 1)
        self.assertEqual(matches.count(None), 7)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT total FROM daily_forecasts WHERE day='2026-01-08'").fetchone(), (8,))

    def test_unavailable_storage_preserves_live_verdict(self):
        self.path.mkdir()
        with self.assertLogs(level="ERROR"):
            cards = replay("on-time", history=self.history(7))
        self.assertEqual(sum(card["header"] == "PREDICTION VERIFIED" for _, card in cards), 1)
