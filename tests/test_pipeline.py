"""The LangGraph pipeline: the guardrail is a hard gate and every decision is auditable."""

import random

import pytest

from crew.disruption import SCENARIOS, apply_disruption, random_disruption
from crew.recovery import apply_choice
from crew.synthetic import build_roster, planning_week
from llm import explain
from pipeline.graph import run
from rules.fdtl import validate_roster
from rules.profiles import DGCA_CAR_7J3_REV1, GLOBAL_BASELINE, PROFILES


@pytest.fixture(scope="session")
def plan():
    roster, stats = build_roster()
    return roster, stats


def test_synthetic_plan_is_legal_and_fully_covered(plan):
    roster, stats = plan
    assert stats["uncovered_planning_week"] == []
    assert validate_roster(roster, DGCA_CAR_7J3_REV1).legal
    assert validate_roster(roster, GLOBAL_BASELINE).legal
    assert len(planning_week(roster)) == stats["slots_planning_week"]


@pytest.mark.parametrize("key", list(SCENARIOS))
def test_presets_are_recovered_with_an_auditable_trace(plan, key):
    state, _ = run(plan[0], SCENARIOS[key], "india")
    assert state["status"] == "recovered"
    assert validate_roster(state["approved"], DGCA_CAR_7J3_REV1).legal
    for d in state["decisions"]:
        assert len(d["options"]) >= 3
        assert d["options"][0]["legal"] == "yes" and d["winner"] == d["options"][0]["option"]
        assert len(d["why"]) == len(d["options"]) - 1          # every alternative is explained
        assert all("CAR 7-J-III para" in t for t in d["trigger"])
        absorb = next(o for o in d["options"] if o["option"].startswith("Same crew"))
        assert absorb["legal"] == "NO"                           # the original plan was illegal


def test_trace_shows_the_guardrail_blocking_then_passing(plan):
    state, _ = run(plan[0], SCENARIOS["fog-del-night"], "india")
    verdicts = [e["detail"].split(":")[0] for e in state["trace"] if e["node"] == "fdtl_guardrail"]
    assert verdicts[0] == "BLOCK" and verdicts[-1] == "PASS"


def test_guardrail_never_approves_an_illegal_roster(plan):
    rng = random.Random(2026)
    for i in range(25):
        dis = random_disruption(rng, i)
        for mode in ("india", "global"):
            state, _ = run(plan[0], dis, mode)
            assert state["status"] in {"approved", "recovered", "escalated"}
            if state["status"] == "escalated":
                assert state["approved"] is None
            else:
                assert validate_roster(state["approved"], PROFILES[mode]).legal, (dis.title, mode)


def test_without_recovery_rounds_an_illegal_plan_is_escalated_not_published(plan):
    state, _ = run(plan[0], SCENARIOS["fog-del-night"], "india", max_rounds=0)
    assert state["status"] == "escalated" and state["approved"] is None


def test_global_baseline_does_not_have_the_dgca_two_landing_night_cap(plan):
    state, _ = run(plan[0], SCENARIOS["fog-del-night"], "global")
    assert state["status"] == "approved"


def test_unguarded_choice_is_built_without_the_validator(plan):
    disrupted, _ = apply_disruption(plan[0], SCENARIOS["fog-del-night"])
    opt = apply_choice(disrupted, "DEL-1216-L1", "absorb")
    assert opt.roster is disrupted
    assert not validate_roster(opt.roster, DGCA_CAR_7J3_REV1, opt.touched).legal


def test_narration_falls_back_to_a_template_without_a_key(plan, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    state, _ = run(plan[0], SCENARIOS["atc-bom"], "india", narrate=True)
    assert state["narrative_source"] == "template"
    assert state["decisions"][0]["winner"] in state["narrative"] and "DGCA-NIGHT-LANDINGS" in state["narrative"]
    assert explain.get_api_key() is None
