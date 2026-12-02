"""Replay the coding-to-browser forecast using synthetic monitor events."""

import argparse
import random

from src.backend import ArchiveSession
from src.core.event_bus import EventTypes
from src.ui.parser import TransmissionParser


# Elapsed seconds since the correction burst. None keeps the editor active.
BROWSER_SWITCH = {"on-time": 30, "stay": None, "late": 90.5}


def replay(scenario):
    elapsed = 0.0
    cards = []

    def collect(text):
        cards.append((elapsed, TransmissionParser.parse(text)))

    session = ArchiveSession(collect, clock=lambda: elapsed)
    session.bus.publish(EventTypes.WINDOW_CHANGED, {"app_name": "VS Code", "category": "coding"})
    session.bus.publish(EventTypes.BACKSPACE_BURST, {"backspace_count": 6})

    # Match the live loop: monitor events arrive before the half-second timer poll.
    # The late switch is the first input after expiry, before that poll can run.
    while elapsed < 91:
        elapsed += 0.5
        if elapsed == BROWSER_SWITCH[scenario]:
            session.bus.publish(EventTypes.WINDOW_CHANGED, {"app_name": "Firefox", "category": "browser"})
        session.poll()
    return cards


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=[*BROWSER_SWITCH, "all"], default="all", nargs="?")
    args = parser.parse_args()
    scenarios = BROWSER_SWITCH if args.scenario == "all" else [args.scenario]
    for scenario in scenarios:
        random.seed(83)  # Repeat template choices in this standalone demo.
        print(f"\n[{scenario}]")
        for seconds, card in replay(scenario):
            print(f"{seconds:5.1f}s  {card['header']}  {card['behavior']}")


if __name__ == "__main__":
    main()
