"""Windows GUI entry point and an offline check for the installed bundle."""

import sys

from src.main import main


def check_installation():
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from PyQt6.QtCore import QSettings
    from PyQt6.QtWidgets import QApplication

    from src.replay import replay
    from src.ui.overlay import TemporalOverlay

    app = QApplication([sys.argv[0], "-platform", "offscreen"])
    cards = replay("on-time")
    verdicts = [card for _, card in cards if card["header"] == "PREDICTION VERIFIED"]
    if len(verdicts) != 1:
        return 1
    with TemporaryDirectory() as directory:
        settings = QSettings(str(Path(directory) / "check.ini"), QSettings.Format.IniFormat)
        settings.setValue("reduce_motion", True)
        overlay = TemporalOverlay(settings)
        overlay.display_card(verdicts[0], 1000)
        app.processEvents()
        rendered = overlay.isVisible() and not overlay.grab().isNull()
        overlay.close()
    return 0 if rendered else 1


if __name__ == "__main__":
    sys.exit(check_installation() if sys.argv[1:] == ["--self-test"] else main())
