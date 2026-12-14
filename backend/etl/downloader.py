import logging
from datetime import date

from backend.etl.http import get_with_retry
from backend.seasons import season_start_year

logger = logging.getLogger(__name__)

FOOTBALL_DATA_URL = "https://football-data.co.uk/mmz4281"


def season_csv_url(division: str, start_year: int) -> str:
    """football-data.co.uk names a season by two-digit years: 2026/27 -> 2627."""
    code = f"{start_year % 100:02d}{(start_year + 1) % 100:02d}"
    return f"{FOOTBALL_DATA_URL}/{code}/{division}.csv"


def seasons_to_fetch(today: date) -> tuple[int, int]:
    """Previous and current season: covers late results across the summer changeover."""
    current = season_start_year(today)
    return current - 1, current


def download_season_csv(division: str, start_year: int) -> str:
    """Download one division-season file. Raises on any HTTP failure."""
    url = season_csv_url(division, start_year)
    logger.info("Downloading %s", url)
    response = get_with_retry(url, timeout=60.0, follow_redirects=True)
    return response.content.decode("utf-8-sig")
