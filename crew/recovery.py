"""Recovery options for a duty the FDTL guardrail rejected, and how they are scored.

Options (each becomes a complete candidate roster):
  absorb   - same crew flies on with the delay (usually what broke the rules)
  reserve  - call out a reserve on home standby at the station for the remaining sectors
  swap     - a crew already landing at the station (within 3h) stays on and flies them
  retime   - move the remaining sectors later (next morning for evening flights): same crew after
             legal rest, or a reserve on standby at the new time
  cancel   - cancel the remaining sectors

Legality is a hard gate: an option with any hard FDTL violation can never win. Legal options are
ranked on a weighted score (WEIGHTS) of fatigue impact (Circadian Load Index delta), reserve
buffer kept, and passenger impact (delay minutes, a cancelled sector counts as 900 minutes).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from crew.fatigue import roster_cli
from crew.model import Duty, Roster, fmt_td
from rules.fdtl import Violation, validate_roster
from rules.profiles import FDTLProfile

TZ = ZoneInfo("Asia/Kolkata")
CALLOUT_LEAD = timedelta(minutes=90)     # reserve called at home -> reports 90 min later
REPORT_BEFORE = timedelta(minutes=60)
MIN_TURN = timedelta(minutes=35)
SWAP_WINDOW = timedelta(hours=3)          # a swap crew must land at the station within 3h before departure
CANCEL_EQUIV_MIN = 900                    # passenger-impact minutes charged per cancelled sector
SERVICE_HALF_LIFE_MIN = 240               # service score = 100 * exp(-impact / 240)
WEIGHTS = {"fatigue": 0.3, "reserve": 0.2, "service": 0.5}
LABELS = {"absorb": "Same crew absorbs the delay", "reserve": "Reserve standby call-out",
          "swap": "Crew swap", "retime": "Flight retiming", "cancel": "Cancel remaining sectors"}


@dataclass
class Option:
    key: str
    title: str
    summary: str
    roster: Roster | None
    touched: set[str]
    station: str = ""
    reserves_used: list[str] = field(default_factory=list)
    cancelled: list[str] = field(default_factory=list)
    unavailable: str = ""
    legal: bool | None = None
    violations: list[Violation] = field(default_factory=list)
    fatigue_delta: float = 0.0
    reserve_before: int = 0
    reserve_after: int = 0
    pax_delay_min: int = 0
    scores: dict = field(default_factory=dict)
    score: float | None = None

    def as_row(self) -> dict:
        return {
            "option": self.title, "legal": "yes" if self.legal else "NO",
            "score": None if self.score is None else round(self.score, 1),
            "fatigue Δ (CLI)": round(self.fatigue_delta, 2),
            "reserves left": f"{self.reserve_after}/{self.reserve_before}",
            "passenger impact (min)": self.pax_delay_min,
            "why not": "; ".join(f"{v.rule} ({v.actual} vs {v.limit})" for v in self.violations[:2]) or self.unavailable,
        }


def root_id(duty_id: str) -> str:
    """DEL-1216-L1-RES -> DEL-1216-L1 (recovery duties keep their origin in the id)."""
    return "-".join(duty_id.split("-")[:3])


def _local(dt: datetime) -> str:
    return dt.astimezone(TZ).strftime("%a %H:%M")


def _swap_duty(roster: Roster, old: Duty, new: list[Duty]) -> Roster:
    return roster.with_duties([d for d in roster.duties if d.duty_id != old.duty_id] + new)


def _crew_legal(roster: Roster, crew_id: str, profile: FDTLProfile) -> tuple[bool, list[Violation]]:
    rep = validate_roster(roster, profile, {crew_id})
    return rep.legal, rep.hard


def _busy(roster: Roster, crew_id: str, start: datetime, end: datetime) -> bool:
    return any(d.crew_id == crew_id and d.occupied_start < end and start < d.release for d in roster.duties)


def max_keep(roster: Roster, duty: Duty, profile: FDTLProfile) -> int:
    """Most leading sectors the original crew can still fly legally (0 = none)."""
    for k in range(len(duty.sectors) - 1, 0, -1):
        trial = _swap_duty(roster, duty, [replace(duty, sectors=duty.sectors[:k], note="truncated")])
        if _crew_legal(trial, duty.crew_id, profile)[0]:
            return k
    return 0


def build_options(current: Roster, duty_id: str, profile: FDTLProfile) -> list[Option]:
    d = next(x for x in current.duties if x.duty_id == duty_id)
    c = d.crew_id
    k = max_keep(current, d, profile)
    keep = [replace(d, sectors=d.sectors[:k], note="truncated")] if k else []
    rest = d.sectors[k:]
    station = rest[0].dep
    report_new = rest[0].off_block - REPORT_BEFORE
    flights = "/".join(s.flight for s in rest)
    base = _swap_duty(current, d, keep)
    hand_over = (f"{c} flies {'/'.join(s.flight for s in d.sectors[:k])} and stops at {station}; "
                 if k else f"{c} is stood down; ")
    opts: list[Option] = [Option("absorb", LABELS["absorb"], f"{c} operates all sectors with the delay.",
                                 current, {c}, station)]

    # --- reserve call-out -------------------------------------------------------------------
    callout = report_new - CALLOUT_LEAD
    reserves = sorted((s for s in current.duties if s.kind == "standby" and s.standby_place == "home"
                       and current.crews[s.crew_id].base == station and s.report <= callout <= s.standby_end),
                      key=lambda s: s.report, reverse=True)
    if not reserves:
        opts.append(Option("reserve", LABELS["reserve"], "", None, {c}, station,
                           unavailable=f"no reserve on standby at {station} at {_local(callout)}"))
    else:
        attempt = None
        for sb in reserves:
            new = Duty(f"{d.duty_id}-RES", sb.crew_id, report_new, rest, standby_start=sb.report,
                       standby_place="home", note="reserve call-out")
            roster = _swap_duty(base, sb, [new])
            ok, _ = _crew_legal(roster, sb.crew_id, profile)
            attempt = Option("reserve", LABELS["reserve"],
                             hand_over + f"reserve {sb.crew_id} (home standby since {_local(sb.report)}) is called at "
                             f"{_local(callout)} and flies {flights}.", roster, {c, sb.crew_id}, station,
                             reserves_used=[sb.duty_id])
            if ok:
                break
        opts.append(attempt)

    # --- crew swap: a crew already at the airport, finishing its duty there, picks the sectors up ---
    dep = rest[0].off_block
    finishing = sorted((y for y in current.duties
                        if y.is_flight and y.crew_id != c and y.end_station == station
                        and dep - SWAP_WINDOW <= y.fdp_end <= dep - MIN_TURN),
                       key=lambda y: (y.fdp_end - y.report, y.duty_id))
    swap_opt = None
    for y in finishing:
        extended = replace(y, sectors=y.sectors + rest, note="extended: crew swap")
        roster = _swap_duty(base, y, [extended])
        ok, _ = _crew_legal(roster, y.crew_id, profile)
        cand = Option("swap", LABELS["swap"], hand_over + f"crew {y.crew_id}, landing at {station} at "
                      f"{_local(y.fdp_end)} on {y.sectors[-1].flight}, stays on and flies {flights}.",
                      roster, {c, y.crew_id}, station)
        if ok:
            swap_opt = cand
            break
        swap_opt = swap_opt or cand
    opts.append(swap_opt or Option("swap", LABELS["swap"], "", None, {c}, station,
                                   unavailable=f"no crew finishing at {station} within 3h before {_local(dep)}"))

    # --- retime: same crew after legal rest, or a reserve on standby at the new time ------------
    off_local = rest[0].off_block.astimezone(TZ)
    if off_local.hour >= 15 or off_local.hour < 4:
        day = off_local.date() + timedelta(days=0 if off_local.hour < 4 else 1)
        target = datetime.combine(day, time(7, 0), tzinfo=TZ)
    else:
        target = rest[0].off_block + timedelta(hours=4)
    retime_opt = None
    later_reserves = [s for s in current.duties if s.kind == "standby" and s.standby_place == "home"
                      and current.crews[s.crew_id].base == station
                      and s.report <= target - REPORT_BEFORE - CALLOUT_LEAD <= s.standby_end]
    for x, sb in [(c, None)] + [(s.crew_id, s) for s in later_reserves]:
        t_start = target
        if x == c and keep:
            t_start = max(target, keep[0].release + max(profile.min_rest, keep[0].release - keep[0].report) + REPORT_BEFORE)
        shift = t_start - rest[0].off_block
        moved = tuple(s.shifted(shift) for s in rest)
        new = Duty(f"{d.duty_id}-RT", x, moved[0].off_block - REPORT_BEFORE, moved, note="retimed",
                   standby_start=sb.report if sb else None, standby_place="home")
        roster = _swap_duty(base, sb, [new]) if sb else base.with_duties(list(base.duties) + [new])
        ok, _ = _crew_legal(roster, x, profile)
        who = f"reserve {x} (called from standby)" if sb else x
        cand = Option("retime", LABELS["retime"],
                      hand_over + f"{flights} retimed by {fmt_td(shift)} to {_local(moved[0].off_block)}, flown by {who}.",
                      roster, {c, x}, station, reserves_used=[sb.duty_id] if sb else [])
        if ok:
            retime_opt = cand
            break
        retime_opt = retime_opt or cand
    opts.append(retime_opt or Option("retime", LABELS["retime"], "", None, {c}, station,
                                     unavailable="no crew free to fly the retimed sectors"))

    # --- cancel -------------------------------------------------------------------------------
    opts.append(Option("cancel", LABELS["cancel"], hand_over + f"{flights} cancelled.", base, {c}, station,
                       cancelled=[s.flight for s in rest]))
    for o in opts:
        o.reserve_before = len(reserves)   # reserves on standby at the station at call-out time
    return opts


def gate(opt: Option, profile: FDTLProfile) -> Option:
    """Hard legality gate: the deterministic validator over every crew the option touches."""
    if opt.roster is None:
        opt.legal, opt.violations = False, []
        return opt
    rep = validate_roster(opt.roster, profile, opt.touched)
    opt.legal, opt.violations = rep.legal, rep.hard
    return opt


def measure(opt: Option, baseline: Roster, duty: Duty) -> Option:
    """Fatigue, reserve and passenger metrics plus the weighted score (legal options only)."""
    opt.reserve_after = opt.reserve_before - len(opt.reserves_used)
    if opt.roster is None:
        opt.score = None
        return opt
    opt.fatigue_delta = round(roster_cli(opt.roster, opt.touched) - roster_cli(baseline, opt.touched), 2)
    # Flight numbers repeat daily, so match sectors through the root duty id (e.g. DEL-1216-L1).
    root = root_id(duty.duty_id)
    base_duty = next((x for x in baseline.duties if x.duty_id == root), None)
    base_on = {s.flight: s.on_block for s in base_duty.sectors} if base_duty else {}
    delay = 0
    for x in opt.roster.duties:
        if root_id(x.duty_id) != root:
            continue
        for s in x.sectors:
            if s.flight in base_on:
                delay += max(0, int((s.on_block - base_on[s.flight]).total_seconds() // 60))
    opt.pax_delay_min = delay + CANCEL_EQUIV_MIN * len(opt.cancelled)
    used_share = len(opt.reserves_used) / opt.reserve_before if opt.reserve_before else 0.0
    opt.scores = {
        "fatigue": 100 - min(100.0, max(0.0, opt.fatigue_delta) * 10),
        "reserve": 100.0 - 60.0 * used_share,   # using the last reserve still scores 40: it is what reserves are for
        "service": 100.0 * math.exp(-opt.pax_delay_min / SERVICE_HALF_LIFE_MIN),
    }
    opt.score = sum(WEIGHTS[k] * v for k, v in opt.scores.items()) if opt.legal else None
    return opt


def evaluate(opt: Option, baseline: Roster, duty: Duty, profile: FDTLProfile) -> Option:
    return measure(gate(opt, profile), baseline, duty)


def apply_choice(current: Roster, duty_id: str, key: str, crew_id: str | None = None,
                 keep: int | None = None) -> Option:
    """Build exactly the recovery a scheduler asked for, WITHOUT consulting the validator.
    Used by the benchmark for the unguarded and LLM-only systems."""
    d = next(x for x in current.duties if x.duty_id == duty_id)
    c = d.crew_id
    if key == "absorb" or not d.sectors:
        return Option("absorb", LABELS["absorb"], "same crew continues", current, {c}, d.start_station)
    k = max(0, min(len(d.sectors) - 1, keep if keep is not None else len(d.sectors) - 1))
    keep_d = [replace(d, sectors=d.sectors[:k], note="truncated")] if k else []
    rest = d.sectors[k:]
    station = rest[0].dep
    base = _swap_duty(current, d, keep_d)
    report_new = rest[0].off_block - REPORT_BEFORE
    if key == "cancel":
        return Option("cancel", LABELS["cancel"], "cancelled", base, {c}, station, cancelled=[s.flight for s in rest])
    if key == "reserve":
        sbs = [s for s in current.duties if s.kind == "standby" and (crew_id is None or s.crew_id == crew_id)
               and current.crews[s.crew_id].base == station and s.report <= report_new <= s.standby_end]
        if not sbs:
            return Option("reserve", LABELS["reserve"], "", None, {c}, station, unavailable="no such reserve")
        sb = sbs[0]
        new = Duty(f"{d.duty_id}-RES", sb.crew_id, report_new, rest, standby_start=sb.report, standby_place="home")
        return Option("reserve", LABELS["reserve"], f"reserve {sb.crew_id}", _swap_duty(base, sb, [new]),
                      {c, sb.crew_id}, station, reserves_used=[sb.duty_id])
    if key == "swap":
        x = crew_id or next((y for y, m in current.crews.items() if m.base == station and y != c), None)
        if x is None or x not in current.crews:
            return Option("swap", LABELS["swap"], "", None, {c}, station, unavailable="unknown crew")
        new = Duty(f"{d.duty_id}-SWP", x, report_new, rest, note="crew swap")
        return Option("swap", LABELS["swap"], f"swap to {x}", base.with_duties(list(base.duties) + [new]),
                      {c, x}, station)
    # retime: next morning 07:00 for evening departures, otherwise +4h
    off_local = rest[0].off_block.astimezone(TZ)
    if off_local.hour >= 15:
        target = datetime.combine(off_local.date() + timedelta(days=1), time(7, 0), tzinfo=TZ)
    else:
        target = rest[0].off_block + timedelta(hours=4)
    moved = tuple(s.shifted(target - rest[0].off_block) for s in rest)
    x = crew_id or c
    new = Duty(f"{d.duty_id}-RT", x, moved[0].off_block - REPORT_BEFORE, moved, note="retimed")
    return Option("retime", LABELS["retime"], f"retimed, {x}", base.with_duties(list(base.duties) + [new]),
                  {c, x}, station)


def rank(options: list[Option]) -> list[Option]:
    return sorted(options, key=lambda o: (o.score is None, -(o.score or 0), len(o.reserves_used), o.fatigue_delta))


def why_winner(win: Option, other: Option) -> str:
    if not other.legal:
        if other.roster is None:
            return f"{other.title}: not possible ({other.unavailable})."
        v = other.violations[0]
        more = f" (+{len(other.violations) - 1} more)" if len(other.violations) > 1 else ""
        return f"{other.title}: rejected by the guardrail: {v.rule} {v.title[0].lower() + v.title[1:]}, {v.actual} vs limit {v.limit}{more}."
    parts = []
    if win.fatigue_delta < other.fatigue_delta:
        parts.append(f"lower fatigue load ({win.fatigue_delta:+.1f} vs {other.fatigue_delta:+.1f} CLI)")
    elif win.fatigue_delta > other.fatigue_delta:
        parts.append(f"accepts a higher fatigue load ({win.fatigue_delta:+.1f} vs {other.fatigue_delta:+.1f} CLI)")
    if win.reserve_after > other.reserve_after:
        parts.append(f"keeps more reserves ({win.reserve_after} vs {other.reserve_after} left)")
    elif win.reserve_after < other.reserve_after:
        parts.append(f"uses a reserve that {other.title.lower()} would keep")
    if win.pax_delay_min < other.pax_delay_min:
        parts.append(f"less passenger impact ({win.pax_delay_min} vs {other.pax_delay_min} min)")
    elif win.pax_delay_min > other.pax_delay_min:
        parts.append(f"more passenger impact ({win.pax_delay_min} vs {other.pax_delay_min} min)")
    return f"{other.title}: legal but scored {other.score:.1f} vs {win.score:.1f}; the winner " + ", ".join(parts) + "."
