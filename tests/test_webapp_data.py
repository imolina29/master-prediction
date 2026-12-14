from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

from webapp.data import fetch_matches, fetch_seasons, get_track_record, matches_frame, ttl_cache


def _row(date, home="A", away="B", hg=1, ag=0, result="H", division="SP1"):
    return {
        "division": division,
        "match_date": date,
        "home_team": home,
        "away_team": away,
        "ft_home_goals": hg,
        "ft_away_goals": ag,
        "ft_result": result,
    }


class FakeQuery:
    """Minimal stand-in for the supabase-py query builder: records filters, serves pages."""

    def __init__(self, rows, log):
        self._rows = rows
        self.log = log
        self.not_ = self

    def select(self, cols):
        self.log.append(("select", cols))
        return self

    def eq(self, col, val):
        self.log.append(("eq", col, val))
        return self

    def is_(self, col, val):
        self.log.append(("not_is", col, val))
        return self

    def gte(self, col, val):
        self.log.append(("gte", col, val))
        return self

    def lt(self, col, val):
        self.log.append(("lt", col, val))
        return self

    def order(self, col, **kwargs):
        return self

    def range(self, start, end):
        self.log.append(("range", start, end))
        self._page = self._rows[start : end + 1]
        return self

    def execute(self):
        return SimpleNamespace(data=self._page)


class FakeClient:
    def __init__(self, rows):
        self.rows = rows
        self.log = []

    def table(self, name):
        self.log.append(("table", name))
        return FakeQuery(self.rows, self.log)


# --- parsing ---------------------------------------------------------------


def test_matches_frame_keeps_dashboard_shape_and_dtypes():
    df = matches_frame([_row("2026-08-15", hg=2, ag=1)])

    assert list(df.columns) == [
        "division",
        "match_date",
        "home_team",
        "away_team",
        "ft_home_goals",
        "ft_away_goals",
        "ft_result",
    ]
    assert pd.api.types.is_datetime64_any_dtype(df["match_date"])
    assert df["ft_home_goals"].dtype == "int64"
    assert df["ft_away_goals"].dtype == "int64"
    assert df.loc[0, "match_date"] == pd.Timestamp("2026-08-15")


def test_matches_frame_drops_unplayed_matches():
    rows = [
        _row("2026-08-15"),
        _row("2026-12-20", hg=None, ag=None, result=None),
    ]
    df = matches_frame(rows)
    assert len(df) == 1
    assert df.loc[0, "match_date"] == pd.Timestamp("2026-08-15")


def test_matches_frame_empty_rows_is_empty():
    assert matches_frame([]).empty


# --- ttl cache -------------------------------------------------------------


def test_ttl_cache_hits_within_ttl_and_refetches_after_expiry():
    now = [0.0]
    calls = []

    @ttl_cache(seconds=600, clock=lambda: now[0])
    def fetch(division, season=None):
        calls.append((division, season))
        return len(calls)

    assert fetch("SP1", "2026/2027") == 1
    now[0] = 599
    assert fetch("SP1", "2026/2027") == 1  # cached
    assert fetch("E0", "2026/2027") == 2  # different key
    now[0] = 601
    assert fetch("SP1", "2026/2027") == 3  # expired -> refetch
    assert calls == [("SP1", "2026/2027"), ("E0", "2026/2027"), ("SP1", "2026/2027")]


# --- query building --------------------------------------------------------


def test_fetch_matches_filters_division_season_and_played_server_side():
    client = FakeClient([_row("2026-08-15")])

    df = fetch_matches(client, "SP1", "2026/2027")

    assert len(df) == 1
    assert ("table", "matches") in client.log
    assert ("eq", "division", "SP1") in client.log
    assert ("not_is", "ft_result", "null") in client.log
    assert ("gte", "match_date", "2026-07-01") in client.log
    assert ("lt", "match_date", "2027-07-01") in client.log


def test_fetch_matches_without_season_has_no_date_filter():
    client = FakeClient([_row("2020-08-15")])
    fetch_matches(client, "SP1")
    assert not [op for op in client.log if op[0] in ("gte", "lt")]


def test_fetch_matches_paginates_past_postgrest_row_cap():
    rows = [_row(f"2026-08-{(i % 28) + 1:02d}") for i in range(2500)]
    client = FakeClient(rows)

    df = fetch_matches(client, "SP1", page_size=1000)

    assert len(df) == 2500
    ranges = [op for op in client.log if op[0] == "range"]
    assert ranges == [("range", 0, 999), ("range", 1000, 1999), ("range", 2000, 2999)]


# --- seasons ---------------------------------------------------------------


def test_fetch_seasons_selects_only_dates_and_includes_current_season():
    client = FakeClient(
        [
            {"match_date": "2025-05-10"},
            {"match_date": "2025-09-01"},
            {"match_date": "2026-08-20"},  # current season, a single match
        ]
    )

    seasons = fetch_seasons(client, "SP1")

    assert seasons == ["2026/2027", "2025/2026", "2024/2025"]
    assert ("select", "match_date") in client.log
    assert ("eq", "division", "SP1") in client.log


# --- track record ------------------------------------------------------------


class TableQuery:
    """Serves fixed rows whatever the filters: get_track_record joins them itself."""

    def __init__(self, rows):
        self._rows = rows
        self.not_ = self

    def __getattr__(self, name):
        return lambda *args, **kwargs: self

    def execute(self):
        return SimpleNamespace(data=self._rows)


def _prediction(division, home):
    return {
        "match_date": "2026-11-01",
        "home_team": home,
        "away_team": "X",
        "division": division,
        "predicted_result": "H",
        "confidence": "alta",
    }


def test_track_record_leaves_out_untracked_divisions():
    """EN (National League, relabelled from EC) must not count in the track record."""
    tables = {
        "predictions": [_prediction("EC", "Arsenal"), _prediction("EN", "Boston Utd")],
        "matches": [
            _row("2026-11-01", home="Arsenal", away="X", division="EC"),
            _row("2026-11-01", home="Boston Utd", away="X", division="EN"),
        ],
    }
    client = SimpleNamespace(table=lambda name: TableQuery(tables[name]))

    with patch("webapp.data.get_supabase_client", return_value=client):
        record = get_track_record()

    assert list(record["home_team"]) == ["Arsenal"]
