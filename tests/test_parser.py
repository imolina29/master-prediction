from pathlib import Path

import pytest

from backend.etl.parser import CSV_DIVISIONS, parse_football_data_csv

# Recorded from https://www.football-data.co.uk/mmz4281/2627/SP1.csv (header + 3 rows).
FIXTURE = Path(__file__).parent / "fixtures" / "football_data_sp1_2627.csv"


def _fixture_text() -> str:
    return FIXTURE.read_bytes().decode("utf-8-sig")


def test_parses_a_recorded_football_data_file_into_db_columns():
    rows = parse_football_data_csv(_fixture_text())

    assert len(rows) == 3
    assert rows[0] == {
        "division": "SP1",
        "match_date": "2026-08-15",
        "match_time": "18:30:00",
        "home_team": "Alaves",
        "away_team": "Getafe",
        "ft_home_goals": 3,
        "ft_away_goals": 0,
        "ft_result": "H",
        "ht_home_goals": 0,
        "ht_away_goals": 0,
        "ht_result": "D",
        "home_shots": 18,
        "away_shots": 6,
        "home_shots_target": 8,
        "away_shots_target": 2,
        "home_fouls": 16,
        "away_fouls": 13,
        "home_corners": 5,
        "away_corners": 3,
        "home_yellow": 4,
        "away_yellow": 3,
        "home_red": 0,
        "away_red": 1,
        "odd_home": pytest.approx(2.33),
        "odd_draw": pytest.approx(2.82),
        "odd_away": pytest.approx(3.62),
        "odd_max_home": pytest.approx(2.4),
        "odd_max_draw": pytest.approx(2.9),
        "odd_max_away": pytest.approx(3.8),
        "odd_over25": pytest.approx(3.08),
        "odd_under25": pytest.approx(1.35),
        "odd_max_over25": pytest.approx(3.2),
        "odd_max_under25": pytest.approx(1.4),
        "odd_handi_size": pytest.approx(-0.25),
        "odd_handi_home": pytest.approx(1.98),
        "odd_handi_away": pytest.approx(1.88),
    }
    assert rows[2]["match_date"] == "2026-12-07"
    assert rows[2]["away_team"] == "Malaga"


def test_empty_cells_become_none():
    text = (
        "Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,FTR,HS,AvgH\nSP1,20/12/2026,,Betis,Elche,,,,,\n"
    )

    [row] = parse_football_data_csv(text)

    assert row["match_time"] is None
    assert row["ft_home_goals"] is None
    assert row["home_shots"] is None
    assert row["odd_home"] is None


def test_columns_missing_from_the_file_become_none():
    text = "Div,Date,HomeTeam,AwayTeam,FTHG\nD1,05/12/2026,Dortmund,Schalke 04,2\n"

    [row] = parse_football_data_csv(text)

    assert row["ft_home_goals"] == 2
    assert row["odd_handi_home"] is None


def test_never_emits_ec_the_csv_national_league_code():
    """In football-data.co.uk EC is the English National League; here EC means Champions League."""
    text = (
        "Div,Date,HomeTeam,AwayTeam,FTHG,FTAG\n"
        "EC,05/12/2026,Boston Utd,Tamworth,1,0\n"
        "E1,05/12/2026,Leeds,Hull,2,0\n"
        "E0,05/12/2026,Arsenal,Chelsea,2,1\n"
    )

    rows = parse_football_data_csv(text)

    assert [r["division"] for r in rows] == ["E0"]
    assert "EC" not in CSV_DIVISIONS


def test_skips_blank_trailing_rows():
    text = "Div,Date,HomeTeam,AwayTeam\nF1,06/12/2026,Marseille,Nice\n,,,\n"

    assert len(parse_football_data_csv(text)) == 1
