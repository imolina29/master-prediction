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
