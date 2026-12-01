# ShiftSense Crew engineering rules

1. **The rulebook decides, not the model.** All time maths and every legality decision lives in `rules/` (numbers in
   `rules/profiles.py`, logic in `rules/fdtl.py`). Never ask an LLM to compute durations, limits or legality. `llm/`
   may only narrate a finished decision trace or, in the benchmark, propose a choice that the validator then grades.
2. **One approval path.** Only `fdtl_guardrail` in `pipeline/graph.py` may set `approved`, and only when
   `validate_roster` reports zero hard violations for the whole roster. Every recovery option goes through `gate()`
   before it can be ranked. Keep `tests/test_pipeline.py::test_guardrail_never_approves_an_illegal_roster` green.
3. **Timezone-aware everything.** Datetimes must carry tzinfo (`crew.model` rejects naive ones). Night and local-night
   windows are evaluated in the rulebook's time zone. Boundaries: touching 00:00 or 06:00 does not encroach.
4. **Cite the source.** A new rule needs a value in a profile, a `para` citation, a plain-English line in
   `rules/dgca_fdtl.RULES`, and boundary tests on both sides of the limit.
5. **Synthetic data only.** Fictional carrier ZZ; no real airline, crew or roster data in the repo.
6. **Testing gate.** After any change run `pytest` (100% pass) and `python -m pyflakes app.py crew rules pipeline llm
   benchmarks tests`. If ranking or recovery changes, re-run `python -m benchmarks.run_eval` and update the README
   table from `benchmarks/results.md`.
