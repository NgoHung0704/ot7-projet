"""Refresh the gold layer after each simulation rebuild: the star schema and the game views, built and tested
by dbt. This is the last step of the pipeline. It also sets up the two accounts of the game app.
"""

import os
from datetime import datetime, timezone

from airflow.providers.mongo.hooks.mongo import MongoHook
from airflow.providers.postgres.hooks.postgres import PostgresHook
from airflow.sdk import Asset, dag, task

from dbt_runner import DBT_POOL, run_dbt
from game.reader import ensure_reader_role
from game.writer import ensure_writer_user


@dag(
    dag_id="transform_gold",
    schedule=Asset("simulation_results"),
    start_date=datetime(2026, 11, 1, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    tags=["dbt", "gold"],
    doc_md=__doc__,
)
def transform_gold():
    @task
    def game_reader_role() -> None:
        """dbt grants the game views to this role, so it must exist first."""
        conn = PostgresHook(postgres_conn_id="postgres_warehouse").get_conn()
        try:
            ensure_reader_role(conn, os.environ.get("GAME_READER_PASSWORD", ""))
        finally:
            conn.close()

    @task
    def game_writer_user() -> None:
        """The game app records the rounds played with this MongoDB user."""
        client = MongoHook(mongo_conn_id="mongo_raw").get_conn()
        try:
            ensure_writer_user(client["raw"], os.environ.get("GAME_WRITER_PASSWORD", ""))
        finally:
            client.close()

    @task(outlets=[Asset("gold")], pool=DBT_POOL)
    def dbt_build_gold() -> None:
        run_dbt("build", "--select", "tag:gold")

    game_reader_role() >> dbt_build_gold()
    game_writer_user()


transform_gold()
