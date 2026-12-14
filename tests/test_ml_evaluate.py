import json

import numpy as np
import pandas as pd
import pytest

from backend.ml.config import BASE_FEATURES
from backend.ml.evaluate import (
    _compute_drawdown,
    _compute_max_streak,
    _fair_market,
    _kelly_profit,
    _value_bets,
    accuracy_by_division,
    baseline_accuracies,
    evaluate_fold,
    season_folds,
    simulate_roi,
    walk_forward_backtest,
)
from backend.ml.train import temporal_holdout


def _make_multiyear_data(n_per_year=100):
    rng = np.random.RandomState(42)
    rows = []
    for year in range(2017, 2025):
        for i in range(n_per_year):
            month = rng.randint(8, 13) if i < n_per_year // 2 else rng.randint(1, 7)
            day = rng.randint(1, 28)
            row = {col: rng.rand() for col in BASE_FEATURES}
            row["match_date"] = pd.Timestamp(year, month, day)
            row["target_1x2"] = rng.choice([0, 1, 2])
            row["target_over25"] = rng.choice([0, 1])
            row["target_btts"] = rng.choice([0, 1])
            row["odd_home"] = round(rng.uniform(1.2, 5.0), 2)
            row["odd_draw"] = round(rng.uniform(2.5, 5.0), 2)
            row["odd_away"] = round(rng.uniform(1.5, 8.0), 2)
            row["division"] = "E0"
            row["home_team"] = f"Team_{i % 10}"
            row["away_team"] = f"Team_{(i + 5) % 10}"
            rows.append(row)
    return pd.DataFrame(rows)


def test_evaluate_fold_returns_metrics():
    df = _make_multiyear_data()
    train = df[df["match_date"] < "2023-07-01"]
    test = df[(df["match_date"] >= "2023-07-01") & (df["match_date"] < "2024-07-01")]
    metrics = evaluate_fold(train, test, "1x2", BASE_FEATURES)
    assert "accuracy" in metrics
    assert "log_loss" in metrics
    assert 0 <= metrics["accuracy"] <= 1
    assert metrics["log_loss"] > 0
    assert metrics["n_test"] == len(test)


def test_evaluate_fold_binary():
    df = _make_multiyear_data()
    train = df[df["match_date"] < "2023-07-01"]
    test = df[(df["match_date"] >= "2023-07-01") & (df["match_date"] < "2024-07-01")]
    metrics = evaluate_fold(train, test, "over25", BASE_FEATURES)
    assert "accuracy" in metrics
    assert "brier_score" in metrics


def test_simulate_roi():
    probs = np.array([[0.60, 0.20, 0.20], [0.30, 0.30, 0.40], [0.20, 0.50, 0.30]])
    actuals = np.array([0, 2, 1])
    odds = pd.DataFrame(
        {"odd_home": [2.0, 3.0, 5.0], "odd_draw": [3.5, 3.2, 2.0], "odd_away": [4.0, 2.5, 3.5]}
    )
    result = simulate_roi(probs, actuals, odds, threshold=0.05)
    assert "roi_pct" in result
    assert "n_bets" in result
    assert isinstance(result["roi_pct"], float)


def test_simulate_roi_pins_hand_sized_outputs():
    """Rows 5 (missing home odd) and 6 (odd of 1.0) bet only on the valid odds."""
    probs = np.array(
        [
            [0.60, 0.20, 0.20],
            [0.30, 0.30, 0.40],
            [0.20, 0.50, 0.30],
            [0.70, 0.10, 0.20],
            [0.10, 0.20, 0.70],
            [0.45, 0.35, 0.20],
        ]
    )
    actuals = np.array([0, 2, 1, 1, 2, 0])
    odds = pd.DataFrame(
        {
            "odd_home": [2.0, 3.0, 5.0, 1.8, np.nan, 1.0],
            "odd_draw": [3.5, 3.2, 2.0, 3.6, 3.4, 3.0],
            "odd_away": [4.0, 2.5, 3.5, 4.5, 2.2, 4.0],
        }
    )
    result = simulate_roi(probs, actuals, odds, threshold=0.05)
    assert result["roi_pct"] == 40.0
    assert result["n_bets"] == 3
    assert result["max_drawdown"] == 1.0
    assert result["max_losing_streak"] == 1
    assert result["profit_curve"] == pytest.approx([1.0, 0.0, 1.2])
    assert result["kelly_roi_pct"] == -0.4


