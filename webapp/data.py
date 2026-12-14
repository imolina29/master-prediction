"""Data access layer — no Streamlit dependency."""

import os
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from functools import lru_cache, wraps
from pathlib import Path

import duckdb
import pandas as pd
from dotenv import load_dotenv

from backend.ml.config import TRACKED_DIVISIONS
from backend.seasons import SEASON_START_MONTH, season_start_year
from supabase import Client, create_client

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_PROJECT_ROOT / ".env")

FEATURES_PATH = _PROJECT_ROOT / "data" / "features" / "team_features.parquet"

DIVISION_NAMES = {
    "E0": "Premier League",
    "SP1": "La Liga",
    "I1": "Serie A",
    "D1": "Bundesliga",
    "F1": "Ligue 1",
    "EC": "Champions League",
    "WC": "FIFA World Cup",
}

DIVISION_FLAGS = {
    "E0": "🏴󠁧󠁢󠁥󠁮󠁧󠁿",
    "SP1": "🇪🇸",
    "I1": "🇮🇹",
    "D1": "🇩🇪",
    "F1": "🇫🇷",
    "EC": "🏆",
    "WC": "🌍",
}

_supabase: Client | None = None


def get_supabase_client() -> Client:
    global _supabase
    if _supabase is None:
        url = os.environ.get("SUPABASE_URL", "")
        key = os.environ.get("SUPABASE_SERVICE_KEY") or os.environ.get("SUPABASE_KEY", "")
        _supabase = create_client(url, key)
    return _supabase


@lru_cache(maxsize=1)
def load_features() -> pd.DataFrame:
    if not FEATURES_PATH.exists():
        return pd.DataFrame()
    return duckdb.sql(f"SELECT * FROM '{FEATURES_PATH}'").df()


MATCH_COLUMNS = [
    "division",
    "match_date",
    "home_team",
    "away_team",
    "ft_home_goals",
    "ft_away_goals",
    "ft_result",
]
CACHE_TTL_SECONDS = 600
PAGE_SIZE = 1000  # PostgREST caps each response at 1000 rows


def ttl_cache(seconds: float, clock: Callable[[], float] = time.monotonic):
    """Memoize by call args for `seconds`; expired entries are refetched on next call."""

    def decorator(fn):
        entries: dict = {}

        @wraps(fn)
        def wrapper(*args, **kwargs):
            key = (args, tuple(sorted(kwargs.items())))
            hit = entries.get(key)
            now = clock()
            if hit and now - hit[0] < seconds:
                return hit[1]
            value = fn(*args, **kwargs)
            entries[key] = (now, value)
            return value

        wrapper.cache_clear = entries.clear
        return wrapper

    return decorator


def matches_frame(rows: list[dict]) -> pd.DataFrame:
    """Supabase `matches` rows -> played-matches frame the dashboard pages expect."""
    df = pd.DataFrame(rows, columns=MATCH_COLUMNS)
    df = df[df["ft_result"].notna()]
    return pd.DataFrame(
        {
            "division": df["division"],
            "match_date": pd.to_datetime(df["match_date"]),
            "home_team": df["home_team"],
            "away_team": df["away_team"],
            "ft_home_goals": df["ft_home_goals"].astype("int64"),
            "ft_away_goals": df["ft_away_goals"].astype("int64"),
            "ft_result": df["ft_result"],
        }
    ).reset_index(drop=True)


def _fetch_all(build_query: Callable, page_size: int) -> list[dict]:
    rows: list[dict] = []
    offset = 0
    while True:
        page = build_query().range(offset, offset + page_size - 1).execute().data or []
        rows.extend(page)
        if len(page) < page_size:
            return rows
        offset += page_size


def _played_matches_query(client: Client, columns: str, division: str | None):
    query = client.table("matches").select(columns).not_.is_("ft_result", "null")
    if division:
        query = query.eq("division", division)
    return query


def fetch_matches(
    client: Client,
    division: str | None = None,
    season: str | None = None,
    page_size: int = PAGE_SIZE,
) -> pd.DataFrame:
    def build():
        query = _played_matches_query(client, ",".join(MATCH_COLUMNS), division)
        if season:
            start_year = int(season[:4])
            month = f"{SEASON_START_MONTH:02d}-01"
            query = query.gte("match_date", f"{start_year}-{month}").lt(
                "match_date", f"{start_year + 1}-{month}"
            )
        # Stable order (the upsert key) so pages never overlap or skip rows.
        return query.order("match_date").order("home_team")

    return matches_frame(_fetch_all(build, page_size))


