import unittest
from unittest.mock import Mock

from src.backend import ArchiveSession
from src.core.event_bus import EventTypes
from src.ui.notification_manager import NotificationManager


class QueuedForecastTests(unittest.TestCase):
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
