from PyQt6.QtCore import QObject, pyqtSlot

from src.core.event_bus import EventTypes
from src.observer.observer_engine import Priority
from .parser import TransmissionParser


class NotificationManager(QObject):
    def __init__(self, overlay):
        super().__init__()
        self.overlay = overlay
        self.overlay.overlay_freed.connect(self._on_overlay_freed)
        self.current_priority = None
        self.queue = []
        self.preview_pending = False
        self.previewing = False

    def clear(self):
        self.queue.clear()
        self.current_priority = None
        self.previewing = self.preview_pending = False
        self.overlay.dismiss()

    @pyqtSlot()
    def preview(self):
        if self.queue or self.current_priority in (Priority.HIGH, Priority.CRITICAL):
            self.preview_pending = True
            return
        self.preview_pending = False
        self.previewing = True
        self.current_priority = Priority.NORMAL
        self.overlay.display_card({
            "header": "FORECAST PREVIEW", "animate_header": True, "severity": "LOW",
            "behavior": "A switch from the editor to the browser is expected within 90 seconds.",
            "stability_old": "85%", "stability_new": "85%", "delta": "0%",
            "analysis_title": "Archive note", "analysis_text": "Sample transmission for display calibration.",
            "metadata": ["Archive ID: PREVIEW"], "lore": None,
        }, 5000)

    @pyqtSlot(object)
    def process_transmission(self, transmission):
        parsed_data = TransmissionParser.parse(transmission.text)
        parsed_data["animate_header"] = transmission.observation.event_type == EventTypes.PREDICTION_REGISTERED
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
            if self.previewing or self.queue or self.current_priority in [Priority.CRITICAL, Priority.HIGH]:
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
        self.previewing = False
        if self.queue:
            self._pop_and_play()
        elif self.preview_pending:
            self.preview()

    def _pop_and_play(self):
        priority, data, duration = self.queue.pop(0)
        self.current_priority = priority
        self.overlay.display_card(data, duration)
