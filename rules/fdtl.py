"""Deterministic FDTL validator.

Pure functions over the facts in ``crew.model``. No LLM, no I/O, no wall-clock: given the same
roster and rulebook it always returns the same violations. All maths is done on timezone-aware
datetimes; "night" and "local night" are evaluated in the rulebook's acclimatised time zone.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from crew.model import CrewMember, Duty, Roster, fmt_td

from .profiles import FDTLProfile

HARD, ADVISORY = "hard", "advisory"
ZERO = timedelta(0)


@dataclass(frozen=True)
class Violation:
    rule: str
    title: str
    crew_id: str
    duty_id: str
    severity: str
    detail: str
    actual: str = ""
    limit: str = ""
    reference: str = ""
    at: datetime | None = None


@dataclass
class Report:
    profile_key: str
    violations: list[Violation] = field(default_factory=list)
    facts: list[dict] = field(default_factory=list)

    @property
    def hard(self) -> list[Violation]:
        return [v for v in self.violations if v.severity == HARD]

    @property
    def advisories(self) -> list[Violation]:
        return [v for v in self.violations if v.severity == ADVISORY]

    @property
    def legal(self) -> bool:
        return not self.hard

    def crews_in_breach(self) -> set[str]:
        return {v.crew_id for v in self.hard}


# --------------------------------------------------------------------------- time helpers
def _tz(profile: FDTLProfile) -> ZoneInfo:
    return ZoneInfo(profile.timezone)


def overlap(a0: datetime, a1: datetime, b0: datetime, b1: datetime) -> timedelta:
    return max(ZERO, min(a1, b1) - max(a0, b0))


def _daily_windows(start: datetime, end: datetime, tz: ZoneInfo, t0: time, t1: time):
    """Local [day t0, day(+1) t1) windows that could touch [start, end)."""
    first = start.astimezone(tz).date() - timedelta(days=1)
    last = end.astimezone(tz).date() + timedelta(days=1)
    d = first
    while d <= last:
        ws = datetime.combine(d, t0, tzinfo=tz)
        we = datetime.combine(d if t1 > t0 else d + timedelta(days=1), t1, tzinfo=tz)
        yield d, ws, we
        d += timedelta(days=1)


def night_overlap(start: datetime, end: datetime, profile: FDTLProfile) -> timedelta:
    return sum((overlap(start, end, ws, we)
                for _, ws, we in _daily_windows(start, end, _tz(profile), profile.night_start, profile.night_end)),
               ZERO)


def encroaches_night(start: datetime, end: datetime, profile: FDTLProfile) -> bool:
    """True if any part of [start, end) falls inside the night window. Touching a boundary
    (ending exactly at 00:00 or starting exactly at 06:00) does not encroach."""
    return night_overlap(start, end, profile) > ZERO


def night_dates(start: datetime, end: datetime, profile: FDTLProfile) -> set[date]:
    return {d for d, ws, we in _daily_windows(start, end, _tz(profile), profile.night_start, profile.night_end)
            if overlap(start, end, ws, we) > ZERO}


def local_night_window(profile: FDTLProfile) -> tuple[time, time]:
    t0 = time(profile.local_night_start_hour % 24)
    t1 = time((profile.local_night_start_hour + profile.local_night_hours) % 24)
    return t0, t1


def local_nights_within(start: datetime, end: datetime, profile: FDTLProfile) -> int:
    """How many complete local nights (8h, e.g. 22:00-06:00; DGCA 3.10) lie inside [start, end]."""
    if end <= start:
        return 0
    t0, t1 = local_night_window(profile)
    return sum(1 for _, ws, we in _daily_windows(start, end, _tz(profile), t0, t1) if start <= ws and we <= end)


# --------------------------------------------------------------------------- duty facts
@dataclass(frozen=True)
class FDPFacts:
    fdp_start: datetime
    fdp: timedelta
    flight_time: timedelta
    landings: int
    night: bool
    row: str
    max_flight_time: timedelta | None
    max_fdp: timedelta            # table value
    max_fdp_effective: timedelta  # after standby reduction
    standby_reduction: timedelta
    max_landings: int | None
    duty_period: timedelta
    max_duty_period: timedelta | None


def fdp_facts(duty: Duty, profile: FDTLProfile) -> FDPFacts:
    airport_sb = duty.standby_start is not None and duty.standby_place == "airport"
    start = duty.standby_start if airport_sb else duty.report  # DGCA 11.2.2(a): 100% counts to FDP
    night = encroaches_night(start, duty.fdp_end, profile)
    lim = profile.fdp_limit(duty.landings, night)
    reduction = ZERO
    if duty.standby_start is not None and duty.standby_place in ("home", "hotel"):
        standby = duty.report - duty.standby_start
        if standby >= profile.standby_home_fdp_threshold:   # DGCA 11.2.3(b)
            reduction = standby * profile.standby_home_fdp_reduction
    max_duty = lim.max_fdp + profile.duty_over_fdp if profile.duty_over_fdp is not None else None
    return FDPFacts(start, duty.fdp_end - start, duty.flight_time, duty.landings, night, lim.row,
                    lim.max_flight_time, lim.max_fdp, lim.max_fdp - reduction, reduction, lim.max_landings,
                    duty.release - start, max_duty)


def duty_segments(duty: Duty, profile: FDTLProfile) -> list[tuple[datetime, datetime, float]]:
    """(start, end, weight) pieces that count towards duty time (DGCA 11.2.2-11.2.4)."""
    if not duty.is_flight:
        w = profile.standby_airport_cum_fraction if duty.standby_place == "airport" else profile.standby_home_cum_fraction
        return [(duty.report, duty.standby_end, w)]
    segs = [(duty.report, duty.release, 1.0)]
    if duty.standby_start is not None and duty.standby_start < duty.report:
        sb = duty.report - duty.standby_start
        if duty.standby_place == "airport":
            w = 1.0
        else:
            w = profile.standby_home_fdp_reduction if sb >= profile.standby_home_fdp_threshold else 0.0
        segs.append((duty.standby_start, duty.report, w))
    return segs


def counted_duty(duty: Duty, profile: FDTLProfile) -> timedelta:
    return sum(((b - a) * w for a, b, w in duty_segments(duty, profile)), ZERO)


# --------------------------------------------------------------------------- the validator
def _v(profile: FDTLProfile, rule: str, title: str, crew: str, duty: str, detail: str,
       actual: str = "", limit: str = "", severity: str = HARD, at: datetime | None = None) -> Violation:
    prefix = "DGCA" if profile.key == "india" else "BASE"
    para = profile.para.get(rule, "")
    return Violation(f"{prefix}-{rule}", title, crew, duty, severity, detail, actual, limit,
                     f"{'CAR 7-J-III para ' if profile.key == 'india' else ''}{para}".strip(), at)


def _local(dt: datetime, profile: FDTLProfile) -> str:
    return dt.astimezone(_tz(profile)).strftime("%a %d %b %H:%M")


def validate_crew(crew: CrewMember, duties: list[Duty], profile: FDTLProfile,
                  history_start: datetime | None = None) -> tuple[list[Violation], list[dict]]:
    duties = sorted(duties, key=lambda d: d.occupied_start)
    out: list[Violation] = []
    facts: list[dict] = []
    cid = crew.crew_id
    history_start = history_start or (duties[0].occupied_start if duties else None)

    # ---- per-duty limits ----------------------------------------------------------------
    night_fdp_ends: list[datetime] = []
    night_days: set[date] = set()
    for d in duties:
        if not d.is_flight:
            limit = profile.standby_max_airport if d.standby_place == "airport" else profile.standby_max_home
            length = d.standby_end - d.report
            if length > limit:
                out.append(_v(profile, "STANDBY", "Standby too long", cid, d.duty_id,
                              f"{d.standby_place} standby of {fmt_td(length)}", fmt_td(length), fmt_td(limit)))
            continue
        f = fdp_facts(d, profile)
        if f.night:
            night_fdp_ends.append(d.fdp_end)
            night_days |= night_dates(f.fdp_start, d.fdp_end, profile)
        if f.max_landings is not None and f.landings > f.max_landings:
            rule = "NIGHT-LANDINGS" if f.night else "LANDINGS"
            out.append(_v(profile, rule, "Too many landings" + (" in a night FDP" if f.night else ""), cid,
                          d.duty_id, f"{f.landings} landings under {f.row}", str(f.landings), str(f.max_landings),
                          at=d.fdp_end))
        if f.max_flight_time is not None and f.flight_time > f.max_flight_time:
            out.append(_v(profile, "FLIGHT-TIME", "Flight time over limit", cid, d.duty_id,
                          f"{fmt_td(f.flight_time)} flight time under {f.row}", fmt_td(f.flight_time),
                          fmt_td(f.max_flight_time), at=d.fdp_end))
        if f.fdp > f.max_fdp_effective:
            why = f" (reduced by {fmt_td(f.standby_reduction)} for home standby)" if f.standby_reduction else ""
            out.append(_v(profile, "FDP", "Flight duty period over limit", cid, d.duty_id,
                          f"FDP {fmt_td(f.fdp)} under {f.row}{why}", fmt_td(f.fdp), fmt_td(f.max_fdp_effective),
                          at=d.fdp_end))
        if f.max_duty_period is not None and f.duty_period > f.max_duty_period:
            out.append(_v(profile, "DUTY-PERIOD", "Duty period over limit", cid, d.duty_id,
                          f"duty {fmt_td(f.duty_period)} (max FDP + 1h)", fmt_td(f.duty_period),
                          fmt_td(f.max_duty_period), at=d.release))
        if d.standby_start is not None:
            sb = d.report - d.standby_start
            limit = profile.standby_max_airport if d.standby_place == "airport" else profile.standby_max_home
            if sb > limit:
                out.append(_v(profile, "STANDBY", "Standby too long before call-out", cid, d.duty_id,
                              f"{d.standby_place} standby of {fmt_td(sb)} before report", fmt_td(sb), fmt_td(limit)))
        facts.append({
            "crew": cid, "duty": d.duty_id, "flights": d.label(), "route": "-".join([d.start_station] + [s.arr for s in d.sectors]),
            "report": d.report, "fdp_end": d.fdp_end, "release": d.release,
            "fdp_h": f.fdp.total_seconds() / 3600, "flight_time_h": f.flight_time.total_seconds() / 3600,
            "landings": f.landings, "night": f.night, "limit_row": f.row,
            "max_fdp_h": f.max_fdp_effective.total_seconds() / 3600,
            "max_ft_h": None if f.max_flight_time is None else f.max_flight_time.total_seconds() / 3600,
        })

    # ---- overlaps and rest between duties ---------------------------------------------------
    for prev, cur in zip(duties, duties[1:]):
        gap = cur.occupied_start - prev.release
        if gap < ZERO:
            out.append(_v(profile, "OVERLAP", "Duties overlap", cid, cur.duty_id,
                          f"{cur.duty_id} starts before {prev.duty_id} ends", fmt_td(gap), "0h00m"))
            continue
        prev_duty = counted_duty(prev, profile)
        if not prev.is_flight:
            required, rule = profile.rest_after_standby, "REST-STANDBY"
        elif cur.is_flight:
            required = max(profile.min_rest, prev_duty) if profile.rest_at_least_prev_duty else profile.min_rest
            rule = "REST"
        else:
            required, rule = profile.rest_other_duty, "REST-STANDBY"
        if gap < required:
            basis = (f"max(12h, preceding duty {fmt_td(prev_duty)})" if rule == "REST" else "minimum after/before standby")
            out.append(_v(profile, rule, "Rest too short", cid, cur.duty_id,
                          f"{fmt_td(gap)} rest before {cur.duty_id}; needs {basis}", fmt_td(gap), fmt_td(required),
                          at=cur.occupied_start))
        if (profile.long_duty_needs_local_night is not None and prev_duty > profile.long_duty_needs_local_night
                and local_nights_within(prev.release, cur.occupied_start, profile) < 1):
            out.append(_v(profile, "REST-LOCAL-NIGHT", "Rest after a long duty must include a local night", cid,
                          cur.duty_id, f"preceding duty {fmt_td(prev_duty)} > 18h", "0 local nights", "1 local night"))

    # ---- weekly rest ---------------------------------------------------------------------
    out.extend(_weekly_rest(crew, duties, night_fdp_ends, profile, history_start))

    # ---- consecutive night duties ------------------------------------------------------------
    if profile.max_consecutive_nights is not None and night_days:
        out.extend(_consecutive_nights(cid, sorted(night_days), duties, profile))

    # ---- cumulative limits -------------------------------------------------------------------
    out.extend(_cumulative(crew, duties, profile, history_start))
    return out, facts


def _weekly_rest(crew: CrewMember, duties: list[Duty], night_fdp_ends: list[datetime],
                 profile: FDTLProfile, history_start: datetime | None) -> list[Violation]:
    if not duties:
        return []
    out: list[Violation] = []
    anchor = crew.last_weekly_rest_end or duties[0].occupied_start
    deadline = anchor + profile.weekly_rest_max_gap
    flagged = False
    longest: tuple[timedelta, int] = (ZERO, 0)

    def required_at(rest_start: datetime) -> tuple[timedelta, int]:
        n = sum(1 for t in night_fdp_ends if rest_start - timedelta(hours=168) < t <= rest_start)
        if (profile.weekly_rest_escalated is not None and profile.weekly_rest_night_trigger is not None
                and n > profile.weekly_rest_night_trigger):
            return profile.weekly_rest_escalated, n
        return profile.weekly_rest, n

    for i, d in enumerate(duties):
        if i > 0:
            gs, ge = duties[i - 1].release, d.occupied_start
            if ge > gs:
                need, n_nights = required_at(gs)
                nights = local_nights_within(gs, ge, profile)
                length = ge - gs
                if (length, nights) > longest:
                    longest = (length, nights)
                if length >= need and nights >= profile.weekly_rest_local_nights:
                    anchor, deadline, flagged, longest = ge, ge + profile.weekly_rest_max_gap, False, (ZERO, 0)
                elif (need > profile.weekly_rest and length >= profile.weekly_rest
                      and nights >= profile.weekly_rest_local_nights):
                    out.append(_v(profile, "WEEKLY-REST-60H", "Weekly rest must be 60h after >3 night duties",
                                  crew.crew_id, d.duty_id,
                                  f"{fmt_td(length)} off after {n_nights} night-encroaching FDPs in the preceding 168h",
                                  fmt_td(length), fmt_td(need), at=gs))
                    anchor, deadline, flagged, longest = ge, ge + profile.weekly_rest_max_gap, True, (ZERO, 0)
        if d.release > deadline and not flagged:
            need, _ = required_at(deadline)
            out.append(_v(profile, "WEEKLY-REST", "No weekly rest within 168h", crew.crew_id, d.duty_id,
                          f"weekly rest of {fmt_td(need)} incl. {profile.weekly_rest_local_nights} local nights must start by "
                          f"{_local(deadline, profile)} (168h after the last one ended); longest rest since: "
                          f"{fmt_td(longest[0])} with {longest[1]} local night(s)",
                          _local(d.release, profile), _local(deadline, profile), at=deadline))
            flagged = True
    return out


def _consecutive_nights(cid: str, days: list[date], duties: list[Duty], profile: FDTLProfile) -> list[Violation]:
    runs: list[list[date]] = []
    for d in days:
        if runs and d - runs[-1][-1] == timedelta(days=1):
            runs[-1].append(d)
        else:
            runs.append([d])
    out: list[Violation] = []
    limit = profile.max_consecutive_nights
    exceptions_used: list[date] = []
    for run in runs:
        if len(run) <= limit:
            continue
        first = run[0]
        recent = [e for e in exceptions_used if (first - e).days < 7]
        if len(run) == limit + 1 and not recent:
            exceptions_used.append(first)
            out.append(_v(profile, "CONSECUTIVE-NIGHTS", "Third consecutive night used (once per 168h allowed)", cid, "",
                          f"night duties on {', '.join(x.strftime('%d %b') for x in run)}", str(len(run)), str(limit),
                          severity=ADVISORY))
        else:
            out.append(_v(profile, "CONSECUTIVE-NIGHTS", "Too many consecutive night duties", cid, "",
                          f"night duties on {', '.join(x.strftime('%d %b') for x in run)}"
                          + (" (exception already used in this 168h)" if recent else ""), str(len(run)), str(limit)))
    return out


def _carry(crew: CrewMember, kind: str, days: int, t: datetime, history_start: datetime) -> timedelta:
    total = (crew.carry_in or {}).get(kind, {}).get(days)
    if not total:
        return ZERO
    window = timedelta(days=days)
    share = overlap(t - window, t, history_start - window, history_start) / window
    return timedelta(hours=total) * share


def _cumulative(crew: CrewMember, duties: list[Duty], profile: FDTLProfile,
                history_start: datetime | None) -> list[Violation]:
    if not duties:
        return []
    out: list[Violation] = []
    history_start = history_start or duties[0].occupied_start
    sectors = [s for d in duties for s in d.sectors]
    segments = [seg for d in duties for seg in duty_segments(d, profile)]
    ends = sorted({d.release for d in duties})
    for kind, limits in (("flight", profile.cumulative_flight), ("duty", profile.cumulative_duty)):
        for days, max_hours in sorted(limits.items()):
            window, limit = timedelta(days=days), timedelta(hours=max_hours)
            for t in ends:
                if kind == "flight":
                    used = sum((overlap(t - window, t, s.off_block, s.on_block) for s in sectors), ZERO)
                else:
                    used = sum(((overlap(t - window, t, a, b)) * w for a, b, w in segments), ZERO)
                used += _carry(crew, kind, days, t, history_start)
                if used > limit:
                    duty_id = next((d.duty_id for d in duties if d.release == t), "")
                    out.append(_v(profile, "CUM-FLIGHT" if kind == "flight" else "CUM-DUTY",
                                  f"{'Flight time' if kind == 'flight' else 'Duty time'} over {max_hours}h in {days} days",
                                  crew.crew_id, duty_id, f"{fmt_td(used)} in the {days} days to {_local(t, profile)}",
                                  fmt_td(used), f"{max_hours}h00m", at=t))
                    break  # first breach per window is enough to block the roster
    return out


def validate_roster(roster: Roster, profile: FDTLProfile, crew_ids: set[str] | None = None) -> Report:
    report = Report(profile.key)
    history_start = roster.history_start()
    for cid, duties in roster.by_crew().items():
        if crew_ids is not None and cid not in crew_ids:
            continue
        crew = roster.crews.get(cid) or CrewMember(cid, cid, "")
        v, f = validate_crew(crew, duties, profile, history_start)
        report.violations.extend(v)
        report.facts.extend(f)
    report.violations.sort(key=lambda v: (v.severity != HARD, v.crew_id, v.at or datetime.min.replace(tzinfo=roster.horizon_start.tzinfo)))
    return report
