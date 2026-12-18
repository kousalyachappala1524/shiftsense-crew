# ShiftSense Crew: case study

*Kousalya Chappala · December 2026*

ShiftSense Crew recovers a disrupted pilot roster and publishes only a roster that passes India's DGCA duty-time rules. On 20 synthetic fog and ATC disruptions, it published **0 illegal rosters**; a rule-of-thumb scheduler published 13 (65%). It did so using fewer standby reserves: **8.8% of reserve slots vs 11.2%**.

I built it to show how I approach crew planning: write the rules down exactly, make them the only gate, and explain every decision so a duty manager can check it. All data is synthetic, for a fictional carrier (ZZ).

## The problem

When fog holds arrivals at Delhi for two hours, a crew's evening duty can slide past midnight. Under DGCA rules that single delay can make the plan illegal. A night duty allows only 2 landings and a 10-hour flight duty period (FDP), and the 3rd landing breaks the limit.

The duty manager then has minutes to choose between keeping the crew, calling out a reserve, swapping crews, retiming or cancelling. Each choice has to stay legal for the whole 28-day roster, not just tonight, because rest and weekly limits roll forward.

Common summaries of the rules are also wrong in places, so a planner working from memory can approve an illegal roster without knowing it.

## Rules I modelled

I read the rules from the official DGCA CAR Section 7 Series J Part III, Rev 1 (8 Jan 2024), for two-pilot domestic operations. Every violation the tool reports cites its paragraph.

| Rule | Limit enforced | CAR para |
| --- | --- | --- |
| Night duty | Any FDP touching 00:00–06:00 IST: max 10h FDP, 8h flight time, 2 landings | 3.11, 6.1.4 |
| Day FDP | Falls with landings: 13h for 1–2 landings down to 11h for 6 | 6.1.1–6.1.3 |
| Day flight time | 10h for 1 landing, 9h for 2, 8h for 3 or more | 6.1 |
| Duty period | Max FDP + 1h | 6.2 |
| Rest before an FDP | At least 12h, and at least as long as the duty before it | 10.1 |
| Weekly rest | 48h with 2 local nights, at most 168h apart; 60h after more than 3 night duties | 10.6, 10.6.1 |
| Consecutive nights | Max 2; a 3rd once per 168h; a 4th is blocked | 13.1 |
| Standby | Home ≤ 12h, airport ≤ 8h; standby time cuts the FDP | 11.2 |
| Cumulative limits | e.g. 100h flight time in 28 days; 60h duty in 7 days | 8 |

Two things I found by reading the source rather than a summary:

- There is no "FDP = flight time + 1h" rule. The +1h caps the duty period (6.2); the FDP depends on landings.
- The day flight-time limit is not a flat 10h. It is 10h only for a single landing.

Not modelled: time-zone-crossing rest, split duty, positioning, augmented crews and the transition rule after consecutive nights (13.4).

## How it works

The validator is the only step that can approve a roster, and the chosen option is checked twice: on its own, then as part of the whole roster.

1. A fog or ATC delay is applied and cascades through the crew's duties.
2. The validator checks the roster. If it is legal, it is published with a decision trace.
3. If not, a recovery step builds five options: the same crew absorbs the delay, a reserve on standby is called out, a crew landing nearby swaps in, the flights are retimed, or the sectors are cancelled.
4. Each option goes through the same validator. Illegal options are dropped.
5. Legal options are ranked on passenger delay (50%), fatigue (30%) and reserves kept (20%). The best one goes back to the validator as part of the full roster.
6. If no option is legal, the case is escalated to the operations control centre (OCC) for a person to decide.

In the Delhi fog example, a 120-minute hold gave the crew a 3rd night landing (para 6.1.4). The tool called out a reserve at Mumbai, which cost 120 delay minutes versus 900 for cancelling.

## Results

ShiftSense published no illegal rosters in 20 disruptions and used fewer reserves than the comparison scheduler. Every case was chosen because the delay broke at least one DGCA rule: fog, ATC flow control, thunderstorms and runway closures at DEL, BOM, BLR and HYD, with holds of 75–240 minutes. Both systems got identical inputs.

| System | Published rosters breaking a DGCA rule | Reserve slots used | Time per decision |
| --- | ---: | ---: | ---: |
| Rule-of-thumb scheduler (no validator) | 13 of 20 (65%) | 11.2% | 1.3 ms |
| ShiftSense | **0 of 20 (0%)** | **8.8%** | 576 ms |

- **What the comparison is:** a simple scheduler that keeps the crew unless the duty passes a generic 13h FDP or 01:00, then calls a reserve. It is not an AI model. It misses the DGCA-specific rules: the 00:00–06:00 window, the 2-landing night cap and the standby reduction.
- **Why ShiftSense is slower:** it re-checks the full 28-day roster for every option. Under a second is still well inside a duty manager's decision window.
- **Tests:** 64 automated tests cover each rule's boundary (for example 00:00 vs 00:01, 2 vs 3 night landings, 12h vs 11h59 rest). A property test runs 25 random disruptions and checks that nothing illegal is ever approved.

The benchmark is reproducible: `python -m benchmarks.run_eval` (20 cases, seed 2026).

## Limits, and what I would do with real data

This is a demonstration, not an approved FDTL scheme or a fatigue risk management system. The limits matter:

- **Synthetic data:** 28 crews over 28 days for a fictional carrier, with simple pairings.
- **Fatigue score is a heuristic:** it charges hours in 02:00–06:00, early reports, long FDPs and night landings. It is not a validated bio-mathematical model.
- **Scoring weights are my assumption:** passengers 50%, fatigue 30%, reserves 20%.
- **The AI part is optional:** recovery options are generated and checked by code. Claude only writes the duty manager's note from the decision trace and never changes a roster.

With a real airline's data, I would:

1. Load real rosters and pairings, and measure how often today's disruption decisions come close to a limit.
2. Add the operator's own DGCA-approved scheme and union rules on top of the CAR.
3. Agree the scoring weights with the operations control centre instead of choosing them myself.
4. Compare decisions with what duty managers actually did on past disruption days.

## What this means for a crew-planning team

I bring workforce-planning experience from UK retail at TFG and REISS, where I built Power BI and SQL dashboards tracking capacity, shrinkage, adherence and attrition across multiple sites. ShiftSense Crew shows the same discipline applied to aviation:

- **Rules first:** I read the regulation itself and wrote its limits down exactly, including where common summaries are wrong.
- **Legality as a gate, cost as a ranking:** an illegal option can never win, however cheap it looks.
- **Decisions a duty manager can audit:** every recovery comes with the rule it broke, the options tried and why the winner beat them.
- **Measured claims:** a reproducible benchmark and 64 tests, with the limits stated plainly.

## Links

- Live demo (synthetic data, no login): [shiftsense-crew.streamlit.app/?mode=india](https://shiftsense-crew.streamlit.app/?mode=india)
- Code, benchmark and tests: [github.com/kousalyachappala1524/shiftsense-crew](https://github.com/kousalyachappala1524/shiftsense-crew)
- Portfolio: [kousalya-chappala.netlify.app](https://kousalya-chappala.netlify.app)
