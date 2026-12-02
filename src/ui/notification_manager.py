from PyQt6.QtCore import QObject, pyqtSlot

from src.observer.observer_engine import Priority
from .parser import TransmissionParser


class NotificationManager(QObject):
    def __init__(self, overlay):
        super().__init__()
        self.overlay = overlay
        self.overlay.overlay_freed.connect(self._on_overlay_freed)
        self.current_priority = None
        self.queue = []

    @pyqtSlot(object)
    def process_transmission(self, transmission):
        parsed_data = TransmissionParser.parse(transmission.text)
        priority = transmission.observation.priority
        duration = transmission.observation.duration_ms

        if priority >= Priority.HIGH:
            # High/Critical always get queued to ensure they are seen
            self.queue.append((priority, parsed_data, duration))
            self.queue.sort(key=lambda x: x[0], reverse=True)  # Sort by highest priority

            if self.current_priority is None:
                self._pop_and_play()
            elif self.current_priority < priority:
                # Force current lower-priority card to fade out immediately to make room
                self.overlay.force_finish()

        elif priority == Priority.NORMAL:
            if self.queue or self.current_priority in [Priority.CRITICAL, Priority.HIGH]:
                # A routine card must also yield while the overlay fades for a queued forecast.
                return
            elif self.current_priority == Priority.NORMAL:
                # Interrupt and replace the current routine notification (Crossfade)
                self.overlay.interrupt_card(parsed_data, duration)
            else:
                # Screen is idle
                self.current_priority = priority
                self.overlay.display_card(parsed_data, duration)

    @pyqtSlot()
    def _on_overlay_freed(self):
        """Called when the overlay has completely faded out and is empty."""
        self.current_priority = None
        if self.queue:
            self._pop_and_play()

    def _pop_and_play(self):
        priority, data, duration = self.queue.pop(0)
        self.current_priority = priority
        self.overlay.display_card(data, duration)
