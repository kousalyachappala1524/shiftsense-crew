"""India mode: the DGCA FDTL rulebook (CAR Section 7 Series J Part III, Rev 1, 8 Jan 2024).

This module is the single entry point the app, the LangGraph guardrail and the benchmark use for
``?mode=india``. The maths lives in ``rules.fdtl``; the numbers live in ``rules.profiles``.
"""

from __future__ import annotations

from crew.model import Roster

from .fdtl import Report, validate_roster
from .profiles import DGCA_CAR_7J3_REV1 as PROFILE

# What is enforced, in plain words (shown in the app and the README).
RULES = [
    ("Night duty", "Any duty touching 00:00-06:00 local (IST) is night duty.", "3.11"),
    ("Night FDP", "An FDP encroaching night duty: max 10h FDP, 8h flight time, 2 landings.", "6.1.4"),
    ("Day FDP table", "1 landing: 13h FDP / 10h flight time. 2 landings: 13h / 9h. 3-6 landings: 12h30 / 12h / "
     "11h30 / 11h FDP with 8h flight time. Max 6 landings.", "6.1.1-6.1.3"),
    ("Duty period", "Duty period no more than 1h beyond the maximum allowable FDP.", "6.2"),
    ("Rest before FDP", "At least 12h, and at least as long as the preceding duty period.", "10.1"),
    ("Long duty", "If the preceding duty exceeded 18h, the rest must include a local night.", "10.4"),
    ("Weekly rest", "48h continuous incl. 2 local nights; never more than 168h between weekly rests.", "10.6"),
    ("Weekly rest after nights", "60h incl. 2 local nights if more than 3 FDPs encroached night duty in the "
     "preceding 168h.", "10.6.1"),
    ("Consecutive nights", "No more than 2 consecutive night duties, except once in 168h.", "13.1"),
    ("Standby", "Home/hotel standby max 12h, airport max 8h. Home standby >= 6h cuts the FDP by 50% of the "
     "standby; airport standby counts 100% towards the FDP.", "11.2"),
    ("Cumulative flight time", "35h / 7 days, 65h / 14 days, 100h / 28 days, 300h / 90 days, 1000h / 365 days.", "8"),
    ("Cumulative duty", "60h / 7 days, 100h / 14 days, 190h / 28 days, 600h / 90 days, 1800h / 365 days.", "8"),
    ("Local night", "8 hours between 22:00 and 08:00 (operator-defined; this app uses 22:00-06:00).", "3.10, 4.1.3"),
]


def validate(roster: Roster, crew_ids: set[str] | None = None) -> Report:
    """Validate a roster against the DGCA rulebook."""
    return validate_roster(roster, PROFILE, crew_ids)
