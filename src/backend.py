"""Event processing shared by the desktop app and the synthetic forecast replay."""

import datetime
import logging
import random
import sqlite3
import time
from pathlib import Path

from src.core.event_bus import EventBus, EventTypes
from src.core.prediction_engine import PredictionEngine
from src.core.temporal_memory import TemporalMemory
from src.core.timeline import TimelineEngine
from src.narrative.lore_engine import LoreEngine
from src.narrative.template_engine import TemplateEngine
from src.observer.observer_engine import ObserverEngine, Transmission


def get_ordinal(n):
    if 11 <= (n % 100) <= 13: return str(n) + 'th'
    return str(n) + {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')


def create_transmission_subscriber(template_engine, timeline_engine, memory, lore_engine, observer, emit_transmission,
                                   history=None):
    last_stability = 85

    def subscriber(event_type, payload):
        nonlocal last_stability
        if event_type in (EventTypes.FOREGROUND_SAMPLED, EventTypes.TIMELINE_STABILITY_CHANGED, EventTypes.TIMELINE_STATE_CHANGED):
            return

        header = "████████ TEMPORAL TRANSMISSION ████████"
        is_prediction_event = False
        if event_type == EventTypes.PREDICTION_REGISTERED:
            header = "████████ TEMPORAL FORECAST ████████"
            is_prediction_event = True
        elif event_type == EventTypes.PREDICTION_VERIFIED:
            header = "████████ PREDICTION VERIFIED ████████"
            is_prediction_event = True
        elif event_type == EventTypes.PREDICTION_AVERTED:
            header = "████████ TIMELINE DEVIATION ████████"
            is_prediction_event = True

        is_transition = (event_type == EventTypes.WINDOW_CHANGED)
        specific_template_key = event_type

        if event_type == EventTypes.WINDOW_CHANGED:
            app_visits = memory.get_app_visits(memory.current_app)
            dominant_sector = memory.get_most_visited_sector()
            if app_visits >= 3:
                if memory.current_sector == dominant_sector and memory.current_sector not in ["Coding", "System"]:
                    specific_template_key = "WindowChanged_Dominant_Deviation"
                else:
                    specific_template_key = "WindowChanged_Repeated"
            else:
                p_sec = memory.prev_sector.lower()
                c_sec = memory.current_sector.lower()
                specific_template_key = f"WindowChanged_{p_sec}_to_{c_sec}"
        elif event_type == EventTypes.IDLE_ENDED:
            if memory.idle_count >= 3:
                specific_template_key = "IdleEnded_Repeated"

        new_stability = timeline_engine.score
        delta = new_stability - last_stability
        if new_stability >= 90:
            severity = "INFO"
        elif new_stability >= 70:
            severity = "LOW"
        elif new_stability >= 50:
            severity = "MEDIUM"
        elif new_stability >= 25:
            severity = "HIGH"
        else:
            severity = "CRITICAL"

        now = datetime.datetime.now()
        # February 29 has no anniversary 21 years later.
        day = 28 if (now.month, now.day) == (2, 29) else now.day
        future_date = now.replace(year=now.year + 21, day=day)

        rich_payload = dict(payload)
        if history is not None and event_type in history.outcomes:
            verdict_day = history.today()
            try:
                prior_day = history.record(event_type, payload.get("forecast_kind"), day=verdict_day)
            except (OSError, sqlite3.Error):
                logging.exception("Could not save the forecast to local history")
            else:
                rich_payload["verdict_date"] = verdict_day.isoformat()
                if prior_day:
                    rich_payload["previous_verdict_date"] = prior_day
        rich_payload.update({
            "tx_id": f"TR-83B-{random.randint(10000, 99999)}",
            "future_date": future_date.strftime("%d %B %Y"),
            "transmission_age": 21,
            "subject": "Vedang",
            "old_stability": last_stability,
            "new_stability": new_stability,
            "delta": delta,
            "severity": severity,
            "is_transition": is_transition,
            "prev_app": memory.prev_app,
            "prev_sector": memory.prev_sector,
            "current_app": memory.current_app,
            "current_sector": memory.current_sector,
            "visit_count": memory.get_app_visits(memory.current_app),
            "visit_count_ordinal": get_ordinal(memory.get_app_visits(memory.current_app)),
            "idle_count": memory.idle_count,
            "idle_count_ordinal": get_ordinal(memory.idle_count),
            "dominant_sector": memory.get_most_visited_sector()
        })

        observation = observer.observe(event_type, rich_payload, specific_template_key)
        transmission = template_engine.generate_transmission(observation.template_key, observation.evidence)
        if not transmission:
            transmission = template_engine.generate_transmission(event_type, rich_payload)

        if transmission:
            lines = transmission.split("\n")
            lines[0] = header
            transmission = "\n".join(lines)
            transmission = lore_engine.process(transmission, event_type, rich_payload)
            emit_transmission(Transmission(transmission, observation))

        if not is_prediction_event:
            last_stability = new_stability

    return subscriber


class ArchiveSession:
    def __init__(self, emit_transmission, clock=time.monotonic, history=None):
        templates_dir = Path(__file__).resolve().parents[1] / "data" / "templates"
        self.bus = EventBus()
        self.timeline = TimelineEngine(self.bus, clock)
        self.memory = TemporalMemory(self.bus, clock)
        self.observer = ObserverEngine(self.bus, clock)
        self.predictions = PredictionEngine(self.bus, self.memory, clock, self.observer)
        subscriber = create_transmission_subscriber(
            TemplateEngine(templates_dir), self.timeline, self.memory,
            LoreEngine(templates_dir), self.observer, emit_transmission, history,
        )
        for name, event_type in vars(EventTypes).items():
            if name.isupper():
                self.bus.subscribe(event_type, subscriber)

    def poll(self):
        self.timeline.poll()
        self.predictions.poll()
