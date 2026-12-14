from backend.etl.alias_merge import plan_alias_merge

ALIASES = {"Málaga CF": "Malaga CF"}


def normalize(name):
    return ALIASES.get(name, name)


def _row(id_, home, away, date="2026-08-19", **extra):
    return {
        "id": id_,
        "division": "SP1",
        "match_date": date,
        "home_team": home,
        "away_team": away,
        **extra,
    }


def test_alias_row_without_canonical_twin_is_renamed():
    rows = [_row(1, "Málaga CF", "Sevilla", date="2026-09-01")]
    plan = plan_alias_merge(rows, normalize)
    assert plan.renames == [(1, {"home_team": "Malaga CF", "away_team": "Sevilla"})]
    assert plan.fills == []
    assert plan.deletes == []


def test_alias_row_with_canonical_twin_fills_gaps_and_is_deleted():
    rows = [
        _row(1, "Malaga CF", "Sevilla", ft_result="H", home_shots=None),
        _row(2, "Málaga CF", "Sevilla", ft_result="H", home_shots=12),
    ]
    plan = plan_alias_merge(rows, normalize)
    assert plan.renames == []
    assert plan.fills == [(1, {"home_shots": 12})]
    assert plan.deletes == [2]


def test_canonical_rows_are_left_alone():
    rows = [_row(1, "Malaga CF", "Sevilla")]
    plan = plan_alias_merge(rows, normalize)
    assert (plan.renames, plan.fills, plan.deletes) == ([], [], [])


def test_planning_twice_after_applying_is_a_no_op():
    rows = [_row(1, "Malaga CF", "Sevilla", home_shots=12)]
    assert plan_alias_merge(rows, normalize).is_empty()
