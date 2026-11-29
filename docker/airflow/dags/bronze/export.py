"""Copy the raw MongoDB batches into the PostgreSQL schema `bronze`, where dbt reads them: dbt has no MongoDB
adapter, and the silver and gold layers are dbt models.

One table per collection, holding each document as JSONB. A batch is appended once, keyed by its load_id, so
older batches stay as history and exporting the same batch again adds nothing.
"""

import json
import logging
from datetime import date, datetime

from ingestion.store import RawStore

BRONZE_LOCK = 41573  # parallel export tasks would otherwise race on CREATE SCHEMA

log = logging.getLogger(__name__)


class BronzeCountError(RuntimeError):
    pass


def _to_json(value):
    """MongoDB values that JSON does not know: dates become ISO strings, ObjectId and others text."""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def _create_table(cur, collection: str) -> None:
    cur.execute("SELECT pg_advisory_xact_lock(%s)", (BRONZE_LOCK,))
    cur.execute("CREATE SCHEMA IF NOT EXISTS bronze")
    cur.execute(f"""CREATE TABLE IF NOT EXISTS bronze.{collection} (
                        load_id   TEXT NOT NULL,
                        batch_id  TEXT NOT NULL,
                        loaded_at TIMESTAMPTZ NOT NULL,
                        doc       JSONB NOT NULL)""")
    cur.execute(f"CREATE INDEX IF NOT EXISTS {collection}_load_id ON bronze.{collection} (load_id)")


def _count(cur, collection: str, load_id: str) -> int:
    cur.execute(f"SELECT count(*) FROM bronze.{collection} WHERE load_id = %s", (load_id,))
    return cur.fetchone()[0]


def export_collection(store: RawStore, conn, collection: str) -> int:
    """Rows added to bronze.<collection>: the current batch, or 0 if it is already there or missing."""
    entry = store.latest_complete(collection)
    with conn.cursor() as cur:
        # Created even empty: the dbt models read every bronze table, including those not ingested yet.
        _create_table(cur, collection)
        if entry is None:
            conn.commit()
            log.info("%s: never ingested, nothing to export", collection)
            return 0
        if _count(cur, collection, entry["load_id"]):
            conn.commit()
            log.info("%s: batch %s already in bronze", collection, entry["load_id"])
            return 0
        with cur.copy(f"COPY bronze.{collection} (load_id, batch_id, loaded_at, doc) FROM STDIN") as copy:
            for doc in store.db[collection].find({"_meta.load_id": entry["load_id"]}, {"_id": 0}):
                copy.write_row((entry["load_id"], entry["batch_id"], entry["finished_at"],
                                json.dumps(doc, default=_to_json)))
        # Quality check: the batch arrives whole, or not at all.
        exported = _count(cur, collection, entry["load_id"])
        if exported != entry["n_docs"]:
            conn.rollback()
            raise BronzeCountError(f"{collection}: {exported} rows exported, the catalog says {entry['n_docs']}")
    conn.commit()
    log.info("%s: exported batch %s, %d rows", collection, entry["load_id"], exported)
    return exported
