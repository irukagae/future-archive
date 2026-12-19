"""Replay the coding-to-browser forecast using synthetic monitor events."""

import argparse
import random
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from src.backend import ArchiveSession
from src.core.archive_history import ArchiveHistory
from src.core.event_bus import EventTypes
from src.ui.parser import TransmissionParser


# (first browser sample, first editor sample on return), relative to the correction burst.
BROWSER_VISITS = {
    "on-time": (30, 35),
    "stay": (None, None),
    "late": (90.5, None),
    "quick-return": (30, 30.5),
    "verdict-priority": (30, None),
}


def replay(scenario, on_transmission=None, *, history=None):
    elapsed = -1.0
    cards = []

    def collect(transmission):
        cards.append((elapsed, TransmissionParser.parse(transmission.text)))
        if on_transmission:
            on_transmission(elapsed, transmission)

    session = ArchiveSession(collect, clock=lambda: elapsed, history=history)
    start, end = BROWSER_VISITS[scenario]
    while elapsed <= 92:
        in_browser = start is not None and elapsed >= start and (end is None or elapsed < end)
        app, category = ("Firefox", "browser") if in_browser else ("VS Code", "coding")
        session.bus.publish(EventTypes.FOREGROUND_SAMPLED, {"app_name": app, "category": category})
        if elapsed == 0 or (scenario == "verdict-priority" and elapsed == 29):
            session.bus.publish(EventTypes.BACKSPACE_BURST, {"backspace_count": 6})
        session.poll()
        elapsed += 0.5
    return cards


def replay_incident_session(history, scenario, show_fragment):
    def present(_, transmission):
        history.present_incident(transmission.observation, show_fragment)

    replay(scenario, present, history=history)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=[*BROWSER_VISITS, "cross-day", "incident-2047", "all"],
                        default="all", nargs="?")
    args = parser.parse_args()
    if args.scenario == "incident-2047":
        with TemporaryDirectory() as directory:
            for day, scenario in [(7, "on-time"), (8, "on-time"), (9, "stay")]:
                session_day = date(2026, 1, day)
                history = ArchiveHistory(Path(directory) / "archive.sqlite3", today=lambda: session_day)
                print(f"\n[{session_day} / {scenario}]")
                replay_incident_session(history, scenario, print)
        return
    if args.scenario == "cross-day":
        with TemporaryDirectory() as directory:
            for day in (date(2026, 1, 7), date(2026, 1, 7), date(2026, 1, 8)):
                history = ArchiveHistory(Path(directory) / "archive.sqlite3", today=lambda: day)
                for _, card in replay("on-time", history=history):
                    if card["header"] == "PREDICTION VERIFIED":
                        print(day, card["behavior"])
        return
    scenarios = BROWSER_VISITS if args.scenario == "all" else [args.scenario]
    for scenario in scenarios:
        random.seed(83)  # Repeat template choices in this standalone demo.
        print(f"\n[{scenario}]")
        for seconds, card in replay(scenario):
            print(f"{seconds:5.1f}s  {card['header']}  {card['behavior']}")


if __name__ == "__main__":
    main()
