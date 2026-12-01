"""Versioned FDTL rulebooks. Every number the engine enforces lives here, next to its source.

India (DGCA): Civil Aviation Requirement Section 7 Series J Part III, "Flight Duty Period, Flight
Time Limitations and Prescribed Rest Periods - Flight crew engaged in scheduled air transport",
Rev 1 dated 8 January 2024 (two-pilot, unaugmented operations). Paragraph numbers are quoted on
every rule. Check later revisions and your operator's DGCA-approved FDTL scheme before relying on
this for live operations.

Global baseline: a deliberately simplified comparison rulebook inspired by EASA ORO.FTL
(EU Reg. 965/2012 as amended by 83/2014). It is NOT a legal implementation of EASA FTL: the FDP
table is reduced to "13h minus 30 min per sector after the second, minus 1h if the FDP touches the
WOCL", and extensions, split duty and acclimatisation states are not modelled.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import time, timedelta
from typing import Callable

H = lambda x: timedelta(minutes=round(x * 60))  # noqa: E731


@dataclass(frozen=True)
class FDPLimit:
    max_flight_time: timedelta | None
    max_fdp: timedelta
    max_landings: int | None
    row: str  # where the limit comes from, e.g. "DGCA 6.1.1 (3 landings)"


def dgca_fdp_limit(landings: int, encroaches_night: bool) -> FDPLimit:
    """DGCA CAR 7-J-III para 6.1 table, two-pilot operation, within the acclimatised zone."""
    if encroaches_night:
        return FDPLimit(H(8), H(10), 2, "DGCA 6.1.4 (FDP encroaching night duty)")
    if landings <= 1:
        return FDPLimit(H(10), H(13), 1, "DGCA 6.1.3 (1 landing)")
    if landings == 2:
        return FDPLimit(H(9), H(13), 2, "DGCA 6.1.2 (2 landings)")
    table = {3: 12.5, 4: 12.0, 5: 11.5, 6: 11.0}
    if landings <= 6:
        return FDPLimit(H(8), H(table[landings]), 6, f"DGCA 6.1.1 ({landings} landings)")
    return FDPLimit(H(8), H(11), 6, "DGCA 6.1.1 (more than 6 landings)")


def baseline_fdp_limit(landings: int, encroaches_wocl: bool) -> FDPLimit:
    """Simplified EASA-style FDP: 13h for up to 2 sectors, -30 min per extra sector (floor 9h),
    -1h if the FDP touches the window of circadian low. No daily flight-time or landing cap."""
    fdp = H(13) - timedelta(minutes=30) * max(0, landings - 2)
    if encroaches_wocl:
        fdp -= H(1)
    return FDPLimit(None, max(fdp, H(9)), None,
                    "Baseline FDP (13h, -30 min/sector after 2nd" + (", -1h WOCL)" if encroaches_wocl else ")"))


@dataclass(frozen=True)
class FDTLProfile:
    key: str
    name: str
    source: str
    timezone: str
    # "night" for FDP limits, night-duty counting and consecutive nights
    night_start: time
    night_end: time
    night_label: str
    fdp_limit: Callable[[int, bool], FDPLimit] = field(compare=False, repr=False)
    duty_over_fdp: timedelta | None = None          # max duty period = max FDP + this
    min_rest: timedelta = H(12)
    rest_at_least_prev_duty: bool = True
    rest_other_duty: timedelta = H(10)               # before a non-flight duty (standby)
    rest_after_standby: timedelta = H(12)
    long_duty_needs_local_night: timedelta | None = None
    local_night_start_hour: int = 22
    local_night_hours: int = 8
    weekly_rest: timedelta = H(48)
    weekly_rest_escalated: timedelta | None = None
    weekly_rest_night_trigger: int | None = None    # more than N night FDPs in prior 168h
    weekly_rest_local_nights: int = 2
    weekly_rest_max_gap: timedelta = H(168)
    max_consecutive_nights: int | None = None
    standby_max_home: timedelta = H(12)
    standby_max_airport: timedelta = H(8)
    standby_home_fdp_threshold: timedelta = H(6)
    standby_home_fdp_reduction: float = 0.5
    standby_home_cum_fraction: float = 0.25
    standby_airport_cum_fraction: float = 1.0
    cumulative_flight: dict = field(default_factory=dict)   # days -> max hours
    cumulative_duty: dict = field(default_factory=dict)     # days -> max hours
    para: dict = field(default_factory=dict)                # rule id -> citation


DGCA_CAR_7J3_REV1 = FDTLProfile(
    key="india",
    name="India · DGCA CAR 7-J-III (Rev 1, 8 Jan 2024)",
    source="DGCA Civil Aviation Requirement Section 7 Series J Part III, Rev 1 dated 8 Jan 2024",
    timezone="Asia/Kolkata",
    night_start=time(0, 0),
    night_end=time(6, 0),
    night_label="night duty 00:00-06:00 (para 3.11)",
    fdp_limit=dgca_fdp_limit,
    duty_over_fdp=H(1),
    min_rest=H(12),
    rest_at_least_prev_duty=True,
    rest_other_duty=H(10),
    rest_after_standby=H(12),
    long_duty_needs_local_night=H(18),
    local_night_start_hour=22,
    local_night_hours=8,
    weekly_rest=H(48),
    weekly_rest_escalated=H(60),
    weekly_rest_night_trigger=3,
    weekly_rest_local_nights=2,
    weekly_rest_max_gap=H(168),
    max_consecutive_nights=2,
    standby_max_home=H(12),
    standby_max_airport=H(8),
    standby_home_fdp_threshold=H(6),
    standby_home_fdp_reduction=0.5,
    standby_home_cum_fraction=0.25,
    standby_airport_cum_fraction=1.0,
    cumulative_flight={7: 35, 14: 65, 28: 100, 90: 300, 365: 1000},
    cumulative_duty={7: 60, 14: 100, 28: 190, 90: 600, 365: 1800},
    para={
        "NIGHT-LANDINGS": "6.1.4", "LANDINGS": "6.1", "FLIGHT-TIME": "6.1", "FDP": "6.1",
        "DUTY-PERIOD": "6.2", "REST": "10.1", "REST-STANDBY": "10.2 / 10.3.1", "REST-LOCAL-NIGHT": "10.4",
        "WEEKLY-REST": "10.6", "WEEKLY-REST-60H": "10.6.1", "CONSECUTIVE-NIGHTS": "13.1",
        "STANDBY": "11.2.1", "STANDBY-FDP": "11.2.2 / 11.2.3", "CUM-FLIGHT": "8", "CUM-DUTY": "8",
        "LOCAL-NIGHT": "3.10 / 4.1.3", "OVERLAP": "4.4",
    },
)

GLOBAL_BASELINE = FDTLProfile(
    key="global",
    name="Global baseline (simplified, EASA ORO.FTL-inspired)",
    source="Simplified comparison rulebook inspired by EASA ORO.FTL; not a legal implementation",
    timezone="Asia/Kolkata",
    night_start=time(2, 0),
    night_end=time(6, 0),
    night_label="window of circadian low 02:00-06:00",
    fdp_limit=baseline_fdp_limit,
    duty_over_fdp=None,
    min_rest=H(12),
    rest_at_least_prev_duty=True,
    rest_other_duty=H(10),
    rest_after_standby=H(12),
    long_duty_needs_local_night=None,
    local_night_start_hour=22,
    local_night_hours=8,
    weekly_rest=H(36),
    weekly_rest_escalated=None,
    weekly_rest_night_trigger=None,
    weekly_rest_local_nights=2,
    weekly_rest_max_gap=H(168),
    max_consecutive_nights=None,
    standby_max_home=H(16),
    standby_max_airport=H(16),
    standby_home_fdp_threshold=H(6),
    standby_home_fdp_reduction=0.5,
    standby_home_cum_fraction=0.25,
    standby_airport_cum_fraction=1.0,
    cumulative_flight={28: 100, 365: 1000},
    cumulative_duty={7: 60, 14: 110, 28: 190},
    para={
        "FDP": "ORO.FTL.205 (simplified)", "REST": "ORO.FTL.235(a)", "WEEKLY-REST": "ORO.FTL.235(d)",
        "CUM-FLIGHT": "ORO.FTL.210(b)", "CUM-DUTY": "ORO.FTL.210(a)", "STANDBY": "ORO.FTL.225 (simplified)",
        "STANDBY-FDP": "ORO.FTL.225 (simplified)", "REST-STANDBY": "baseline", "LOCAL-NIGHT": "ORO.FTL.105",
        "OVERLAP": "general",
    },
)

PROFILES = {p.key: p for p in (DGCA_CAR_7J3_REV1, GLOBAL_BASELINE)}
