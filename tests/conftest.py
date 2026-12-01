from datetime import datetime, timedelta

import pytest

from crew.model import IST, CrewMember, Duty, Roster, Sector


def t(day: int, hhmm: str, month: int = 12) -> datetime:
    """A time in December 2026, IST."""
    h, m = map(int, hhmm.split(":"))
    return datetime(2026, month, day, h, m, tzinfo=IST)


def flight_duty(duty_id, report, legs, crew="C1", post=30, **kw) -> Duty:
    """legs: [(off_block, on_block), ...]; stations alternate DEL/BOM."""
    st = ["DEL", "BOM"]
    sectors = tuple(Sector(f"DJ{100 + i}", st[i % 2], st[(i + 1) % 2], off, on) for i, (off, on) in enumerate(legs))
    return Duty(duty_id, crew, report, sectors, post_flight=timedelta(minutes=post), **kw)


def even_legs(start: datetime, n: int, block_min: int, turn_min: int = 40):
    """n sectors of block_min each, turn_min apart, first off-block at start."""
    legs, cur = [], start
    for _ in range(n):
        legs.append((cur, cur + timedelta(minutes=block_min)))
        cur = cur + timedelta(minutes=block_min + turn_min)
    return legs


def roster_of(*duties, last_weekly=None, carry=None, crew_id="C1") -> Roster:
    crew = CrewMember(crew_id, "Crew 1", "DEL", last_weekly_rest_end=last_weekly, carry_in=carry or {})
    start = min(d.occupied_start for d in duties)
    end = max(d.release for d in duties)
    return Roster({crew_id: crew}, tuple(duties), start, end)


def hard_rules(report) -> set[str]:
    return {v.rule for v in report.hard}


@pytest.fixture
def T():
    return t
