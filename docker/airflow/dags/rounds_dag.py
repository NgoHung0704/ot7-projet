"""Write the synthetic sample of game rounds into MongoDB (raw.game_rounds), as the game would, until the game
records its own: the report's player questions (Q1, Q2, Q7, Q8) need rounds.

Triggered by hand, after game_views. The same seed always gives the same rounds, and a new run replaces the
previous sample.
"""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from airflow.providers.mongo.hooks.mongo import MongoHook
from airflow.providers.postgres.hooks.postgres import PostgresHook
from airflow.sdk import Asset, Param, dag, get_current_context, task

from game.rounds import generate_rounds, read_candidates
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
    schedule=None,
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
        documents = generate_rounds(candidates, seed, ROUNDS, PLAYERS)
        with raw_store() as store:
            # A fixed batch id: each run replaces the previous sample instead of adding to it.
            store.write_batch(COLLECTION, SYNTHETIC_BATCH, documents, {"dataset_version": f"synthetic, seed {seed}"},
                              context["run_id"], datetime.now(timezone.utc))
        return len(documents)

    generate()


generate_rounds_dag()