def test_simulate_roi_pins_outputs_on_a_seeded_season():
    rng = np.random.default_rng(7)
    n = 500
    probs = rng.dirichlet([2, 1.5, 2], n)
    actuals = rng.integers(0, 3, n)
    odds = pd.DataFrame(rng.uniform(1.2, 6, (n, 3)), columns=["odd_home", "odd_draw", "odd_away"])
    odds.iloc[::17, 1] = np.nan
    odds.iloc[::23, 0] = 0.9
    result = simulate_roi(probs, actuals, odds)
    assert result["roi_pct"] == 32.84
    assert result["n_bets"] == 468
    assert result["max_drawdown"] == 16.8124
    assert result["max_losing_streak"] == 11
    assert result["kelly_roi_pct"] == 235.73
    assert len(result["profit_curve"]) == 468
    assert sum(result["profit_curve"]) == pytest.approx(38986.11894943532)


def test_fair_market_drops_unusable_odds_and_removes_vig():
    row = pd.Series({"odd_home": 2.0, "odd_draw": np.nan, "odd_away": 2.0})
    assert _fair_market(row) == [(0, 2.0, 0.5), (2, 2.0, 0.5)]


def test_fair_market_needs_two_usable_odds():
    row = pd.Series({"odd_home": 2.0, "odd_draw": 1.0, "odd_away": np.nan})
    assert _fair_market(row) == []


def test_value_bets_keeps_outcomes_whose_edge_beats_threshold():
    probs = np.array([[0.70, 0.10, 0.20]])
    odds = pd.DataFrame({"odd_home": [2.0], "odd_draw": [np.nan], "odd_away": [2.0]})
    bets = _value_bets(probs, np.array([2]), odds, threshold=0.1)
    assert bets == [(2.0, pytest.approx(0.2), False)]


def test_kelly_profit_compounds_a_quarter_kelly_stake():
    # stake 100 * 0.25 * (0.2 / 1.0) = 5 -> win 5; then stake 105 * 0.05 = 5.25 -> lose
    assert _kelly_profit([(2.0, 0.2, True), (2.0, 0.2, False)]) == pytest.approx(-0.25)


def test_walk_forward_backtest_returns_all_folds(tmp_path):
    df = _make_multiyear_data()
    results = walk_forward_backtest(
        df, "1x2", "base", BASE_FEATURES, output_path=tmp_path / "bt.json"
    )
    assert "folds" in results
    assert len(results["folds"]) > 0
    assert "mean_accuracy" in results
    assert (tmp_path / "bt.json").exists()
    with open(tmp_path / "bt.json") as f:
        saved = json.load(f)
    assert "base_1x2" in saved


def test_compute_drawdown_empty():
    assert _compute_drawdown([]) == 0.0


def test_compute_drawdown_no_drawdown():
    assert _compute_drawdown([1.0, 2.0, 3.0]) == 0.0


def test_compute_drawdown_simple():
    curve = [0.0, 5.0, 3.0, 7.0, 2.0]
    result = _compute_drawdown(curve)
    assert result == pytest.approx(5.0)


def test_compute_drawdown_all_decline():
    curve = [10.0, 8.0, 5.0, 1.0]
    result = _compute_drawdown(curve)
    assert result == pytest.approx(9.0)


def test_compute_max_streak_empty():
    assert _compute_max_streak([], True) == 0
    assert _compute_max_streak([], False) == 0


def test_compute_max_streak_wins():
    results = [True, True, False, True, True, True, False]
    assert _compute_max_streak(results, True) == 3


def test_compute_max_streak_losses():
    results = [False, True, False, False, False, True]
    assert _compute_max_streak(results, False) == 3


def test_compute_max_streak_all_same():
    assert _compute_max_streak([True, True, True], True) == 3
    assert _compute_max_streak([False, False], False) == 2


def test_simulate_roi_extended_fields():
    probs = np.array([[0.60, 0.20, 0.20], [0.30, 0.30, 0.40], [0.20, 0.50, 0.30]])
    actuals = np.array([0, 2, 1])
    odds = pd.DataFrame(
        {"odd_home": [2.0, 3.0, 5.0], "odd_draw": [3.5, 3.2, 2.0], "odd_away": [4.0, 2.5, 3.5]}
    )
    result = simulate_roi(probs, actuals, odds, threshold=0.05)
    assert "max_drawdown" in result
    assert "max_losing_streak" in result
    assert "profit_curve" in result
    assert "kelly_roi_pct" in result
    assert isinstance(result["max_drawdown"], float)
    assert isinstance(result["max_losing_streak"], int)
    assert isinstance(result["profit_curve"], list)
    assert isinstance(result["kelly_roi_pct"], float)


