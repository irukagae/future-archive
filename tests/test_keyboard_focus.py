import unittest

from pynput.keyboard import Key

from src.backend import ArchiveSession
from src.core.event_bus import EventTypes
from src.monitors.keyboard_monitor import KeyboardMonitor


class KeyboardFocusTests(unittest.TestCase):
    def test_input_windows_require_fresh_evidence_from_the_settled_editor(self):
        # Production sampling order with synthetic window handles and key presses.
        for key, threshold in [(Key.backspace, 6), (Key.space, 42)]:
            with self.subTest(key=key):
                now = 0
                hwnd = 1
                messages = []
                session = ArchiveSession(messages.append, clock=lambda: now)
                keyboard = KeyboardMonitor(session.bus, foreground_window=lambda: hwnd)

                def sample(seconds, app, category):
                    nonlocal now
                    now = seconds
                    session.bus.publish(EventTypes.FOREGROUND_SAMPLED, {"app_name": app, "category": category})
                    keyboard.poll(None if session.observer.focus_uncertain else hwnd)
                    session.poll()

                sample(0, "VS Code", "coding")
                sample(1, "VS Code", "coding")
                for _ in range(threshold - 1):
                    keyboard.on_press(key)
                hwnd = 2
                keyboard.on_press(key)  # Focus changed between foreground samples.
                hwnd = 1
                sample(1.5, "VS Code", "coding")
                hwnd = 2
                sample(2, "Firefox", "browser")
                for _ in range(threshold):
                    keyboard.on_press(key)
                hwnd = 1
                sample(2.5, "VS Code", "coding")
                for _ in range(threshold - 1):
                    keyboard.on_press(key)
                sample(3, "VS Code", "coding")
                self.assertFalse(session.predictions.pending_predictions)

                keyboard.on_press(key)
                sample(3.5, "VS Code", "coding")
                hwnd = 2
                sample(4, "Firefox", "browser")
                sample(5, "Firefox", "browser")
                kinds = [m.observation.event_type for m in messages
                         if m.observation.evidence.get("forecast_kind") == "browser_research"]
                self.assertEqual(kinds, [EventTypes.PREDICTION_REGISTERED, EventTypes.PREDICTION_VERIFIED])
