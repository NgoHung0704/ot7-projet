"""Export each new raw MongoDB batch into the PostgreSQL bronze layer, the input of the dbt models.

Runs after ingest_raw or generate_rounds publishes data. A source whose batches are all in bronze already ends
as skipped. The rounds played in the game are exported by load_played_rounds instead.
"""

from contextlib import contextmanager
from datetime import datetime, timezone

from airflow.providers.mongo.hooks.mongo import MongoHook
from airflow.providers.postgres.hooks.postgres import PostgresHook
from airflow.sdk import Asset, dag, task
from airflow.sdk.exceptions import AirflowSkipException

from bronze.export import PLAYED_ROUNDS, create_tables, export_collection
from ingestion.store import RawStore

# Raw asset published by ingestion -> the MongoDB collections it writes.
SOURCES = {
    "sentry": ["sentry_objects", "sentry_details", "sentry_removed"],
    "emdat": ["emdat_events"],
    "geonames": ["geonames_cities", "geonames_countries", "geonames_admin1"],
    "gem": ["gem_exposure_adm1"],
    "game_rounds": ["game_rounds"],
}


@contextmanager
def raw_store():
    client = MongoHook(mongo_conn_id="mongo_raw").get_conn()
    try:
        yield RawStore(client["raw"])
    finally:
        client.close()


@dag(
    dag_id="export_bronze",
    schedule=(Asset("raw_sentry") | Asset("raw_emdat") | Asset("raw_geonames") | Asset("raw_gem")
              | Asset("raw_game_rounds")),
    start_date=datetime(2026, 11, 1, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    tags=["bronze"],
    doc_md=__doc__,
)
def export_bronze():
    @task
    def create_bronze_tables() -> None:
        """Before any export: a bronze asset must never wake dbt while another table is still missing."""
        conn = PostgresHook(postgres_conn_id="postgres_warehouse").get_conn()
        try:
            create_tables(conn, [*(collection for collections in SOURCES.values() for collection in collections),
                                 PLAYED_ROUNDS])
        finally:
            conn.close()

    tables = create_bronze_tables()
    for source, collections in SOURCES.items():

        @task(task_id=source, outlets=[Asset(f"bronze_{source}")])
        def export(collections: list[str] = collections) -> dict[str, int]:
            conn = PostgresHook(postgres_conn_id="postgres_warehouse").get_conn()
            try:
                with raw_store() as store:
                    exported = {collection: export_collection(store, conn, collection) for collection in collections}
            finally:
                conn.close()
            if not any(exported.values()):
                raise AirflowSkipException(f"No new batch for {', '.join(collections)}")
            return exported

        tables >> export()


export_bronze()
