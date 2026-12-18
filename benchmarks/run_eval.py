"""Reproducible benchmark: 20 synthetic disruption cases that break at least one DGCA rule.

Systems compared on identical inputs:
  unguarded  - rule-of-thumb recovery with NO FDTL validator: keep the same crew unless the duty
               now runs past 13h or past 01:00, then call the first reserve (or swap) for the last
               sector. It is a stand-in for an unchecked scheduler, NOT an LLM.
  shiftsense - the LangGraph pipeline with the deterministic DGCA guardrail (rules/dgca_fdtl.py).
  llm-only   - (only with --llm and ANTHROPIC_API_KEY) Claude picks each recovery from a JSON brief
               that includes the DGCA rules; the validator then grades what it picked. Costs API credit.

Metrics:
  Constraint Violation Rate  % of cases whose published roster has >= 1 hard DGCA violation
                             (an escalated case publishes nothing, so it cannot violate).
  Mean Recovery Latency      wall-clock ms from disruption to decision, per case.
  Reserve Utilization        reserves called out / reserve standby slots that day (2 per hub, 4 total).

Usage:  python -m benchmarks.run_eval [--cases 20] [--seed 2026] [--llm]
"""

from __future__ import annotations

import argparse
import json
import platform
import random
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from crew.disruption import SCENARIOS, apply_disruption, random_disruption
from crew.recovery import apply_choice
from crew.synthetic import HUBS, build_roster
from pipeline.graph import run
from rules.dgca_fdtl import PROFILE, RULES
from rules.fdtl import validate_roster

OUT = Path(__file__).resolve().parent
ROSTER_SEEDS = (7, 11, 19, 23)


def _reserves_that_day(roster, day) -> int:
    return sum(1 for d in roster.duties if d.kind == "standby" and d.report.astimezone(d.report.tzinfo).date() == day
               and roster.crews[d.crew_id].base in HUBS)


def build_cases(n: int, seed: int):
    rosters = {s: build_roster(seed=s)[0] for s in ROSTER_SEEDS}
    cases = [(7, dis) for dis in SCENARIOS.values()]
    rng = random.Random(seed)
    i = 0
    while len(cases) < n:
        i += 1
        rs = ROSTER_SEEDS[i % len(ROSTER_SEEDS)]
        dis = random_disruption(rng, i)
        disrupted, changed = apply_disruption(rosters[rs], dis)
        if changed and not validate_roster(disrupted, PROFILE).legal:
            cases.append((rs, dis))
    return rosters, cases[:n]


def unguarded(baseline, dis):
    t0 = time.perf_counter()
    roster, changed = apply_disruption(baseline, dis)
    used = 0
    for duty_id in changed:
        d = next(x for x in roster.duties if x.duty_id == duty_id)
        fdp = d.fdp_end - d.report
        end_h = d.fdp_end.astimezone(d.report.tzinfo).hour
        if fdp > timedelta(hours=13) or 1 <= end_h < 6:
            opt = apply_choice(roster, duty_id, "reserve", keep=len(d.sectors) - 1)
            if opt.roster is None:
                opt = apply_choice(roster, duty_id, "swap", keep=len(d.sectors) - 1)
            if opt.roster is not None:
                roster, used = opt.roster, used + len(opt.reserves_used)
    ms = (time.perf_counter() - t0) * 1000
    return roster, ms, used, "published"


def guarded(baseline, dis):
    state, ms = run(baseline, dis, "india")
    used = sum(len(d["reserves_used"]) for d in state["decisions"])
    return state.get("approved"), ms, used, state["status"]


def llm_only(baseline, dis):
    from llm.explain import llm_choose

    t0 = time.perf_counter()
    roster, changed = apply_disruption(baseline, dis)
    used = 0
    for duty_id in changed:
        d = next(x for x in roster.duties if x.duty_id == duty_id)
        st = d.sectors[-1].dep
        brief = {
            "rules": [f"{name}: {text} (para {para})" for name, text, para in RULES],
            "delayed_duty": {"crew": d.crew_id, "report": d.report.isoformat(),
                             "sectors": [{"flight": s.flight, "from": s.dep, "to": s.arr, "off": s.off_block.isoformat(),
                                          "on": s.on_block.isoformat()} for s in d.sectors]},
            "reserves_on_home_standby": [{"crew": x.crew_id, "base": roster.crews[x.crew_id].base,
                                          "standby": [x.report.isoformat(), x.standby_end.isoformat()]}
                                         for x in roster.duties if x.kind == "standby"
                                         and x.report <= d.fdp_end <= x.standby_end + timedelta(hours=2)],
            "line_crews_at_station": [{"crew": c, "duties_nearby": [[y.occupied_start.isoformat(), y.release.isoformat()]
                                                                    for y in roster.duties if y.crew_id == c
                                                                    and abs((y.report - d.report).total_seconds()) < 2 * 86400]}
                                      for c, m in roster.crews.items() if m.base == st and c != d.crew_id][:8],
        }
        try:
            choice = llm_choose(brief)
            opt = apply_choice(roster, duty_id, choice.get("option", "absorb"), choice.get("crew_id"),
                               choice.get("keep_sectors"))
            if opt.roster is not None:
                roster, used = opt.roster, used + len(opt.reserves_used)
        except Exception as e:  # noqa: BLE001 - an unusable answer means the delayed plan stands
            print(f"  llm-only: {dis.key} {duty_id}: {e}", file=sys.stderr)
    return roster, (time.perf_counter() - t0) * 1000, used, "published"


