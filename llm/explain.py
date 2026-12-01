"""Optional Claude layer. It never does time maths and never changes a roster.

* ``narrate``: turns the deterministic decision trace into a short note for the OCC duty manager.
* ``llm_choose``: used only by ``benchmarks/run_eval.py --llm`` to measure an LLM-only scheduler
  (Claude picks the recovery itself, then the validator grades what it picked).

The API key is read from Streamlit secrets or the environment, never from code. Without a key the
app uses a template built from the same trace, and the benchmark skips the LLM-only system.
"""

from __future__ import annotations

import json
import os
import re

DEFAULT_MODEL = "claude-opus-5-5"


class AIError(Exception):
    """User-facing message for any failed Claude call."""


def setting(name: str, default: str | None = None) -> str | None:
    try:
        import streamlit as st

        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:  # no secrets file / not under Streamlit
        pass
    return os.environ.get(name, default)


def get_api_key() -> str | None:
    return setting("ANTHROPIC_API_KEY") or None


def model_id() -> str:
    return setting("CLAUDE_MODEL", DEFAULT_MODEL)


def call_claude(system: str, user: str, effort: str = "medium", max_tokens: int = 4000) -> str:
    import anthropic

    key = get_api_key()
    if not key:
        raise AIError("No ANTHROPIC_API_KEY configured.")
    client = anthropic.Anthropic(api_key=key, max_retries=2, timeout=60.0)
    try:
        resp = client.beta.messages.create(
            model=model_id(),
            max_tokens=max_tokens,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": effort},
            system=system,
            messages=[{"role": "user", "content": user}],
        )
    except anthropic.AuthenticationError:
        raise AIError("The Anthropic API key was rejected.")
    except anthropic.RateLimitError:
        raise AIError("Rate limit reached. Try again in a minute.")
    except anthropic.APIStatusError as e:
        raise AIError(f"Anthropic API error ({e.status_code}).")
    except anthropic.APIConnectionError:
        raise AIError("Could not reach the Anthropic API.")
    if resp.stop_reason == "refusal":
        raise AIError("Claude declined this request.")
    return "\n".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()


# ------------------------------------------------------------------ narration
NARRATE_SYSTEM = (
    "You write a short operational note for an airline OCC duty manager. You receive a decision trace "
    "produced by a deterministic FDTL rule engine. Use ONLY facts and numbers present in the trace. Never "
    "calculate, convert or invent times, durations or limits. Plain English, no hype, under 160 words: "
    "what happened, which rule blocked the original plan, what was chosen and why, what was rejected."
)


def template_note(state: dict) -> str:
    dis = state.get("disruption")
    lines = [f"**Event:** {dis.title}." if dis else "**Event:** none (plan check)."]
    decisions = state.get("decisions", [])
    if not decisions:
        lines.append("The published plan passed every FDTL check; no recovery was needed.")
    for d in decisions:
        if d["trigger"]:
            lines.append(f"**{d['duty_id']}** ({d['crew']}) was blocked: {d['trigger'][0]}.")
        if d["winner"]:
            lines.append(f"**Chosen:** {d['winner']}. {d['winner_summary']}")
            lines.extend(f"- {w}" for w in d["why"])
        else:
            lines.append("No legal option was found; the case went to the OCC duty manager.")
    status = state.get("status", "")
    if status in ("approved", "recovered"):
        lines.append("Every crew in the published roster passed the deterministic FDTL guardrail.")
    return "\n\n".join(lines)


def narrate(state: dict) -> tuple[str, str]:
    """Returns (markdown, source) with source "claude" or "template"."""
    if not get_api_key():
        return template_note(state), "template"
    trace = {"event": state["disruption"].title if state.get("disruption") else None,
             "decisions": state.get("decisions", []), "status": state.get("status")}
    try:
        return call_claude(NARRATE_SYSTEM, json.dumps(trace, default=str)), "claude"
    except AIError:
        return template_note(state), "template"


# ------------------------------------------------------------------ LLM-only scheduler (benchmark)
CHOOSE_SYSTEM = (
    "You are an airline crew scheduler. A disruption delayed a crew duty. Using the DGCA FDTL rules given, "
    "choose ONE recovery and return only JSON: {\"option\": \"absorb|reserve|swap|retime|cancel\", "
    "\"crew_id\": \"<crew for reserve/swap/retime or null>\", \"keep_sectors\": <int sectors the original crew "
    "keeps>, \"reason\": \"<one sentence>\"}. Prefer keeping reserves, then low fatigue, then low passenger delay."
)


def llm_choose(case: dict) -> dict:
    text = call_claude(CHOOSE_SYSTEM, json.dumps(case, default=str), effort="low", max_tokens=1500)
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise AIError("No JSON in the reply.")
    return json.loads(match.group(0))
