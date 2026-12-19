from PyQt6.QtCore import (
    QEasingCurve, QParallelAnimationGroup, QPoint, QPropertyAnimation, QSettings, Qt, QTimer, pyqtSignal,
)
from PyQt6.QtWidgets import QApplication, QLabel, QWidget

from .components import TransmissionCard


def corner_position(area, size, corner):
    spare_x = max(0, area.width() - size.width())
    spare_y = max(0, area.height() - size.height())
    margin_x = min(40, spare_x // 2)
    margin_y = min(40, spare_y // 2)
    x = margin_x if corner.endswith("left") else spare_x - margin_x
    y = spare_y - margin_y if corner.startswith("Bottom") else margin_y
    return area.topLeft() + QPoint(x, y)


class TemporalOverlay(QWidget):
    overlay_freed = pyqtSignal()
    card_held = pyqtSignal(object)

    def __init__(self, settings=None):
        super().__init__()
        self.settings = settings if settings is not None else QSettings("Future Archive", "Future Archive")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.current_card = None
        self.next_card_data = None
        self.scaled_card = QLabel(self)
        self.scaled_card.hide()
        self.phase = "hidden"

        self.anim_group = QParallelAnimationGroup(self)
        self.fade_anim = QPropertyAnimation(self, b"windowOpacity")
        self.slide_anim = QPropertyAnimation(self, b"pos")
        self.slide_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim_group.addAnimation(self.fade_anim)
        self.anim_group.addAnimation(self.slide_anim)
        self.anim_group.finished.connect(self._animation_finished)
        self.hold_timer = QTimer(self)
        self.hold_timer.setSingleShot(True)
        self.hold_timer.timeout.connect(self._start_fade_out)

        app = QApplication.instance()
        for screen in app.screens():
            self._watch_screen(screen)
        app.screenAdded.connect(self._watch_screen)
        app.screenRemoved.connect(self.refresh_placement)
        app.primaryScreenChanged.connect(self.refresh_placement)

    def _watch_screen(self, screen):
        screen.availableGeometryChanged.connect(self.refresh_placement)
        self.refresh_placement()

    def _place(self):
        name = self.settings.value("screen", "")
        app = QApplication.instance()
        screen = next((item for item in app.screens() if item.name() == name), app.primaryScreen())
        if screen is None:
            return self.pos()
        if self.screen() != screen:
            self.setScreen(screen)
        area = screen.availableGeometry()
        card = self.current_card
        card.ensurePolished()
        card.adjustSize()
        size = card.size()
        if size.width() > area.width() or size.height() > area.height():
            # Preserve the whole dossier on small or highly scaled displays.
            card.finish_headline()
            size = size.scaled(area.size(), Qt.AspectRatioMode.KeepAspectRatio)
            pixmap = card.grab()
            self.scaled_card.setPixmap(pixmap)
            self.scaled_card.setScaledContents(True)
            self.scaled_card.resize(size)
            card.hide()
            self.scaled_card.show()
        else:
            self.scaled_card.hide()
            card.show()
        self.setFixedSize(size)
        corner = self.settings.value("corner", "Top right")
        target = corner_position(area, size, corner)
        self.move(target)
        return target

    def refresh_placement(self):
        if self.phase == "hidden":
            return
        self.anim_group.stop()
        self.current_card.finish_headline()
        self._place()
        if self.phase == "exiting":
            self._finish_exit()
        else:
            self._hold()

    def display_card(self, parsed_data, duration_ms):
        self.dismiss()
        self.story_verdict = parsed_data.get("story_verdict")
        self.current_duration = duration_ms
        self.current_card = TransmissionCard(parsed_data)
        self.current_card.setParent(self)
        self.phase = "entering"
        target = self._place()
        reduced = self.settings.value("reduce_motion", False, type=bool)
        self.setWindowOpacity(1.0 if reduced else 0.0)
        self.show()
        if reduced:
            self._hold()
            return
        if parsed_data.get("animate_header") and self.scaled_card.isHidden():
            self.current_card.reveal_headline()
        area = self.screen().availableGeometry()
        offset = min(20, max(0, area.bottom() - self.geometry().bottom()))
        self._animate(target + QPoint(0, offset), target, 0.0, 1.0, 400, 600)

    def _animate(self, start, target, opacity, end_opacity, fade_ms, slide_ms):
        self.anim_group.stop()
        self.fade_anim.setDuration(fade_ms)
        self.fade_anim.setStartValue(opacity)
        self.fade_anim.setEndValue(end_opacity)
        self.slide_anim.setDuration(slide_ms)
        self.slide_anim.setStartValue(start)
        self.slide_anim.setEndValue(target)
        self.anim_group.start()

    def interrupt_card(self, parsed_data, duration_ms):
        self.next_card_data = (parsed_data, duration_ms)
        self._start_fade_out()

    def force_finish(self):
        self.next_card_data = None
        self._start_fade_out()

    def _start_fade_out(self):
        if self.phase in ("hidden", "exiting"):
            return
        self.phase = "exiting"
        self.hold_timer.stop()
        if self.settings.value("reduce_motion", False, type=bool):
            self._finish_exit()
        else:
            self._animate(self.pos(), self.pos(), self.windowOpacity(), 0.0, 400, 400)

    def _animation_finished(self):
        if self.phase == "entering":
            self._hold()
        elif self.phase == "exiting":
            self._finish_exit()

    def _hold(self):
        self.phase = "holding"
        self.setWindowOpacity(1.0)
        if self.story_verdict is not None:
            verdict = self.story_verdict
            self.story_verdict = None
            self.card_held.emit(verdict)
        factor = {"Short": 0.75, "Long": 1.5}.get(self.settings.value("reading_time"), 1.0)
        self.hold_timer.start(round(self.current_duration * factor))

    def show_lore(self, fragment):
        self.current_card.set_lore(fragment)
        self._place()

    def _finish_exit(self):
        following = self.next_card_data
        self.dismiss()
        if following:
            self.display_card(*following)
        else:
            self.overlay_freed.emit()

    def dismiss(self):
        self.story_verdict = None
        self.phase = "hidden"
        self.hold_timer.stop()
        self.anim_group.stop()
        self.next_card_data = None
        self.hide()
        self.scaled_card.clear()
        self.scaled_card.hide()
        if self.current_card is not None:
            self.current_card.finish_headline()
            self.current_card.hide()
            self.current_card.deleteLater()
            self.current_card = None
