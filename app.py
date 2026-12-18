"""ShiftSense Crew: pilot crew planning and disruption recovery with a deterministic FDTL guardrail.

India mode (?mode=india, default) enforces DGCA CAR Section 7 Series J Part III (Rev 1, 8 Jan 2024).
Global mode (?mode=global) uses a simplified EASA-inspired baseline for comparison.
All data is synthetic, for a fictional carrier.
"""

from __future__ import annotations

import json
from datetime import datetime, time, timedelta
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from crew.disruption import SCENARIOS, Disruption, apply_disruption
from crew.model import IST
from crew.synthetic import HUBS, PLAN_START, build_roster, planning_week
from pipeline.graph import run
from rules.dgca_fdtl import RULES as DGCA_RULES
from rules.fdtl import validate_roster
from rules.profiles import PROFILES

st.set_page_config(page_title="ShiftSense Crew | DGCA FDTL crew recovery", page_icon="✈️", layout="wide")
st.markdown("""
<style>
  .block-container {padding-top: 2rem; max-width: 1280px;}
  [data-testid="stMetric"] {border: 1px solid #E5E7EB; border-radius: 10px; padding: 10px 14px; background: #fff;}
  [data-testid="stMetricLabel"] p {color: #4B5563; font-size: .82rem;}
  [data-testid="stMetricValue"] {font-size: 1.55rem;}
  .badge {display:inline-block; padding:2px 10px; border:1px solid #E5E7EB; border-radius:999px; font-size:.78rem;
          color:#4B5563; margin:0 6px 6px 0; background:#fff;}
  .note {color:#4B5563; font-size:.85rem;}
  @media (max-width: 1180px) { [data-testid="stMetricValue"] {font-size: 1.25rem;} }
  @media (max-width: 640px) {
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"] > [data-testid="stMetric"]) {
      flex-direction: row !important; flex-wrap: wrap !important; gap: .6rem !important;}
    [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] > [data-testid="stVerticalBlock"] > [data-testid="stElementContainer"] > [data-testid="stMetric"]) > [data-testid="stColumn"] {
      width: calc(50% - .3rem) !important; flex: 0 0 calc(50% - .3rem) !important; min-width: 0 !important;}
  }
</style>""", unsafe_allow_html=True)

MODES = {"india": "India · DGCA FDTL", "global": "Global baseline"}


@st.cache_resource(show_spinner="Building a legal 28-day roster for the fictional airline...")
def base_roster():
    return build_roster()


def badges(items):
    st.markdown(" ".join(f"<span class='badge'>{b}</span>" for b in items), unsafe_allow_html=True)


def local(dt: datetime) -> datetime:
    return dt.astimezone(IST).replace(tzinfo=None)


def timeline(roster, crews, start: datetime, end: datetime, key: str, highlight: set[str] = frozenset(), height=None):
    rows = []
    for d in roster.duties:
        if d.crew_id not in crews or d.release < start or d.occupied_start > end:
            continue
        kind = ("Recovery duty" if d.duty_id in highlight or any(x in d.duty_id for x in ("-RES", "-SWP", "-RT"))
                else ("Standby (reserve)" if not d.is_flight else "Flight duty"))
        rows.append({"crew": d.crew_id, "start": local(d.occupied_start), "end": local(d.release), "kind": kind,
                     "label": d.label(), "route": "-".join([d.start_station] + [s.arr for s in d.sectors])})
    if not rows:
        st.caption("No duties in this window.")
        return
    df = pd.DataFrame(rows)
    fig = px.timeline(df, x_start="start", x_end="end", y="crew", color="kind", hover_data=["label", "route"],
                      category_orders={"crew": sorted(crews), "kind": ["Flight duty", "Standby (reserve)", "Recovery duty"]},
                      color_discrete_map={"Flight duty": "#1D4ED8", "Standby (reserve)": "#9CA3AF",
                                          "Recovery duty": "#059669"})
    day = local(start).date()
    while datetime.combine(day, time(0)) < local(end):
        fig.add_vrect(x0=datetime.combine(day, time(0)), x1=datetime.combine(day, time(6)), fillcolor="#111827",
                      opacity=0.07, line_width=0)
        day += timedelta(days=1)
    fig.update_yaxes(title=None)
    fig.update_layout(height=height or max(220, 34 * df["crew"].nunique() + 90), margin=dict(l=0, r=0, t=10, b=0),
                      legend=dict(orientation="h", y=1.08, title=None), xaxis_title=None)
    st.plotly_chart(fig, width="stretch", key=f"tl-{key}")
    st.caption("Shaded bands = 00:00-06:00 IST, the DGCA night-duty window.")


