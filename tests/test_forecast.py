import unittest

from src.backend import ArchiveSession
from src.core.event_bus import EventTypes
from src.replay import replay
from src.ui.parser import TransmissionParser


class ForecastTests(unittest.TestCase):
    def test_replay_transmissions(self):
        for scenario, seconds, verdict in [
            ("on-time", 31, "PREDICTION VERIFIED"),
            ("stay", 90.5, "TIMELINE DEVIATION"),
            ("late", 90.5, "TIMELINE DEVIATION"),
        ]:
            with self.subTest(scenario=scenario):
                cards = replay(scenario)
                forecasts = [(t, c["header"]) for t, c in cards if c["header"] != "TEMPORAL TRANSMISSION"]
                self.assertEqual(forecasts, [(0, "TEMPORAL FORECAST"), (seconds, verdict)])
                for _, card in cards:
                    self.assertTrue(card["behavior"])
                    self.assertTrue(card["analysis_text"])
                    self.assertNotIn("_UNKNOWN]", card["behavior"])

    def test_exact_deadline_is_inclusive_and_resolves_once(self):
        elapsed = 0
        session = ArchiveSession(lambda _: None, clock=lambda: elapsed)
        events = []

        def record(kind, payload):
            events.append((kind, payload["prediction_id"]))

        for kind in (EventTypes.PREDICTION_REGISTERED, EventTypes.PREDICTION_VERIFIED, EventTypes.PREDICTION_AVERTED):
            session.bus.subscribe(kind, record)
        session.bus.publish(EventTypes.WINDOW_CHANGED, {"app_name": "VS Code", "category": "coding"})
        session.bus.publish(EventTypes.BACKSPACE_BURST, {"backspace_count": 6})
        elapsed = 90
        session.poll()
        session.bus.publish(EventTypes.WINDOW_CHANGED, {"app_name": "Firefox", "category": "browser"})
        elapsed = 91
        session.poll()
        self.assertEqual([kind for kind, _ in events], [EventTypes.PREDICTION_REGISTERED, EventTypes.PREDICTION_VERIFIED])
        self.assertEqual(events[0][1], events[1][1])

    def test_repeated_idle_ordinal_reaches_card(self):
        messages = []
        session = ArchiveSession(messages.append)
        for _ in range(3):
            session.bus.publish(EventTypes.IDLE_STARTED)
            session.bus.publish(EventTypes.IDLE_ENDED, {"formatted_duration": "5 seconds", "idle_duration_seconds": 5})
        self.assertIn("3rd hibernation cycle", TransmissionParser.parse(messages[-1].text)["behavior"])
