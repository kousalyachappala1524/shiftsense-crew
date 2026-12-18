# ShiftSense Crew

**Pilot crew planning and disruption recovery with a deterministic DGCA FDTL guardrail.**

When fog at Delhi pushes a crew past midnight, ShiftSense finds which DGCA rule just broke. It then builds five recovery options, re-checks every one against the rulebook, and publishes only a roster that is 100% legal, with a written trace of why the winner beat the alternatives.

**Live demo:** https://shiftsense-crew.streamlit.app/?mode=india (synthetic data, no login)

[![34-second demo: fog at Delhi, the DGCA guardrail blocks the 3rd night landing, LangGraph recovers with a reserve call-out](docs/demo-thumbnail.jpg)](docs/shiftsense-crew-demo.mp4)

*34-second demo (MP4, silent with captions): fog at DEL → deterministic validation flags the 3rd night landing (para 6.1.4) → 5 options re-validated → reserve call-out → zero-violation roster.*

- **Rules engine, not prompts.** `rules/fdtl.py` does every time calculation on timezone-aware datetimes. It encodes DGCA CAR Section 7 Series J Part III (Rev 1, 8 Jan 2024), and every violation cites its paragraph.
- **LangGraph guardrail.** A recovery node proposes options in code (no LLM picks a roster); the guardrail node is the only place a roster can be approved, and only with zero hard violations.
- **Measured.** 64 pytest tests, plus a reproducible 20-case benchmark against a rule-of-thumb scheduler with no validator.
- **Case study:** [one-page write-up](docs/CASE_STUDY.md) of the problem, rules, results and limits.

---

## 60-second quickstart

```bash
git clone https://github.com/kousalyachappala1524/shiftsense-crew.git && cd shiftsense-crew
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest                                               # 64 tests, ~40 s
streamlit run app.py                                 # opens http://localhost:8501/?mode=india
python -m benchmarks.run_eval                        # prints the benchmark table below
```

No API key needed. Add `ANTHROPIC_API_KEY` to `.streamlit/secrets.toml` (see the `.example`) if you want Claude to write the duty manager's note. Claude never changes a roster.

---

## Architecture

```mermaid
flowchart LR
    subgraph Data["crew/ (facts only)"]
        M[model.py<br/>Sector · Duty · Roster<br/>tz-aware datetimes]
        S[synthetic.py<br/>fictional carrier ZZ<br/>28 crews, 28 days]
        D[disruption.py<br/>fog / ATC delays<br/>cascade through duties]
    end
    subgraph Rules["rules/ (deterministic)"]
        P[profiles.py<br/>DGCA CAR 7-J-III Rev 1<br/>+ global baseline]
        F[fdtl.py<br/>validator → violations<br/>with CAR para]
    end
    subgraph Graph["pipeline/graph.py (LangGraph)"]
        PL[planner] --> G{FDTL guardrail}
        G -- legal --> PUB[publish]
        G -- blocked --> RA[recovery node<br/>5 options]
        RA --> OG[option guardrail<br/>legality gate]
        OG --> SC[scorer<br/>fatigue · reserves · pax]
        SC -- re-check whole roster --> G
        SC -- no legal option --> ESC[escalate to OCC]
        G -- rounds exhausted --> ESC
    end
    D --> PL
    S --> PL
    F -. used by .-> G
    F -. used by .-> OG
    PUB --> UI[app.py · Streamlit<br/>?mode=india / ?mode=global]
    ESC --> UI
    PUB -. optional .-> LLM[llm/explain.py<br/>Claude writes the note<br/>from the trace only]
```

The state schema (`CrewState`) carries `baseline`, `proposed`, `guardrail`, `options`, `decisions` and `trace`, plus `approved`. Only `fdtl_guardrail` writes `approved`, and it writes `None` whenever the validator reports a hard violation. `publish` asserts that `approved` is set. A property test runs 25 random disruptions under both rulebooks and checks that nothing illegal is ever approved.

---

## DGCA FDTL rules enforced in `?mode=india`

Source: DGCA Civil Aviation Requirement, Section 7 Series J Part III, *Flight Duty Period, Flight Time Limitations and Prescribed Rest Periods – Flight crew engaged in scheduled air transport*, Rev 1 dated 8 January 2024. Two-pilot, unaugmented, domestic (IST).