def violations_table(vs):
    if not vs:
        st.success("No hard violations.")
        return
    st.dataframe(pd.DataFrame([{"rule": v.rule, "actual": v.actual, "limit": v.limit, "what": v.title,
                                "crew": v.crew_id, "duty": v.duty_id, "source": v.reference} for v in vs]),
                 hide_index=True, width="stretch")


# ----------------------------------------------------------------------------------- header
st.markdown("# ShiftSense Crew")
initial = st.query_params.get("mode", "india")
mode = st.segmented_control("Rulebook", list(MODES), format_func=MODES.get, key="mode",
                            default=initial if initial in MODES else "india", label_visibility="collapsed") or "india"
if st.query_params.get("mode") != mode:
    st.query_params["mode"] = mode
profile = PROFILES[mode]
roster, stats = base_roster()
st.markdown("Pilot crew planning and disruption recovery. A deterministic rule engine does every time "
            "calculation and decides what is legal; LangGraph nodes build and rank recovery options in code, and no LLM picks a roster.")
badges(["Fictional carrier ZZ · synthetic data", f"{stats['crews']} crews at DEL and BOM",
        f"Planning week {PLAN_START:%d} – {PLAN_START + timedelta(days=6):%d %b %Y}", profile.name])

tabs = st.tabs(["Disruption simulator", "Roster & legality", "Rules enforced", "Benchmark", "How it works"])

# ----------------------------------------------------------------------------------- simulator
with tabs[0]:
    left, right = st.columns([1, 2], gap="large")
    with left:
        options = {k: v.title for k, v in SCENARIOS.items()} | {"custom": "Custom event"}
        choice = st.radio("Scenario", list(options), format_func=options.get, key="scenario")
        if choice == "custom":
            station = st.selectbox("Station", ["DEL", "BOM", "BLR", "HYD", "MAA", "CCU"])
            day = st.selectbox("Day", [PLAN_START + timedelta(days=i) for i in range(7)], index=2,
                               format_func=lambda d: d.strftime("%a %d %b"))
            start_t = st.time_input("Starts (IST)", time(20, 0), step=1800)
            hours = st.slider("Lasts (hours)", 1, 8, 4)
            delay = st.slider("Delay (minutes)", 15, 300, 120, step=15)
            what = st.radio("Applies to", ["arrival", "departure"], horizontal=True)
            s = datetime.combine(day, start_t, tzinfo=IST)
            dis = Disruption("custom", f"Custom: {station} {s:%a %d %b %H:%M} for {hours}h, {what}s held {delay} min",
                             station, s, s + timedelta(hours=hours), timedelta(minutes=delay), what)
        else:
            dis = SCENARIOS[choice]
        go = st.button("Run recovery", type="primary", width="stretch")
        st.caption("Runs: planner → FDTL guardrail → recovery node → option guardrail → scorer → guardrail again "
                   "→ publish (or escalate to a human).")
    with right:
        if go or st.session_state.get("last_key") != (mode, dis.key, dis.title):
            state, ms = run(roster, dis, mode, narrate=True)
            st.session_state.update(last=(state, ms), last_key=(mode, dis.key, dis.title))
        state, ms = st.session_state["last"]
        disrupted, changed = apply_disruption(roster, dis)
        before = validate_roster(disrupted, profile)
        used = sum(len(d["reserves_used"]) for d in state["decisions"])
        c = st.columns(4)
        c[0].metric("Outcome", {"recovered": "Recovered", "approved": "No breach", "escalated": "Escalated"}[state["status"]])
        c[1].metric("Rules broken", len(before.hard))
        c[2].metric("Reserves called", used)
        c[3].metric("Pipeline time", f"{ms:,.0f} ms")
        st.markdown(f"**{dis.title}**")
        if not changed:
            st.info("This event does not touch any flight in the roster. Try another time or station.")
        st.markdown("#### What the delay broke")
        violations_table(before.hard)
        for dec in state["decisions"]:
            st.markdown(f"#### Recovery for {dec['duty_id']} ({dec['crew']})")
            rows = pd.DataFrame(dec["options"])
            st.dataframe(rows, hide_index=True, width="stretch")
            if dec["winner"]:
                st.success(f"**Chosen: {dec['winner']}.** {dec['winner_summary']}")
                with st.expander("Why it beat the alternatives (decision trace)", expanded=True):
                    for w in dec["why"]:
                        st.markdown(f"- {w}")
        if state["status"] == "escalated":
            st.error(state.get("escalation", "Escalated to the OCC duty manager."))
        touched = set()
        for dec in state["decisions"]:
            touched.add(dec["crew"])
        if state.get("approved") is not None:
            for d in state["approved"].duties:
                if any(x in d.duty_id for x in ("-RES", "-SWP", "-RT")) or (d.note.startswith("extended")):
                    touched.add(d.crew_id)
        if touched and state.get("approved") is not None:
            st.markdown("#### Crews before and after")
            w0, w1 = dis.start - timedelta(hours=14), dis.end + timedelta(hours=20)
            b, a = st.columns(2)
            with b:
                st.caption("Before: the delayed plan")
                timeline(disrupted, touched, w0, w1, "before", height=230)
            with a:
                st.caption("After: the published plan")
                timeline(state["approved"], touched, w0, w1, "after", height=230)
        if state.get("narrative"):
            src = "Claude" if state.get("narrative_source") == "claude" else "template (no API key: written from the trace)"
            with st.expander(f"Note for the OCC duty manager · {src}"):
                st.markdown(state["narrative"])
        with st.expander("LangGraph run log"):
            st.dataframe(pd.DataFrame([{"node": e["node"], "ms": e["ms"], "detail": e["detail"]} for e in state["trace"]]),
                         hide_index=True, width="stretch")

