import unittest
from dataclasses import replace
from unittest.mock import Mock

from src.backend import ArchiveSession
from src.core.event_bus import EventTypes
from src.replay import replay
from src.ui.notification_manager import NotificationManager


class QueuedForecastTests(unittest.TestCase):
    def test_verdict_preempts_visible_routine_card_even_with_a_renamed_heading(self):
        overlay = Mock()
        manager = NotificationManager(overlay)

        def deliver(seconds, transmission):
            if seconds < 29:
                return  # Earlier cards have finished by the time the routine burst arrives.
            text = transmission.text.replace("PREDICTION VERIFIED", "ARCHIVE SEALED")
            manager.process_transmission(replace(transmission, text=text))

        replay("verdict-priority", deliver)
        overlay.force_finish.assert_called_once()
        overlay.interrupt_card.assert_not_called()
        first, duration = overlay.display_card.call_args.args
        self.assertIn("correction burst", first["behavior"])
        self.assertEqual(duration, 2500)
        overlay.overlay_freed.connect.call_args.args[0]()
        verdict, duration = overlay.display_card.call_args.args
        self.assertEqual((verdict["header"], duration), ("ARCHIVE SEALED", 8000))

    def test_routine_card_yields_while_forecast_waits_for_fade(self):
        overlay = Mock()
        manager = NotificationManager(overlay)
        session = ArchiveSession(manager.process_transmission)
        session.bus.publish(EventTypes.WINDOW_CHANGED, {"app_name": "VS Code", "category": "coding"})
        session.bus.publish(EventTypes.BACKSPACE_BURST, {"backspace_count": 6})
        overlay.force_finish.assert_called_once()
        overlay.interrupt_card.assert_not_called()
        overlay.overlay_freed.connect.call_args.args[0]()
        self.assertEqual(overlay.display_card.call_args.args[0]["header"], "TEMPORAL FORECAST")
