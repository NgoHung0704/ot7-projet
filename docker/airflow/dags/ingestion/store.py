"""The raw MongoDB database, as used by the ingestion tasks and by staging.

A source's data is written as a batch (one month, `batch_id`), and the `ingest_catalog`
collection records which batch is the current one for each collection. Ingestion writes batches
and reads the catalog to skip a source that did not change; staging reads the batch the catalog
points to.
"""

import logging
from datetime import UTC, datetime

from pymongo.database import Database

from docker.airflow.dags.ingestion.utils import new_load_id

CATALOG = "ingest_catalog"

log = logging.getLogger(__name__)


class RawStore:
    """The raw mongoDB database wrapper: one collection per source, plus `ingest_catalog`"""

    def __init__(self, db: Database):
        self.db = db

    def latest_complete(self, collection: str) -> dict | None:
        """Find the latest collection that was successfullly downloaded.

        Returns: the catalog entry of that batch (`batch_id`, `load_id`, `n_docs`,
        `dataset_version`, `sha256`, `run_id`, `started_at`, `finished_at`), or None if the
        collection was never ingested.
        """
        return self.db[CATALOG].find_one(
            {"collection": collection, "status": "complete"}, sort=[("batch_id", -1)]
        )

    def read_latest(self, collection: str) -> list[dict]:
        """The documents of the batch currently in use: what staging reads."""
        entry = self.latest_complete(collection)
        if entry is None:
            return []
        return list(self.db[collection].find({"_meta.load_id": entry["load_id"]}))

    def write_batch(
        self, collection: str, batch_id: str, docs: list[dict], meta: dict, run_id: str, now: datetime
    ) -> dict:
        """Store `docs` as the new current batch of `collection` for the month `batch_id`.

        The batch becomes visible only once fully written, so a failed run leaves the previous one
        in place. Re-running a month replaces its documents; other months are kept. Each document
        records where it came from in `_meta`. Returns the catalog entry of the write.
        """
        load_id = new_load_id(collection, batch_id, now)
        defaults = {key: meta.get(key) for key in ("url", "dataset_version", "sha256")}
        defaults["retrieved_at"] = now
        fixed = {"source": collection, "batch_id": batch_id, "run_id": run_id, "load_id": load_id}
        stored = [{**doc, "_meta": {**defaults, **doc.get("_meta", {}), **fixed}} for doc in docs]

        target = self.db[collection]
        target.create_index("_meta.load_id")
        if stored:
            target.insert_many(stored)

        entry = {
            "_id": f"{collection}/{batch_id}",
            "collection": collection,
            "batch_id": batch_id,
            "status": "complete",
            "load_id": load_id,
            "n_docs": len(stored),
            "dataset_version": defaults["dataset_version"],
            "sha256": defaults["sha256"],
            "run_id": run_id,
            "started_at": now,
            "finished_at": datetime.now(UTC),
        }
        self.db[CATALOG].replace_one({"_id": entry["_id"]}, entry, upsert=True)
        removed = target.delete_many({"_meta.batch_id": batch_id, "_meta.load_id": {"$ne": load_id}}).deleted_count
        log.info("%s %s: wrote %d docs, removed %d superseded (load %s)",
                 collection, batch_id, len(stored), removed, load_id)
        return entry