def evaluate(system, rosters, cases):
    rows = []
    for rs, dis in cases:
        base = rosters[rs]
        roster, ms, used, status = system(base, dis)
        violations = [] if roster is None else validate_roster(roster, PROFILE).hard
        day = dis.start.date()
        rows.append({"case": dis.key, "roster_seed": rs, "event": dis.title, "status": status,
                     "violations": len(violations), "rules": sorted({v.rule for v in violations}),
                     "ms": round(ms, 1), "reserves_used": used, "reserves_available": _reserves_that_day(base, day)})
    n = len(rows)
    return {
        "constraint_violation_rate_pct": round(100 * sum(1 for r in rows if r["violations"]) / n, 1),
        "mean_recovery_latency_ms": round(statistics.mean(r["ms"] for r in rows), 1),
        "reserve_utilization_pct": round(100 * sum(r["reserves_used"] for r in rows)
                                         / max(1, sum(r["reserves_available"] for r in rows)), 1),
        "escalated": sum(1 for r in rows if r["status"] == "escalated"),
        "cases": rows,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cases", type=int, default=20)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--llm", action="store_true", help="also run the LLM-only system (needs ANTHROPIC_API_KEY)")
    args = ap.parse_args(argv)

    rosters, cases = build_cases(args.cases, args.seed)
    systems = {"Rule-of-thumb scheduler (no validator)": unguarded,
               "ShiftSense (DGCA guardrail + LangGraph recovery)": guarded}
    if args.llm:
        from llm.explain import get_api_key
        if get_api_key():
            systems = {"LLM-only (Claude, no validator)": llm_only, **systems}
        else:
            print("--llm ignored: no ANTHROPIC_API_KEY set.", file=sys.stderr)
    results = {name: evaluate(fn, rosters, cases) for name, fn in systems.items()}

    print(f"\n{len(cases)} cases (each delay breaks at least one DGCA rule), roster seeds {ROSTER_SEEDS}, case seed {args.seed}\n")
    head = f"{'System':52} {'Violation rate':>15} {'Mean latency':>13} {'Reserve use':>12} {'Escalated':>10}"
    print(head + "\n" + "-" * len(head))
    for name, r in results.items():
        print(f"{name:52} {r['constraint_violation_rate_pct']:>14.1f}% {r['mean_recovery_latency_ms']:>10.1f} ms "
              f"{r['reserve_utilization_pct']:>11.1f}% {r['escalated']:>10}")
    if "LLM-only (Claude, no validator)" not in results:
        print("\nLLM-only row not run (needs --llm and an ANTHROPIC_API_KEY). The unguarded row is a rule-blind\n"
              "heuristic, not an LLM.")

    meta = {"generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "python": platform.python_version(), "cases": len(cases), "case_seed": args.seed,
            "roster_seeds": ROSTER_SEEDS, "rulebook": PROFILE.source}
    (OUT / "results.json").write_text(json.dumps({"meta": meta, "results": results}, indent=2, default=str),
                                      encoding="utf-8")
    lines = ["| System | Constraint violation rate | Mean recovery latency | Reserve utilization | Escalated |",
             "|---|---:|---:|---:|---:|"]
    for name, r in results.items():
        lines.append(f"| {name} | {r['constraint_violation_rate_pct']:.1f}% | {r['mean_recovery_latency_ms']:.1f} ms | "
                     f"{r['reserve_utilization_pct']:.1f}% | {r['escalated']} |")
    lines += ["", f"_{len(cases)} cases, case seed {args.seed}, roster seeds {list(ROSTER_SEEDS)}, "
              f"Python {meta['python']}, generated {meta['generated_utc']}._", "", "| # | Event | Rules broken by the delay |",
              "|---|---|---|"]
    raw = {(rs, dis.key): sorted({v.rule for v in validate_roster(apply_disruption(rosters[rs], dis)[0], PROFILE).hard})
           for rs, dis in cases}
    for i, (rs, dis) in enumerate(cases, 1):
        lines.append(f"| {i} | {dis.title} (roster seed {rs}) | {', '.join(raw[(rs, dis.key)])} |")
    (OUT / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nWrote {OUT / 'results.json'} and {OUT / 'results.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
