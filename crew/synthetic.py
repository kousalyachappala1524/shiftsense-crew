"""Deterministic synthetic airline: a fictional carrier ("ZZ") with crew bases at DEL and BOM.

Builds 28 days of duties (21 days of history + the 7-day planning week, 14-20 Dec 2026) so the
7/14/28-day cumulative limits are checked on real duties; 90/365-day limits use carry-in totals.
Every assignment is made by a greedy planner that asks the FDTL validator first, so the plan it
publishes is legal by construction (and the tests prove it).
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from crew.model import IST, CrewMember, Duty, Roster, Sector
from rules.fdtl import validate_crew
from rules.profiles import DGCA_CAR_7J3_REV1, FDTLProfile

BLOCK_MIN = {
    ("DEL", "BOM"): 130, ("DEL", "BLR"): 165, ("DEL", "HYD"): 135, ("DEL", "CCU"): 130, ("DEL", "MAA"): 165,
    ("BOM", "BLR"): 95, ("BOM", "HYD"): 80, ("BOM", "MAA"): 110, ("BOM", "CCU"): 160,
    ("BLR", "HYD"): 70, ("BLR", "MAA"): 55, ("HYD", "MAA"): 70, ("CCU", "BLR"): 150, ("CCU", "HYD"): 125,
    ("CCU", "MAA"): 135,
}
HUBS = ("DEL", "BOM")
TURN = timedelta(minutes=45)
REPORT_BEFORE = timedelta(minutes=60)
PLAN_START = date(2026, 12, 14)   # Monday
PLAN_DAYS = 7
HISTORY_DAYS = 21


def block(a: str, b: str) -> timedelta:
    return timedelta(minutes=BLOCK_MIN.get((a, b)) or BLOCK_MIN[(b, a)])


@dataclass(frozen=True)
class PairingTemplate:
    code: str
    route: tuple[str, ...]   # stations, first == last == base
    first_dep: time
    kind: str                # early / day / late / night


TEMPLATES = {
    "DEL": [
        PairingTemplate("E1", ("DEL", "BOM", "DEL"), time(6, 0), "early"),
        PairingTemplate("D1", ("DEL", "BLR", "HYD", "DEL"), time(9, 30), "day"),
        PairingTemplate("D2", ("DEL", "CCU", "DEL"), time(12, 0), "day"),
        PairingTemplate("L1", ("DEL", "HYD", "BOM", "DEL"), time(16, 0), "late"),
        PairingTemplate("N1", ("DEL", "BLR", "DEL"), time(23, 30), "night"),
    ],
    "BOM": [
        PairingTemplate("E1", ("BOM", "DEL", "BOM"), time(6, 15), "early"),
        PairingTemplate("D1", ("BOM", "MAA", "BLR", "BOM"), time(9, 0), "day"),
        PairingTemplate("D2", ("BOM", "CCU", "BOM"), time(11, 45), "day"),
        PairingTemplate("L1", ("BOM", "BLR", "HYD", "BOM"), time(17, 0), "late"),
        PairingTemplate("N1", ("BOM", "DEL", "BOM"), time(23, 45), "night"),
    ],
}
# Home standby reserve windows per base per day (start hour, length h): DGCA 11.2.1 max 12h
RESERVE_WINDOWS = [(5, 12), (14, 12)]


def _dt(d: date, t: time) -> datetime:
    return datetime.combine(d, t, tzinfo=IST)


def build_pairing(base: str, tpl: PairingTemplate, d: date, seq: int) -> tuple[datetime, tuple[Sector, ...]]:
    cur = _dt(d, tpl.first_dep)
    sectors = []
    for i, (a, b) in enumerate(zip(tpl.route, tpl.route[1:])):
        on = cur + block(a, b)
        flight = f"ZZ{(100 if base == 'DEL' else 500) + seq * 10 + i}"
        sectors.append(Sector(flight, a, b, cur, on, tail=f"VT-Z{base[0]}{seq}"))
        cur = on + TURN
    return sectors[0].off_block - REPORT_BEFORE, tuple(sectors)


@dataclass
class Slot:
    slot_id: str
    base: str
    day: date
    kind: str              # template kind or "reserve"
    report: datetime
    sectors: tuple[Sector, ...] = ()
    standby_end: datetime | None = None


def _slots(base: str, d: date) -> list[Slot]:
    out = []
    for seq, tpl in enumerate(TEMPLATES[base], start=1):
        report, sectors = build_pairing(base, tpl, d, seq)
        out.append(Slot(f"{base}-{d:%m%d}-{tpl.code}", base, d, tpl.kind, report, sectors))
    for i, (start_h, length) in enumerate(RESERVE_WINDOWS, start=1):
        start = _dt(d, time(start_h))
        out.append(Slot(f"{base}-{d:%m%d}-R{i}", base, d, "reserve", start, standby_end=start + timedelta(hours=length)))
    return sorted(out, key=lambda s: s.report)


def _duty_for(slot: Slot, crew_id: str) -> Duty:
    if slot.kind == "reserve":
        return Duty(slot.slot_id, crew_id, slot.report, kind="standby", standby_end=slot.standby_end,
                    standby_place="home", note="reserve")
    return Duty(slot.slot_id, crew_id, slot.report, slot.sectors, note=slot.kind)


def build_roster(seed: int = 7, crews_per_base: int = 14, profile: FDTLProfile = DGCA_CAR_7J3_REV1,
                 history_days: int = HISTORY_DAYS) -> tuple[Roster, dict]:
    """Greedy, validator-checked roster. Returns (roster, stats)."""
    rng = random.Random(seed)
    first_day = PLAN_START - timedelta(days=history_days)
    days = [first_day + timedelta(days=i) for i in range(history_days + PLAN_DAYS)]
    anchor = _dt(first_day, time(6))
    crews: dict[str, CrewMember] = {}
    pattern: dict[str, int] = {}
    for base in HUBS:
        for i in range(1, crews_per_base + 1):
            cid = f"{base}-{i:02d}"
            fl90, fl365 = rng.uniform(150, 200), rng.uniform(640, 760)
            crews[cid] = CrewMember(
                cid, f"Crew {cid}", base, last_weekly_rest_end=anchor,
                carry_in={"flight": {90: round(fl90, 1), 365: round(fl365, 1)},
                          "duty": {90: round(fl90 * 1.9, 1), 365: round(fl365 * 1.8, 1)}})
            pattern[cid] = (i * 3 + (0 if base == "DEL" else 1)) % 7   # first of two days off each week
    duties: dict[str, list[Duty]] = {cid: [] for cid in crews}
    uncovered: list[str] = []
    load = {cid: 0 for cid in crews}

    def off(cid: str, d: date) -> bool:
        k = (d - first_day).days % 7
        return k in (pattern[cid], (pattern[cid] + 1) % 7)

    for d in days:
        for base in HUBS:
            for slot in _slots(base, d):
                cands = [c for c in crews if crews[c].base == base and not off(c, d)]
                rng.shuffle(cands)
                cands.sort(key=lambda c: (load[c], c))
                placed = False
                for cid in cands:
                    trial = duties[cid] + [_duty_for(slot, cid)]
                    if duties[cid] and duties[cid][-1].release > slot.report:
                        continue
                    viol, _ = validate_crew(crews[cid], trial, profile, history_start=anchor)
                    if not any(v.severity == "hard" for v in viol):
                        duties[cid] = trial
                        load[cid] += 1 if slot.kind == "reserve" else 2
                        placed = True
                        break
                if not placed:
                    uncovered.append(slot.slot_id)
    all_duties = tuple(x for cid in crews for x in duties[cid])
    roster = Roster(crews, all_duties, _dt(PLAN_START, time(0)), _dt(PLAN_START + timedelta(days=PLAN_DAYS), time(0)))
    plan_slots = [s.slot_id for d in days[-PLAN_DAYS:] for b in HUBS for s in _slots(b, d)]
    stats = {
        "crews": len(crews),
        "slots_planning_week": len(plan_slots),
        "uncovered_planning_week": [s for s in uncovered if s in set(plan_slots)],
        "uncovered_total": len(uncovered),
    }
    return roster, stats


def planning_week(roster: Roster) -> list[Duty]:
    return [d for d in roster.duties if roster.horizon_start <= d.report < roster.horizon_end]
