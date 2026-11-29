"""EM-DAT: the Excel export is downloaded by hand (an account is required) and dropped in a folder."""

import logging
import os
from datetime import datetime
from pathlib import Path

import openpyxl

from docker.airflow.dags.ingestion.utils import clean_record, sha256_hex
from ingestion.store import RawStore

COLLECTION = "emdat_events"
DEFAULT_DIR = "/opt/airflow/data/landing/emdat"
DATA_SHEET = "EM-DAT Data"
INFO_SHEET = "EM-DAT Info"

log = logging.getLogger(__name__)


def emdat_dir() -> Path:
    return Path(os.environ.get("EMDAT_DIR", DEFAULT_DIR))


def find_latest_excel_EMDAT_file(directory: Path) -> Path | None:
    """Newest .xlsx; `~$…` files are Excel lock files left while the export is open."""
    if not directory.is_dir():
        return None
    files = [path for path in directory.glob("*.xlsx") if not path.name.startswith("~$")]
    return max(files, key=lambda path: path.stat().st_mtime, default=None)


def read_EMDAT_excel_workbook(path: Path) -> tuple[list[dict], str]:
    """Read the Excel EM DAT file, extract the data and return it"""
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        if DATA_SHEET not in workbook.sheetnames:
            raise RuntimeError(f"{path.name}: no sheet {DATA_SHEET!r} (sheets: {workbook.sheetnames})")
        sheet = workbook[DATA_SHEET]
        sheet.reset_dimensions()  # the real export declares a 1x1 sheet
        rows = sheet.iter_rows(values_only=True)
        header = next(rows)
        records = [
            clean_record({key: value for key, value in zip(header, row) if key is not None})
            for row in rows
            if any(value not in (None, "") for value in row)
        ]

        version = path.name
        if INFO_SHEET in workbook.sheetnames:
            info = workbook[INFO_SHEET]
            info.reset_dimensions()
            for row in info.iter_rows(values_only=True):
                if len(row) > 1 and isinstance(row[0], str) and row[0].strip() == "Version:" and row[1]:
                    version = str(row[1])
                    break
        return records, version
    finally:
        workbook.close()


def ingest_emdat(store: RawStore, directory: Path, batch_id: str, run_id: str, now: datetime) -> dict | None:
    """Load the EM-DAT export dropped in `directory` into the `emdat_events` collection.

    EM-DAT cannot be downloaded automatically (an account is required), so the Excel export is
    fetched by hand and left in the landing folder. This function:

    - takes the newest `.xlsx` of the folder, ignoring the lock files Excel
    - does nothing when that file is the one already ingested;
    - turns the "EM-DAT Data" sheet into one document per disaster, empty cells becoming null,
      and reads the dataset version from the "EM-DAT Info" sheet (the file name if absent);
    - writes the whole export as one batch.

    Returns the catalog entry of the write, or None when nothing was ingested.
    """
    path = find_latest_excel_EMDAT_file(directory)
    if path is None:
        log.info("No EM-DAT export in %s: download it by hand and drop the .xlsx there", directory)
        return None

    # if the Excel file content is == to the content alredy in the store, then we do nothing
    digest = sha256_hex(path.read_bytes())
    previous = store.latest_complete(COLLECTION)
    if previous and previous["sha256"] == digest:
        log.info("EM-DAT export %s already ingested in batch %s", path.name, previous["batch_id"])
        return None

    # else (Excel file content != to the content already in the store), we update the store
    records, version = read_EMDAT_excel_workbook(path)
    log.info("EM-DAT export %s: version %s, %d rows", path.name, version, len(records))
    meta = {"url": path.resolve().as_uri(), "dataset_version": version, "sha256": digest}
    return store.write_batch(COLLECTION, batch_id, records, meta, run_id, now)
