"""NASA/JPL Sentry API: asteroid list (mode S), removed objects (mode R) and one detail call per asteroid (mode O)."""

import json
import logging
import time
from datetime import datetime

import requests

from docker.airflow.dags.ingestion.utils import sha256_hex
from ingestion.store import RawStore

SENTRY_URL = "https://ssd-api.jpl.nasa.gov/sentry.api"
EXPECTED_MAJOR = "2"
REUSED_META = ("url", "sha256", "retrieved_at", "listing_sha256")
# JPL's firewall answers 403 after ~180 calls at ~4 calls/s: stay around 2 calls/s, and when
# blocked anyway, wait for the block to lift instead of failing and starting over.
MIN_INTERVAL_S = 0.5
BLOCKED_STATUSES = (403, 429)
BLOCKED_WAITS_S = (60, 120, 300, 600)
PROGRESS_EVERY = 100  # a first run makes ~2,200 detail calls: show where it stands

log = logging.getLogger(__name__)


class SentryFormatError(RuntimeError):
    pass


def check_version_or_throw(payload: dict) -> str:
    """The API says its format can change at any time: stop on a new major version."""
    version = str(payload.get("signature", {}).get("version", ""))
    if version.split(".")[0] != EXPECTED_MAJOR:
        raise SentryFormatError(
            f"Sentry API version {version!r}, expected {EXPECTED_MAJOR}.x: check the format before ingesting"
        )
    return version


def listing_fingerprint(record: dict) -> str:
    """Hash of an asteroid's list record: its details are fetched again only when this changes."""
    return sha256_hex(json.dumps(record, sort_keys=True).encode())


def _get(session: requests.Session, params: dict) -> tuple[dict, str, str]:
    for wait_s in (*BLOCKED_WAITS_S, None):
        response = session.get(SENTRY_URL, params=params, timeout=60)
        if response.status_code not in BLOCKED_STATUSES or wait_s is None:
            break
        log.warning("Sentry API answered %s (rate limit): waiting %d s", response.status_code, wait_s)
        time.sleep(wait_s)
    response.raise_for_status()
    return response.json(), response.url, sha256_hex(response.content)


def _reuse(doc: dict) -> dict:
    """A detail document from the previous batch, keeping where and when it was fetched."""
    body = {key: value for key, value in doc.items() if key not in ("_id", "_meta")}
    return {**body, "_meta": {key: doc["_meta"][key] for key in REUSED_META}}


def ingest_sentry(
    store: RawStore,
    session: requests.Session,
    batch_id: str,
    run_id: str,
    now: datetime,
    min_interval_s: float = MIN_INTERVAL_S,
) -> dict[str, int]:
    """Fetch the Sentry asteroid data into three raw collections.

    See https://ssd-api.jpl.nasa.gov/doc/sentry.html for API description

    - `sentry_objects`: every asteroid currently on the risk list.
    - `sentry_removed`: the asteroids removed from the list since the last publication.
    - `sentry_details`: the full detail of each asteroid (impact dates, energy, mass...).

    The detail of an asteroid is downloaded again only when its entry in the list changed;
    otherwise the previous detail is kept, so a monthly run only fetches the asteroids data that changed.

    The API is called slowly because JPL blocks fast clients, and a blocked call waits before
    retrying. An asteroid removed while the run is in progress is skipped. Nothing is written
    until every call succeeded: a failed run leaves the previous batch in place, so staging never
    mixes a new list with old details.

    Returns the number of documents written per collection, plus how many details were downloaded,
    re-used, and skipped because the object was removed during the run.
    """
    # Mode S: the full asteroid list (no parameter).
    asteroid_listing, asteroid_listing_url, asteroid_listing_sha256 = _get(session, {})
    api_version = check_version_or_throw(asteroid_listing)
    # Mode R: objects removed from the list since the last publication.
    removed_objects_listing, removed_objects_listing_url, removed_objects_listing_sha256 = _get(
        session, {"removed": "1"}
    )
    check_version_or_throw(removed_objects_listing)
    total_asteroids = len(asteroid_listing["data"])
    log.info("Sentry list: %d asteroids, %d removed objects", total_asteroids, len(removed_objects_listing["data"]))

    # Previous detail documents, indexed by the hash of the list record they were fetched for.
    previous_details_by_listing_sha256 = {
        doc["_meta"].get("listing_sha256"): doc for doc in store.read_latest("sentry_details")
    }
    asteroid_detail_documents = []
    details_fetched_count, details_reused_count, objects_removed_during_run_count, detail_calls_count = 0, 0, 0, 0
    last_detail_call_monotonic = None

    # Mode O: one detail call per asteroid, only for the asteroids whose list record changed
    for asteroids_processed_count, asteroid_list_record in enumerate(asteroid_listing["data"], start=1):
        listing_record_sha256 = listing_fingerprint(asteroid_list_record)
        if listing_record_sha256 in previous_details_by_listing_sha256:
            asteroid_detail_documents.append(_reuse(previous_details_by_listing_sha256[listing_record_sha256]))
            details_reused_count += 1
        else:
            detail_calls_count += 1
            # JPL asks clients not to send parallel requests: space the detail calls out.
            if last_detail_call_monotonic is not None:
                remaining_wait_s = min_interval_s - (time.monotonic() - last_detail_call_monotonic)
                if remaining_wait_s > 0:
                    time.sleep(remaining_wait_s)
            last_detail_call_monotonic = time.monotonic()
            asteroid_detail_payload, detail_url, detail_sha256 = _get(
                session, {"des": asteroid_list_record["des"]}
            )
            if "error" in asteroid_detail_payload:
                # The object was removed between the list call and this one: skip it.
                log.warning(
                    "Sentry object %s skipped: %s", asteroid_list_record["des"], asteroid_detail_payload["error"]
                )
                objects_removed_during_run_count += 1
            else:
                asteroid_detail_documents.append({
                    **asteroid_detail_payload,
                    "_meta": {"url": detail_url, "sha256": detail_sha256, "listing_sha256": listing_record_sha256},
                })
                details_fetched_count += 1
        # After every PROGRESS_EVERY detail calls, and once at the end
        detail_was_fetched = listing_record_sha256 not in previous_details_by_listing_sha256
        progress_due = detail_was_fetched and detail_calls_count % PROGRESS_EVERY == 0
        if progress_due or asteroids_processed_count == total_asteroids:
            log.info(
                "Sentry details %d/%d: %d fetched, %d re-used",
                asteroids_processed_count, total_asteroids, details_fetched_count, details_reused_count,
            )

    # Written together once everything is fetched: staging never sees this month's list
    # next to last month's details.
    store.write_batch(
        "sentry_objects", batch_id, asteroid_listing["data"],
        {"url": asteroid_listing_url, "dataset_version": api_version, "sha256": asteroid_listing_sha256}, run_id, now,
    )
    store.write_batch(
        "sentry_removed", batch_id, removed_objects_listing["data"],
        {
            "url": removed_objects_listing_url,
            "dataset_version": api_version,
            "sha256": removed_objects_listing_sha256,
        },
        run_id, now,
    )
    store.write_batch(
        "sentry_details", batch_id, asteroid_detail_documents, {"dataset_version": api_version}, run_id, now
    )

    return {
        "sentry_objects": len(asteroid_listing["data"]),
        "sentry_removed": len(removed_objects_listing["data"]),
        "sentry_details": len(asteroid_detail_documents),
        "details_fetched": details_fetched_count,
        "details_reused": details_reused_count,
        "removed_during_run": objects_removed_during_run_count,
    }