def test_simulate_roi_profit_curve_length():
    probs = np.array([[0.60, 0.20, 0.20], [0.30, 0.30, 0.40], [0.20, 0.50, 0.30]])
    actuals = np.array([0, 2, 1])
    odds = pd.DataFrame(
        {"odd_home": [2.0, 3.0, 5.0], "odd_draw": [3.5, 3.2, 2.0], "odd_away": [4.0, 2.5, 3.5]}
    )
    result = simulate_roi(probs, actuals, odds, threshold=0.05)
    assert len(result["profit_curve"]) == result["n_bets"]


def test_simulate_roi_no_bets():
    probs = np.array([[0.33, 0.33, 0.34]])
    actuals = np.array([0])
    odds = pd.DataFrame({"odd_home": [2.0], "odd_draw": [3.5], "odd_away": [4.0]})
    result = simulate_roi(probs, actuals, odds, threshold=0.99)
    assert result["n_bets"] == 0
    assert result["max_drawdown"] == 0.0
    assert result["max_losing_streak"] == 0
    assert result["profit_curve"] == []
    assert result["kelly_roi_pct"] == 0.0


def test_walk_forward_backtest_summary_metrics(tmp_path):
    df = _make_multiyear_data()
    results = walk_forward_backtest(
        df, "1x2", "base", BASE_FEATURES, output_path=tmp_path / "bt2.json"
    )
    assert "mean_max_drawdown" in results
    assert "mean_max_losing_streak" in results
    assert "mean_kelly_roi_pct" in results


def _dates_frame(dates):
    return pd.DataFrame({"match_date": pd.to_datetime(dates)})


def test_season_folds_derives_folds_from_data_up_to_partial_current_season():
    df = _dates_frame(["2017-08-10", "2019-09-01", "2025-05-01", "2026-12-06"])
    folds = season_folds(df, first_test_season=2019)
    assert [f.label for f in folds] == [
        "2019/20",
        "2020/21",
        "2021/22",
        "2022/23",
        "2023/24",
        "2024/25",
        "2025/26",
        "2026/27",
    ]
    assert folds[-1].test_start == pd.Timestamp("2026-07-01")
    assert folds[-1].test_end == pd.Timestamp("2027-07-01")


def test_season_folds_season_starts_on_july_first():
    df = _dates_frame(["2018-01-01", "2020-06-30"])
    assert [f.label for f in season_folds(df, first_test_season=2019)] == ["2019/20"]


def test_season_folds_never_overlap_and_test_is_after_train():
    df = _dates_frame(["2015-08-01", "2026-12-06"])
    folds = season_folds(df, first_test_season=2019)
    assert len(folds) == 8
    for fold in folds:
        assert fold.train_end <= fold.test_start < fold.test_end
    for prev, nxt in zip(folds, folds[1:]):
        assert prev.test_end <= nxt.test_start


def test_temporal_holdout_takes_latest_tenth_of_train():
    df = _dates_frame(pd.date_range("2020-01-01", periods=100, freq="D")).sample(
        frac=1, random_state=0
    )
    fit, early = temporal_holdout(df, frac=0.1)
    assert len(early) == 10
    assert len(fit) == 90
    assert early["match_date"].min() > fit["match_date"].max()


def test_temporal_holdout_keeps_same_day_matches_together():
    df = _dates_frame(["2020-01-01"] * 5 + ["2020-01-02"] * 5)
    fit, early = temporal_holdout(df, frac=0.3)
    assert set(early["match_date"]).isdisjoint(set(fit["match_date"]))


def test_temporal_holdout_never_leaves_fit_empty_when_one_day_dominates():
    df = _dates_frame(["2020-01-01"] * 10 + ["2020-01-02"])
    fit, early = temporal_holdout(df, frac=0.1)
    assert len(fit) == 10
    assert len(early) == 1


def test_temporal_holdout_rejects_a_single_match_day():
    with pytest.raises(ValueError, match="two match days"):
        temporal_holdout(_dates_frame(["2020-01-01"] * 5))


