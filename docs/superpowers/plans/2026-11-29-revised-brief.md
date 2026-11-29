# Align analytics with the revised business brief

Replace the superseded risk-weighted questions from #13/PR41 with the five questions supplied by Hung. Do not reset main or rewrite merged history. Inspection found no in-repository consumer of the two old views beyond their own tests/docs.

Views stay in Gold and inherit tag:gold:
- player_accuracy: separate death and damage correctness, plus share of correct answered questions overall. NULL damage means not asked.
- damage_estimation_errors: incorrect damage answers whose absolute asteroid/country-disaster damage difference is strictly greater than USD 10,000,000, divided by all incorrect damage answers. Hung explicitly confirmed this denominator. If a wrong answer has missing tolls, show the missing count and NULL share rather than silently classifying it.
- asteroid_overestimation: chose asteroid and recorded death answer incorrect, divided by answered death questions. Uses as-played correctness, relying on the existing game's exclusion of ties.
- event_consequences: current events' average deaths and material damage across locations, not sums of alternative city scenarios. Historical NULL figures remain NULL; PostgreSQL AVG ignores missing figures.
- perfect_players: group by natural player_id across SCD versions. All death answers and every asked damage answer correct, with at least one answered damage question.

Damage gaps use warehouse tolls linked to the round's asteroid version and location and its historical disaster. The schema does not preserve the numeric gap as played; revisions to those source tolls may change this retrospective metric. Accuracy remains based on recorded correctness.

Implementation and verification:
- Real dbt/PostgreSQL tests first, with exact USD 10m boundary, missing damage, wrong-answer direction, SCD account grouping, empty denominators and retirement of existing views.
- Remove obsolete models/tests and pandas-only dependency. Keep historical plan documents as provenance.
- on-run-end retires only the two named legacy views, without CASCADE, after all five replacements and selected tests succeed. Partial or failing builds preserve legacy views.
- Update README with definitions, SELECT examples, deployment/rollback notes and current tooling caveat.
- Run full suite on disposable PostgreSQL 18, review, commit, push and open a follow-up PR. Do not migrate the real PG16 volume, auto-merge or close obsolete issue #13.

Verification: initial tests failed because the replacement views were missing. Final suite with the confirmed denominator: 110 passed, 1 skipped (Airflow unavailable locally), in 189.78 seconds. Actual dbt 1.11.17/postgres adapter 1.11.0 against disposable PostgreSQL 18, both drivers. Partial and intentionally failed builds retained the legacy views; a successful complete build retired both. Gold model selection contains the five new views and no old risk-ranking models. Independent read-only review found no blockers. Both virtualenvs passed pip check. Real warehouse validation remains blocked by the previously identified PG16-volume/PG18-runtime mismatch; this change does not modify that volume.

Verification: initial tests failed because the replacement views were missing. Final suite with the confirmed denominator: 110 passed, 1 skipped (Airflow unavailable locally), in 189.78 seconds. Actual dbt 1.11.17/postgres adapter 1.11.0 against disposable PostgreSQL 18, both drivers. Partial and intentionally failed builds retained the legacy views; a successful complete build retired both. Gold model selection contains the five new views and no old risk-ranking models. Independent read-only review found no blockers. Both virtualenvs passed pip check. Real warehouse validation remains blocked by the previously identified PG16-volume/PG18-runtime mismatch; this change does not modify that volume.
