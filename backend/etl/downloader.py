import asyncio
import logging
from datetime import date
from pathlib import Path

import httpx

from backend.etl.http import get_with_retry
from backend.seasons import season_start_year

FOOTBALL_DATA_URL = "https://www.football-data.co.uk/mmz4281"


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
    response = get_with_retry(url, timeout=60.0)
    return response.content.decode("utf-8-sig")


MATCHES_URL = (
    "https://raw.githubusercontent.com/xgabora/"
    "Club-Football-Match-Data-2000-2025/main/data/Matches.csv"
)

logger = logging.getLogger(__name__)

MAX_RETRIES = 3
BACKOFF = 5.0
RETRYABLE = (httpx.ReadTimeout, httpx.ConnectTimeout, httpx.ConnectError)


async def download_matches_csv(dest_dir: Path) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    output_path = dest_dir / "Matches.csv"

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                logger.info("Downloading matches CSV from %s", MATCHES_URL)
                response = await client.get(MATCHES_URL)
                response.raise_for_status()
            break
        except RETRYABLE as exc:
            if attempt == MAX_RETRIES:
                raise
            wait = BACKOFF * attempt
            logger.warning(
                "Download failed (attempt %d/%d): %s. Retrying in %.0fs",
                attempt,
                MAX_RETRIES,
                exc,
                wait,
            )
            await asyncio.sleep(wait)

    output_path.write_bytes(response.content)
    size_mb = len(response.content) / (1024 * 1024)
    logger.info("Downloaded %.1f MB to %s", size_mb, output_path)
    return output_path
