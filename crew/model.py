"""Crew planning data model.

Every datetime is timezone-aware and every duration is a ``timedelta``. Nothing here knows any
regulation: the rule engine in ``rules/`` reads these facts and decides what is legal.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
POST_FLIGHT = timedelta(minutes=30)  # post-flight duty allowance (DGCA 4.1.2: operator-defined)


def _require_aware(value: datetime, name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware, got {value!r}")


@dataclass(frozen=True)
class Sector:
    """One flight, block to block (off-block to on-block = flight time, DGCA 3.5.3)."""

    flight: str
    dep: str
    arr: str
    off_block: datetime
    on_block: datetime
    tail: str = ""

    def __post_init__(self) -> None:
        _require_aware(self.off_block, "off_block")
        _require_aware(self.on_block, "on_block")
        if self.on_block <= self.off_block:
            raise ValueError(f"{self.flight}: on-block must be after off-block")

    @property
    def block(self) -> timedelta:
        return self.on_block - self.off_block

    def shifted(self, delta: timedelta) -> "Sector":
        return replace(self, off_block=self.off_block + delta, on_block=self.on_block + delta)


@dataclass(frozen=True)
class Duty:
    """One duty period for one crew.

    kind="flight": a flight duty period (FDP) of one or more sectors.
    kind="standby": a reserve standby that did NOT turn into a flight (report..standby_end).
    A flight duty that started as a standby call-out carries ``standby_start``/``standby_place``.
    """

    duty_id: str
    crew_id: str
    report: datetime
    sectors: tuple[Sector, ...] = ()
    kind: str = "flight"
    post_flight: timedelta = POST_FLIGHT
    standby_start: datetime | None = None
    standby_place: str = "home"  # "home", "hotel" or "airport"
    standby_end: datetime | None = None
    note: str = ""

    def __post_init__(self) -> None:
        _require_aware(self.report, "report")
        if self.kind == "flight":
            if not self.sectors:
                raise ValueError(f"{self.duty_id}: a flight duty needs at least one sector")
            if self.sectors[0].off_block < self.report:
                raise ValueError(f"{self.duty_id}: first off-block is before report time")
            for a, b in zip(self.sectors, self.sectors[1:]):
                if b.off_block < a.on_block:
                    raise ValueError(f"{self.duty_id}: sectors {a.flight} and {b.flight} overlap")
            if self.standby_start is not None:
                _require_aware(self.standby_start, "standby_start")
                if self.standby_start > self.report:
                    raise ValueError(f"{self.duty_id}: standby starts after report")
        elif self.kind == "standby":
            if self.standby_end is None:
                raise ValueError(f"{self.duty_id}: a standby needs standby_end")
            _require_aware(self.standby_end, "standby_end")
            if self.standby_end <= self.report:
                raise ValueError(f"{self.duty_id}: standby must end after it starts")
        else:
            raise ValueError(f"{self.duty_id}: unknown duty kind {self.kind!r}")

    # ---- facts (no regulation in here) ---------------------------------------------------
    @property
    def is_flight(self) -> bool:
        return self.kind == "flight"

    @property
    def occupied_start(self) -> datetime:
        """When the crew stops resting: the standby start if this duty began as a standby."""
        return self.standby_start if (self.is_flight and self.standby_start) else self.report

    @property
    def fdp_end(self) -> datetime:
        """Engines off at the end of the last sector (DGCA 3.5.2)."""
        return self.sectors[-1].on_block if self.is_flight else self.standby_end

    @property
    def release(self) -> datetime:
        return self.fdp_end + self.post_flight if self.is_flight else self.standby_end

    @property
    def flight_time(self) -> timedelta:
        return sum((s.block for s in self.sectors), timedelta())

    @property
    def landings(self) -> int:
        return len(self.sectors)

    @property
    def start_station(self) -> str:
        return self.sectors[0].dep if self.sectors else ""

    @property
    def end_station(self) -> str:
        return self.sectors[-1].arr if self.sectors else ""

    def label(self) -> str:
        if not self.is_flight:
            return f"Standby ({self.standby_place})"
        return " / ".join(s.flight for s in self.sectors)


@dataclass(frozen=True)
class CrewMember:
    """A two-pilot crew unit (captain + first officer rostered together)."""

    crew_id: str
    name: str
    base: str
    role: str = "line"  # "line" or "reserve"
    last_weekly_rest_end: datetime | None = None
    # Hours accrued BEFORE the earliest duty on file, per window length in days
    # (e.g. {"flight": {90: 180.0, 365: 640.0}, "duty": {...}}); assumed evenly spread.
    carry_in: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Roster:
    crews: dict[str, CrewMember]
    duties: tuple[Duty, ...]
    horizon_start: datetime
    horizon_end: datetime
    timezone: str = "Asia/Kolkata"

    def by_crew(self) -> dict[str, list[Duty]]:
        out: dict[str, list[Duty]] = {cid: [] for cid in self.crews}
        for d in self.duties:
            out.setdefault(d.crew_id, []).append(d)
        for cid in out:
            out[cid].sort(key=lambda d: d.occupied_start)
        return out

    def with_duties(self, duties) -> "Roster":
        return replace(self, duties=tuple(duties))

    def history_start(self) -> datetime:
        return min((d.occupied_start for d in self.duties), default=self.horizon_start)


def hours(value: float) -> timedelta:
    return timedelta(minutes=round(value * 60))


def fmt_td(value: timedelta) -> str:
    """12h05m style; negative values keep their sign."""
    minutes = int(round(value.total_seconds() / 60))
    sign = "-" if minutes < 0 else ""
    minutes = abs(minutes)
    return f"{sign}{minutes // 60}h{minutes % 60:02d}m"