| Rule | Exact value enforced | CAR para |
|---|---|---|
| Night duty | Any duty touching 00:00–06:00 IST. An FDP is night-encroaching if any part from report to last engines-off is in that window. Ending exactly at 00:00 or reporting exactly at 06:00 does not encroach. | 3.11 |
| Night FDP | Max **10h FDP**, **8h flight time**, **2 landings** | 6.1.4 |
| Day FDP table | 1 landing: 13h FDP / 10h flight time · 2 landings: 13h / 9h · 3: 12h30 · 4: 12h · 5: 11h30 · 6: 11h (8h flight time); max 6 landings | 6.1.1–6.1.3 |
| Duty period | ≤ max FDP + 1h | 6.2 |
| Rest before an FDP | ≥ **12h** and ≥ the preceding duty period | 10.1 |
| Long duty | Preceding duty > 18h → rest must include a local night | 10.4 |
| Weekly rest | **48h** continuous incl. **2 local nights**; never more than **168h** between weekly rests | 10.6 |
| Weekly rest after nights | **60h** incl. 2 local nights if **more than 3** night-encroaching FDPs in the preceding 168h | 10.6.1 |
| Consecutive nights | Max 2; a 3rd allowed once per 168h (advisory); a 4th, or a second run of 3, is blocked | 13.1 |
| Standby | Home/hotel ≤ 12h, airport ≤ 8h; home standby ≥ 6h cuts the FDP by 50% of the standby; airport standby counts 100% toward the FDP | 11.2 |
| Cumulative flight time | 35h/7d · 65h/14d · **100h/28d** · 300h/90d · 1000h/365d (rolling) | 8 |
| Cumulative duty | **60h/7d** · 100h/14d · 190h/28d · 600h/90d · 1800h/365d (rolling) | 8 |
| Local night | 8h between 22:00 and 08:00, operator-defined (22:00–06:00 used here) | 3.10, 4.1.3 |

**Two places where the published CAR differs from common summaries:**
- **There is no "FDP = flight time + 1h" rule.** The FDP cap depends on the number of landings (table 6.1). The "+1h" is the cap on the *duty period* (6.2).
- **The day flight-time limit is not a flat 10h.** It is 10h only for a single-landing FDP, 9h for 2 landings and 8h otherwise.

**Not modelled:** time-zone-crossing rest (domestic only), split duty, positioning, augmented crews, cargo exceptions, and the transition rule after consecutive nights (13.4). Check later revisions and the operator's DGCA-approved FDTL scheme before relying on any of this operationally.

`?mode=global` runs the same roster against a **simplified, EASA ORO.FTL-inspired baseline** for comparison. It has no night-landing cap, 36h weekly rest and a 13h FDP reduced per sector and for the window of circadian low (WOCL). It is not a legal implementation of EASA FTL. The same fog event that breaks DGCA 6.1.4 needs no recovery under it.

---

## Disruption recovery

For every duty the guardrail blocks, the recovery node builds complete candidate rosters:

| Option | What it does |
|---|---|
| Same crew absorbs | Keeps the delayed plan; shown so the trace says exactly what broke |
| Reserve standby call-out | Original crew flies as many sectors as stay legal; a reserve on home standby at that station is called out for the rest (standby-to-FDP rules applied) |
| Crew swap | A crew landing at that station within 3h stays on and flies the remaining sectors |
| Flight retiming | Remaining sectors move to the next morning (evening flights) or +4h, flown by the same crew after legal rest or by a reserve on standby then |
| Cancel | Remaining sectors cancelled (last resort) |

Each option goes through the **same validator** (a hard gate). Legal options are ranked on:
- **(a) FDTL legality:** a pass/fail gate; an illegal option can never win.
- **(b) Fatigue delta:** change in a transparent, heuristic **Circadian Load Index**. This charges WOCL (02:00–06:00) hours, early reports, long FDPs and night landings. It is *not* a validated bio-mathematical model.
- **(c) Reserve buffer:** the share of the station's standby reserves kept.
- **Passenger impact:** delay minutes, with a cancelled sector counted as 900.

The weights are fatigue 30%, reserves 20% and passengers 50% (`crew/recovery.py`).

Example trace (fog at DEL, Wed 16 Dec, arrivals held 120 min):

> **Blocked:** DGCA-NIGHT-LANDINGS: 3 landings in a night FDP vs 2 (para 6.1.4). DGCA-FDP: 10h15m vs 10h00m (para 6.1).
> **Chosen:** reserve standby call-out. DEL-02 flies ZZ140/ZZ141 and stops at BOM; reserve BOM-08 (home standby since 14:00) is called at 20:35 and flies ZZ142.
> - Cancel: legal but scored 51.2 vs 61.9: 900 vs 120 passenger-impact minutes.
> - Retiming: legal but scored 50.6 vs 61.9: 765 vs 120 minutes.
> - Crew swap: not possible, because no crew is finishing at BOM within 3h before 23:05.
> - Same crew absorbs the delay: rejected by the guardrail: DGCA-NIGHT-LANDINGS, 3 vs limit 2 (+1 more).

