"""Rebuild the silver layer with dbt (models and tests) each time the bronze layer receives a new batch.

The simulation then runs on the new silver tables.
"""

from datetime import datetime, timezone

from airflow.sdk import Asset, dag, task

from dbt_runner import DBT_POOL, run_dbt


@dag(
    dag_id="transform_silver",
    schedule=(Asset("bronze_sentry") | Asset("bronze_emdat") | Asset("bronze_geonames") | Asset("bronze_gem")
              | Asset("bronze_game_rounds")),
    start_date=datetime(2026, 11, 1, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    tags=["dbt", "silver"],
    doc_md=__doc__,
)
def transform_silver():
    @task(outlets=[Asset("silver")], pool=DBT_POOL)
    def dbt_build_silver() -> None:
        run_dbt("build", "--select", "silver")

    dbt_build_silver()


transform_silver()
