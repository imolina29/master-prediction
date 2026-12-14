"""Move English National League rows stored as EC (Champions League) to EN.

Dry run by default; pass --apply to write. Non-destructive (relabel, no delete)
and safe to rerun: relabelled rows leave EC, so a second run selects nothing.
Needs FOOTBALL_DATA_TOKEN: the Champions League teams come from the fixtures API.

Use the final xgabora file (an older copy misses the 2025/26 National League rows):
    curl -L -o data/Matches_xgabora_final.csv \
      https://raw.githubusercontent.com/xgabora/Club-Football-Match-Data-2000-2025/main/data/Matches.csv
    PYTHONPATH=. python scripts/relabel_national_league.py --csv data/Matches_xgabora_final.csv
    PYTHONPATH=. python scripts/relabel_national_league.py --csv data/Matches_xgabora_final.csv --apply
"""

import argparse
import logging
from collections import Counter
from datetime import date

from backend.db.client import get_supabase
from backend.etl.downloader import seasons_to_fetch
from backend.etl.fixtures import _api_get, _get_token
from backend.etl.national_league import (
    NATIONAL_LEAGUE,
    national_league_keys,
    select_national_league_ids,
)
from backend.services.teams import TeamNormalizer

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)

TABLES = ("matches", "predictions")
KNOWN_CL_CLUBS = (
    "Real Madrid",
    "Bayern Munich",
    "Arsenal",
    "Inter Milan",
    "Liverpool",
    "Paris SG",
    "Barcelona",
    "Manchester City",
)
CHUNK = 200


def _fetch_ec(client, table: str) -> list[dict]:
    rows, offset = [], 0
    while True:
        page = (
            client.table(table)
            .select("id,match_date,home_team,away_team")
            .eq("division", "EC")
            .order("id")
            .range(offset, offset + 999)
            .execute()
        ).data
        rows += page
        if len(page) < 1000:
            return rows
        offset += 1000


def _api_cl_teams(normalize) -> set[str]:
    """CL teams of the current and previous season from the fixtures API (football-data.org).

    Its CL rows exist since 2025/26 only, so these seasons cover every real CL row in EC.
    """
    token = _get_token()  # raises when FOOTBALL_DATA_TOKEN is missing: no guard, no run
    teams = set()
    for season in seasons_to_fetch(date.today()):
        data = _api_get("/competitions/CL/teams", token, {"season": season})
        teams |= {normalize(t["name"]) for t in data.get("teams", [])}
    return teams


def _report(table: str, rows: list[dict], ids: list[int]) -> None:
    selected = set(ids)
    chosen = [r for r in rows if r["id"] in selected]
    per_year = Counter(str(r["match_date"])[:4] for r in chosen)
    teams = {r["home_team"] for r in chosen} | {r["away_team"] for r in chosen}
    logging.info(
        "%s: %d EC rows, %d National League -> EN, %d stay EC",
        table,
        len(rows),
        len(ids),
        len(rows) - len(ids),
    )
    logging.info("%s per year: %s", table, dict(sorted(per_year.items())))
    leaked = sorted(teams & set(KNOWN_CL_CLUBS))
    logging.info("%s known CL clubs in relabel set: %s", table, leaked or "none")


def _apply(client, table: str, ids: list[int]) -> None:
    for i in range(0, len(ids), CHUNK):
        client.table(table).update({"division": NATIONAL_LEAGUE}).in_(
            "id", ids[i : i + CHUNK]
        ).execute()
    logging.info("%s: relabelled %d rows EC -> %s", table, len(ids), NATIONAL_LEAGUE)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--csv", required=True, help="final xgabora Matches.csv (frozen Aug 2026, has every EC row)"
    )
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)

    normalize = TeamNormalizer().normalize
    with open(args.csv, newline="", encoding="utf-8") as f:
        keys = national_league_keys(f, normalize)
    logging.info("%d EC (National League) keys in %s", len(keys), args.csv)

    cl_teams = _api_cl_teams(normalize)
    logging.info("%d Champions League teams protected", len(cl_teams))

    client = get_supabase()
    plans = {}
    for table in TABLES:
        rows = _fetch_ec(client, table)
        plans[table] = select_national_league_ids(rows, keys, cl_teams)
        _report(table, rows, plans[table])

    if not args.apply:
        logging.info("Dry run: nothing written. Pass --apply to relabel.")
        return
    # matches.division references competitions(code): EN must exist first.
    client.table("competitions").upsert(
        {"code": NATIONAL_LEAGUE, "name": "National League", "country": "England"}
    ).execute()
    for table in TABLES:
        _apply(client, table, plans[table])


if __name__ == "__main__":
    main()
