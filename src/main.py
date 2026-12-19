import argparse
import logging
import os
import signal
import sqlite3
import sys
import threading
import time
import win32gui
from pathlib import Path

# Keep existing IDE configurations that run this file directly working.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtCore import QObject, QSettings, QTimer, pyqtSignal, pyqtSlot
from PyQt6.QtWidgets import QApplication, QMessageBox

from src.backend import ArchiveSession
from src.core.archive_history import ArchiveHistory
from src.monitors.idle_monitor import IdleMonitor
from src.monitors.keyboard_monitor import KeyboardMonitor
from src.monitors.window_monitor import WindowMonitor
from src.ui.notification_manager import NotificationManager
from src.ui.overlay import TemporalOverlay
from src.ui.desktop_controls import DesktopControls


class ObservationRunner(QObject):
    transmission_ready = pyqtSignal(object)
    backend_failed = pyqtSignal(int)
    _queued = pyqtSignal(object, object)

    def __init__(self, idle_seconds, history=None):
        super().__init__()
        self.idle_seconds = idle_seconds
        self.paused_at = time.monotonic()
        self.paused_seconds = 0.0
        self.worker = None
        self.stop_event = threading.Event()
        self.history = history
        self.session = ArchiveSession(self._publish, clock=self.active_time, history=history)
        self._queued.connect(self._deliver)

    def active_time(self):
        now = self.paused_at if self.paused_at is not None else time.monotonic()
        return now - self.paused_seconds

    def start(self):
        if self.worker is not None:
            return
        self.paused_seconds += time.monotonic() - self.paused_at
        self.paused_at = None
        self.stop_event = threading.Event()
        self.worker = threading.Thread(target=self._run, name="Future Archive monitors")
        self.worker.start()

    def stop(self):
        if self.worker is None:
            return
        self.stop_event.set()
        self.worker.join()
        self.worker = None
        self.paused_at = time.monotonic()
        self.session.observer.reset_pending_switches()

    def _publish(self, transmission):
        self._queued.emit(self.stop_event, transmission)

    def erase_history(self):
        was_running = self.worker is not None
        self.stop()
        try:
            self.history.erase()
            self.session = ArchiveSession(self._publish, clock=self.active_time, history=self.history)
        finally:
            if was_running:
                self.start()

    @pyqtSlot(object, object)
    def _deliver(self, source, transmission):
        if not source.is_set():
            self.transmission_ready.emit(transmission)
            print(transmission.text, flush=True)

    def _run(self):
        try:
            window = WindowMonitor(self.session.bus)
            keyboard = KeyboardMonitor(self.session.bus, foreground_window=win32gui.GetForegroundWindow)
            idle = IdleMonitor(self.session.bus, idle_threshold_seconds=self.idle_seconds)
            keyboard.start()
            try:
                while not self.stop_event.is_set():
                    window.poll()
                    keyboard.poll(None if self.session.observer.focus_uncertain else window.sampled_hwnd)
                    idle.poll()
                    self.session.poll()
                    self.stop_event.wait(0.5)
            finally:
                keyboard.stop()
        except Exception:
            logging.exception("Future Archive monitoring stopped")
            self.backend_failed.emit(1)


def main():
    parser = argparse.ArgumentParser(description="Run the Future Archive desktop overlay.")
    parser.add_argument("--demo", action="store_true", help="Detect idle after 5 seconds (normally 60).")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    app = QApplication([sys.argv[0]])
    app.setQuitOnLastWindowClosed(False)
    settings = QSettings("Future Archive", "Future Archive")
    overlay = TemporalOverlay(settings)
    history = ArchiveHistory(Path(os.environ["LOCALAPPDATA"]) / "Future Archive" / "archive.sqlite3")
    manager = NotificationManager(overlay, history)
    runner = ObservationRunner(5 if args.demo else 60, history)
    runner.transmission_ready.connect(manager.process_transmission)
    runner.backend_failed.connect(app.exit)
    controls = DesktopControls(app, settings)
    controls.preferences_changed.connect(overlay.refresh_placement)
    controls.preview_requested.connect(manager.preview)

    def erase_history():
        try:
            runner.erase_history()
        except (OSError, sqlite3.Error) as error:
            QMessageBox.warning(None, "Future Archive", f"Could not erase the archive.\n{error}")
        else:
            manager.clear()

    controls.erase_requested.connect(erase_history)

    def set_paused(paused):
        manager.clear()
        if paused:
            runner.stop()
        else:
            runner.start()

    controls.pause_changed.connect(set_paused)

    # Give Python a chance to dispatch console signals while Qt owns the event loop.
    heartbeat = QTimer()
    heartbeat.timeout.connect(lambda: None)
    heartbeat.start(250)
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    print("Future Archive is running. Open its desktop controls or press Ctrl+C to quit.", flush=True)
    runner.start()
    try:
        return app.exec()
    finally:
        runner.stop()
        manager.clear()
        controls.close()


if __name__ == "__main__":
    sys.exit(main())
