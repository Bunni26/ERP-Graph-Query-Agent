import os
import logging
import time
from typing import Callable, Iterator

import pandas as pd
from neo4j import Session

from app.db.neo4j_client import get_neo4j_client
from app.config import settings

logger = logging.getLogger("data_loader")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%H:%M:%S"
)

DEFAULT_CHUNK_SIZE = 1000
DATA_ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "data")


def find_data_files(folder_name: str, filename_hint: str = None) -> list[str]:
    """
    Find all .jsonl files in the given data folder.
    Falls back to .json files if no .jsonl files found.
    Raises FileNotFoundError if the folder does not exist.
    """
    folder_path = os.path.join(DATA_ROOT, folder_name)

    if not os.path.exists(folder_path):
        raise FileNotFoundError(
            f"Data folder not found: {folder_path}\n"
            f"Expected your data at: backend/data/{folder_name}/"
        )

    # Try .jsonl first, then .json
    files = [
        os.path.join(folder_path, f)
        for f in os.listdir(folder_path)
        if f.endswith(".jsonl")
    ]
    if not files:
        files = [
            os.path.join(folder_path, f)
            for f in os.listdir(folder_path)
            if f.endswith(".json")
        ]

    if not files:
        raise FileNotFoundError(
            f"No .jsonl or .json files found in: {folder_path}\n"
            f"Files present: {os.listdir(folder_path)}"
        )

    if filename_hint:
        hinted = [f for f in files if filename_hint in os.path.basename(f)]
        if hinted:
            return hinted

    logger.debug(f"Found {len(files)} file(s) in '{folder_name}': {[os.path.basename(f) for f in files]}")
    return sorted(files)


def clean_row(row: dict) -> dict:
    """
    Cleans a single row dict:
    - Replaces NaN/None variants with None
    - Converts all values to JSON-safe primitives
    - Converts datetime objects and date objects to ISO strings
    - Flattens any nested dicts that snuck through (e.g. Neo4j DateTime objects)
    """
    import math
    from datetime import datetime, date

    cleaned = {}
    for k, v in row.items():
        # Handle NaN floats
        if isinstance(v, float) and math.isnan(v):
            cleaned[k] = None

        # Handle null-like strings
        elif isinstance(v, str) and v.strip().lower() in ("nan", "none", "null", ""):
            cleaned[k] = None

        # Convert datetime to ISO string
        elif isinstance(v, datetime):
            cleaned[k] = v.isoformat()

        # Convert date to ISO string
        elif isinstance(v, date):
            cleaned[k] = v.isoformat()

        # Flatten nested dicts — these are malformed datetime objects from JSONL
        # e.g. {"_DateTime_date": {...}, "_DateTime_time": {...}}
        elif isinstance(v, dict):
            # Try to detect and extract a date string from known patterns
            if "_DateTime_date" in v or "_Date_ordinal" in v:
                # Extract year/month/day if present
                date_part = v.get("_DateTime_date", v)
                year = date_part.get("_Date_year")
                month = date_part.get("_Date_month")
                day = date_part.get("_Date_day")
                if year and month and day:
                    cleaned[k] = f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
                else:
                    cleaned[k] = None
            else:
                # Any other nested dict — convert to string to avoid Neo4j type errors
                cleaned[k] = str(v)

        # Handle lists — convert to None if empty, string if non-empty
        elif isinstance(v, list):
            cleaned[k] = str(v) if v else None

        # Strip whitespace from strings
        elif isinstance(v, str):
            cleaned[k] = v.strip() or None

        else:
            cleaned[k] = v

    return cleaned


def read_chunks(
    folder_name: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    filename_hint: str = None
) -> Iterator[list[dict]]:
    """
    Read all .jsonl files in a folder and yield them as batches of dicts.
    Combines all files in the folder before chunking.
    Never loads the entire dataset into memory at once.
    """
    files = find_data_files(folder_name, filename_hint)
    logger.info(f"  Found {len(files)} file(s) to read in '{folder_name}'")

    all_frames = []
    total_rows = 0

    for filepath in files:
        filename = os.path.basename(filepath)
        try:
            df = pd.read_json(filepath, lines=True, dtype=str)
            # Normalize: strip whitespace from all column names
            df.columns = [c.strip() for c in df.columns]
            # Replace NaN with None for safe downstream handling
            df = df.where(pd.notna(df), None)
            row_count = len(df)
            total_rows += row_count
            logger.info(f"  Read '{filename}': {row_count} rows, columns: {list(df.columns)}")
            all_frames.append(df)
        except Exception as e:
            logger.error(f"  ERROR reading '{filename}': {e}")
            raise

    if not all_frames:
        logger.warning(f"  No data loaded from folder '{folder_name}'")
        return

    combined = pd.concat(all_frames, ignore_index=True)
    logger.info(f"  Total rows combined from '{folder_name}': {len(combined)}")

    # Yield in chunks to avoid memory overload
    for start in range(0, len(combined), chunk_size):
        chunk_df = combined.iloc[start:start + chunk_size]
        rows = chunk_df.to_dict(orient="records")
        yield [clean_row(r) for r in rows]


def run_batched_merge(
    session: Session,
    rows: list[dict],
    cypher: str,
    param_key: str = "rows"
) -> int:
    try:
        session.run(cypher, {param_key: rows})
        return len(rows)
    except Exception:
        logger.exception("Neo4j batch merge failed for %s rows", len(rows))
        raise


def ingest_file(
    cypher_template: str,
    folder_name: str,
    label: str,
    filename_hint: str = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    transform_fn: Callable[[dict], dict | None] = None
) -> int:
    logger.info(f"Starting ingestion: {label} from folder '{folder_name}'")
    logger.info("Ingestion settings: env=%s chunk_size=%s", settings.environment, chunk_size)

    client = get_neo4j_client()
    total_processed = 0
    start = time.perf_counter()

    with client._driver.session() as session:
        for chunk in read_chunks(folder_name, chunk_size, filename_hint):
            rows = chunk
            if transform_fn is not None:
                rows = [mapped for mapped in (transform_fn(row) for row in rows) if mapped is not None]

            if not rows:
                continue

            processed = run_batched_merge(session=session, rows=rows, cypher=cypher_template)
            total_processed += processed
            logger.info("  %s: %s rows processed...", label, total_processed)

    elapsed = round(time.perf_counter() - start, 2)
    logger.info("Completed %s: %s total rows in %ss.", label, total_processed, elapsed)
    return total_processed