def fetch_seasons(client: Client, division: str, page_size: int = PAGE_SIZE) -> list[str]:
    def build():
        query = _played_matches_query(client, "match_date", division)
        return query.order("match_date").order("home_team")

    dates = pd.to_datetime([r["match_date"] for r in _fetch_all(build, page_size)])
    starts = sorted({season_start_year(d) for d in dates}, reverse=True)
    return [f"{y}/{y + 1}" for y in starts]


@ttl_cache(seconds=CACHE_TTL_SECONDS)
def load_matches(division: str | None = None, season: str | None = None) -> pd.DataFrame:
    return fetch_matches(get_supabase_client(), division, season)


@ttl_cache(seconds=CACHE_TTL_SECONDS)
def get_seasons(division: str) -> list[str]:
    return fetch_seasons(get_supabase_client(), division)


def get_teams(division: str, season: str | None = None) -> list[str]:
    df = load_matches(division, season=season)
    if df.empty:
        return []
    return sorted(set(df["home_team"].unique()) | set(df["away_team"].unique()))


def get_filtered_predictions(
    division: str | None = None,
    confidence: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> pd.DataFrame:
    client = get_supabase_client()
    query = client.table("predictions").select("*").order("match_date")
    if division:
        query = query.eq("division", division)
    if confidence:
        query = query.eq("confidence", confidence)
    if date_from:
        query = query.gte("match_date", date_from)
    if date_to:
        query = query.lte("match_date", date_to)
    resp = query.limit(200).execute()
    return pd.DataFrame(resp.data) if resp.data else pd.DataFrame()


def load_wc_matches() -> list[dict]:
    client = get_supabase_client()
    resp = (
        client.table("matches")
        .select("home_team,away_team,match_date,ft_result,ft_home_goals,ft_away_goals")
        .eq("division", "WC")
        .order("match_date")
        .execute()
    )
    return resp.data or []


def get_upcoming_predictions() -> pd.DataFrame:
    client = get_supabase_client()
    col_tz = timezone(timedelta(hours=-5))
    now_col = datetime.now(col_tz)
    today = now_col.strftime("%Y-%m-%d")
    end = (now_col + timedelta(days=21)).strftime("%Y-%m-%d")
    resp = (
        client.table("predictions")
        .select("*")
        .gte("match_date", today)
        .lte("match_date", end)
        .order("match_date")
        .limit(50)
        .execute()
    )
    return pd.DataFrame(resp.data) if resp.data else pd.DataFrame()


def get_track_record(limit: int = 100) -> pd.DataFrame:
    client = get_supabase_client()
    db_limit = max(limit, 500)
    preds_resp = (
        client.table("predictions")
        .select("*")
        .order("match_date", desc=True)
        .limit(db_limit)
        .execute()
    )
    if not preds_resp.data:
        return pd.DataFrame()

    pred_dates = sorted({p["match_date"] for p in preds_resp.data})

    matches_resp = (
        client.table("matches")
        .select("match_date,home_team,away_team,division,ft_result,ft_home_goals,ft_away_goals")
        .not_.is_("ft_result", "null")
        .gte("match_date", pred_dates[0])
        .order("match_date", desc=True)
        .execute()
    )
    if not matches_resp.data:
        return pd.DataFrame()

    match_map = {}
    for m in matches_resp.data:
        key = (m["match_date"], m["home_team"], m["away_team"])
        match_map[key] = m

    rows = []
    for p in preds_resp.data:
        if p["division"] not in TRACKED_DIVISIONS:
            continue
        key = (p["match_date"], p["home_team"], p["away_team"])
        m = match_map.get(key)
        if not m:
            continue
        rows.append(
            {
                **p,
                "ft_result": m["ft_result"],
                "ft_home_goals": m["ft_home_goals"],
                "ft_away_goals": m["ft_away_goals"],
            }
        )

    return pd.DataFrame(rows).head(limit) if rows else pd.DataFrame()