---

## Benchmark

`python -m benchmarks.run_eval` builds 4 synthetic 28-day rosters, then draws seeded disruptions until it has **20 cases where the delay breaks at least one DGCA rule**. Every system gets identical inputs.

| System | Constraint violation rate | Mean recovery latency | Reserve utilization | Escalated |
|---|---:|---:|---:|---:|
| Rule-of-thumb scheduler (no validator) | 65.0% | 1.3 ms | 11.2% | 0 |
| ShiftSense (DGCA guardrail + LangGraph recovery) | **0.0%** | 576.0 ms | 8.8% | 0 |

- **Constraint violation rate:** share of cases whose *published* roster still breaks a hard DGCA rule.
- **Mean recovery latency:** wall-clock time from disruption to decision on a laptop; expect ±25% between runs. ShiftSense is slower because it re-validates the full 28-day roster for every option, while the heuristic checks nothing.
- **Reserve utilization:** reserves called out ÷ reserve standby slots that day (2 per hub).
- **The comparison row is a rule-of-thumb scheduler, not an LLM.** It keeps the crew unless the duty passes a generic 13h FDP or 01:00, then calls a reserve. It misses DGCA-specific rules: the 00:00–06:00 window, the 2-landing night cap, and the standby FDP reduction.
- **Adding an LLM-only row:** run `python -m benchmarks.run_eval --llm` with `ANTHROPIC_API_KEY` set. Claude picks each recovery from a JSON brief that includes the rules, and the validator grades it. That run costs API credit, so it isn't in the published table.

Per-case details: [`benchmarks/results.md`](benchmarks/results.md) · raw output: [`benchmarks/results.json`](benchmarks/results.json).

---

## Tests

```
pytest            # 64 passed
```

- `tests/test_dgca_fdtl.py` (54) covers every boundary above:
  - the night window at 23:59/00:00/00:01 and 05:59/06:00
  - landings 2 vs 3 at night and 6 vs 7 by day
  - FDP 10h00 vs 10h01 at night, and 12h30/11h00 by landings
  - flight time 8h/9h/10h, and duty period = FDP + 1h
  - rest 12h vs 11h59 and rest ≥ the preceding duty
  - weekly rest with 1 vs 2 local nights, the 168h deadline, and the 60h escalation after 4 vs 3 night duties
  - consecutive nights 2/3/4, cumulative 35h/7d, 60h/7d and 100h/28d
  - standby length, standby-to-FDP reduction, airport standby, UTC input, naive datetimes rejected
- `tests/test_pipeline.py` (10) checks that:
  - the synthetic plan is fully covered and legal
  - each preset is recovered with an auditable trace
  - the guardrail log goes BLOCK then PASS
  - the property test passes: 25 random disruptions × 2 rulebooks, never an approved illegal roster
  - with zero recovery rounds the case escalates instead of publishing
  - the narration falls back to a template without a key

## Layout

```
app.py                 Streamlit UI (?mode=india | ?mode=global)
rules/profiles.py      versioned rulebooks: every number + its source
rules/fdtl.py          deterministic validator
rules/dgca_fdtl.py     India entry point + plain-English rule list
crew/model.py          Sector, Duty, CrewMember, Roster
crew/synthetic.py      fictional carrier, validator-checked greedy planner
crew/disruption.py     fog / ATC events and delay cascade
crew/fatigue.py        Circadian Load Index (heuristic)
crew/recovery.py       options, legality gate, scoring, decision trace text
pipeline/graph.py      LangGraph StateGraph with the guardrail
llm/explain.py         optional Claude note + LLM-only benchmark chooser
benchmarks/run_eval.py reproducible 20-case benchmark
tests/                 pytest suite
scripts/keep_awake.py  + .github/workflows/keep-awake.yml: opens the public demo every
                       6h so Streamlit Community Cloud doesn't put it to sleep
```

## Disclaimer

A demonstration with synthetic data for a fictional airline (carrier code ZZ). It encodes the DGCA CAR as published in Rev 1 (8 Jan 2024). It is not an approved FDTL scheme, not a fatigue risk management system (FRMS) and not for operational use.

Built by **Kousalya Chappala**, Workforce Planning & HR Operations, with Python, LangGraph, Streamlit and Claude Code. Portfolio: https://kousalya-chappala.netlify.app
