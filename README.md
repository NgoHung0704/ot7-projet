# Asteroid impacts vs. historical disasters

OT7 Data Engineering, INSA Lyon

A web game where the player guesses which is deadlier: a real historical disaster (EM-DAT) or the simulated impact of an asteroid from NASA's Sentry risk list on a major city.

# How to run

Everything runs locally with Docker Compose. Run the commands from the repository root.

### 1. Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/), or Docker Engine with Compose 2.20 or later.
- About 8 GB of free disk space for the Docker images, and an internet connection: the pipeline downloads its data.

### 2. Create the configuration files (first time only)

```bash
cp .env.example .env
cp docker/airflow/.env.example docker/airflow/.env
cp docker/mongo/.env.example docker/mongo/.env
cp docker/postgres/.env.example docker/postgres/.env
cp docker/app/.env.example docker/app/.env
```

The example values work as they are on a local machine.

- On Linux, set `AIRFLOW_UID` in `docker/airflow/.env` to the output of `id -u`.
- If you change the warehouse user, password or database in `docker/postgres/.env`, change `AIRFLOW_CONN_POSTGRES_WAREHOUSE` in `docker/airflow/.env` the same way, and the database name `GAME_DB_NAME` in `docker/app/.env`.
- The `.env` files are git-ignored: never commit them.

### 3. Add the EM-DAT export (manual)

EM-DAT requires a free account, so its file cannot be downloaded by the pipeline.

