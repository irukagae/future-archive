import json
import os
import tempfile
import threading
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from PyQt6.QtCore import QPoint, QSettings, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox

from src.main import ObservationRunner
from src.core.archive_history import ArchiveHistory
from src.replay import replay
from src.ui.desktop_controls import DesktopControls
from src.ui.notification_manager import NotificationManager
from src.ui.overlay import TemporalOverlay


class DesktopOverlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # A relative config path avoids the Windows drive colon in Qt's platform options.
        with tempfile.TemporaryDirectory(dir=".") as tmp:
            path = Path(tmp) / "displays.json"
            path.write_text(json.dumps({"screens": [
                {"name": "Desk", "width": 1200, "height": 800},
                {"name": "Left", "x": -900, "y": -100, "width": 900, "height": 700},
                {"name": "Small", "x": 1200, "width": 360, "height": 260},
            ]}))
            cls.app = QApplication(["test", "-platform", "offscreen:configfile=" + os.path.relpath(path)])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = str(Path(tmp.name) / "preferences.ini")
        self.settings = QSettings(self.path, QSettings.Format.IniFormat)
        self.overlay = TemporalOverlay(self.settings)
        self.manager = NotificationManager(self.overlay)
        self.controls = DesktopControls(self.app, self.settings)
        self.controls.preferences_changed.connect(self.overlay.refresh_placement)
        self.controls.preview_requested.connect(self.manager.preview)
        self.addCleanup(self.controls.close)
        self.addCleanup(self.manager.clear)

    @staticmethod
    def action(menu, label):
        return next(action for action in menu.actions() if action.text() == label)

    def test_menu_preview_and_persisted_placement_on_secondary(self):
        menu = self.controls.menu
        self.action(menu, "Reduce motion").trigger()
        self.action(menu, "Preview transmission").trigger()
        self.assertTrue(self.overlay.isVisible())
        self.assertTrue(self.overlay.windowFlags() & Qt.WindowType.WindowTransparentForInput)
        self.assertTrue(self.overlay.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus)
        screens = self.action(menu, "Display").menu()
        screens.aboutToShow.emit()
        self.action(screens, "2 · Left").trigger()
        corner = self.action(menu, "Corner").menu()
        area = self.app.screens()[1].availableGeometry()
        for location in ("Top left", "Top right", "Bottom left", "Bottom right"):
            self.action(corner, location).trigger()
            bounds = self.overlay.geometry()
            self.assertTrue(area.contains(bounds), (area, bounds))
            x = bounds.left() - area.left() if location.endswith("left") else area.right() - bounds.right()
            y = bounds.top() - area.top() if location.startswith("Top") else area.bottom() - bounds.bottom()
            self.assertEqual((x, y), (40, 40))
        self.action(self.action(menu, "Reading time").menu(), "Long").trigger()
        self.assertEqual(self.overlay.hold_timer.interval(), 7500)
        restored = QSettings(self.path, QSettings.Format.IniFormat)
        self.assertEqual(restored.value("corner"), "Bottom right")
        self.assertEqual(restored.value("screen"), "Left")
        self.assertEqual(restored.value("reading_time"), "Long")
        self.assertTrue(restored.value("reduce_motion", type=bool))

    def test_small_display_and_disconnected_display_fallback(self):
        self.settings.setValue("screen", "Small")
        self.manager.preview()
        self.assertEqual(self.overlay.screen().name(), "Small")
        self.assertTrue(self.overlay.screen().availableGeometry().contains(self.overlay.geometry()))
        self.assertTrue(self.overlay.scaled_card.isVisible())
        self.settings.setValue("screen", "disconnected")
        self.overlay.refresh_placement()
        self.assertEqual(self.overlay.screen(), self.app.primaryScreen())
        self.assertEqual(self.settings.value("screen"), "disconnected")
        self.assertTrue(self.overlay.scaled_card.isHidden())

    def test_erase_menu_resets_paused_session_only_after_confirmation(self):
        history = ArchiveHistory(Path(self.path).with_suffix(".sqlite3"))
        runner = ObservationRunner(60, history)
        replay("on-time", history=history)
        self.controls.erase_requested.connect(runner.erase_history)
        self.action(self.controls.menu, "Reduce motion").trigger()
        old_session = runner.session
        erase = self.action(self.controls.menu, "Erase archive history…")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            erase.trigger()
        self.assertIs(old_session, runner.session)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            erase.trigger()
        self.assertIsNot(old_session, runner.session)
        self.assertEqual(runner.session.timeline.score, 85)
        self.assertIsNone(runner.worker)
        self.assertTrue(self.settings.value("reduce_motion", type=bool))

    def test_motion_and_preview_yield_to_live_verdict(self):
        self.manager.preview()
        card = self.overlay.current_card
        self.assertTrue(card.reveal_timer.isActive())
        self.assertLess(len(card.header.text()), len(card.headline))
        self.action(self.controls.menu, "Reduce motion").trigger()
        self.assertFalse(card.reveal_timer.isActive())
        self.assertEqual(card.header.text(), card.headline)
        self.assertEqual(self.overlay.phase, "holding")
        messages = []
        replay("on-time", lambda _, msg: messages.append(msg))
        verdict = next(m for m in messages if m.observation.event_type == "PredictionVerified")
        self.manager.process_transmission(verdict)
        self.assertEqual(self.overlay.current_card.header.text(), "PREDICTION VERIFIED")
        self.manager.preview()
        self.assertTrue(self.manager.preview_pending)
        self.overlay.force_finish()
        self.assertEqual(self.overlay.current_card.header.text(), "FORECAST PREVIEW")
        self.manager.clear()
        self.assertFalse(self.overlay.isVisible())
        self.assertFalse(self.overlay.hold_timer.isActive())

    def test_story_waits_for_visible_verdict_and_fits_scaled_display(self):
        history = ArchiveHistory(Path(self.path).with_suffix(".sqlite3"), today=lambda: date(2026, 1, 7))
        overlay = TemporalOverlay(self.settings)
        manager = NotificationManager(overlay, history)
        self.addCleanup(manager.clear)
        self.settings.setValue("screen", "Small")
        verdicts = []
        replay("on-time", lambda _, tx: verdicts.append(tx) if tx.observation.event_type == "PredictionVerified"
               else None, history=history)
        verdict, = verdicts
        manager.process_transmission(verdict)
        manager.process_transmission(verdict)
        self.assertEqual(overlay.phase, "entering")
        self.assertEqual(len(manager.queue), 1)
        manager.clear()
        manager.preview()
        manager.clear()
        manager.process_transmission(verdict)
        for _ in range(40):
            if overlay.phase == "holding":
                break
            QTest.qWait(50)
        self.assertEqual(overlay.phase, "holding")
        self.assertIn("Intake", overlay.current_card.lore_label.text())
        image = overlay.scaled_card.pixmap().toImage()
        card = overlay.current_card
        label = card.lore_label
        origin = label.mapTo(card, QPoint(0, 0))
        self.assertTrue(card.rect().contains(label.rect().translated(origin)))
        ratio = image.devicePixelRatio()
        ink = any(
            image.pixelColor(x, y).name() == "#a79ce5"
            for y in range(int(origin.y() * ratio), int((origin.y() + label.height()) * ratio))
            for x in range(int(origin.x() * ratio), int((origin.x() + label.width()) * ratio))
        )
        self.assertTrue(ink, "Scaled verdict omitted the story text")
        self.assertTrue(overlay.screen().availableGeometry().contains(overlay.geometry()))
        manager.clear()
        self.settings.setValue("reduce_motion", True)
        manager.process_transmission(verdict)
        label = overlay.current_card.lore_label
        self.assertFalse(label and "Incident 2047 / Intake" in label.text())

    def test_pause_releases_monitors_freezes_clock_and_rejects_old_deliveries(self):
        ready = threading.Event()
        messages = []
        # Monitor I/O stays synthetic. The worker and GUI-thread delivery are real.
        with (patch("src.main.time.monotonic", return_value=100) as clock,
              patch("src.main.KeyboardMonitor") as keyboard,
              patch("src.main.WindowMonitor"),
              patch("src.main.IdleMonitor") as idle):
            idle.return_value.poll.side_effect = ready.set
            runner = ObservationRunner(60)
            runner.transmission_ready.connect(messages.append)
            try:
                runner.start()
                self.assertTrue(ready.wait(2))
                session = runner.session
                source = runner.stop_event
                runner.stop()
                keyboard.return_value.stop.assert_called_once()
                frozen = runner.active_time()
                clock.return_value += 300
                self.assertEqual(runner.active_time(), frozen)
                ready.clear()
                runner.start()
                self.assertTrue(ready.wait(2))
                self.assertIs(runner.session, session)
                self.assertEqual(runner.active_time(), frozen)
                runner._deliver(source, object())
                self.assertFalse(messages)
                self.assertEqual(keyboard.call_count, 2)
            finally:
                runner.stop()
            self.assertEqual(keyboard.return_value.stop.call_count, 2)