# ----------------------------------------------------------------------------------- roster
with tabs[1]:
    rep = validate_roster(roster, profile)
    week = planning_week(roster)
    facts = [f for f in rep.facts if roster.horizon_start <= f["report"] < roster.horizon_end]
    c = st.columns(5)
    c[0].metric("Duties this week", len(week))
    c[1].metric("Flight duty periods", sum(1 for d in week if d.is_flight))
    c[2].metric("Night-encroaching FDPs", sum(1 for f in facts if f["night"]))
    c[3].metric("Reserve standbys", sum(1 for d in week if not d.is_flight))
    c[4].metric("Hard violations", len(rep.hard))
    st.caption("Built by a greedy planner that asks the validator before every assignment; 21 days of history are "
               "included so 7/14/28-day limits are checked on real duties.")
    day = st.select_slider("Day", [PLAN_START + timedelta(days=i) for i in range(7)],
                           format_func=lambda d: d.strftime("%a %d %b"))
    base = st.radio("Base", HUBS, horizontal=True)
    crews = {cid for cid, m in roster.crews.items() if m.base == base}
    s = datetime.combine(day, time(0), tzinfo=IST)
    timeline(roster, crews, s - timedelta(hours=2), s + timedelta(hours=30), "roster")
    st.markdown("#### Every flight duty this week, as the engine sees it")
    df = pd.DataFrame([{**f, "report": local(f["report"]), "fdp_end": local(f["fdp_end"])} for f in facts])
    if not df.empty:
        st.dataframe(df[["crew", "flights", "route", "report", "fdp_end", "fdp_h", "flight_time_h", "landings", "night",
                         "limit_row", "max_fdp_h"]].sort_values("report"), hide_index=True, width="stretch",
                     column_config={"fdp_h": st.column_config.NumberColumn("FDP h", format="%.2f"),
                                    "flight_time_h": st.column_config.NumberColumn("Flight h", format="%.2f"),
                                    "max_fdp_h": st.column_config.NumberColumn("Max FDP h", format="%.2f"),
                                    "night": "Night FDP", "limit_row": "Limit applied"})
    if rep.advisories:
        st.markdown("#### Advisories")
        violations_table(rep.advisories)

# ----------------------------------------------------------------------------------- rules
with tabs[2]:
    if mode == "india":
        st.markdown(f"**Source:** {profile.source}. Every violation the engine raises cites the paragraph below.")
        st.dataframe(pd.DataFrame(DGCA_RULES, columns=["Rule", "What the engine enforces", "CAR para"]),
                     hide_index=True, width="stretch")
        st.caption("FDPs are treated as night-encroaching when any part from report to last engines-off falls in "
                   "00:00-06:00 IST. 'More than two consecutive nights except once in 168h' is read as: a third "
                   "consecutive night is allowed once per 168h (advisory); a fourth, or a second run of three, is blocked. "
                   "Time-zone crossing rest, split duty, positioning and augmented crew are not modelled (domestic, "
                   "two-pilot ops only). Check later revisions and the operator's approved FDTL scheme.")
    else:
        st.markdown(f"**{profile.name}.** {profile.source}.")
        st.markdown("- FDP 13h for up to 2 sectors, minus 30 min per extra sector (floor 9h), minus 1h if it touches "
                    "02:00-06:00\n- Rest at least 12h and at least the preceding duty\n- Weekly rest 36h incl. 2 local "
                    "nights within every 168h\n- Duty 60h/7d, 110h/14d, 190h/28d · flight time 100h/28d, 1000h/365d\n"
                    "- No daily flight-time cap, no night-landing cap")

