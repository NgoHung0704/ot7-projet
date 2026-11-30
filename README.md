# Asteroid impacts vs. historical disasters

OT7 Data Engineering, INSA Lyon

A web game where the player guesses which is deadlier: a real historical disaster (EM-DAT) or the simulated impact of an asteroid from NASA's Sentry risk list on a major city. The rounds played feed a star schema in PostgreSQL.

# How to run

Everything runs locally with Docker Compose, from the repository root.

### 1. Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/), or Docker Engine with Compose 2.20 or later.
- About 8 GB of free disk space and an internet connection: the pipeline downloads its data.

### 2. Configuration (first time only)

```bash
cp .env.example .env
cp docker/airflow/.env.example docker/airflow/.env
cp docker/mongo/.env.example docker/mongo/.env
cp docker/postgres/.env.example docker/postgres/.env
cp docker/app/.env.example docker/app/.env
```

The example values work as they are. On Linux, set `AIRFLOW_UID` in `docker/airflow/.env` to the output of `id -u`. If you change the warehouse credentials in `docker/postgres/.env`, change `AIRFLOW_CONN_POSTGRES_WAREHOUSE` in `docker/airflow/.env` and `GAME_DB_NAME` in `docker/app/.env` too. Never commit the `.env` files.

### 3. EM-DAT export (manual)