def test_evaluate_fold_early_stopping_never_sees_test_rows(monkeypatch):
    import backend.ml.train as tr

    seen = {}
    real_fit = tr.XGBClassifier.fit

    def spy_fit(self, x, y, eval_set=None, **kw):
        seen["eval_index"] = set(eval_set[0][0].index)
        return real_fit(self, x, y, eval_set=eval_set, **kw)

    monkeypatch.setattr(tr.XGBClassifier, "fit", spy_fit)
    df = _make_multiyear_data()
    train = df[df["match_date"] < "2023-07-01"]
    test = df[(df["match_date"] >= "2023-07-01") & (df["match_date"] < "2024-07-01")]
    evaluate_fold(train, test, "1x2", BASE_FEATURES)
    assert seen["eval_index"]
    assert seen["eval_index"] <= set(train.index)
    assert seen["eval_index"].isdisjoint(set(test.index))


def test_baseline_accuracies_on_tiny_frame():
    test = pd.DataFrame({"target_1x2": [0, 1, 2, 2], "elo_diff": [1.0, 1.0, -2.0, -3.0]})
    # always-home predicts H everywhere -> 1/4; ELO picks H,H,A,A -> 3/4
    assert baseline_accuracies(test) == {"always_home": 0.25, "elo_only": 0.75}


def test_baseline_elo_only_picks_away_when_elo_diff_is_zero():
    test = pd.DataFrame({"target_1x2": [2], "elo_diff": [0.0]})
    assert baseline_accuracies(test)["elo_only"] == 1.0


def test_baseline_elo_only_ignores_rows_without_elo():
    test = pd.DataFrame({"target_1x2": [0, 0, 2], "elo_diff": [np.nan, np.nan, -5.0]})
    result = baseline_accuracies(test)
    assert result["elo_only"] == 1.0
    assert result["always_home"] == pytest.approx(2 / 3)


def test_baseline_elo_only_is_none_when_no_row_has_elo():
    test = pd.DataFrame({"target_1x2": [2], "elo_diff": [np.nan]})
    assert baseline_accuracies(test)["elo_only"] is None


def test_accuracy_by_division():
    test = pd.DataFrame({"division": ["E0", "E0", "SP1"]})
    y_true = np.array([0, 1, 2])
    y_pred = np.array([0, 0, 2])
    assert accuracy_by_division(test, y_true, y_pred) == {"E0": 0.5, "SP1": 1.0}


def test_evaluate_fold_1x2_reports_draw_share_division_and_baselines():
    df = _make_multiyear_data()
    df.loc[df.index % 2 == 0, "division"] = "SP1"
    train = df[df["match_date"] < "2023-07-01"]
    test = df[(df["match_date"] >= "2023-07-01") & (df["match_date"] < "2024-07-01")]
    metrics = evaluate_fold(train, test, "1x2", BASE_FEATURES)
    assert 0.0 <= metrics["draw_pct"] <= 1.0
    assert set(metrics["accuracy_by_division"]) == {"E0", "SP1"}
    assert metrics["baseline_always_home"] == pytest.approx((test["target_1x2"] == 0).mean())
    assert "baseline_elo_only" in metrics
    assert "roi_pct" in metrics


def test_evaluate_fold_keeps_rows_with_nan_features_like_serving():
    df = _make_multiyear_data()
    df.loc[df.index % 3 == 0, BASE_FEATURES[0]] = np.nan
    train = df[df["match_date"] < "2023-07-01"]
    test = df[(df["match_date"] >= "2023-07-01") & (df["match_date"] < "2024-07-01")]
    metrics = evaluate_fold(train, test, "1x2", BASE_FEATURES)
    assert metrics["n_test"] == len(test)
    assert metrics["n_train"] == len(train)


def test_evaluate_fold_skips_test_rows_without_a_result():
    df = _make_multiyear_data()
    train = df[df["match_date"] < "2023-07-01"]
    test = df[(df["match_date"] >= "2023-07-01") & (df["match_date"] < "2024-07-01")].copy()
    test.iloc[:5, test.columns.get_loc("target_btts")] = np.nan
    assert evaluate_fold(train, test, "btts", BASE_FEATURES)["n_test"] == len(test) - 5


