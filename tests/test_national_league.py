import io

from backend.etl.national_league import (
    champions_league_teams,
    national_league_keys,
    select_national_league_ids,
)

XGABORA_CSV = (
    "Division,MatchDate,MatchTime,HomeTeam,AwayTeam,FTHome\n"
    "EC,2024-08-10,15:00:00,Boston Utd,Tamworth,1\n"
    "EC,2024-08-10,15:00:00,Yeovil,Man United,0\n"
    "E0,2024-08-16,20:00:00,Man United,Fulham,1\n"
)
ALIASES = {"Man United": "Manchester United"}


def _keys():
    return national_league_keys(io.StringIO(XGABORA_CSV), normalize=lambda n: ALIASES.get(n, n))


def _ec(row_id, date, home, away):
    return {"id": row_id, "match_date": date, "home_team": home, "away_team": away}


def test_keys_are_ec_rows_of_the_old_csv_with_loader_names():
    assert _keys() == {
        ("2024-08-10", "Boston Utd", "Tamworth"),
        ("2024-08-10", "Yeovil", "Manchester United"),
    }


def test_champions_league_teams_are_those_of_ec_rows_the_old_csv_did_not_write():
    rows = [
        _ec(1, "2024-08-10", "Boston Utd", "Tamworth"),
        _ec(2, "2024-09-17", "Real Madrid", "Stuttgart"),
    ]

    assert champions_league_teams(rows, _keys()) == {"Real Madrid", "Stuttgart"}


def test_selects_ec_rows_that_the_old_csv_wrote():
    rows = [
        _ec(1, "2024-08-10", "Boston Utd", "Tamworth"),
        _ec(2, "2024-09-17", "Real Madrid", "Stuttgart"),
    ]

    assert select_national_league_ids(rows, _keys(), cl_teams={"Real Madrid"}) == [1]


def test_keeps_a_row_when_either_team_plays_in_the_champions_league():
    rows = [_ec(1, "2024-08-10", "Yeovil", "Manchester United")]

    assert select_national_league_ids(rows, _keys(), cl_teams={"Manchester United"}) == []


def test_keeps_a_row_missing_from_the_old_csv():
    """Same teams on another date: not proven National League, left as is."""
    rows = [_ec(1, "2024-08-11", "Boston Utd", "Tamworth")]

    assert select_national_league_ids(rows, _keys(), cl_teams=set()) == []
