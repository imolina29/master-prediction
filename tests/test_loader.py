from unittest.mock import MagicMock, patch

from backend.etl.loader import load_matches, upsert_record


def _row(**overrides) -> dict:
    row = {
        "division": "E0",
        "match_date": "2026-12-06",
        "match_time": "16:30:00",
        "home_team": "Man United",
        "away_team": "Man City",
        "ft_home_goals": 1,
        "ft_away_goals": 1,
        "ft_result": "D",
        "home_shots": 12,
        "odd_home": 3.1,
    }
    row.update(overrides)
    return row


def test_upsert_record_normalizes_team_names():
    mapping = {"Man United": "Manchester United", "Man City": "Manchester City"}

    record = upsert_record(_row(), normalize=lambda x: mapping.get(x, x))

    assert record["home_team"] == "Manchester United"
    assert record["away_team"] == "Manchester City"


def test_upsert_record_leaves_out_empty_fields():
    """An upsert overwrites every column it sends: a None would erase a stored value."""
    record = upsert_record(_row(home_shots=None, odd_home=None), normalize=lambda x: x)

    assert "home_shots" not in record
    assert "odd_home" not in record
    assert record["ft_result"] == "D"


def _load(rows: list[dict], batch_size: int = 500) -> MagicMock:
    client = MagicMock()
    table = client.table.return_value
    table.upsert.return_value = table
    with patch("backend.etl.loader.get_supabase", return_value=client):
        loaded = load_matches(rows, normalize=lambda x: x, batch_size=batch_size)
    assert loaded == len(rows)
    return table.upsert


def test_load_matches_never_sends_none_and_each_call_shares_one_column_set():
    """PostgREST sends the union of keys; a row missing a key would get NULL for it."""
    rows = [
        _row(match_date="2026-12-01"),
        _row(match_date="2026-12-02", home_shots=None),
        _row(match_date="2026-12-03"),
        _row(match_date="2026-12-04", odd_home=None),
    ]

    upsert = _load(rows)

    sent = [record for call in upsert.call_args_list for record in call.args[0]]
    assert sorted(r["match_date"] for r in sent) == [r["match_date"] for r in rows]
    assert all(None not in r.values() for r in sent)
    for call in upsert.call_args_list:
        assert len({frozenset(r) for r in call.args[0]}) == 1
        assert call.kwargs["on_conflict"] == "division,match_date,home_team,away_team"


def test_load_matches_batches_upserts():
    rows = [_row(match_date=f"2026-12-{i + 1:02d}") for i in range(5)]

    upsert = _load(rows, batch_size=2)

    assert upsert.call_count == 3  # 2 + 2 + 1
