import time
import random
from src.core.event_bus import EventTypes


class PendingPrediction:
    def __init__(self, expected_event_type, expected_behavior_text, time_window_seconds, confidence,
                 verification_lambda, creation_time, forecast_kind, target_app=None):
        self.forecast_kind = forecast_kind
        self.target_app = target_app
        self.id = f"PRD-{random.randint(1000, 9999)}"
        self.expected_event_type = expected_event_type
        self.expected_behavior = expected_behavior_text
        self.creation_time = creation_time
        self.expiry_time = self.creation_time + time_window_seconds
        self.time_window = time_window_seconds
        self.confidence = confidence
        self.status = "Pending"

        # A lambda function that takes the payload of the expected event type
        # and returns True if the specific condition is met.
        self.verification_logic = verification_lambda


class PredictionEngine:
    def __init__(self, event_bus, memory, clock=time.monotonic, observer=None):
        self.event_bus = event_bus
        self.memory = memory
        self.observer = observer
        self.clock = clock
        self.pending_predictions = []

        # Cooldown to prevent prediction spam. (Set short for testing, normally ~1800s)
        self.last_prediction_time = None
        self.cooldown_seconds = 60

        self._subscribe()

    def _subscribe(self):
        # Listen to all primary events to evaluate heuristics AND resolve active predictions
        events_to_watch = [
            EventTypes.WINDOW_CHANGED,
            EventTypes.HIGH_VELOCITY_TYPING,
            EventTypes.BACKSPACE_BURST,
            EventTypes.IDLE_STARTED,
            EventTypes.IDLE_ENDED
        ]
        for event_type in events_to_watch:
            self.event_bus.subscribe(event_type, self._on_event)

    def _on_event(self, event_type, payload):
        """Processes an event: first checks if it resolves a prediction, then checks if it sparks a new one."""
        now = self.clock()
        self._expire_predictions(now)
        self._check_resolutions(event_type, payload)
        self._evaluate_heuristics(event_type, payload, now)

    def _check_resolutions(self, event_type, payload):
        """Check if the current event verifies any pending predictions."""
        for pred in self.pending_predictions.copy():
            if pred.status == "Pending" and pred.expected_event_type == event_type:
                # Run the lambda logic to see if it matches exactly what we predicted
                if pred.verification_logic(payload):
                    pred.status = "Confirmed"
                    self.pending_predictions.remove(pred)
                    self._publish_result(EventTypes.PREDICTION_VERIFIED, pred)

    def _evaluate_heuristics(self, event_type, payload, now):
        """Determines if current behavior warrants a new prediction."""
        if self.last_prediction_time is not None and now - self.last_prediction_time < self.cooldown_seconds:
            return

        new_pred = None

        # Heuristic 1: The Frustration Loop
        # If typing fast or deleting rapidly, predict they will seek external help (Browser)
        if event_type in [EventTypes.BACKSPACE_BURST, EventTypes.HIGH_VELOCITY_TYPING]:
            if self.observer is not None and self.observer.focus_uncertain:
                return
            if self.memory.current_sector == "Coding":
                new_pred = PendingPrediction(
                    creation_time=now,
                    expected_event_type=EventTypes.WINDOW_CHANGED,
                    expected_behavior_text="a sector shift from the editor to a browser",
                    forecast_kind="browser_research",
                    time_window_seconds=90,
                    confidence=88,
                    verification_lambda=lambda _: (
                        self.memory.prev_sector == "Coding" and self.memory.current_sector == "Browser"
                    )
                )

        # Heuristic 2: The Fatigue Loop
        # If they've gone idle multiple times, predict they will go idle again soon
        elif event_type == EventTypes.IDLE_ENDED:
            if self.memory.idle_count >= 2:
                new_pred = PendingPrediction(
                    creation_time=now,
                    expected_event_type=EventTypes.IDLE_STARTED,
                    expected_behavior_text="Subject will enter another Hibernation State",
                    forecast_kind="hibernation",
                    time_window_seconds=120,
                    confidence=74,
                    verification_lambda=lambda p: True
                )

        # Heuristic 3: The Addictive Loop
        # If they just left a highly visited Media app, predict they will return to it.
        elif event_type == EventTypes.WINDOW_CHANGED:
            prev_app = self.memory.prev_app
            prev_sector = self.memory.prev_sector
            if prev_sector == "Media" and self.memory.get_app_visits(prev_app) >= 2:
                new_pred = PendingPrediction(
                    creation_time=now,
                    expected_event_type=EventTypes.WINDOW_CHANGED,
                    expected_behavior_text=f"Return to {prev_app} ({prev_sector} Sector)",
                    forecast_kind="media_return",
                    target_app=prev_app,
                    time_window_seconds=180,
                    confidence=92,
                    verification_lambda=lambda p: p.get("app_name") == prev_app
                )

        if new_pred is None:
            return
        # A repeat trigger keeps the first forecast's deadline and cooldown.
        if any(p.forecast_kind == new_pred.forecast_kind and p.target_app == new_pred.target_app
               for p in self.pending_predictions):
            return
        self.pending_predictions.append(new_pred)
        self.last_prediction_time = now
        self._publish_result(EventTypes.PREDICTION_REGISTERED, new_pred)

    def poll(self):
        """Checks for expired predictions (Averted Destiny). Called by the main loop."""
        self._expire_predictions(self.clock())

    def _expire_predictions(self, now):
        for pred in self.pending_predictions.copy():
            if pred.status == "Pending" and now > pred.expiry_time:
                pred.status = "Averted"
                self.pending_predictions.remove(pred)
                self._publish_result(EventTypes.PREDICTION_AVERTED, pred)

    def _publish_result(self, event_type, pred):
        payload = {
            "prediction_id": pred.id,
            "forecast_kind": pred.forecast_kind,
            "expected_behavior": pred.expected_behavior,
            "confidence": pred.confidence,
            "time_window": pred.time_window
        }
        self.event_bus.publish(event_type, payload)
