import unittest

from src.backend import ArchiveSession
from src.core.event_bus import EventTypes
from src.observer.observer_engine import Priority
from src.replay import replay


class ObserverTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.messages = []
        self.session = ArchiveSession(self.messages.append, clock=lambda: self.now)

    def sample(self, seconds, app, category):
        self.now = seconds
        self.session.bus.publish(EventTypes.FOREGROUND_SAMPLED, {"app_name": app, "category": category})
        self.session.poll()

    def test_quick_return_leaves_visits_score_and_forecast_untouched(self):
        self.sample(0, "VS Code", "coding")
        self.sample(1, "VS Code", "coding")
        self.session.bus.publish(EventTypes.BACKSPACE_BURST, {"backspace_count": 6})
        score = self.session.timeline.score
        count = len(self.messages)
        self.sample(2, "Firefox", "browser")
        self.sample(2.5, "VS Code", "coding")
        self.sample(3.5, "VS Code", "coding")
        self.assertEqual(dict(self.session.memory.app_visits), {"VS Code": 1})
        self.assertEqual(self.session.timeline.score, score)
        self.assertEqual(len(self.messages), count)
        self.assertEqual(self.session.predictions.pending_predictions[0].status, "Pending")

    def test_missing_sample_and_replacement_restart_dwell(self):
        self.sample(0, "Firefox", "browser")
        self.sample(0.5, None, None)
        self.sample(1, "Firefox", "browser")
        self.sample(1.5, "VS Code", "coding")
        self.sample(2, "VS Code", "coding")
        self.assertFalse(self.messages)
        self.sample(2.5, "VS Code", "coding")
        self.sample(3, "VS Code", "coding")
        self.assertEqual(len(self.messages), 1)
        observation = self.messages[0].observation
        self.assertEqual(observation.event_type, EventTypes.WINDOW_CHANGED)
        self.assertEqual(observation.evidence["dwell_seconds"], 1)

    def test_typing_during_browser_switch_cannot_predict_that_switch(self):
        self.sample(0, "VS Code", "coding")
        self.sample(1, "VS Code", "coding")
        self.sample(2, "Firefox", "browser")
        self.session.bus.publish(EventTypes.BACKSPACE_BURST, {"backspace_count": 6})
        self.session.bus.publish(EventTypes.HIGH_VELOCITY_TYPING, {"current_kpm": 300})
        self.sample(3, "Firefox", "browser")
        self.assertFalse(any(m.observation.evidence.get("forecast_kind") for m in self.messages))

    def test_unavailable_focus_blocks_typing_forecast_until_editor_returns(self):
        self.sample(0, "VS Code", "coding")
        self.sample(1, "VS Code", "coding")
        self.sample(2, None, None)
        self.session.bus.publish(EventTypes.HIGH_VELOCITY_TYPING, {"current_kpm": 300})
        self.assertFalse(self.session.predictions.pending_predictions)
        self.sample(3, "VS Code", "coding")
        self.session.bus.publish(EventTypes.HIGH_VELOCITY_TYPING, {"current_kpm": 300})
        self.assertEqual(len(self.session.predictions.pending_predictions), 1)

    def test_two_correction_bursts_one_browser_visit_one_verdict(self):
        self.sample(-1, "VS Code", "coding")
        self.sample(0, "VS Code", "coding")
        burst = {"backspace_count": 6}
        self.session.bus.publish(EventTypes.BACKSPACE_BURST, burst)
        self.now = 61  # The cooldown has elapsed, but the first forecast is still live.
        self.session.bus.publish(EventTypes.BACKSPACE_BURST, burst)
        self.sample(64, "Firefox", "browser")
        self.sample(65, "Firefox", "browser")
        self.sample(152, "Firefox", "browser")  # Past both potential deadlines.

        events = [m.observation for m in self.messages if m.observation.evidence.get("forecast_kind") == "browser_research"]
        self.assertEqual([e.event_type for e in events],
                         [EventTypes.PREDICTION_REGISTERED, EventTypes.PREDICTION_VERIFIED])
        self.assertEqual(events[0].evidence["prediction_id"], events[1].evidence["prediction_id"])
        self.assertFalse(self.session.predictions.pending_predictions)

    def test_duplicate_trigger_preserves_deadline_and_allows_new_forecast_after_expiry(self):
        self.sample(-1, "VS Code", "coding")
        self.sample(0, "VS Code", "coding")
        self.session.bus.publish(EventTypes.BACKSPACE_BURST, {"backspace_count": 6})
        self.now = 61
        self.session.bus.publish(EventTypes.HIGH_VELOCITY_TYPING, {"current_kpm": 300})
        self.now = 91
        self.session.poll()
        self.assertFalse(self.session.predictions.pending_predictions)
        self.session.bus.publish(EventTypes.BACKSPACE_BURST, {"backspace_count": 6})
        kinds = [m.observation.event_type for m in self.messages if m.observation.evidence.get("forecast_kind") == "browser_research"]
        self.assertEqual(kinds, [EventTypes.PREDICTION_REGISTERED, EventTypes.PREDICTION_AVERTED,
                                 EventTypes.PREDICTION_REGISTERED])

    def test_media_forecasts_for_different_apps_can_overlap(self):
        for seconds, app in [(0, "Spotify"), (2, "VLC"), (4, "Spotify"), (6, "VLC")]:
            self.sample(seconds, app, "media")
            self.sample(seconds + 1, app, "media")
        self.sample(67, "VS Code", "coding")
        self.sample(68, "VS Code", "coding")
        pending = self.session.predictions.pending_predictions
        self.assertEqual([p.target_app for p in pending], ["Spotify", "VLC"])
        self.sample(69, "Spotify", "media")
        self.sample(70, "Spotify", "media")
        self.assertEqual([p.target_app for p in pending], ["VLC"])

    def test_editor_to_mail_to_browser_forecast_expires(self):
        self.sample(-1, "VS Code", "coding")
        self.sample(0, "VS Code", "coding")
        self.session.bus.publish(EventTypes.BACKSPACE_BURST, {"backspace_count": 6})
        self.sample(10, "Mail", "communication")
        self.sample(11, "Mail", "communication")
        self.sample(20, "Firefox", "browser")
        self.sample(21, "Firefox", "browser")
        self.assertEqual(self.session.memory.prev_sector, "Communication")
        self.assertEqual(self.session.memory.current_sector, "Browser")
        self.sample(91, "Firefox", "browser")

        forecasts = [message.observation for message in self.messages
                     if message.observation.evidence.get("forecast_kind") == "browser_research"]
        self.assertEqual([event.event_type for event in forecasts],
                         [EventTypes.PREDICTION_REGISTERED, EventTypes.PREDICTION_AVERTED])
        self.assertEqual(forecasts[0].evidence["prediction_id"], forecasts[1].evidence["prediction_id"])

    def test_browser_context_requires_a_matching_forecast(self):
        transmissions = []
        replay("on-time", lambda _, message: transmissions.append(message))
        keys = [item.observation.template_key for item in transmissions]
        self.assertIn("PredictionVerified_BrowserResearch", keys)
        self.assertIn("WindowChanged_ResearchReturn", keys)
        for seconds, app, category in [(0, "Spotify", "media"), (8, "Firefox", "browser"), (16, "VS Code", "coding")]:
            self.sample(seconds, app, category)
            self.sample(seconds + 1, app, category)
        self.assertNotIn("research", self.messages[-2].text.lower())
        self.assertIn("unconfirmed", self.messages[-1].text)

    def test_burst_summarizes_only_settled_switches(self):
        for seconds, app, sector in [(0, "VS Code", "coding"), (1.5, "Spotify", "media"), (3, "Slack", "communication")]:
            self.sample(seconds, app, sector)
            self.sample(seconds + 1, app, sector)
        observation = self.messages[-1].observation
        self.assertEqual(observation.evidence["sector_sequence"], "Coding → Media → Communication")
        self.assertEqual(observation.duration_ms, 3500)
        self.assertIn("Coding → Media → Communication", self.messages[-1].text)

    def test_idle_events_share_the_same_policy_regardless_of_wording(self):
        self.session.bus.publish(EventTypes.IDLE_STARTED)
        self.session.bus.publish(EventTypes.IDLE_ENDED, {"formatted_duration": "5 seconds"})
        for message in self.messages:
            self.assertEqual((message.observation.priority, message.observation.duration_ms), (Priority.HIGH, 4000))

    def test_settlement_after_deadline_cannot_verify(self):
        self.sample(-1, "VS Code", "coding")
        self.sample(0, "VS Code", "coding")
        self.session.bus.publish(EventTypes.BACKSPACE_BURST, {"backspace_count": 6})
        self.sample(89.5, "Firefox", "browser")
        self.sample(90, "Firefox", "browser")
        self.sample(90.5, "Firefox", "browser")
        self.assertEqual([m.observation.event_type for m in self.messages[-2:]],
                         [EventTypes.PREDICTION_AVERTED, EventTypes.WINDOW_CHANGED])
        self.assertEqual(self.session.memory.get_app_visits("Firefox"), 1)
