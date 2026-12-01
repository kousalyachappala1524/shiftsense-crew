"""Circadian Load Index (CLI): a transparent, heuristic fatigue score.

It is NOT a validated bio-mathematical fatigue model (such as SAFE, FAID or BAM). It only ranks
recovery options consistently, and every point can be traced to a duty fact:

  2.0 per hour of FDP inside the window of circadian low (02:00-06:00 local)
  1.0 per hour of FDP between 00:00 and 02:00 local
  1.0 if report time is before 06:00 local, 0.5 if between 06:00 and 07:00
  0.5 per hour of FDP beyond 10h
  0.5 per landing in a night-encroaching FDP, 0.1 per landing otherwise
  0.5 if the rest before the duty was under 14h
"""

from __future__ import annotations

from datetime import time, timedelta
from zoneinfo import ZoneInfo

from crew.model import Duty, Roster
from rules.fdtl import _daily_windows, overlap

TZ = ZoneInfo("Asia/Kolkata")


def _hours_in(start, end, t0: time, t1: time) -> float:
    return sum((overlap(start, end, ws, we) for _, ws, we in _daily_windows(start, end, TZ, t0, t1)),
               timedelta()).total_seconds() / 3600


def duty_cli(d: Duty, rest_before: timedelta | None = None) -> float:
    if not d.is_flight:
        return 0.0
    # Home standby is not duty (the pilot may be asleep); airport standby counts like the CAR does.
    start = d.standby_start if (d.standby_start is not None and d.standby_place == "airport") else d.report
    end = d.fdp_end
    wocl = _hours_in(start, end, time(2), time(6))
    early_night = _hours_in(start, end, time(0), time(2))
    report_local = d.report.astimezone(TZ).time()
    score = 2.0 * wocl + 1.0 * early_night
    score += 1.0 if report_local < time(6) else (0.5 if report_local < time(7) else 0.0)
    fdp_h = (end - start).total_seconds() / 3600
    score += 0.5 * max(0.0, fdp_h - 10)
    night = wocl + early_night > 0
    score += (0.5 if night else 0.1) * d.landings
    if rest_before is not None and rest_before < timedelta(hours=14):
        score += 0.5
    return round(score, 3)


def crew_cli(duties: list[Duty], window_start=None, window_end=None) -> float:
    duties = sorted(duties, key=lambda d: d.occupied_start)
    total, prev = 0.0, None
    for d in duties:
        rest = d.occupied_start - prev.release if prev is not None else None
        prev = d
        if window_start is not None and not (window_start <= d.occupied_start < window_end):
            continue
        total += duty_cli(d, rest)
    return round(total, 3)


def roster_cli(roster: Roster, crew_ids: set[str]) -> float:
    by = roster.by_crew()
    return round(sum(crew_cli(by.get(c, []), roster.horizon_start, roster.horizon_end) for c in crew_ids), 3)
