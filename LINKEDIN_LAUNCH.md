# ShiftSense Crew: LinkedIn launch kit

Live demo (India mode): **https://shiftsense-crew.streamlit.app/?mode=india**
Code: **https://github.com/kousalyachappala1524/shiftsense-crew**

Every number below comes from `python -m benchmarks.run_eval` (20 cases, case seed 2026) and the test suite. If you change the code, re-run both and update the numbers before posting.

---

## Before you post

- Leave a week after your ShiftSense UK-mode post (1 Dec). Good slot: **Tue 8 Dec or Wed 9 Dec, 8:30–10:00 IST.**
- Attach 3 screenshots, in this order. They're saved in `Downloads\KOUSALYAAA\LinkedIn post - ShiftSense Crew\`, each with alt text to paste:
  1. `1-what-the-delay-broke.jpg`. Alt text: "ShiftSense Crew after fog at Delhi: the delayed duty breaks DGCA rules 6.1.4 (3 landings in a night duty, limit 2) and 6.1 (10h15m duty, limit 10h). Five recovery options are scored, and a reserve call-out is chosen."
  2. `2-crews-before-after.jpg`. Alt text: "Timeline of the two crews before and after recovery: the delayed duty is shortened, and a reserve on standby flies the last sector. Shaded bands mark the 00:00-06:00 night-duty window."
  3. `3-benchmark.jpg`. Alt text: "Benchmark on 20 synthetic disruption cases: the unguarded scheduler publishes an illegal roster 65% of the time, ShiftSense 0%; mean decision time 1.3 ms vs 576 ms."
- Put no links in the post itself; they go in the first comment.

---

## The post

Fog at Delhi holds the last flight of a 3-sector day for two hours. The crew now lands at 01:15.

Under DGCA's revised duty rules that is two breaches at once. A flight duty that runs into 00:00–06:00 is capped at 10 hours and 2 landings. This one has 3 landings and 10h15m.

I built ShiftSense Crew with Claude Code to catch that and recover from it:

• A rule engine encodes the DGCA CAR (Section 7 Series J Part III) clause by clause. It does every time calculation. No LLM is asked to add up hours.
• A LangGraph pipeline proposes five recoveries (reserve call-out, crew swap, retiming, cancelling, or flying on) and sends every one back through the rules before it can be ranked.
• Only a roster with zero violations can be published, and every decision comes with a written reason why it beat the others.

On 20 synthetic fog and ATC cases, a rule-of-thumb scheduler without the rule engine published an illegal roster 65% of the time. ShiftSense: 0%.

The cost is speed: about 0.6 seconds per decision instead of 1 millisecond, because it re-checks 28 days of duties for every option. For crew legality I think that trade is easy.

Two things surprised me in the CAR itself. There is no "duty = flight time + 1 hour" rule; the limit depends on the number of landings. And any report before 06:00 counts as night duty, so in a normal demo week 28 of 70 flight duties were "night".

It's synthetic data for a fictional airline, not an approved scheme. Demo and code are in the comments. If you work in crew scheduling or an OCC, I'd really value your corrections.

#WorkforcePlanning #Aviation #AIEngineering

---

## First comment (post straight after publishing)

```
Demo (India / DGCA mode, no login): https://shiftsense-crew.streamlit.app/?mode=india
Code, rules table and benchmark: https://github.com/kousalyachappala1524/shiftsense-crew
Portfolio: https://kousalya-chappala.netlify.app
```

---

## Cold outreach templates

Fill in the brackets. Keep each under 120 words, and send it to one person at a time.

### 1. Aviation / Ops Tech Engineering Managers

> Hi [Name], I saw [Company] is [hiring for crew planning / investing in OCC tooling]. I built a small demo of crew disruption recovery under the revised DGCA FDTL rules. A deterministic engine checks CAR 7-J-III clause by clause (the 00:00–06:00 night window, 2 night landings, 48h/60h weekly rest). A LangGraph loop only publishes rosters with zero violations.
>
> Demo: https://shiftsense-crew.streamlit.app/?mode=india (try "Dense fog at DEL").
>
> My background is workforce planning and rostering in UK retail, and I'm looking for workforce planning or operations roles where rule-heavy scheduling matters. Could I have 15 minutes of your feedback, or would you point me to whoever owns crew planning tools?

### 2. Applied AI / Agentic Systems Leads

> Hi [Name], your post on [guardrails / agents in production] made me want to share this. In ShiftSense Crew the LangGraph agents propose airline crew recoveries, but a deterministic validator is the only node allowed to approve a roster. Every option is re-checked, and every decision has a written trace.
>
> On 20 synthetic disruption cases: 0% rule violations vs 65% for an unguarded scheduler, at about 0.6 s per decision.
>
> Demo: https://shiftsense-crew.streamlit.app/?mode=india · Code: https://github.com/kousalyachappala1524/shiftsense-crew
>
> I'd value your view on where the LLM should sit in a loop like this. And if your team hires for AI operations or workforce roles, I'd like to talk.

### 3. Founders / CTOs (aviation, ops SaaS, workforce tech)

> Hi [Name], quick one. The revised DGCA FDTL rules changed the maths of crew planning for Indian operators: night duty is now 00:00–06:00, night duties allow 2 landings, and weekly rest is 48h (60h after more than 3 night duties). I built a demo that checks a roster against the CAR clause by clause and recovers from fog and ATC delays with a full audit trail: https://shiftsense-crew.streamlit.app/?mode=india
>
> It runs on synthetic data, but the rule engine has 54 boundary tests. I come from workforce planning and HR operations (London retail, now Hyderabad). If [Company] is building in crew, workforce or compliance scheduling, could I show you a 5-minute walkthrough?

---

## What not to claim

- **The baseline is not "LLM-only".** It is a rule-of-thumb scheduler without the validator. Only call a row LLM-only after running `python -m benchmarks.run_eval --llm` with an API key, and quote that run's numbers.
- **The fatigue score is a heuristic index, not a validated fatigue model.**
- **The rules are DGCA CAR 7-J-III Rev 1 (8 Jan 2024) as published.** This is not an approved FDTL scheme.
