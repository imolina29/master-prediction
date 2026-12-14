import logging
from collections import defaultdict
from typing import Callable

from backend.db.client import get_supabase

logger = logging.getLogger(__name__)

ON_CONFLICT = "division,match_date,home_team,away_team"


def upsert_record(row: dict, normalize: Callable[[str], str]) -> dict:
    """Canonical team names; empty fields left out so the upsert keeps stored values."""
    record = {field: value for field, value in row.items() if value is not None}
    record["home_team"] = normalize(row["home_team"])
    record["away_team"] = normalize(row["away_team"])
    return record


def _group_by_columns(records: list[dict]) -> list[list[dict]]:
    # PostgREST upserts the union of the batch's keys and sets a missing one to
    # NULL, so every upsert call must send rows with the same columns.
    groups: dict[frozenset, list[dict]] = defaultdict(list)
    for record in records:
        groups[frozenset(record)].append(record)
    return list(groups.values())


def load_matches(
    rows: list[dict],
    normalize: Callable[[str], str],
    batch_size: int = 500,
) -> int:
    client = get_supabase()
    records = [upsert_record(row, normalize) for row in rows]
    total = 0

    for group in _group_by_columns(records):
        for i in range(0, len(group), batch_size):
            batch = group[i : i + batch_size]
            client.table("matches").upsert(batch, on_conflict=ON_CONFLICT).execute()
            total += len(batch)
            logger.info("Loaded %d rows (%d total)", len(batch), total)

    return total
