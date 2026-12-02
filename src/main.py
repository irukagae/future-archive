import argparse
import logging
import signal
import sys
import threading
from pathlib import Path

# Keep existing IDE configurations that run this file directly working.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtWidgets import QApplication

from src.backend import ArchiveSession
from src.monitors.idle_monitor import IdleMonitor
from src.monitors.keyboard_monitor import KeyboardMonitor
from src.monitors.window_monitor import WindowMonitor
from src.ui.notification_manager import NotificationManager
from src.ui.overlay import TemporalOverlay


class SignalBridge(QObject):
    transmission_ready = pyqtSignal(object)
    backend_failed = pyqtSignal(int)


def run_backend(bridge, stop, idle_seconds):
    def emit_transmission(transmission):
        bridge.transmission_ready.emit(transmission)
        print(transmission.text, flush=True)

    try:
        session = ArchiveSession(emit_transmission)
        window = WindowMonitor(session.bus)
        keyboard = KeyboardMonitor(session.bus)
        idle = IdleMonitor(session.bus, idle_threshold_seconds=idle_seconds)
        keyboard.start()
        try:
            while not stop.is_set():
                window.poll()
                keyboard.poll()
                idle.poll()
                session.poll()
                stop.wait(0.5)
        finally:
            keyboard.stop()
    except Exception:
        logging.exception("Future Archive monitoring stopped")
        bridge.backend_failed.emit(1)


def main():
    parser = argparse.ArgumentParser(description="Run the Future Archive desktop overlay.")
    parser.add_argument("--demo", action="store_true", help="Detect idle after 5 seconds (normally 60).")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    app = QApplication([sys.argv[0]])
    overlay = TemporalOverlay()
    manager = NotificationManager(overlay)
    bridge = SignalBridge()
    bridge.transmission_ready.connect(manager.process_transmission)
    bridge.backend_failed.connect(app.exit)
    stop = threading.Event()
    worker = threading.Thread(target=run_backend, args=(bridge, stop, 5 if args.demo else 60))

    # Give Python a chance to dispatch console signals while Qt owns the event loop.
    heartbeat = QTimer()
    heartbeat.timeout.connect(lambda: None)
    heartbeat.start(250)
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    print("Future Archive is running. Press Ctrl+C to quit.", flush=True)
    worker.start()
    try:
        return app.exec()
    finally:
        stop.set()
        worker.join()


if __name__ == "__main__":
    sys.exit(main())
