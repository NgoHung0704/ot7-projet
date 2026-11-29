"""GEM Global Exposure Model: building occupants and replacement cost per admin-1 region, one CSV per country."""

import csv
import io
import logging
from datetime import datetime

import requests

from docker.airflow.dags.ingestion.utils import clean_record, sha256_hex
from ingestion.store import RawStore

API_URL = "https://api.github.com/repos/gem/global_exposure_model"
RAW_URL = "https://raw.githubusercontent.com/gem/global_exposure_model"
COLLECTION = "gem_exposure_adm1"
ADM1_SUFFIX = "summaries/Exposure_Summary_Adm1.csv"
WORLD_PREFIX = "World/"  # aggregate of every country: its regions are already in the country files

log = logging.getLogger(__name__)


def latest_commit(session: requests.Session) -> str:
    response = session.get(f"{API_URL}/commits/main", timeout=60)
    response.raise_for_status()
    return response.json()["sha"]


def adm1_paths(session: requests.Session, sha: str) -> list[str]:
    response = session.get(f"{API_URL}/git/trees/{sha}", params={"recursive": "1"}, timeout=60)
    response.raise_for_status()
    tree = response.json()
    if tree.get("truncated"):
        raise RuntimeError(f"gem/global_exposure_model@{sha}: file tree truncated by GitHub")
    paths = sorted(
        entry["path"] for entry in tree["tree"]
        if entry["type"] == "blob" and entry["path"].endswith(ADM1_SUFFIX) and not entry["path"].startswith(WORLD_PREFIX)
    )
    if not paths:
        raise RuntimeError(f"no {ADM1_SUFFIX} in gem/global_exposure_model@{sha}: repository layout changed?")
    return paths


def parse_csv(text: str) -> list[dict]:
    return [clean_record(row) for row in csv.DictReader(io.StringIO(text))]


def ingest_gem(store: RawStore, session: requests.Session, batch_id: str, run_id: str, now: datetime) -> int | None:
    """Load the GEM Global Exposure Model into the `gem_exposure_adm1` collection.

    GEM publishes one CSV per country, giving the buildings, occupants and replacement cost of
    each admin-1 region, split by occupancy type (residential, commercial...). This function:

    - reads the latest commit of the GEM GitHub repository and does nothing when it is the one
      already ingested;
    - lists the admin-1 summary files of that commit, leaving out the "World" file, which repeats
      the regions already present in the country files;
    - downloads each file and stores one document per row (a region and an occupancy type), each
      keeping the URL and hash of the file it came from;
    - writes everything as one batch.

    Returns the number of documents written, or None when nothing was ingested.
    """
    sha = latest_commit(session)
    previous = store.latest_complete(COLLECTION)
    if previous and previous["dataset_version"] == sha:
        log.info("GEM unchanged since batch %s (commit %s)", previous["batch_id"], sha[:10])
        return None

    paths = adm1_paths(session, sha)
    log.info("GEM commit %s: downloading %d admin-1 files", sha[:10], len(paths))
    docs = []
    for path in paths:
        response = session.get(f"{RAW_URL}/{sha}/{path}", timeout=60)
        response.raise_for_status()
        meta = {"url": response.url, "sha256": sha256_hex(response.content)}
        docs.extend({**row, "_meta": meta} for row in parse_csv(response.content.decode("utf-8-sig")))
    store.write_batch(COLLECTION, batch_id, docs, {"dataset_version": sha}, run_id, now)
    return len(docs)