# ----------------------------------------------------------------------------------- benchmark
with tabs[3]:
    path = Path(__file__).parent / "benchmarks" / "results.json"
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        st.dataframe(pd.DataFrame([{"System": k, "Constraint violation rate": f"{v['constraint_violation_rate_pct']}%",
                                    "Mean recovery latency": f"{v['mean_recovery_latency_ms']} ms",
                                    "Reserve utilization": f"{v['reserve_utilization_pct']}%",
                                    "Escalated": v["escalated"]} for k, v in data["results"].items()]),
                     hide_index=True, width="stretch")
        m = data["meta"]
        st.caption(f"{m['cases']} synthetic cases where the delay breaks at least one DGCA rule · case seed "
                   f"{m['case_seed']} · roster seeds {m['roster_seeds']} · generated {m['generated_utc']} UTC. "
                   "Reproduce with `python -m benchmarks.run_eval`.")
        st.markdown(
            "- **Constraint violation rate**: share of cases whose published roster still breaks a hard DGCA rule.\n"
            "- **Mean recovery latency**: wall-clock time from disruption to decision. ShiftSense is slower because it "
            "re-validates the full 28-day roster for every option; the rule-of-thumb scheduler checks nothing.\n"
            "- **Reserve utilization**: reserves called out ÷ reserve standby slots that day.\n"
            "- The **rule-of-thumb scheduler** has no validator (generic 13h limit, nothing DGCA-specific). "
            "It is not an LLM. An **LLM-only** row is added when the script runs with `--llm` and an Anthropic key.")
        first = next(iter(data["results"].values()))
        with st.expander("All 20 cases"):
            st.dataframe(pd.DataFrame([{"#": i + 1, "event": c["event"]} for i, c in enumerate(first["cases"])]),
                         hide_index=True, width="stretch")
    else:
        st.info("Run `python -m benchmarks.run_eval` to generate results.")

# ----------------------------------------------------------------------------------- how
with tabs[4]:
    st.graphviz_chart("""
digraph G { rankdir=LR; node [shape=box, style="rounded,filled", fillcolor="#F3F4F6", color="#9CA3AF", fontname="Helvetica"];
  planner [label="Planner\\n(applies disruption)"]; guard [label="FDTL guardrail\\n(deterministic, rules/)", fillcolor="#DBEAFE"];
  rec [label="Recovery node\\n(5 options)"]; og [label="Option guardrail\\n(legality gate)", fillcolor="#DBEAFE"];
  sc [label="Scorer\\n(fatigue · reserves · pax)"]; pub [label="Publish", fillcolor="#D1FAE5"]; esc [label="Escalate to OCC", fillcolor="#FEE2E2"];
  planner -> guard; guard -> pub [label="legal"]; guard -> rec [label="blocked"]; rec -> og -> sc; sc -> guard [label="re-check"];
  sc -> esc [label="no legal option"]; guard -> esc [label="rounds exhausted"]; }""")
    st.markdown(
        "- **The rulebook decides, not the model.** `rules/fdtl.py` does all time maths on timezone-aware datetimes and "
        "returns violations with CAR paragraph numbers. The guardrail node is the only place a roster can be approved.\n"
        "- **The recovery node proposes.** It builds complete candidate rosters (absorb, reserve call-out, crew swap, "
        "retime, cancel). Every candidate goes back through the validator; an illegal one can never win.\n"
        "- **Ranking is transparent.** Legal options are scored on a heuristic Circadian Load Index (fatigue), reserve "
        "buffer kept, and passenger impact. Weights live in `crew/recovery.py`.\n"
        "- **Claude is optional.** With an API key it writes the duty manager's note from the decision trace; it never "
        "computes or changes anything. Without a key a template note is used.")

st.divider()
st.markdown("<span class='note'><b>Demonstration only.</b> Synthetic data for a fictional airline. Encodes DGCA CAR "
            "Section 7 Series J Part III (Rev 1, 8 Jan 2024) as published; it is not an approved FDTL scheme and not "
            "for operational use. Built by Kousalya Chappala with Python, LangGraph and Streamlit.</span>",
            unsafe_allow_html=True)
