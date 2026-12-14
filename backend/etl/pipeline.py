import logging
from datetime import date

import httpx

from backend.etl.downloader import download_season_csv, seasons_to_fetch
from backend.etl.loader import load_matches
from backend.etl.parser import CSV_DIVISIONS, parse_football_data_csv
from backend.services.teams import TeamNormalizer

logger = logging.getLogger(__name__)


def run_pipeline(today: date | None = None) -> dict:
    """Load the previous and current football-data.co.uk season of each tracked league."""
    rows: list[dict] = []
    failed: list[str] = []
    for division in CSV_DIVISIONS:
        for season in seasons_to_fetch(today or date.today()):
            try:
                rows += parse_football_data_csv(download_season_csv(division, season))
            except (httpx.HTTPError, ValueError) as exc:
                logger.error("%s %d failed: %s", division, season, exc)
                failed.append(f"{division} {season}")

    loaded = load_matches(rows, normalize=TeamNormalizer().normalize) if rows else 0
    logger.info("Parsed %d matches, loaded %d, failed %s", len(rows), loaded, failed)
    return {"parsed": len(rows), "loaded": loaded, "failed": failed}
