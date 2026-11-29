"""Refresh the gold layer after each simulation rebuild: the star schema and the game views, built and tested
by dbt. This is the last step of the pipeline.
"""

import os
from datetime import datetime, timezone

from airflow.providers.postgres.hooks.postgres import PostgresHook
from airflow.sdk import Asset, dag, task

from dbt_runner import run_dbt
from game.reader import ensure_reader_role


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

    @task(outlets=[Asset("gold")])
    def dbt_build_gold() -> None:
        run_dbt("build", "--select", "tag:gold")

    game_reader_role() >> dbt_build_gold()


transform_gold()
