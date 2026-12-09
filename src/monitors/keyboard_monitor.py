import time
from threading import Lock
from pynput import keyboard

import sys
import os

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))
from src.core.event_bus import EventTypes, EventBus


class KeyboardMonitor:
    def __init__(self, event_bus, foreground_window=None):
        self.event_bus = event_bus
        self.foreground_window = foreground_window
        self.settled_window = None
        self.input_lock = Lock()
        self.total_keys = 0
        self.backspace_count = 0
        self.enter_count = 0

        self.key_timestamps = []
        self.backspace_timestamps = []

        self.kpm_window_seconds = 10.0
        self.high_velocity_kpm = 250
        self.backspace_burst_window = 5.0
        self.backspace_burst_threshold = 6

        self.last_velocity_alert_time = float("-inf")
        self.last_backspace_alert_time = float("-inf")

        self.listener = None

    def on_press(self, key):
        with self.input_lock:
            if self.foreground_window is not None:
                if not self.settled_window:
                    return
                if self.foreground_window() != self.settled_window:
                    self._reset_window(None)
                    return
            now = time.monotonic()
            self.key_timestamps.append(now)
            self.total_keys += 1
            if key == keyboard.Key.backspace:
                self.backspace_timestamps.append(now)
                self.backspace_count += 1
            elif key == keyboard.Key.enter:
                self.enter_count += 1

    def _reset_window(self, window):
        self.settled_window = window
        self.key_timestamps.clear()
        self.backspace_timestamps.clear()

    def _clean_old_timestamps(self, timestamps, window_size, current_time):
        cutoff_time = current_time - window_size
        while timestamps and timestamps[0] < cutoff_time:
            timestamps.pop(0)

    def start(self):
        self.listener = keyboard.Listener(on_press=self.on_press)
        self.listener.start()
        self.listener.wait()

    def stop(self):
        if self.listener:
            self.listener.stop()
            self.listener.join()
            self.listener = None

    def poll(self, settled_window=None):
        with self.input_lock:
            if self.foreground_window is not None:
                if settled_window and self.foreground_window() != settled_window:
                    settled_window = None
                if settled_window != self.settled_window:
                    self._reset_window(settled_window)
                if not settled_window:
                    return
            now = time.monotonic()
            self._clean_old_timestamps(self.key_timestamps, self.kpm_window_seconds, now)
            self._clean_old_timestamps(self.backspace_timestamps, self.backspace_burst_window, now)
            current_kpm = int(len(self.key_timestamps) * 60.0 / self.kpm_window_seconds)
            backspaces = len(self.backspace_timestamps)

        # PUBLISH HIGH VELOCITY TYPING
        if current_kpm >= self.high_velocity_kpm:
            if (now - self.last_velocity_alert_time) > 10.0:
                self.event_bus.publish(EventTypes.HIGH_VELOCITY_TYPING, {
                    "current_kpm": current_kpm
                })
                self.last_velocity_alert_time = now

        # PUBLISH BACKSPACE BURST
        if backspaces >= self.backspace_burst_threshold:
            if (now - self.last_backspace_alert_time) > 5.0:
                self.event_bus.publish(EventTypes.BACKSPACE_BURST, {
                    "backspace_count": backspaces
                })
                self.last_backspace_alert_time = now


if __name__ == "__main__":
    test_bus = EventBus()
    test_bus.subscribe(EventTypes.HIGH_VELOCITY_TYPING, lambda e, p: print(f"[{e}] {p}"))
    test_bus.subscribe(EventTypes.BACKSPACE_BURST, lambda e, p: print(f"[{e}] {p}"))

    monitor = KeyboardMonitor(test_bus)
    monitor.start()
    print("Keyboard Monitor running in standalone mode (PubSub). Press Ctrl+C to stop.")
    try:
        while True:
            monitor.poll()
            time.sleep(1)
    except KeyboardInterrupt:
        monitor.stop()
