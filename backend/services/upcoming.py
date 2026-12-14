from datetime import datetime, timedelta

WINDOW_DAYS = 21
_KEY = ("match_date", "home_team", "away_team")


def _key(row: dict) -> tuple:
    return tuple(str(row[k]) for k in _KEY)


def drop_played(predictions: list[dict], played: list[dict]) -> list[dict]:
    """Predictions whose match has no result yet."""
    finished = {_key(m) for m in played}
    return [p for p in predictions if _key(p) not in finished]


def fetch_upcoming_predictions(client, now: datetime, limit: int = 100) -> list[dict]:
    """Predictions from today (local `now`) to WINDOW_DAYS ahead, minus finished matches."""
    start = now.strftime("%Y-%m-%d")
    end = (now + timedelta(days=WINDOW_DAYS)).strftime("%Y-%m-%d")
    predictions = (
        client.table("predictions")
        .select("*")
        .gte("match_date", start)
        .lte("match_date", end)
        .order("match_date")
        .execute()
        .data
        or []
    )
    played = (
        client.table("matches")
        .select(",".join(_KEY))
        .gte("match_date", start)
        .lte("match_date", end)
        .not_.is_("ft_result", "null")
        .execute()
        .data
        or []
    )
    return drop_played(predictions, played)[:limit]
