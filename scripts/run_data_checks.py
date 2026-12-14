"""Fail loudly when team names split a club into two (see backend.etl.quality)."""

import logging
import sys
from datetime import date

import pandas as pd

from backend.db.client import get_supabase
from backend.db.helpers import fetch_all
from backend.ml.config import PREMIUM_LEAGUES
from backend.seasons import season_start_year

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


def main() -> None:
    from backend.etl.quality import same_day_duplicates, unseen_teams

    matches = pd.DataFrame(fetch_all(get_supabase(), "matches"))
    matches = matches[matches["division"].isin(PREMIUM_LEAGUES)]
    season_start = f"{season_start_year(date.today())}-07-01"
    current = matches[matches["match_date"] >= season_start]
    history = matches[matches["match_date"] < season_start]

    duplicates = same_day_duplicates(current)
    for dup in duplicates:
        logging.error("Same club under two names: %s", dup)
    for name in unseen_teams(current, history):
        logging.warning("No history for %r: new club or missing alias in team_mappings.json", name)

    if duplicates:
        sys.exit(1)


if __name__ == "__main__":
    main()
