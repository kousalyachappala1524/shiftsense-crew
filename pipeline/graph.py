"""LangGraph pipeline with a deterministic FDTL guardrail.

    planner -> fdtl_guardrail --legal--> publish
                     |  ^
            illegal  |  |  re-check the whole roster after every recovery
                     v  |
             recovery_agent -> option_guardrail -> scorer
                     |
          no legal option / too many rounds --> escalate (to a human OCC duty manager)

The guardrail node is the ONLY place that sets ``approved``, and it sets it only when the
validator reports zero hard violations for the full roster. Agents propose; the rulebook disposes.
"""

from __future__ import annotations

import operator
import time
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from crew.disruption import Disruption, apply_disruption
from crew.model import Roster
from crew.recovery import build_options, gate, measure, rank, why_winner
from rules.fdtl import validate_roster
from rules.profiles import PROFILES

MAX_ROUNDS = 6


class CrewState(TypedDict, total=False):
    mode: str                                   # "india" (DGCA) or "global"
    baseline: Roster                            # published plan before the disruption
    disruption: Disruption | None
    proposed: Roster                            # roster under evaluation
    guardrail: dict                             # latest validator summary
    approved: Roster | None                     # set ONLY by fdtl_guardrail, ONLY when legal
    target_duty: str
    options: list
    decisions: Annotated[list, operator.add]
    trace: Annotated[list, operator.add]
    rounds: int
    max_rounds: int
    status: str                                 # approved | recovered | escalated
    escalation: str
    narrate: bool
    narrative: str
    narrative_source: str


def _event(node: str, t0: float, detail: str, **extra) -> list[dict]:
    return [{"node": node, "ms": round((time.perf_counter() - t0) * 1000, 2), "detail": detail, **extra}]


def planner(state: CrewState) -> dict:
    t0 = time.perf_counter()
    dis = state.get("disruption")
    if dis is None:
        return {"proposed": state["baseline"], "rounds": 0,
                "trace": _event("planner", t0, "No disruption: validating the published plan.")}
    proposed, changed = apply_disruption(state["baseline"], dis)
    return {"proposed": proposed, "rounds": 0,
            "trace": _event("planner", t0, f"Applied: {dis.title}. {len(changed)} duty(ies) delayed: "
                            + (", ".join(changed) or "none") + ".")}


def fdtl_guardrail(state: CrewState) -> dict:
    t0 = time.perf_counter()
    profile = PROFILES[state.get("mode", "india")]
    rep = validate_roster(state["proposed"], profile)
    summary = {"legal": rep.legal, "hard": rep.hard, "advisory": rep.advisories,
               "duties": len(state["proposed"].duties)}
    if rep.legal:
        detail = f"PASS: 0 hard violations across {summary['duties']} duties ({profile.name})."
    else:
        rules = sorted({v.rule for v in rep.hard})
        detail = f"BLOCK: {len(rep.hard)} hard violation(s) ({', '.join(rules)}). Roster cannot be published."
    return {"guardrail": summary, "approved": state["proposed"] if rep.legal else None,
            "trace": _event("fdtl_guardrail", t0, detail)}


def route_after_guardrail(state: CrewState) -> str:
    if state["guardrail"]["legal"]:
        return "publish"
    if state.get("rounds", 0) >= state.get("max_rounds", MAX_ROUNDS):
        return "escalate"
    return "recovery_agent"


def recovery_agent(state: CrewState) -> dict:
    t0 = time.perf_counter()
    profile = PROFILES[state.get("mode", "india")]
    targets = [v for v in state["guardrail"]["hard"] if v.duty_id]
    if not targets:
        return {"options": [], "target_duty": "", "trace": _event("recovery_agent", t0,
                "Violation is not tied to a single duty; needs a human planner.")}
    target = min(targets, key=lambda v: v.at or state["proposed"].horizon_end).duty_id
    options = build_options(state["proposed"], target, profile)
    return {"options": options, "target_duty": target,
            "trace": _event("recovery_agent", t0, f"{target}: generated {len(options)} options: "
                            + ", ".join(o.title for o in options) + ".")}


def option_guardrail(state: CrewState) -> dict:
    t0 = time.perf_counter()
    profile = PROFILES[state.get("mode", "india")]
    options = [gate(o, profile) for o in state.get("options", [])]
    legal = [o.title for o in options if o.legal]
    return {"options": options, "trace": _event("option_guardrail", t0,
            f"Validated every option: {len(legal)} legal ({', '.join(legal) or 'none'}), "
            f"{len(options) - len(legal)} blocked.")}