EM-DAT requires a free account. Log in on [public.emdat.be](https://public.emdat.be), download the public table as Excel **with the events before 2000 included**, and put the `.xlsx` in `docker/airflow/data/landing/emdat/`. Never commit it: its licence forbids redistribution. Without it, the pipeline skips EM-DAT.

### 4. Start

```bash
docker compose up -d --build
```

The pipeline then runs by itself. Open Airflow on [localhost:8080](http://localhost:8080) (login `_AIRFLOW_WWW_USER_USERNAME` / `_AIRFLOW_WWW_USER_PASSWORD` in `docker/airflow/.env`). Each DAG wakes the next:

1. `ingest_raw` (monthly) downloads the sources into MongoDB. The first run takes about 30 minutes.
2. `export_bronze` copies each new batch into PostgreSQL `bronze`, then `transform_silver` builds `silver` with dbt.
3. `simulation` computes the deaths and damage of each asteroid × city.
4. `transform_gold` builds and tests the star schema and the game views with dbt.
5. `generate_rounds` writes a synthetic sample of rounds, which goes through bronze, silver and gold again.
6. `load_played_rounds` (hourly) brings the rounds played in the game into the star schema. Trigger it by hand to see a game you just played.

### 5. Play and explore

| What | Where | Login |
|---|---|---|
| The game | [localhost:8501](http://localhost:8501), once `transform_gold` has run | none: choose a player name and a country |
| Raw data (MongoDB `raw`) | mongo-express, [localhost:8081](http://localhost:8081) | `MONGO_EXPRESS_USERNAME` / `MONGO_EXPRESS_PASSWORD` in `docker/mongo/.env` |
| Warehouse (PostgreSQL) | pgAdmin, [localhost:5050](http://localhost:5050) | `PGADMIN_DEFAULT_EMAIL` / `PGADMIN_DEFAULT_PASSWORD` in `docker/airflow/.env` |

In pgAdmin, add a server with host `database`, port `5432`, and the database, user and password of `docker/postgres/.env`.

### 6. Run the business queries

Setup the virtual env:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Then you can run the queries in the `business_questions.ipynb` notebook. 

### 7. Stop

`docker compose down` keeps the data; `docker compose down -v` deletes it all.

# Pipeline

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

- **Raw (MongoDB).** `ingest_raw` has one task per source (Sentry, EM-DAT, GeoNames, GEM). Documents are stored as received, with a `_meta` field; a source that did not change is skipped.
- **Bronze (PostgreSQL, Python).** One table per MongoDB collection, the document as JSONB. A batch is appended once, keyed by `load_id`, so a re-run adds nothing. Quality check: the rows exported must match the MongoDB count, or the batch is rolled back.
- **Silver (dbt).** Typed, cleaned tables over the current batch: `stg_asteroid`, `stg_asteroid_removed`, `stg_disaster`, `stg_city`, `stg_round`. Records missing a needed field (e.g. an asteroid without mass) are left out. Tests in [`silver.yml`](dbt/models/silver/silver.yml).
- **Simulation (Python).** Deaths and damage of each asteroid striking each city, as educational orders of magnitude, not predictions. See [the model](docs/simulation-model.md).
- **Gold (dbt).** The star schema below, plus the five analytics views and the `game` views the game reads (as the read-only role `game_reader`).
- **Played rounds.** The game inserts each round into MongoDB `raw.played_rounds`, as `game_writer`, which may only insert there. `load_played_rounds` appends the new ones to bronze and rebuilds what depends on them.
- **Synthetic sample.** The business questions need more rounds than a class can play, so `generate_rounds` also draws 200,000 rounds by 2,000 simulated players (seed 2026). Players overestimate the asteroid, less so as they gain experience. Filter on `fact_round.is_synthetic` to separate them.

The dbt tasks share an Airflow pool with one slot, so two builds never run at the same time.

## Star schema

Built by dbt in schema `gold` ([`dbt/models/gold/`](dbt/models/gold), tests and documentation in [`gold.yml`](dbt/models/gold/gold.yml)).

| Table | One row per | History |
|---|---|---|
| `fact_event_toll` | event at one place (EM-DAT record in its country, or asteroid version striking a city): deaths and damage | incremental |
| `fact_round` | round played: the answers, whether they were right, `is_synthetic` | rebuilt |
| `dim_event` | historical disaster, or asteroid version | Type 2 on the asteroid's physical parameters (dbt snapshot) |
| `dim_location` | impact city, or country of a historical disaster | Type 1 |
| `dim_date` | date, with `decade` | static |
| `dim_player` | player version, one per level reached | Type 2 on level |

Keys are surrogate keys computed from the natural keys, so rebuilding a dimension never breaks the facts.

## Screenshots

**Airflow DAGs**, all active, last run successful.

![Airflow DAG list](docs/images/airflow_dags.png)

**How the DAGs trigger each other**, through Airflow Assets.

![Airflow dependencies, from ingest_raw to generate_rounds](docs/images/airflow_dependencies.png)

**Tasks of `export_bronze`**: the tables are created, then one export per source.

![Tasks of export_bronze](docs/images/airflow_export_bronze.png)

**dbt lineage**: bronze and simulation sources, silver, the snapshot, the star schema, the game and analytics views.

![dbt lineage graph](docs/images/dbt_lineage.png)

# Business questions

```sql
SELECT * FROM gold.player_accuracy;
SELECT * FROM gold.damage_estimation_errors;
SELECT * FROM gold.asteroid_overestimation;
SELECT * FROM gold.event_consequences ORDER BY event_id;
SELECT count(*) AS perfect_player_count FROM gold.perfect_players;
```

## Results

On 30 November 2026: EM-DAT export of 23 November 2026, Sentry list of the day, and the 200,000 rounds of the synthetic sample. No round had been played in the game yet, so the player results demonstrate the pipeline rather than measure real behaviour.

| Question | Result |
|---|---|
| Overall player accuracy | **77.9%** of 276,739 answers (deaths 76.9%, damage 80.4%) |
| Wrong damage answers where the two damages differ by more than US$10 million | **99.5%** (14,944 of 15,023) |
| Death overestimation rate (asteroid picked, disaster deadlier) | **22.1%** of the 200,000 death answers |
| Players always right on deaths and damage | **27** of 2,000 |

Average consequences per event (`event_consequences`, 30,306 events):

| Origin | Events | Mean deaths | Mean damage |
|---|---|---|---|
| Historical (EM-DAT) | 28,047 | 1,485 | US$1.35 billion |
| Simulated asteroid, averaged over its impact cities | 2,259 | 78,514 | US$7.87 billion |

A few large asteroids make most of the gap: 101955 Bennu averages 5.3 million deaths and US$519 billion over its 158 impact cities.

Rates are fractions from 0 to 1. A damage question not asked is null and left out of the rates.

# Tests

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt   # Linux / macOS: .venv/bin/pip
.venv/Scripts/python -m pytest                  # Linux / macOS: .venv/bin/python -m pytest
```

The same environment includes the Jupyter kernel and libraries used by `business_questions.ipynb`. Select `.venv` as the notebook's Python kernel in VS Code. The tests that write to PostgreSQL run only when `WAREHOUSE_TEST_DSN` points to a database, for example the stack's warehouse: `postgresql://username:password@localhost:5433/warehouse`. `tests/test_dag.py` runs only where Airflow is installed, for example inside the Airflow image.
