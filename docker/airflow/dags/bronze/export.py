"""Copy the raw MongoDB batches into the PostgreSQL schema `bronze`, where dbt reads them: dbt has no MongoDB
adapter, and the silver and gold layers are dbt models.

One table per collection, holding each document as JSONB. A batch is appended once, keyed by its load_id, so
older batches stay as history and exporting the same batch again adds nothing.

The rounds played in the game (collection played_rounds) have no batches: the game inserts them one by one, and
each export appends those not in bronze yet.
"""

import json
import logging
from datetime import date, datetime

from ingestion.store import RawStore
from ingestion.utils import new_load_id

PLAYED_ROUNDS = "played_rounds"

log = logging.getLogger(__name__)


class BronzeCountError(RuntimeError):
    pass


def _to_json(value):
    """MongoDB values that JSON does not know: dates become ISO strings, ObjectId and others text."""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value)


def create_tables(conn, collections: list[str]) -> None:
    """Every bronze table, even before its first batch: the dbt models read all of them."""
    with conn.cursor() as cur:
        cur.execute("CREATE SCHEMA IF NOT EXISTS bronze")
        for collection in collections:
            cur.execute(f"""CREATE TABLE IF NOT EXISTS bronze.{collection} (
                                load_id   TEXT NOT NULL,
                                batch_id  TEXT NOT NULL,
                                loaded_at TIMESTAMPTZ NOT NULL,
                                doc       JSONB NOT NULL)""")
            cur.execute(f"CREATE INDEX IF NOT EXISTS {collection}_load_id ON bronze.{collection} (load_id)")
    conn.commit()


def _count(cur, collection: str, load_id: str) -> int:
    cur.execute(f"SELECT count(*) FROM bronze.{collection} WHERE load_id = %s", (load_id,))
    return cur.fetchone()[0]


def export_collection(store: RawStore, conn, collection: str) -> int:
    """Rows added to bronze.<collection>: the current batch, or 0 if it is already there or missing."""
    entry = store.latest_complete(collection)
    if entry is None:
        log.info("%s: never ingested, nothing to export", collection)
        return 0
    with conn.cursor() as cur:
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


def export_played_rounds(store: RawStore, conn, now: datetime) -> int:
    """Rows added to bronze.played_rounds: the rounds played since the previous export, as one new load."""
    with conn.cursor() as cur:
        cur.execute(f"SELECT doc ->> 'round_id' FROM bronze.{PLAYED_ROUNDS}")
        exported = {row[0] for row in cur.fetchall()}
        new = [doc for doc in store.db[PLAYED_ROUNDS].find({}, {"_id": 0}) if doc["round_id"] not in exported]
        if not new:
            conn.commit()
            log.info("%s: no new round", PLAYED_ROUNDS)
            return 0
        batch_id = f"{now:%Y-%m}"
        load_id = new_load_id(PLAYED_ROUNDS, batch_id, now)
        with cur.copy(f"COPY bronze.{PLAYED_ROUNDS} (load_id, batch_id, loaded_at, doc) FROM STDIN") as copy:
            for doc in new:
                copy.write_row((load_id, batch_id, now, json.dumps(doc, default=_to_json)))
    conn.commit()
    log.info("%s: exported %d new rounds (load %s)", PLAYED_ROUNDS, len(new), load_id)
    return len(new)
