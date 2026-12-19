from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QActionGroup
from PyQt6.QtWidgets import QMenu, QMessageBox, QStyle, QSystemTrayIcon, QToolButton


class DesktopControls(QObject):
    preferences_changed = pyqtSignal()
    preview_requested = pyqtSignal()
    pause_changed = pyqtSignal(bool)
    erase_requested = pyqtSignal()

    def __init__(self, app, settings):
        super().__init__(app)
        self.app = app
        self.settings = settings
        self.menu = QMenu("Future Archive")
        self.menu.addAction("Preview transmission", self.preview_requested.emit)
        self.pause_action = self.menu.addAction("Pause observation")
        self.pause_action.setCheckable(True)
        self.pause_action.toggled.connect(self._pause)
        self.menu.addSeparator()

        corners = [(name, name) for name in ("Top right", "Top left", "Bottom right", "Bottom left")]
        self._choices(self.menu.addMenu("Corner"), "corner", corners, "Top right")
        self.screens = self.menu.addMenu("Display")
        self.screens.aboutToShow.connect(self._list_screens)
        self._choices(self.menu.addMenu("Reading time"), "reading_time",
                      [("Short", "Short"), ("Standard", "Standard"), ("Long", "Long")], "Standard")
        motion = self.menu.addAction("Reduce motion")
        motion.setCheckable(True)
        motion.setChecked(settings.value("reduce_motion", False, type=bool))
        motion.toggled.connect(lambda enabled: self._save("reduce_motion", enabled))
        self.menu.addSeparator()
        self.menu.addAction("Erase archive history…", self._confirm_erase)
        self.menu.addAction("Quit Future Archive", app.quit)

        icon = app.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip("Future Archive")
        self.tray.setContextMenu(self.menu)
        self.fallback = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
        else:
            self.fallback = QToolButton()
            app.lastWindowClosed.connect(app.quit)
            self.fallback.setWindowTitle("Future Archive")
            self.fallback.setText("Future Archive controls")
            self.fallback.setMenu(self.menu)
            self.fallback.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            self.fallback.show()

    def _save(self, key, value):
        self.settings.setValue(key, value)
        self.settings.sync()
        self.preferences_changed.emit()

    def _confirm_erase(self):
        answer = QMessageBox.question(
            None, "Erase archive history?",
            "Delete saved forecast counts and story progress, and start a fresh session? Your display preferences will be kept.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.erase_requested.emit()

    def _choices(self, menu, key, choices, default):
        group = QActionGroup(menu)
        saved = self.settings.value(key, default)
        if saved not in [value for _, value in choices]:
            saved = default
        for label, value in choices:
            action = menu.addAction(label)
            group.addAction(action)
            action.setCheckable(True)
            action.setChecked(value == saved)
            action.triggered.connect(lambda _, choice=value: self._save(key, choice))
        return group

    def _list_screens(self):
        self.screens.clear()
        for group in self.screens.findChildren(QActionGroup):
            group.deleteLater()
        choices = [("Follow primary display", "")]
        for index, screen in enumerate(self.app.screens(), start=1):
            choices.append((f"{index} · {screen.model() or screen.name()}", screen.name()))
        self._choices(self.screens, "screen", choices, "")

    def _pause(self, paused):
        self.pause_changed.emit(paused)
        self.pause_action.setText("Resume observation" if paused else "Pause observation")
        self.tray.setToolTip("Future Archive (paused)" if paused else "Future Archive")

    def close(self):
        self.tray.hide()
        self.menu.close()
        if self.fallback:
            self.fallback.close()
