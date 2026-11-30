"""Bring the rounds played in the game into the star schema, every hour.

The game inserts each round into MongoDB (raw.played_rounds). This DAG appends the new ones to bronze, then
rebuilds with dbt only what depends on the rounds: stg_round, dim_player, fact_round and the analytics on them.
The events did not change, so the simulation does not run again. With no new round, the run ends as skipped.
Trigger it by hand to see a game just played in fact_round.
"""

from contextlib import contextmanager
from datetime import datetime, timezone

from airflow.providers.mongo.hooks.mongo import MongoHook
from airflow.providers.postgres.hooks.postgres import PostgresHook
from airflow.sdk import dag, task
from airflow.sdk.exceptions import AirflowSkipException

from bronze.export import PLAYED_ROUNDS, create_tables, export_played_rounds
from dbt_runner import DBT_POOL, run_dbt
from ingestion.store import RawStore


@contextmanager
def raw_store():
    client = MongoHook(mongo_conn_id="mongo_raw").get_conn()
    try:
        yield RawStore(client["raw"])
    finally:
        client.close()


@dag(
    dag_id="load_played_rounds",
    schedule="@hourly",
    start_date=datetime(2026, 11, 1, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    tags=["game", "bronze", "dbt"],
    doc_md=__doc__,
)
def load_played_rounds():
    @task
    def export() -> int:
        conn = PostgresHook(postgres_conn_id="postgres_warehouse").get_conn()
        try:
            create_tables(conn, [PLAYED_ROUNDS])
            with raw_store() as store:
                exported = export_played_rounds(store, conn, datetime.now(timezone.utc))
        finally:
            conn.close()
        if not exported:
            raise AirflowSkipException("No round played since the previous export")
        return exported

    @task(pool=DBT_POOL)
    def dbt_build_rounds() -> None:
        run_dbt("build", "--select", "stg_round+")

    export() >> dbt_build_rounds()


load_played_rounds()
