"""Local calendar-day totals for resolved forecasts."""

import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from src.core.event_bus import EventTypes
from src.narrative.incident_2047 import next_scene


class ArchiveHistory:
    kinds = {"browser_research", "hibernation", "media_return"}
    outcomes = {EventTypes.PREDICTION_VERIFIED: "verified", EventTypes.PREDICTION_AVERTED: "averted"}

    def __init__(self, path, today=date.today):
        self.path = Path(path)
        self.today = today

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(self.path)

    def record(self, event_type, kind, *, day=None):
        """Return the last earlier match on today's first verified browser forecast."""
        outcome = self.outcomes.get(event_type)
        if outcome is None or kind not in self.kinds:
            return None
        today = (day or self.today()).isoformat()
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                CREATE TABLE IF NOT EXISTS daily_forecasts (
                    day TEXT NOT NULL, kind TEXT NOT NULL, outcome TEXT NOT NULL,
                    total INTEGER NOT NULL, PRIMARY KEY (day, kind, outcome)
                )
            """)
            total, = db.execute("""
                INSERT INTO daily_forecasts VALUES (?, ?, ?, 1)
                ON CONFLICT(day, kind, outcome) DO UPDATE SET total = total + 1
                RETURNING total
            """, (today, kind, outcome)).fetchone()
            if kind == "browser_research" and outcome == "verified" and total == 1:
                return db.execute("""
                    SELECT MAX(day) FROM daily_forecasts
                    WHERE day < ? AND kind = ? AND outcome = ?
                """, (today, kind, outcome)).fetchone()[0]
        return None

    def present_incident(self, observation, show_fragment):
        """Serialize scene selection, presentation and progress across running copies."""
        evidence = observation.evidence
        if (evidence.get("forecast_kind") != "browser_research" or not evidence.get("verdict_date")
                or observation.event_type not in self.outcomes):
            return
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                CREATE TABLE IF NOT EXISTS incident_2047 (
                    id INTEGER PRIMARY KEY CHECK (id = 1), scene TEXT NOT NULL, day TEXT NOT NULL
                )
            """)
            previous = db.execute("SELECT scene, day FROM incident_2047 WHERE id = 1").fetchone()
            scene = next_scene(previous, observation.event_type, evidence)
            if scene:
                scene_id, fragment = scene
                show_fragment(fragment)
                db.execute("INSERT OR REPLACE INTO incident_2047 VALUES (1, ?, ?)",
                           (scene_id, observation.evidence["verdict_date"]))

    def erase(self):
        if self.path.exists():
            with closing(self._connect()) as db, db:
                db.execute("PRAGMA secure_delete = ON")
                db.execute("BEGIN IMMEDIATE")
                db.execute("DROP TABLE IF EXISTS daily_forecasts")
                db.execute("DROP TABLE IF EXISTS incident_2047")