def test_walk_forward_backtest_keeps_other_models_in_output_file(tmp_path):
    out = tmp_path / "bt.json"
    out.write_text(json.dumps({"premium_btts": {"folds": []}}))
    walk_forward_backtest(_make_multiyear_data(), "over25", "base", BASE_FEATURES, out)
    assert set(json.loads(out.read_text())) == {"premium_btts", "base_over25"}


def test_walk_forward_backtest_skips_folds_with_too_few_test_rows():
    df = _make_multiyear_data()
    df = pd.concat([df, df.iloc[[0]].assign(match_date=pd.Timestamp("2026-08-01"))])
    results = walk_forward_backtest(df, "over25", "base", BASE_FEATURES)
    seasons = [f["test_season"] for f in results["folds"]]
    assert "2026/27" not in seasons
    assert "2025/26" not in seasons  # no rows at all
    assert results["mean_accuracy"] == pytest.approx(
        round(np.mean([f["accuracy"] for f in results["folds"]]), 4)
    )
    assert "mean_roi_pct" not in results  # binary targets have no ROI


def test_walk_forward_backtest_with_no_usable_fold_reports_no_means():
    df = _make_multiyear_data(n_per_year=5)
    assert walk_forward_backtest(df, "over25", "base", BASE_FEATURES) == {"folds": []}


def test_walk_forward_backtest_scores_rows_with_nan_features():
    df = _make_multiyear_data()
    df.loc[df.index % 3 == 0, BASE_FEATURES[0]] = np.nan
    results = walk_forward_backtest(df, "over25", "base", BASE_FEATURES)
    assert sum(f["n_test"] for f in results["folds"]) == (df["match_date"] >= "2019-07-01").sum()


def test_walk_forward_backtest_folds_follow_the_data():
    df = _make_multiyear_data()  # last matches in Dec 2024 -> season 2024/25 exists
    results = walk_forward_backtest(df, "1x2", "base", BASE_FEATURES)
    assert [f["test_season"] for f in results["folds"]] == [
        "2019/20",
        "2020/21",
        "2021/22",
        "2022/23",
        "2023/24",
        "2024/25",
    ]


def test_walk_forward_backtest_skips_season_of_mostly_unplayed_fixtures():
    # Early in a new season the frame holds upcoming fixtures (NaN targets) and
    # only a handful of results: the fold must be skipped, not crash.
    df = _make_multiyear_data()
    upcoming = df.iloc[:20].assign(match_date=pd.Timestamp("2025-08-20"), target_1x2=np.nan)
    played = df.iloc[20:23].assign(match_date=pd.Timestamp("2025-08-10"))
    results = walk_forward_backtest(pd.concat([df, upcoming, played]), "1x2", "base", BASE_FEATURES)
    assert "2025/26" not in [f["test_season"] for f in results["folds"]]


def test_evaluate_fold_1x2_scores_a_test_season_without_draws():
    df = _make_multiyear_data()
    train = df[df["match_date"] < "2023-07-01"]
    test = df[(df["match_date"] >= "2023-07-01") & (df["match_date"] < "2024-07-01")]
    test = test[test["target_1x2"] != 1]
    metrics = evaluate_fold(train, test, "1x2", BASE_FEATURES)
    assert metrics["n_test"] == len(test)
    assert metrics["log_loss"] > 0


def test_outcome_metrics_draw_share_is_share_of_draw_picks():
    from backend.ml.evaluate import _outcome_metrics

    test = pd.DataFrame({"target_1x2": [0, 1, 2, 0], "elo_diff": [1.0, 1.0, -1.0, 1.0]})
    metrics = _outcome_metrics(test, np.array([1, 1, 0, 2]), np.full((4, 3), 1 / 3))
    assert metrics["draw_pct"] == 0.5
    assert "roi_pct" not in metrics  # no odds columns, no ROI


def test_summary_reports_roi_means_only_when_every_fold_has_roi():
    from backend.ml.evaluate import _summarize

    roi = {"roi_pct": 1.0, "max_drawdown": 2.0, "max_losing_streak": 3, "kelly_roi_pct": 4.0}
    with_roi = {"accuracy": 0.5, "log_loss": 1.0, **roi}
    without_roi = {"accuracy": 0.7, "log_loss": 0.8}
    mixed = _summarize([with_roi, without_roi])
    assert mixed == {"mean_accuracy": 0.6, "mean_log_loss": 0.9}
    assert _summarize([with_roi, with_roi])["mean_roi_pct"] == 1.0
