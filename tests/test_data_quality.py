import pandas as pd

from backend.etl.quality import same_day_duplicates, unseen_teams


def _matches(rows):
    return pd.DataFrame(rows, columns=["division", "match_date", "home_team", "away_team"])


def test_same_day_duplicates_finds_team_listed_twice_against_same_opponent():
    df = _matches(
        [
            ("SP1", "2026-08-17", "Deportivo La Coruna", "Sevilla"),
            ("SP1", "2026-08-17", "RC Deportivo La Coruña", "Sevilla"),
            ("SP1", "2026-08-17", "Barcelona", "Getafe"),
        ]
    )
    assert same_day_duplicates(df) == [
        ("SP1", "2026-08-17", "Sevilla", ("Deportivo La Coruna", "RC Deportivo La Coruña"))
    ]


def test_same_day_duplicates_ignores_same_team_in_other_division_or_day():
    df = _matches(
        [
            ("SP1", "2026-08-17", "Barcelona", "Sevilla"),
            ("EC", "2026-08-17", "Barcelona", "Sevilla"),
            ("SP1", "2026-08-24", "Barcelona", "Sevilla"),
        ]
    )
    assert same_day_duplicates(df) == []


def test_unseen_teams_lists_current_names_absent_from_history():
    history = _matches([("SP1", "2025-03-01", "Malaga CF", "Sevilla")])
    current = _matches(
        [
            ("SP1", "2026-09-01", "Málaga CF", "Sevilla"),
            ("SP1", "2026-09-08", "Sevilla", "Malaga CF"),
        ]
    )
    assert unseen_teams(current, history) == ["Málaga CF"]
