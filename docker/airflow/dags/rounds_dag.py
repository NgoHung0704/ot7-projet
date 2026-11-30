"""Write the synthetic sample of game rounds into MongoDB (raw.game_rounds), with the fields of the rounds the
game records (raw.played_rounds): the report's player questions need far more rounds than a class can play.

Runs after each gold refresh, since it draws from the game views. The same seed always gives the same rounds, and
a new run replaces the previous sample. When the events and the seed are those of the current sample, the run ends
as skipped: otherwise the new rounds would refresh the gold layer, which would run this DAG again, endlessly.
Trigger it by hand with another `seed` for another sample.
"""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from airflow.providers.mongo.hooks.mongo import MongoHook
from airflow.providers.postgres.hooks.postgres import PostgresHook
from airflow.sdk import Asset, Param, dag, get_current_context, task
from airflow.sdk.exceptions import AirflowSkipException

from game.rounds import generate_rounds, read_candidates, sample_fingerprint
from ingestion.store import RawStore

COLLECTION = "game_rounds"
SYNTHETIC_BATCH = "synthetic"
ROUNDS = 200_000
PLAYERS = 2_000


@contextmanager
def raw_store():
    client = MongoHook(mongo_conn_id="mongo_raw").get_conn()
    try:
        yield RawStore(client["raw"])
    finally:
        client.close()


@dag(
    dag_id="generate_rounds",
    schedule=Asset("gold"),
    start_date=datetime(2026, 11, 1, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    # Typed, so that a seed typed in the trigger form gives the same rounds as the same number in code.
    params={"seed": Param(2026, type="integer")},
    tags=["game"],
    doc_md=__doc__,
)
def generate_rounds_dag():
    @task(outlets=[Asset("raw_game_rounds")], execution_timeout=timedelta(minutes=30))
    def generate() -> int:
        context = get_current_context()
        seed = context["params"]["seed"]
        conn = PostgresHook(postgres_conn_id="postgres_warehouse").get_conn()
        try:
            candidates = read_candidates(conn)
        finally:
            conn.close()
        fingerprint = sample_fingerprint(candidates, seed)
        with raw_store() as store:
            current = store.latest_complete(COLLECTION)
            if current and current.get("sha256") == fingerprint:
                raise AirflowSkipException(f"Rounds already generated from these events with seed {seed}")
            documents = generate_rounds(candidates, seed, ROUNDS, PLAYERS)
            # A fixed batch id: each run replaces the previous sample instead of adding to it.
            store.write_batch(COLLECTION, SYNTHETIC_BATCH, documents,
                              {"dataset_version": f"synthetic, seed {seed}", "sha256": fingerprint},
                              context["run_id"], datetime.now(timezone.utc))
        return len(documents)

    generate()


generate_rounds_dag()
