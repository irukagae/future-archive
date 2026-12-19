"""Incident 2047 fragments attached to playable browser forecast verdicts."""

from src.core.event_bus import EventTypes


def next_scene(previous, event_type, evidence):
    day = evidence["verdict_date"]
    if previous is None:
        if event_type == EventTypes.PREDICTION_VERIFIED:
            return "slip", (
                "Incident 2047 / Intake\n"
                "A blue carbon slip is pinned to your browser forecast. "
                "Someone punched two boxes in it and left the second one empty."
            )
        return None

    scene, shown_for_day = previous
    if scene == "slip" and event_type == EventTypes.PREDICTION_VERIFIED:
        earlier = evidence.get("previous_verdict_date")
        if earlier and shown_for_day <= earlier < day:
            return "impression", (
                "Incident 2047 / Carbon copy\n"
                f"Your confirmed crossing on {earlier} left a dent in the blue slip. "
                "Today's crossing fits it exactly. Under the empty box you can read one word: STAY."
            )
    if scene == "impression" and event_type == EventTypes.PREDICTION_AVERTED and day >= shown_for_day:
        return "release", (
            "Incident 2047 / Release order\n"
            "The browser deadline passed. Ink comes through the box marked STAY: "
            '"Release the subject when a forecast fails." The blue slip was your exit form.'
        )
    return None