1. Log in on [public.emdat.be](https://public.emdat.be) and download the public table as Excel, **with the historical events (before 2000) included**.
2. Put the `.xlsx` file in `docker/airflow/data/landing/emdat/`. Create the folder if needed.

Never commit this file: the EM-DAT licence forbids redistributing it, and this repository is public. `data/` is git-ignored. Without the file, the pipeline still runs and only skips EM-DAT.

### 4. Start everything

```bash
docker compose up -d --build
```

That is all: the pipeline runs by itself, from the downloads to the game. The first time, building the images takes a few minutes. Check that everything is up with `docker compose ps`: all services should be `running`, and `healthy` when they have a health check.

### 5. Follow the pipeline

Open Airflow on [localhost:8080](http://localhost:8080) to watch it. The user and password are `_AIRFLOW_WWW_USER_USERNAME` and `_AIRFLOW_WWW_USER_PASSWORD` in `docker/airflow/.env`. Every DAG is active from the start, and each one wakes the next:

1. `ingest_raw` downloads the sources into MongoDB, at the first start and then once a month. The first run takes about 30 minutes: NASA's API gives the details of the ~2,200 asteroids one at a time. The next runs take less than a minute.
2. `export_bronze` copies each new batch into the bronze layer, then `transform_silver` rebuilds the silver layer with dbt.
3. `simulation` computes the asteroid × city tolls and the historical intensity classes.
4. `transform_gold` refreshes the star schema and the game views with dbt, and tests them.
5. `generate_rounds` writes the synthetic game rounds, which go through bronze, silver and gold again to fill `fact_round` and `dim_player`. It skips itself once the rounds match the events. See [Game rounds](#game-rounds).
6. Every hour, `load_played_rounds` brings the rounds played in the game into `fact_round` and `dim_player`. Trigger it by hand to see a game you just played.

After changing the simulation code, trigger `simulation` by hand with the ▶ button.

### 6. Play

Open the game on [localhost:8501](http://localhost:8501) once `transform_gold` has run. Choose a player name and a country: each round you play is recorded. After a change to `docker/app/`, rebuild it with `docker compose up -d --build app`.

### 7. Look at the data

| Data | Where | Login |
|---|---|---|
| Raw data, as downloaded (database `raw`) | mongo-express on [localhost:8081](http://localhost:8081) | `MONGO_EXPRESS_USERNAME` / `MONGO_EXPRESS_PASSWORD` in `docker/mongo/.env` |
| Bronze copy of the raw data, clean tables (schemas `bronze`, `silver`) | pgAdmin on [localhost:5050](http://localhost:5050) | `PGADMIN_DEFAULT_EMAIL` / `PGADMIN_DEFAULT_PASSWORD` in `docker/airflow/.env` |

The first time you open pgAdmin, register the warehouse:

1. *Add New Server*, any name.
2. In the *Connection* tab:
   - host `database`, port `5432`;
   - maintenance database, username and password: `POSTGRES_DB`, `POSTGRES_USER` and `POSTGRES_PASSWORD` from `docker/postgres/.env`.
3. The tables are under *Databases* → your database → *Schemas* → `bronze`, `silver`, `simulation` → *Tables*.

### 8. Stop

```bash
docker compose down
```

The data is kept for the next start, including MongoDB's `raw` database in the named `mongo-data` volume.

```bash
docker compose down -v
```

This deletes all the data (including the `mongo-data` volume, warehouse and Airflow history), to start again from scratch.

# Pipeline details

## Overview

```mermaid
flowchart LR
  S[NASA/JPL Sentry API] --> I
  E[EM-DAT Excel export] --> I
  G[GeoNames, GEM exposure] --> I
  I[[ingest_raw, monthly]] --> M[(MongoDB raw)]
  M --> B[[export_bronze]]
  B --> BR[(PostgreSQL schema bronze)]
  BR --> T[[transform_silver: dbt]]
  T --> P[(PostgreSQL schema silver)]
  P --> S2[[simulation]]
  S2 --> R[(PostgreSQL schema simulation)]
  R --> G2[[transform_gold: dbt]]
  P --> G2
  G2 --> GOLD[(PostgreSQL schema gold: star schema)]
  G2 --> GV[(PostgreSQL schema game: views)]
  GV --> APP[Impact Duel game, Streamlit]
  GV --> GR[[generate_rounds]]
  GR --> M
  APP -- rounds played --> M
  M --> LP[[load_played_rounds, hourly]]
  LP --> BR
```

## Screenshots

Taken on 30 November 2026 on the real data. Click an image to open it at full resolution.

**Airflow DAGs.** Every DAG is active and its last run succeeded. The asset-triggered DAGs show the asset they wait for; `ingest_raw` (monthly) and `load_played_rounds` (hourly) run on a schedule.

![Airflow DAG list](docs/images/airflow_dags.png)

**How the DAGs wake each other**, through Airflow Assets (Airflow's dependency graph): `ingest_raw` publishes the raw assets, `export_bronze` the bronze ones, then `transform_silver`, `simulation`, `transform_gold` and `generate_rounds` follow. `generate_rounds` publishes `raw_game_rounds`, which loops back to `export_bronze`.

![Airflow dependencies, from ingest_raw to generate_rounds](docs/images/airflow_dependencies.png)

**Tasks of one DAG**, `export_bronze`: the bronze tables are created first, then one export task per source.

![Tasks of export_bronze](docs/images/airflow_export_bronze.png)

**dbt lineage graph** (`dbt docs generate`): the bronze and simulation sources (green) feed the silver models, the snapshot `asteroid_versions`, the star schema, the game views and the analytics; the two singular tests on the rounds come last. `stg_round` merges the synthetic rounds (`bronze.game_rounds`) and the rounds played in the game (`bronze.played_rounds`).

![dbt lineage graph](docs/images/dbt_lineage.png)

## Airflow

**`ingest_raw`** runs once a month. It has one task per source, so a source that fails does not stop the others.

| Task | Fetches | Into MongoDB `raw` |
|---|---|---|
| `sentry` | NASA/JPL Sentry: the asteroid list, the removed objects, and the details of each asteroid (details are fetched again only when an asteroid changed) | `sentry_objects`, `sentry_removed`, `sentry_details` |
| `emdat` | the EM-DAT export from `docker/airflow/data/landing/emdat/` | `emdat_events` |
| `geonames` | GeoNames: cities over 15,000 inhabitants, countries, regions | `geonames_cities`, `geonames_countries`, `geonames_admin1` |
| `gem` | GEM Global Exposure Model: building occupants and value per region | `gem_exposure_adm1` |

- Documents are stored as the source gives them, with a `_meta` field (source, month, URL, version, hash).
- `ingest_catalog` records each complete batch. Readers take the latest complete batch of a collection.
- A source that did not change is skipped: same EM-DAT file, same GEM commit, same GeoNames files.

**`transform_silver`** runs each time a bronze table receives a new batch. It runs `dbt build --select silver` (with `--indirect-selection cautious`, so a test spanning two layers, like the gold test on `stg_round`, waits for the gold build): the dbt models of [`dbt/models/silver/`](dbt/models/silver), then their tests. Each model is a SQL `SELECT` over the current batch of its bronze tables, rebuilt as a table in schema `silver`:

| Table | One row per |
|---|---|
| `stg_asteroid` | asteroid of the latest Sentry list that has a size, a mass, an entry speed and an impact date: diameter in m, entry speed, energy, impact probability, most probable impact date |
| `stg_asteroid_removed` | asteroid removed from the Sentry list |
| `stg_disaster` | EM-DAT disaster: start date and its precision, deaths, damage in US$. Missing figures stay empty, never 0 |
| `stg_city` | impact city: the 15 most populous of each continent plus capitals over 1 M inhabitants (dbt variables `cities_per_continent`, `capital_min_population`), with their GEM region values |
| `stg_round` | game round |

- A record missing what a table needs is left out of it (e.g. an asteroid without a mass).
- Quality checks are dbt tests, declared in [`silver.yml`](dbt/models/silver/silver.yml) with the column documentation: unique and not-null keys, accepted values. A failing test fails the task, and the simulation does not run.
- dbt runs in its own virtualenv in the Airflow image (`/home/airflow/dbt-venv`), with the credentials of the Airflow connection `postgres_warehouse` (`dags/dbt_runner.py`). Nothing is hard-coded in [`profiles.yml`](dbt/profiles.yml).
- Databases created before the silver layer still hold the schema `staging` of the former Python staging. Nothing reads it any more once `transform_gold` has run; it can be dropped with `DROP SCHEMA staging CASCADE`.

## Simulation

The `simulation` DAG stores one conditional estimate per asteroid × city in `simulation.event_toll`, and EM-DAT intensity classes in `simulation.historical_intensity`. Results include deaths, direct building replacement damage, magnitude and wind at 1 km. These are educational estimates with explicit assumptions, not NASA city-impact predictions. See [the model, reference cases and limitations](docs/simulation-model.md).

Rebuild the Airflow image after this change (`docker compose up -d --build`). To print the reference cases and time 220,000 synthetic pairs:

```powershell
$env:PYTHONPATH = 'docker/airflow/dags'
.venv/Scripts/python -m simulation.reference --benchmark
```

## Game views

The views the game reads are dbt models ([`dbt/models/game/`](dbt/models/game)) in schema `game`, built by `transform_gold`. The game logs in as the read-only role `game_reader`, which may read these views and nothing else: `transform_gold` creates it before dbt runs, with the password `GAME_READER_PASSWORD` of the root `.env`.

| View | One row per |
|---|---|
| `asteroid_scenario` | asteroid still on the Sentry list × impact city: diameter, entry speed, city, population, coordinates, deaths, damage, intensity classes |
| `historical_disaster` | sudden EM-DAT disaster (earthquake, storm, flood, volcanic activity, mass movement, explosion, industrial accident) with a known death toll: deaths, inflation-adjusted damage when known, intensity classes |

The views read the `silver` and `simulation` tables live. dbt drops and recreates the silver tables, which drops the views with them: `transform_gold` recreates them after the simulation that follows, so the game is unavailable for a few seconds after each silver rebuild.

## Game

The `app` service runs **Impact Duel** (Streamlit, `docker/app/`). It logs in as `game_reader` and reads only the `game` views.

- A game has 10 rounds. Each round puts an asteroid striking a city against a historical disaster. The player picks which caused more deaths and which caused more material damage, then reveals the figures.
- One point per correct answer. When EM-DAT has no damage figure, the round asks only about deaths.
- The draw skips ties and pairs where one side is over 1,000 times worse than the other, and never replays an asteroid or a disaster within a game.
- The asteroid causes more deaths in half the rounds. 94% of Sentry scenarios kill no one, so without this rule "Disaster" would almost always be right. A harmless asteroid still appears in a quarter of the rounds.
- Asteroid figures are rounded to two significant figures: they are estimates, not predictions.
- The player chooses a name and a country. Each round is recorded in MongoDB, collection `raw.played_rounds`: the player, the two events, the answers and whether they were right, and the response time. The same name on another day continues the same player. See [Game rounds](#game-rounds).
- The score of the current game lives in the browser session.

## Game rounds

`fact_round` and `dim_player` hold two kinds of rounds, with the same fields. Filter on `fact_round.is_synthetic` to keep one kind.

- **Rounds played in the game.** The game inserts each round into MongoDB (`raw.played_rounds`), as the user `game_writer`, which may only read and insert in that collection (`transform_gold` creates it, with `GAME_WRITER_PASSWORD` from the root `.env`). Every hour, **`load_played_rounds`** appends the new rounds to `bronze.played_rounds`, then runs `dbt build --select stg_round+`: only the rounds, the players and the analytics on them are rebuilt, not the simulation. With no new round, the run ends as skipped. A player's level is computed by the game, from the rounds they played on earlier days, with the same thresholds as below.
- **A synthetic sample.** The business questions need far more rounds than a class can play, so the pipeline also draws 200,000 rounds played by 2,000 players from May to October 2026.

The three dbt tasks (`transform_silver`, `transform_gold`, `load_played_rounds`) share the Airflow pool `dbt`, with one slot: they never rebuild the same tables at the same time. `airflow-init` creates it.


- **`generate_rounds`** (after each gold refresh, parameter `seed`, default 2026) draws each round like the game: same events (the `game` views), same fairness and balance rules. It writes them into MongoDB, collection `raw.game_rounds`, with the fields the game would write. The same seed always gives the same rounds, and a new run replaces the previous sample. When the events and the seed are those of the current sample, the run ends as skipped: the new rounds refresh the gold layer, which runs `generate_rounds` again. For another sample, trigger it by hand with another `seed`.
- **Players.** Each has a country (one of the cities' countries) and a signup date. A player is a `beginner`, becomes `intermediate` after 30 rounds and `expert` after 120, counted at the start of each day.
- **Answers.** For deaths and for damage separately, the player picks the asteroid with probability `logistic(1.5 · log10((asteroid + 1) / (disaster + 1)) + bias)`. The bias towards the asteroid is 2.0 for a beginner, 1.0 for an intermediate player and 0.3 for an expert: people overestimate rare, spectacular hazards (Lichtenstein et al., 1978; Slovic, 1987), less so with experience. On the real data, deaths accuracy rises from 68% for beginners to 84% for experts, and beginners pick the asteroid in 64% of the rounds where the disaster was worse.
- **Fields.** Each answer is a boolean: `chose_asteroid_deaths` and `correct_deaths` are always set, never null (the deaths question is asked in every round); `chose_asteroid_damage` and `correct_damage` are null when damage was not asked.

## Bronze

The bronze layer is the input of the dbt models: dbt has no MongoDB adapter, so `export_bronze` copies each raw MongoDB batch into PostgreSQL, schema `bronze`.

- One table per MongoDB collection (`bronze.sentry_objects`, `bronze.emdat_events`, `bronze.game_rounds`…), with the columns `load_id`, `batch_id`, `loaded_at` and `doc`, the whole document as JSONB.
- A first task creates every bronze table, even before its first batch: the dbt models read all of them.
- The rounds played in the game have no batches: `load_played_rounds` appends to `bronze.played_rounds` those not there yet, keyed by `round_id`.
- One task per source. It runs after the source's raw asset (`raw_sentry`, `raw_emdat`, `raw_geonames`, `raw_gem`, `raw_game_rounds`), exports the batch the MongoDB catalog marks as current, and publishes `bronze_<source>`.
- A batch is appended once, keyed by its `load_id`: older batches stay as history, and running the export again adds nothing (the task ends as skipped).
- Quality check: the rows exported must match the catalog's document count, or the batch is rolled back and the task fails.
- To read the current batch of a table: `WHERE load_id = (SELECT load_id FROM bronze.<table> ORDER BY loaded_at DESC LIMIT 1)`.

## Star schema

The gold layer is the star schema of the report, built by dbt ([`dbt/models/gold/`](dbt/models/gold)) in schema `gold` by `transform_gold`, which runs `dbt build --select tag:gold` (models, snapshot and tests) after each simulation.

| Table | One row per | History |
|---|---|---|
| `fact_event_toll` | event at one place: an EM-DAT record in its country, or an asteroid version striking a city. Deaths and damage | incremental: the tolls of the current events are upserted, those of older asteroid versions stay; a scenario the simulation dropped is deleted |
| `fact_round` | round played: the player's answers and whether they were right (boolean; `correct_deaths` is never null, `correct_damage` is null when damage was not asked), and `is_synthetic` | rebuilt from the rounds played in the game and the current synthetic sample |
| `dim_event` | historical disaster, or asteroid version | Type 2 on an asteroid's diameter, mass, entry speed and intensity, from the dbt snapshot `asteroid_versions`; a removed asteroid's version is closed. Type 1 on the rest |
| `dim_location` | impact city, or whole country of a historical disaster | Type 1 |
| `dim_date` | date a fact refers to, with `decade` | static |
| `dim_player` | player version: one per level reached, computed from the rounds | Type 2 on level, Type 1 on country and signup date |

- Keys are BIGINT surrogate keys computed from the natural keys (macro `surrogate_key`), so rebuilding a dimension never breaks the facts that point to it.
- Tests and documentation are in [`gold.yml`](dbt/models/gold/gold.yml): unique and not-null keys, facts → dimensions relationships, accepted values. Two checks of the report on the rounds are singular tests in [`dbt/tests/`](dbt/tests), as warnings: every round reaches `fact_round` (referential), and its answers agree with `fact_event_toll` (consistency). They warn when Sentry revises or removes an asteroid after the rounds were generated; generating the rounds again clears them.
- Indexes on the fact keys support the analytical queries.

## Business analytics (revised brief)

The current brief replaces the old risk-ranking questions. Five views in `gold` inherit `tag:gold` and are built by the existing `transform_gold` DAG:

| View | Business question and definition |
|---|---|
| `player_accuracy` | Accuracy on deaths, damage, and all answered questions combined. NULL damage means not asked and is excluded. |
| `damage_estimation_errors` | Wrong damage answers where the absolute difference between the two tolls is **strictly greater** than USD 10,000,000. Divided by the total number of wrong damage answers. |
| `asteroid_overestimation` | Asteroid chosen with an incorrect death answer, divided by all answered death questions. The game excludes ties. |
| `event_consequences` | Average observed/estimated deaths and material damage per current event across available locations; never sum alternative asteroid/city scenarios. |
| `perfect_players` | Accounts with every death answer and every asked damage answer correct, with at least one answer on both topics. All SCD versions of a player are grouped. |

```sql
SELECT * FROM gold.player_accuracy;
SELECT * FROM gold.damage_estimation_errors;
SELECT * FROM gold.asteroid_overestimation;
SELECT * FROM gold.event_consequences ORDER BY event_id;
SELECT count(*) AS perfect_player_count FROM gold.perfect_players;
```

### Results

On the real data, 30 November 2026: EM-DAT export of 23 November 2026, Sentry list of the day, and the 200,000 rounds of the synthetic sample (seed 2026). No round had been played in the game yet.

| Business question (view) | Result |
|---|---|
| Overall player accuracy (`player_accuracy`) | **77.9%** of the 276,739 answers: deaths 76.9% (200,000 answers), damage 80.4% (76,739 answers) |
| Share of wrong damage answers where the two damages differ by more than US$10 million (`damage_estimation_errors`) | **99.5%**: 14,944 of the 15,023 wrong damage answers, none unverifiable |
| Death overestimation rate (`asteroid_overestimation`) | **22.1%**: 44,180 of the 200,000 death answers picked the asteroid when the disaster was deadlier |
| Average consequences per event (`event_consequences`) | one row per current event, 30,306 events; summary below |
| Players always right on deaths and damage (`perfect_players`) | **27** players of 2,000 |

Average consequences per event, summarized by origin (`avg_deaths` and `avg_damage_usd` of each event, then averaged over the events that have a figure):

| Origin | Events | With deaths | Mean deaths per event | With damage | Mean damage per event |
|---|---|---|---|---|---|
| Historical (EM-DAT) | 28,047 | 22,415 | 1,485 | 6,112 | US$1.35 billion |
| Simulated (Sentry asteroid, averaged over its impact cities) | 2,259 | 2,259 | 78,514 | 2,259 | US$7.87 billion |

For example, 101955 Bennu averages 5.3 million deaths and US$519 billion of damage over its 158 impact cities. Most of the gap with history comes from a few large asteroids. The synthetic answers come from a model (see [Game rounds](#game-rounds)): read the player results as a demonstration of the pipeline, not as measured behaviour.

Answer flags follow the boolean contract of `fact_round`: `correct_deaths` is always TRUE or FALSE (never null), while `correct_damage` is null when damage was not asked. Accuracy casts TRUE/FALSE to 1/0 before averaging, error filters use IS FALSE, and perfect accounts use BOOL_AND. NULL damage stays unasked. Deploy with the complete `transform_gold` build so `fact_round` is rebuilt with boolean columns before the analytics views.

Rates are fractions from 0 to 1. An empty denominator returns NULL, not zero. Historical missing damage remains NULL; average consequences ignore missing figures and remain NULL if none is known. The damage-error denominator is all wrong damage answers, as confirmed for the revised brief. `unverifiable_wrong_answers` counts wrong answers with missing toll gaps; the share remains NULL when this count is nonzero, rather than treating unknown gaps as small errors.

Correctness uses the recorded answers as played. Damage-gap analysis joins the round's asteroid version **and city**, and its historical disaster, to warehouse tolls. The schema has no as-played numeric damage snapshot: corrections to source tolls may change the retrospective damage-gap metric. This is separate from the stored correctness flags.

These views analyze all rows in `gold.fact_round`: the rounds played in the game and the synthetic sample described above, which makes most of them. Filter on `fact_round.is_synthetic = false` for the real players only.

### Deploying the replacement

Deploy this branch and trigger `transform_gold`. An idempotent `on-run-end` hook removes only `gold.v_q3_top_asteroids` and `gold.v_q4_top_cities`, after all five replacement models succeed and the selected build has no failures. A partial build does not run this cleanup. It does not use CASCADE; an unexpected dependent object causes an explicit error instead of being deleted. Normal dbt upstream table rebuilds may independently drop dependent views, as before.

This changes views only, not simulation tolls, game logic or raw data. For rollback, revert this change and rebuild Gold to recreate the old models. Issue #13 describes the superseded questions and must not be used as the new analytics specification. The report's older Python/Pandas staging diagram also differs from the repository's current dbt Silver/Gold implementation; this analytics change does not rewrite that working pipeline.

### Testing

Tests exercise actual dbt/PostgreSQL on a disposable database: manual arithmetic, exact USD 10m boundary, NULL answers/tolls, SCD player grouping, empty data, repeat builds and retirement of existing old views.

```powershell
.venv/Scripts/python -m venv .venv/dbt
.venv/dbt/Scripts/pip install dbt-core==1.11.17 dbt-postgres==1.11.0
docker compose -f tests/docker-compose.yml -p ot7-brief-tests up -d --wait
$env:WAREHOUSE_TEST_DSN = 'postgresql://test:test@127.0.0.1:55433/warehouse_test?connect_timeout=5'
$env:DBT_TEST_EXECUTABLE = (Resolve-Path .venv/dbt/Scripts/dbt.exe).Path
.venv/Scripts/python -m pytest tests/test_business_metrics.py
docker compose -f tests/docker-compose.yml -p ot7-brief-tests down
```

On Linux/macOS use `.venv/bin/python` and `.venv/dbt/bin/dbt`. Inside the Airflow image use `/home/airflow/dbt-venv/bin/dbt`. **Never point these tests at the real warehouse:** they replace its `gold` schema.

- The `database` service no longer runs `sql/schema.sql` (the pseudocode of the report) at its first start: dbt creates the star schema. Databases created before hold its empty tables in schema `public`; nothing uses them, and they can be dropped.

## Postgres & mongo

- **MongoDB holds the raw data.** The APIs return documents whose format can change. A schema-less store keeps them exactly as received, so the ingestion stays simple and nothing is lost.
- **PostgreSQL holds the warehouse.** It holds the `bronze` copy of the raw batches, clean typed tables in the `silver` and `simulation` schemas, the `game` views the game reads, and later the star schema the notebooks query.

## Tests

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements-dev.txt   # Linux / macOS: .venv/bin/pip
.venv/Scripts/python -m pytest
```

The tests that write to PostgreSQL run only when `WAREHOUSE_TEST_DSN` points to a database, for example the stack's warehouse: `postgresql://username:password@localhost:5433/warehouse`. `tests/test_dag.py` runs only where Airflow is installed, for example inside the Airflow image.
