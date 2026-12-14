import logging
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.model_selection import TimeSeriesSplit
from xgboost import XGBClassifier

from backend.ml.config import (
    BASE_FEATURES,
    BASE_PARAMS,
    MODELS_DIR,
    PREMIUM_FEATURES,
    TARGETS,
)

logger = logging.getLogger(__name__)

EARLY_STOPPING_ROUNDS = 20
VAL_SIZE = 0.1

TUNING_GRID = [
    {"max_depth": 4, "n_estimators": 200, "learning_rate": 0.03, "min_child_weight": 10},
    {"max_depth": 5, "n_estimators": 300, "learning_rate": 0.05, "min_child_weight": 7},
    {"max_depth": 6, "n_estimators": 300, "learning_rate": 0.05, "min_child_weight": 5},
    {"max_depth": 6, "n_estimators": 400, "learning_rate": 0.03, "min_child_weight": 5},
    {"max_depth": 7, "n_estimators": 200, "learning_rate": 0.08, "min_child_weight": 10},
]


def labelled_rows(df: pd.DataFrame, target: str) -> pd.DataFrame:
    """Rows whose target is known. NaN features stay: XGBoost handles them, as in serving."""
    label = f"target_{target}"
    rows = df[df[label].notna()]
    return rows.assign(**{label: rows[label].astype(int)})


def temporal_holdout(df: pd.DataFrame, frac: float = VAL_SIZE) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split df by date: the latest ~frac of matches (whole days) become the holdout.

    The first match day always stays in fit, so neither side is ever empty.
    """
    ordered = df.sort_values("match_date", kind="stable")
    days = ordered["match_date"].unique()
    if len(days) < 2:
        raise ValueError("temporal_holdout needs at least two match days")
    cutoff = max(ordered["match_date"].iloc[int(len(ordered) * (1 - frac))], days[1])
    return ordered[ordered["match_date"] < cutoff], ordered[ordered["match_date"] >= cutoff]


def time_series_splits(df: pd.DataFrame, n_splits: int) -> list[tuple[np.ndarray, np.ndarray]]:
    """Expanding-window splits over whole match days: validation always follows training."""
    days = np.sort(df["match_date"].unique())
    positions = df["match_date"].to_numpy()
    splits = []
    for train_days, val_days in TimeSeriesSplit(n_splits=n_splits).split(days):
        train_idx = np.flatnonzero(np.isin(positions, days[train_days]))
        val_idx = np.flatnonzero(np.isin(positions, days[val_days]))
        splits.append((train_idx, val_idx))
    return splits


def _fit(
    params: dict, fit: pd.DataFrame, early: pd.DataFrame, target: str, feature_cols: list[str]
):
    label = f"target_{target}"
    model = XGBClassifier(**params, early_stopping_rounds=EARLY_STOPPING_ROUNDS)
    model.fit(
        fit[feature_cols],
        fit[label],
        eval_set=[(early[feature_cols], early[label])],
        verbose=False,
    )
    return model


def fit_classifier(
    train: pd.DataFrame, target: str, feature_cols: list[str], params: dict
) -> XGBClassifier:
    """The one way every model is fit (production and backtest): early-stop on the latest 10%."""
    fit, early = temporal_holdout(labelled_rows(train, target))
    return _fit(params, fit, early, target, feature_cols)


def _tune_hyperparams(
    rows: pd.DataFrame, target: str, feature_cols: list[str], n_folds: int = 3
) -> dict:
    splits = time_series_splits(rows, n_folds)
    scores = []
    for candidate in TUNING_GRID:
        params = {**BASE_PARAMS, **TARGETS[target], **candidate}
        fold_scores = [
            _fit(params, rows.iloc[tr], rows.iloc[va], target, feature_cols).best_score
            for tr, va in splits
        ]
        scores.append(float(np.mean(fold_scores)))

    best = int(np.argmin(scores))
    logger.info("Best params (score=%.4f): %s", scores[best], TUNING_GRID[best])
    return TUNING_GRID[best]


def train_model(
    df: pd.DataFrame,
    target: str,
    variant: str,
    feature_cols: list[str],
    models_dir: Path | None = None,
    tune: bool = True,
) -> XGBClassifier:
    if models_dir is None:
        models_dir = MODELS_DIR
    models_dir.mkdir(parents=True, exist_ok=True)

    rows = labelled_rows(df, target)
    tuned = {}
    if tune and len(rows) >= 500:
        logger.info("Tuning %s_%s with %d samples...", variant, target, len(rows))
        tuned = _tune_hyperparams(rows, target, feature_cols)

    model = fit_classifier(rows, target, feature_cols, {**BASE_PARAMS, **TARGETS[target], **tuned})

    importance = sorted(
        zip(feature_cols, model.feature_importances_), key=lambda t: t[1], reverse=True
    )
    top5 = ", ".join(f"{name}={val:.3f}" for name, val in importance[:5])
    logger.info("Top features %s_%s: %s", variant, target, top5)

    path = models_dir / f"{variant}_{target}.joblib"
    joblib.dump(model, path)
    logger.info(
        "Saved %s (rows=%d trees=%d) → %s",
        f"{variant}_{target}",
        len(rows),
        model.best_iteration + 1,
        path,
    )
    return model


def train_all(
    base_df: pd.DataFrame,
    premium_df: pd.DataFrame,
    models_dir: Path | None = None,
) -> dict[str, XGBClassifier]:
    models = {}
    for target in TARGETS:
        models[f"base_{target}"] = train_model(base_df, target, "base", BASE_FEATURES, models_dir)
        models[f"premium_{target}"] = train_model(
            premium_df, target, "premium", PREMIUM_FEATURES, models_dir
        )
    return models
