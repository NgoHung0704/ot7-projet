# Issue #13: risk-weighted views

Historical plan for PR #41. Superseded by [the revised business brief](2026-11-29-revised-brief.md); the former Q3/Q4 are not the current business questions.

Goal: publish Q3/Q4 as dbt views in gold, after checking every origin remote branch and open PR for overlapping work.

Branch search found only the old star-schema branch's ad-hoc Q3/Q4 queries. No named views, open PR or issue comment claims this work. Base: origin/main, with gold dbt models already merged.

Design: use the existing gold layer and tag, so transform_gold builds these views automatically. Q3 takes the ten current simulated asteroids with largest impact_probability * AVG(deaths), across their available city scenarios. Q4 retains the top ten cities separately for each asteroid; callers filter by event_id, preserving the report's per-asteroid parameter. Include natural and surrogate keys, retain NULL probability and rank it last; use stable key tie breakers. Never sum alternative city scenarios or modify conditional tolls. Risk weighting is a comparative score, not city-specific impact probability.

- [x] Write failing PostgreSQL/dbt tests on representative gold fixtures, including independent pandas ranking, top-ten cutoff, unequal scenario counts, SCD history, historical rows, zero/NULL probability, city filtering, same-name locations and rerun updates.
- [x] Add two SQL view models and column documentation/tests in the existing gold dbt group. Add pandas only to development dependencies.
- [x] Run actual dbt against the disposable Compose database, then the full suite. Check available real warehouse read-only and validate there if loaded.
- [x] Update README with examples and interpretation; review changes for commit/push.

No changes to other branches, star-schema history semantics, simulation physics or ingestion are needed.

Verification: baseline 102 passed, 1 skipped. Red test failed on missing gold.v_q3_top_asteroids. Full suite with actual dbt 1.11.17/postgres adapter 1.11.0 and disposable PostgreSQL 18: 110 passed, 1 skipped (Airflow unavailable on Windows). Both PostgreSQL drivers exercised. dbt ls --select tag:gold includes both views, so the existing transform_gold DAG selects them. pip check passes for both virtualenvs. Independent code review found no blocking issue; added explicit Q3 zero/NULL ordering coverage in response to its minor observation.

The final additional Q3 zero/NULL assertions passed on both drivers (2 passed). Production model code was unchanged after the full-suite run.

Real deployment limitation: the local ot7-projet_postgres_data volume contains PostgreSQL 16 (read PG_VERSION via a read-only mount), while main's Compose uses PostgreSQL 18. The server rejected that layout before starting. Removed the temporary failed container/network and preserved the volume unchanged. No automatic migration or test write to that volume. Consequently validation on the real loaded warehouse remains pending; no claim that the live pipeline has already published these views and no automatic closure of #13.
