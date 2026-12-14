from datetime import date

import pandas as pd
import pytest

from backend.seasons import season_start_year


@pytest.mark.parametrize(
    "day, expected",
    [
        (date(2026, 12, 10), 2026),
        (date(2026, 6, 30), 2025),
        (date(2026, 7, 1), 2026),
        (pd.Timestamp("2020-06-30 23:00"), 2019),
        (pd.Timestamp("2020-07-01"), 2020),
    ],
)
def test_season_is_named_by_the_year_it_starts_on_july_first(day, expected):
    assert season_start_year(day) == expected


@pytest.mark.parametrize(
    "competition, today, expected",
    [
        ("PL", date(2026, 6, 30), 2025),
        ("PL", date(2026, 7, 1), 2026),
        ("", date(2026, 12, 10), 2026),
        ("WC", date(2026, 6, 30), 2026),
        ("EC", date(2024, 3, 1), 2024),
    ],
)
def test_fixtures_season_uses_league_rule_but_calendar_year_for_tournaments(
    competition, today, expected
):
    from backend.etl.fixtures import _current_season_year

    assert _current_season_year(competition, today) == expected


def _league_rows(second_date: str) -> pd.DataFrame:
    """A beats B, then the two meet again on second_date."""
    rows = []
    for day, a_wins in (("2020-05-01", True), (second_date, False)):
        for team, win in (("A", a_wins), ("B", not a_wins)):
            rows.append(
                {"division": "E0", "team": team, "match_date": day, "win": win, "draw": False}
            )
    return pd.DataFrame(rows)


def test_league_position_resets_on_july_first():
    from backend.services.features import _compute_league_position

    same_season = _compute_league_position(_league_rows("2020-06-30"))
    new_season = _compute_league_position(_league_rows("2020-07-01"))
    assert list(same_season.iloc[2:]) == [0.0, 1.0]
    assert list(new_season.iloc[2:]) == [0.0, 0.0]