def scorer(state: CrewState) -> dict:
    t0 = time.perf_counter()
    target = state.get("target_duty", "")
    proposed = state["proposed"]
    duty = next((d for d in proposed.duties if d.duty_id == target), None)
    options = [measure(o, state["baseline"], duty) for o in state.get("options", [])] if duty else []
    ranked = rank(options)
    trigger = [v for v in state["guardrail"]["hard"] if v.duty_id == target]
    winner = ranked[0] if ranked and ranked[0].legal else None
    decision = {
        "duty_id": target, "crew": duty.crew_id if duty else "", "flights": duty.label() if duty else "",
        "trigger": [f"{v.rule}: {v.title} ({v.actual} vs {v.limit}) - {v.reference}" for v in trigger],
        "options": [o.as_row() for o in ranked],
        "winner": winner.title if winner else None,
        "winner_key": winner.key if winner else None,
        "winner_summary": winner.summary if winner else "",
        "why": [why_winner(winner, o) for o in ranked[1:]] if winner else [],
        "reserves_used": winner.reserves_used if winner else [],
        "cancelled": winner.cancelled if winner else [],
        "pax_delay_min": winner.pax_delay_min if winner else None,
        "fatigue_delta": winner.fatigue_delta if winner else None,
    }
    out = {"decisions": [decision], "rounds": state.get("rounds", 0) + 1,
           "trace": _event("scorer", t0, (f"Winner for {target}: {winner.title} (score {winner.score:.1f})."
                                          if winner else f"No legal option for {target}."))}
    if winner:
        out["proposed"] = winner.roster
    return out


def route_after_scorer(state: CrewState) -> str:
    return "fdtl_guardrail" if state["decisions"] and state["decisions"][-1]["winner"] else "escalate"


def publish(state: CrewState) -> dict:
    t0 = time.perf_counter()
    assert state.get("approved") is not None, "publish reached without a guardrail-approved roster"
    status = "recovered" if state.get("decisions") else "approved"
    out = {"status": status, "trace": _event("publish", t0, "Roster published: every crew is within the rulebook.")}
    if state.get("narrate"):
        from llm.explain import narrate
        out["narrative"], out["narrative_source"] = narrate(state)
    return out


def escalate(state: CrewState) -> dict:
    t0 = time.perf_counter()
    last = state.get("decisions", [])[-1:] or [{}]
    reason = (f"No legal recovery option for {last[0].get('duty_id')}." if last[0].get("duty_id")
              else "Recovery rounds exhausted or violation needs a human planner.")
    return {"status": "escalated", "approved": None, "escalation": reason,
            "trace": _event("escalate", t0, reason + " Escalated to the OCC duty manager; nothing published.")}


def build_graph():
    g = StateGraph(CrewState)
    for name, fn in [("planner", planner), ("fdtl_guardrail", fdtl_guardrail), ("recovery_agent", recovery_agent),
                     ("option_guardrail", option_guardrail), ("scorer", scorer), ("publish", publish),
                     ("escalate", escalate)]:
        g.add_node(name, fn)
    g.add_edge(START, "planner")
    g.add_edge("planner", "fdtl_guardrail")
    g.add_conditional_edges("fdtl_guardrail", route_after_guardrail,
                            {"publish": "publish", "recovery_agent": "recovery_agent", "escalate": "escalate"})
    g.add_edge("recovery_agent", "option_guardrail")
    g.add_edge("option_guardrail", "scorer")
    g.add_conditional_edges("scorer", route_after_scorer, {"fdtl_guardrail": "fdtl_guardrail", "escalate": "escalate"})
    g.add_edge("publish", END)
    g.add_edge("escalate", END)
    return g.compile()


GRAPH = build_graph()


def run(baseline: Roster, disruption: Disruption | None = None, mode: str = "india",
        narrate: bool = False, max_rounds: int = MAX_ROUNDS) -> tuple[CrewState, float]:
    """Run the pipeline; returns (final state, wall-clock milliseconds)."""
    t0 = time.perf_counter()
    state = GRAPH.invoke({"mode": mode, "baseline": baseline, "disruption": disruption, "decisions": [],
                          "trace": [], "max_rounds": max_rounds, "narrate": narrate},
                         {"recursion_limit": 4 * max_rounds + 10})
    return state, (time.perf_counter() - t0) * 1000
