"""Disruptions (fog, ATC flow control) and how delays cascade through a crew's duty."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta

from crew.model import IST, Roster

MIN_TURN = timedelta(minutes=35)


@dataclass(frozen=True)
class Disruption:
    key: str
    title: str
    station: str
    start: datetime
    end: datetime
    delay: timedelta
    mode: str = "departure"   # "departure": departures from station in window; "arrival": arrivals into it

    def hits(self, sector) -> bool:
        if self.mode == "departure":
            return sector.dep == self.station and self.start <= sector.off_block < self.end
        return sector.arr == self.station and self.start <= sector.on_block < self.end


def apply_disruption(roster: Roster, dis: Disruption) -> tuple[Roster, list[str]]:
    """Delay every hit sector (a ground delay: off- and on-block move together) and push later
    sectors of the same duty so each keeps at least MIN_TURN on the ground."""
    changed: list[str] = []
    duties = []
    for d in roster.duties:
        if not d.is_flight or not any(dis.hits(s) for s in d.sectors):
            duties.append(d)
            continue
        new, prev_on = [], None
        for s in d.sectors:
            ns = s.shifted(dis.delay) if dis.hits(s) else s
            if prev_on is not None and ns.off_block < prev_on + MIN_TURN:
                ns = ns.shifted(prev_on + MIN_TURN - ns.off_block)
            new.append(ns)
            prev_on = ns.on_block
        duties.append(replace(d, sectors=tuple(new)))
        changed.append(d.duty_id)
    return roster.with_duties(duties), changed


def _at(d: date, hh: int, mm: int = 0) -> datetime:
    return datetime.combine(d, time(hh, mm), tzinfo=IST)


WED, THU, FRI = date(2026, 12, 16), date(2026, 12, 17), date(2026, 12, 18)


def random_disruption(rng, i: int = 0) -> Disruption:
    """A seeded random event in the planning week (used by property tests and the benchmark)."""
    station = rng.choice(["DEL", "DEL", "BOM", "BOM", "BLR", "HYD"])
    day = date(2026, 12, 14) + timedelta(days=rng.randrange(7))
    start = datetime.combine(day, time(rng.randrange(24)), tzinfo=IST)
    end = start + timedelta(hours=rng.choice([2, 3, 4, 5, 6]))
    delay = timedelta(minutes=rng.choice([45, 60, 90, 120, 150, 180, 240]))
    mode = rng.choice(["departure", "arrival"])
    cause = ("Fog" if station == "DEL" and (start.hour >= 19 or start.hour < 10)
             else rng.choice(["ATC flow control", "Thunderstorms", "Runway closure"]))
    what = "departures" if mode == "departure" else "arrivals"
    return Disruption(f"case-{i:02d}", f"{cause} at {station}, {start:%a %d %b %H:%M}-{end:%H:%M}: {what} held "
                      f"{int(delay.total_seconds() // 60)} min", station, start, end, delay, mode)

SCENARIOS: dict[str, Disruption] = {
    "fog-del-night": Disruption(
        "fog-del-night", "Dense fog at DEL, Wed 16 Dec 19:30-23:59: arrivals into DEL held 120 min",
        "DEL", _at(WED, 19, 30), _at(WED, 23, 59), timedelta(minutes=120), "arrival"),
    "atc-bom": Disruption(
        "atc-bom", "ATC flow control at BOM, Thu 17 Dec 19:00-23:00: departures held 75 min",
        "BOM", _at(THU, 19), _at(THU, 23), timedelta(minutes=75), "departure"),
    "fog-del-morning": Disruption(
        "fog-del-morning", "Fog at DEL, Fri 18 Dec 04:00-09:30: departures delayed 240 min (cascading)",
        "DEL", _at(FRI, 4), _at(FRI, 9, 30), timedelta(minutes=240), "departure"),
}
