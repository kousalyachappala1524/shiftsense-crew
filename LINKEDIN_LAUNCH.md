# ShiftSense Crew: LinkedIn launch kit

Live demo (India mode): **https://shiftsense-crew.streamlit.app/?mode=india**
Code: **https://github.com/kousalyachappala1524/shiftsense-crew**

Every number below comes from `python -m benchmarks.run_eval` (20 cases, case seed 2026) and the test suite. If the code changes, re-run both and update the numbers before posting.

---

## Before you post

- **Video, not pictures.** Attach `shiftsense-crew-demo.mp4` (34 s, 1280×720, silent with captions burned in, so it works when autoplayed on mute). LinkedIn allows one video per post, so the three screenshots are for a later post or a comment.
- **When.** Leave a week after the UK-mode post (1 Dec). Good slots: **Tue 8 Dec or Wed 9 Dec, 8:30–10:00 IST.**
- **Links.** Keep them out of the post body; they go in the first comment.
- **Video title** (asked at upload): `ShiftSense Crew: DGCA crew-duty recovery with LangGraph guardrails`

What the video shows, in order:
1. Fog at Delhi holds evening arrivals for 2 hours.
2. Deterministic validation flags the 3rd landing in a night duty (DGCA para 6.1.4, limit 2) and a 10h15m duty against the 10h cap.
3. The LangGraph recovery agent builds 5 options, and each is re-validated.
4. The reserve standby call-out wins, with a written reason for each rejected option.
5. The published roster has zero violations.

The 60-hour weekly-rest rule (para 10.6.1) is enforced and tested, but none of the demo's fog presets trigger it, so the video doesn't claim it.

---

## The post

Fog at Delhi holds the last flight of a 3-sector day for two hours. The crew now lands at 01:15.

Under India's DGCA flight duty rules (CAR Section 7 Series J Part III), that's two breaches at once. A duty that runs into 00:00–06:00 is capped at 2 landings and 10 hours. This one has 3 landings and 10h15m.

The engineering problem I wanted to solve: how do you let AI agents propose recoveries without ever letting an illegal roster through?

What I built in ShiftSense Crew:
• Deterministic constraint validation. A rule engine encodes the CAR clause by clause and does every time calculation. No LLM is asked to add up hours.
• LangGraph state guardrails. The agents propose five recoveries (reserve call-out, crew swap, retiming, cancelling, or flying on). Only the guardrail node can mark a roster approved, and every option goes back through it.
• An audit trail. Each decision says why the winner beat the alternatives.

On 20 synthetic fog and ATC cases, a rule-of-thumb scheduler without the validator published an illegal roster 65% of the time. ShiftSense Crew: 0%. The cost is about 0.6 seconds per decision instead of 1 millisecond, because it re-checks 28 days of duties for every option. For crew legality that trade is easy.

The same pattern fits anywhere the rules are hard and plans change fast: crew ops, logistics, hospital rostering.

I built it with Claude Code, on synthetic data for a fictional airline; it is not an approved scheme. Demo and code are in the comments. If you build operational AI, I'd value your critique.

#LangGraph #AIEngineering #CrewScheduling #DGCA #WorkforcePlanning

---

## First comment (post straight after publishing)

```
Live demo (India / DGCA mode, no login): https://shiftsense-crew.streamlit.app/?mode=india
Code, rules table and benchmark: https://github.com/kousalyachappala1524/shiftsense-crew
Portfolio: https://kousalya-chappala.netlify.app
```

---

## 3-sentence DMs

Each note gives the problem modelled, the benchmark number and the live link, in 300 characters or fewer, so it also fits a connection-request note. Replace `[Name]` and send each one yourself.

**A. Aviation / crew-ops tech** (299 chars)
> Hi [Name], I modelled India's DGCA pilot duty rules (CAR 7-J-III) as a LangGraph pipeline where a deterministic validator is the only node that can approve a roster. On 20 synthetic fog/ATC disruptions it published 0% illegal rosters vs 65% for a rule-of-thumb scheduler. Demo: shiftsense-crew.streamlit.app/?mode=india

**B. Logistics / supply-chain optimisation** (285)
> Hi [Name], I built disruption recovery where a LangGraph pipeline proposes fixes to a delayed airline crew plan but hard-constraint validation (DGCA duty limits) decides what ships. 20 synthetic disruptions: 0% rule breaches vs 65% for a rule-of-thumb scheduler. Demo: shiftsense-crew.streamlit.app/?mode=india

**C. Applied AI / agentic platforms** (282)
> Hi [Name], I tested a LangGraph pattern where the recovery step can propose anything but only a deterministic guardrail node can approve, on DGCA crew duty rules. 20 synthetic disruptions: 0% illegal outputs vs 65% for a rule-of-thumb scheduler, ~0.6s per decision. Demo: shiftsense-crew.streamlit.app/?mode=india

**D. Workforce / healthcare rostering** (276)
> Hi [Name], I come from workforce planning (UK retail rostering) and modelled airline crew duty rules as hard constraints, with a LangGraph pipeline handling disruption recovery. 20 synthetic cases: 0% rule breaches vs 65% for a rule-of-thumb scheduler. Demo: shiftsense-crew.streamlit.app/?mode=india

**E. Founders / CTOs** (290)
> Hi [Name], India's revised DGCA duty rules (2 night landings, 48h weekly rest) tightened crew recovery, so I built a LangGraph + deterministic-validator demo that only publishes legal rosters. 20 synthetic disruptions: 0% breaches vs 65% for a rule-of-thumb scheduler. shiftsense-crew.streamlit.app/?mode=india

---

## What not to claim

- **The baseline is not "LLM-only".** It is a rule-of-thumb scheduler without the validator. Only call a row LLM-only after running `python -m benchmarks.run_eval --llm` with an API key, and quote that run's numbers.
- **The fatigue score is a heuristic index**, not a validated fatigue model.
- **The rules are DGCA CAR 7-J-III Rev 1 (8 Jan 2024) as published.** This is not an approved FDTL scheme.
