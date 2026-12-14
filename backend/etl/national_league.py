"""Tell English National League rows apart from Champions League rows in division EC.

The retired xgabora CSV used football-data.co.uk codes, where EC is the English
National League (5th tier); in this project EC is the Champions League. The daily
ETL wrote those National League games as EC. They move to EN, untracked.
"""

import csv
from collections.abc import Callable, Iterable
from typing import TextIO

NATIONAL_LEAGUE = "EN"

Key = tuple[str, str, str]  # (match_date YYYY-MM-DD, home_team, away_team)


def national_league_keys(xgabora_csv: TextIO, normalize: Callable[[str], str]) -> set[Key]:
    """Keys of every EC row of the old CSV, team names normalized as the loader did."""
    return {
        (row["MatchDate"], normalize(row["HomeTeam"]), normalize(row["AwayTeam"]))
        for row in csv.DictReader(xgabora_csv)
        if row["Division"] == "EC"
    }


def _key(row: dict) -> Key:
    return (str(row["match_date"]), row["home_team"], row["away_team"])


def champions_league_teams(ec_rows: Iterable[dict], keys: set[Key]) -> set[str]:
    """Teams of EC rows the old CSV did not write: those came from the CL fixtures API."""
    return {
        team
        for row in ec_rows
        if _key(row) not in keys
        for team in (row["home_team"], row["away_team"])
    }


def select_national_league_ids(
    ec_rows: Iterable[dict], keys: set[Key], cl_teams: set[str]
) -> list[int]:
    """Ids of EC rows the old CSV wrote, unless either team plays in the Champions League."""
    return [
        row["id"]
        for row in ec_rows
        if _key(row) in keys
        and row["home_team"] not in cl_teams
        and row["away_team"] not in cl_teams
    ]
