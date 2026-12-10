import numpy as np
import pandas as pd
import pytest

import backend.ml.train as tr
from backend.ml.config import BASE_FEATURES, PREMIUM_FEATURES
from backend.ml.train import labelled_rows, time_series_splits, train_model


def _make_training_data(n=200, premium=False):
    rng = np.random.RandomState(42)
    features = PREMIUM_FEATURES if premium else BASE_FEATURES
    data = {col: rng.rand(n) for col in features}
    data["match_date"] = pd.Timestamp("2020-01-01") + pd.to_timedelta(rng.permutation(n), "D")
    data["target_1x2"] = rng.choice([0, 1, 2], size=n)
    data["target_over25"] = rng.choice([0, 1], size=n)
    data["target_btts"] = rng.choice([0, 1], size=n)
    return pd.DataFrame(data)


def test_train_model_1x2(tmp_path):
    df = _make_training_data()
    model = train_model(df, "1x2", "base", BASE_FEATURES, models_dir=tmp_path)
    proba = model.predict_proba(df[BASE_FEATURES])
    assert proba.shape == (200, 3)
    assert np.allclose(proba.sum(axis=1), 1.0, atol=1e-5)


def test_train_model_binary(tmp_path):
    df = _make_training_data()
    model = train_model(df, "over25", "base", BASE_FEATURES, models_dir=tmp_path)
    proba = model.predict_proba(df[BASE_FEATURES])
    assert proba.shape == (200, 2)


def test_train_model_premium(tmp_path):
    df = _make_training_data(n=100, premium=True)
    model = train_model(df, "btts", "premium", PREMIUM_FEATURES, models_dir=tmp_path)
    proba = model.predict_proba(df[PREMIUM_FEATURES])
    assert proba.shape == (100, 2)


def test_train_model_saves_joblib(tmp_path):
    df = _make_training_data(n=100)
    train_model(df, target="1x2", variant="base", feature_cols=BASE_FEATURES, models_dir=tmp_path)
    path = tmp_path / "base_1x2.joblib"
    assert path.exists()
    assert path.stat().st_size > 0


def _spy_fits(monkeypatch) -> list[dict]:
    """Record the dates each XGBoost fit trains on and early-stops on."""
    calls = []
    real_fit = tr.XGBClassifier.fit

    def spy(self, x, y, eval_set=None, **kw):
        calls.append({"fit": set(x.index), "eval": set(eval_set[0][0].index)})
        return real_fit(self, x, y, eval_set=eval_set, **kw)

    monkeypatch.setattr(tr.XGBClassifier, "fit", spy)
    return calls


def test_train_model_early_stops_on_the_latest_matches(monkeypatch, tmp_path):
    calls = _spy_fits(monkeypatch)
    df = _make_training_data(n=600)
    train_model(df, "1x2", "base", BASE_FEATURES, models_dir=tmp_path, tune=False)
    dates = df["match_date"]
    final = calls[-1]
    assert dates[list(final["fit"])].max() < dates[list(final["eval"])].min()


def test_tuning_validates_only_on_later_matches(monkeypatch, tmp_path):
    calls = _spy_fits(monkeypatch)
    df = _make_training_data(n=600)
    train_model(df, "over25", "base", BASE_FEATURES, models_dir=tmp_path, tune=True)
    dates = df["match_date"]
    assert len(calls) > 1
    for call in calls:
        assert dates[list(call["fit"])].max() < dates[list(call["eval"])].min()


def test_time_series_splits_validate_after_train_and_keep_days_whole():
    days = pd.to_datetime(
        ["2020-01-01"] * 3 + ["2020-01-02"] * 3 + ["2020-01-03"] * 3 + ["2020-01-04"] * 3
    )
    df = pd.DataFrame({"match_date": days}).sample(frac=1, random_state=0)
    splits = time_series_splits(df, n_splits=3)
    assert len(splits) == 3
    for train_idx, val_idx in splits:
        train_days, val_days = df["match_date"].iloc[train_idx], df["match_date"].iloc[val_idx]
        assert train_days.max() < val_days.min()
        assert len(val_idx) == 3


def test_labelled_rows_keep_nan_features_and_drop_missing_targets():
    df = pd.DataFrame({"f": [np.nan, 1.0, 2.0], "target_btts": [1.0, np.nan, 0.0]})
    kept = labelled_rows(df, "btts")
    assert list(kept.index) == [0, 2]
    assert kept["target_btts"].tolist() == [1, 0]


def test_tuning_picks_the_candidate_with_the_lowest_validation_loss(monkeypatch):
    losses = [0.9, 0.7, 0.5, 0.8, 0.6]  # one per TUNING_GRID candidate
    by_depth_lr = {(c["max_depth"], c["learning_rate"]): x for c, x in zip(tr.TUNING_GRID, losses)}

    class FakeModel:
        def __init__(self, params):
            self.best_score = by_depth_lr[(params["max_depth"], params["learning_rate"])]

    monkeypatch.setattr(tr, "_fit", lambda params, *a: FakeModel(params))
    rows = _make_training_data(n=600)
    assert tr._tune_hyperparams(rows, "1x2", BASE_FEATURES) == tr.TUNING_GRID[2]


@pytest.mark.parametrize("n, tuned", [(499, False), (500, True)])
def test_tuning_starts_at_500_labelled_rows(monkeypatch, tmp_path, n, tuned):
    calls = []
    monkeypatch.setattr(tr, "_tune_hyperparams", lambda *a, **k: calls.append(1) or {})
    train_model(_make_training_data(n=n), "over25", "base", BASE_FEATURES, models_dir=tmp_path)
    assert bool(calls) is tuned
