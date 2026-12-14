import numpy as np
import pandas as pd

from backend.ml.config import BASE_FEATURES, PREMIUM_FEATURES
from backend.ml.predict import (
    _model_cache,
    classify_confidence,
    pick_result,
    predict_match,
    predict_upcoming,
    select_variant,
)
from backend.ml.train import train_model


def _train_and_save(tmp_path, variant="base", target="1x2"):
    rng = np.random.RandomState(42)
    features = PREMIUM_FEATURES if variant == "premium" else BASE_FEATURES
    data = {col: rng.rand(200) for col in features}
    data[f"target_{target}"] = rng.choice([0, 1, 2] if target == "1x2" else [0, 1], size=200)
    data["match_date"] = pd.date_range("2020-01-01", periods=200, freq="D")
    df = pd.DataFrame(data)
    train_model(df, target, variant, features, models_dir=tmp_path)
    return df


def test_predict_match_1x2(tmp_path):
    df = _train_and_save(tmp_path, "base", "1x2")
    row = df[BASE_FEATURES].iloc[[0]]
    result = predict_match(row, "1x2", "base", models_dir=tmp_path)
    assert "prob_home" in result
    assert "prob_draw" in result
    assert "prob_away" in result
    total = result["prob_home"] + result["prob_draw"] + result["prob_away"]
    assert abs(total - 1.0) < 0.01


def test_predict_match_binary(tmp_path):
    rng = np.random.RandomState(42)
    data = {col: rng.rand(200) for col in BASE_FEATURES}
    data["target_over25"] = rng.choice([0, 1], size=200)
    data["match_date"] = pd.date_range("2020-01-01", periods=200, freq="D")
    df = pd.DataFrame(data)
    train_model(df, "over25", "base", BASE_FEATURES, models_dir=tmp_path)
    row = df[BASE_FEATURES].iloc[[0]]
    result = predict_match(row, "over25", "base", models_dir=tmp_path)
    assert "prob_over25" in result
    assert 0 <= result["prob_over25"] <= 1


def _row(home_xg, away_xg):
    return pd.DataFrame([{"home_xg_for_avg": home_xg, "away_xg_for_avg": away_xg}])


def test_select_variant_top_league_with_xg_is_premium():
    assert select_variant("E0", _row(1.4, 1.1)) == "premium"
    assert select_variant("SP1", _row(1.4, 1.1)) == "premium"


def test_select_variant_top_league_without_xg_is_base():
    assert select_variant("E0", _row(np.nan, np.nan)) == "base"
    assert select_variant("E0", _row(1.4, np.nan)) == "base"
    assert select_variant("E0", _row(np.nan, 1.1)) == "base"
    assert select_variant("E0", pd.DataFrame([{"home_elo": 1500.0}])) == "base"


def test_select_variant_non_top_league_with_xg_is_base():
    assert select_variant("E1", _row(1.4, 1.1)) == "base"
    assert select_variant("EC", _row(1.4, 1.1)) == "base"


def test_predict_upcoming_top_league_without_xg_uses_base_model(tmp_path):
    _model_cache.clear()
    for target in ("1x2", "over25", "btts"):
        df = _train_and_save(tmp_path, "base", target)
    row = df[BASE_FEATURES].iloc[[0]].copy()
    row["home_xg_for_avg"] = np.nan
    row["away_xg_for_avg"] = np.nan

    result = predict_upcoming(row, "E0", models_dir=tmp_path)

    _model_cache.clear()
    assert result["model_variant"] == "base"


def test_classify_confidence():
    assert classify_confidence(0.65) == "alta"
    assert classify_confidence(0.50) == "media"
    assert classify_confidence(0.40) == "baja"
    assert classify_confidence(0.60) == "media"
    assert classify_confidence(0.61) == "alta"


TIGHT = 0.05


def test_pick_result_prefers_draw_when_tight_and_draw_is_second():
    assert pick_result([0.38, 0.34, 0.28], TIGHT) == "D"


def test_pick_result_prefers_draw_when_tight_and_draw_is_top():
    assert pick_result([0.33, 0.37, 0.30], TIGHT) == "D"


def test_pick_result_picks_clear_winner():
    assert pick_result([0.55, 0.25, 0.20], TIGHT) == "H"
    assert pick_result([0.20, 0.25, 0.55], TIGHT) == "A"


def test_pick_result_no_draw_preference_when_margin_large():
    assert pick_result([0.50, 0.30, 0.20], TIGHT) == "H"


def test_pick_result_tight_home_away_without_draw_picks_top():
    assert pick_result([0.38, 0.20, 0.42], TIGHT) == "A"


def test_pick_result_margin_is_the_callers_decision():
    assert pick_result([0.40, 0.34, 0.26], 0.05) == "H"
    assert pick_result([0.40, 0.34, 0.26], 0.10) == "D"
