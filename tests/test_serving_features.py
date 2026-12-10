"""Serving (scripts/run_predictions.py) must build the same features as training."""

import pytest

from backend.ml.features import build_match_features
from scripts.run_predictions import (
    _build_feature_row_from_club,
    _build_feature_row_from_national,
    _serving_frame,
)
from tests.test_ml_features import _make_matches_df, _make_team_features

TREND = ["home_form_trend", "home_goal_diff_trend", "away_form_trend", "away_goal_diff_trend"]


def test_serving_and_training_rows_have_identical_trend_values():
    team_features = _make_team_features()
    matches = _make_matches_df()
    trained = build_match_features(team_features, matches)
    trained = trained[trained["home_team"] == "Chelsea"].iloc[0]

    rows = team_features[team_features["match_date"] == "2024-01-15"]
    latest_home = rows[rows["venue"] == "home"].iloc[0]
    latest_away = rows[rows["venue"] == "away"].iloc[0]
    match = matches.iloc[1]
    served = _serving_frame(_build_feature_row_from_club(latest_home, latest_away, match)).iloc[0]

    for col in TREND:
        assert served[col] == pytest.approx(trained[col]), col


def test_national_team_rows_get_trend_features_too():
    form = {
        "win_rate_3": 1.0,
        "win_rate_10": 0.5,
        "goals_scored_avg_3": 2.0,
        "goals_conceded_avg_3": 0.0,
        "goals_scored_avg_10": 1.0,
        "goals_conceded_avg_10": 1.0,
    }
    features = {"Spain": form, "France": form}
    row = _build_feature_row_from_national(
        features, "Spain", "France", {"match_date": "2026-06-20"}
    )
    served = _serving_frame(row).iloc[0]
    assert served["home_form_trend"] == pytest.approx(0.5)
    assert served["away_goal_diff_trend"] == pytest.approx(2.0)
