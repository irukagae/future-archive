from collections import deque
from dataclasses import dataclass
from enum import IntEnum

from src.core.event_bus import EventTypes


class Priority(IntEnum):
    NORMAL = 1
    HIGH = 2
    CRITICAL = 3


@dataclass(frozen=True)
class Observation:
    event_type: str
    evidence: dict
    priority: Priority
    duration_ms: int
    template_key: str


@dataclass(frozen=True)
class Transmission:
    text: str
    observation: Observation


class ObserverEngine:
    settle_seconds = 0.6

    def __init__(self, bus, clock):
        self.bus = bus
        self.clock = clock
        self.accepted_app = None
        self.focus_uncertain = False
        self.candidate = None
        self.candidate_since = 0
        self.browser_forecast_matched = False
        self.research_visit = False
        self.recent_switches = deque()
        bus.subscribe(EventTypes.FOREGROUND_SAMPLED, self._sample)

    def reset_pending_switches(self):
        self.candidate = None
        self.focus_uncertain = True
        self.recent_switches.clear()

    def _sample(self, event_type, sample):
        app = sample.get("app_name")
        self.focus_uncertain = not app or app != self.accepted_app
        if not app or app == self.accepted_app:
            self.candidate = None
            return
        now = self.clock()
        if app != self.candidate:
            self.candidate = app
            self.candidate_since = now
            return
        if now - self.candidate_since >= self.settle_seconds:
            self.candidate = None
            self.accepted_app = app
            self.focus_uncertain = False
            self.bus.publish(EventTypes.WINDOW_CHANGED, {
                "app_name": app,
                "category": sample["category"],
                "dwell_seconds": now - self.candidate_since,
            })

    def observe(self, event_type, evidence, template_key):
        priority, duration = self._display_policy(event_type, evidence["severity"])
        if priority >= Priority.HIGH:
            self.recent_switches.clear()
        if event_type == EventTypes.PREDICTION_VERIFIED and evidence.get("forecast_kind") == "browser_research":
            # Prediction resolution runs synchronously inside the accepted switch.
            self.browser_forecast_matched = True
            if evidence["prev_sector"] == "Coding":
                template_key = ("PredictionVerified_BrowserHistory" if evidence.get("previous_verdict_date")
                                else "PredictionVerified_BrowserResearch")
        if event_type == EventTypes.WINDOW_CHANGED:
            context = self._window_context(evidence)
            if context:
                template_key = context
                self.recent_switches.clear()
            elif priority == Priority.NORMAL:
                now = self.clock()
                while self.recent_switches and now - self.recent_switches[0][0] > 4:
                    self.recent_switches.popleft()
                self.recent_switches.append((now, evidence["current_sector"], evidence["old_stability"]))
                if len(self.recent_switches) >= 3:
                    evidence = dict(evidence)
                    evidence["sector_sequence"] = " → ".join(item[1] for item in self.recent_switches)
                    evidence["old_stability"] = self.recent_switches[0][2]
                    evidence["delta"] = evidence["new_stability"] - evidence["old_stability"]
                    self.recent_switches.clear()
                    template_key = "WindowChanged_Burst"
                    duration = 3500
        return Observation(event_type, evidence, priority, duration, template_key)

    def _window_context(self, evidence):
        sector = evidence["current_sector"]
        previous = evidence["prev_sector"]
        was_research = self.research_visit
        self.research_visit = sector == "Browser" and (
            (previous == "Coding" and self.browser_forecast_matched)
            or (previous == "Browser" and was_research)
        )
        self.browser_forecast_matched = False
        if self.research_visit and previous == "Coding":
            return "WindowChanged_ForecastResearch"
        if was_research and sector == "Coding":
            return "WindowChanged_ResearchReturn"
        return None

    @staticmethod
    def _display_policy(event_type, severity):
        if severity == "CRITICAL" or event_type in (EventTypes.PREDICTION_VERIFIED, EventTypes.PREDICTION_AVERTED):
            return Priority.CRITICAL, 8000
        if severity == "HIGH" or event_type == EventTypes.PREDICTION_REGISTERED:
            return Priority.HIGH, 5000
        if event_type in (EventTypes.IDLE_STARTED, EventTypes.IDLE_ENDED):
            return Priority.HIGH, 4000
        return Priority.NORMAL, 2500
