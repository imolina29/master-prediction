import json
import logging
from dataclasses import dataclass
from itertools import accumulate
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss

from backend.betting.value import remove_vig
from backend.ml.config import BASE_PARAMS, TARGETS
from backend.ml.train import fit_classifier, labelled_rows
from backend.seasons import SEASON_START_MONTH, season_start_year

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Fold:
    """One walk-forward fold: train on everything before train_end, test on one season."""

    label: str
    train_end: pd.Timestamp
    test_start: pd.Timestamp
    test_end: pd.Timestamp


def season_folds(df: pd.DataFrame, first_test_season: int = 2019) -> list[Fold]:
    """One fold per season from first_test_season up to the latest season present in df."""
    last_season = season_start_year(pd.to_datetime(df["match_date"]).max())
    folds = []
    for year in range(first_test_season, last_season + 1):
        start = pd.Timestamp(year, SEASON_START_MONTH, 1)
        label = f"{year}/{(year + 1) % 100:02d}"
        folds.append(Fold(label, start, start, pd.Timestamp(year + 1, SEASON_START_MONTH, 1)))
    return folds


def _compute_drawdown(profit_curve: list[float]) -> float:
    if not profit_curve:
        return 0.0
    peak = profit_curve[0]
    max_dd = 0.0
    for value in profit_curve:
        if value > peak:
            peak = value
        dd = peak - value
        if dd > max_dd:
            max_dd = dd
    return max_dd


def _compute_max_streak(results: list[bool], target: bool) -> int:
    if not results:
        return 0
    max_streak = 0
    current = 0
    for r in results:
        if r == target:
            current += 1
            if current > max_streak:
                max_streak = current
        else:
            current = 0
    return max_streak


HOME, DRAW, AWAY = 0, 1, 2  # target_1x2 encoding (features.RESULT_MAP)


def baseline_accuracies(test: pd.DataFrame) -> dict:
    """Accuracy of two naive 1x2 pickers: always home, and home iff elo_diff > 0.

    The ELO picker abstains where elo_diff is unknown (None if it never picks).
    """
    actual = test["target_1x2"].to_numpy()
    elo_diff = test["elo_diff"].to_numpy(dtype=float)
    known = ~np.isnan(elo_diff)
    elo_pick = np.where(elo_diff[known] > 0, HOME, AWAY)
    return {
        "always_home": float(np.mean(actual == HOME)),
        "elo_only": float(np.mean(actual[known] == elo_pick)) if known.any() else None,
    }


def accuracy_by_division(
    test: pd.DataFrame, y_true: np.ndarray, y_pred: np.ndarray
) -> dict[str, float]:
    hits = pd.Series(np.asarray(y_true) == np.asarray(y_pred), index=test.index)
    return {div: float(v) for div, v in hits.groupby(test["division"]).mean().items()}


def _outcome_metrics(test: pd.DataFrame, y_pred: np.ndarray, y_proba: np.ndarray) -> dict:
    """1x2-only report: share of draws predicted, naive baselines and betting ROI."""
    baselines = baseline_accuracies(test)
    metrics = {
        "draw_pct": float(np.mean(y_pred == DRAW)),
        "baseline_always_home": baselines["always_home"],
        "baseline_elo_only": baselines["elo_only"],
    }
    if "odd_home" in test.columns:
        odds_df = test[ODD_COLS].reset_index(drop=True)
        metrics.update(simulate_roi(y_proba, test["target_1x2"].to_numpy(), odds_df))
    return metrics


def evaluate_fold(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    target: str,
    feature_cols: list[str],
) -> dict:
    params = {**BASE_PARAMS, **TARGETS[target]}
    label = f"target_{target}"
    train = labelled_rows(train_df, target)
    test = labelled_rows(test_df, target)
    model = fit_classifier(train, target, feature_cols, params)

    x_test = test[feature_cols]
    y_test = test[label]
    y_pred = model.predict(x_test)
    y_proba = model.predict_proba(x_test)

    metrics = {
        "accuracy": float(accuracy_score(y_test, y_pred)),
        "log_loss": float(log_loss(y_test, y_proba, labels=model.classes_)),
        "n_test": int(len(y_test)),
        "n_train": int(len(train)),
    }

    if "division" in test.columns:
        metrics["accuracy_by_division"] = accuracy_by_division(test, y_test, y_pred)

    if target == "1x2":
        metrics.update(_outcome_metrics(test, y_pred, y_proba))
    else:
        metrics["brier_score"] = float(brier_score_loss(y_test, y_proba[:, 1], pos_label=1))

    return metrics


ODD_COLS = ["odd_home", "odd_draw", "odd_away"]  # in target_1x2 order


def _usable_odd(odd) -> bool:
    return not pd.isna(odd) and odd > 1.0


def _fair_market(row_odds: pd.Series) -> list[tuple[int, float, float]]:
    """(outcome, odd, vig-free probability) per usable odd; none if fewer than two."""
    valid = [
        (cls_idx, row_odds[col])
        for cls_idx, col in enumerate(ODD_COLS)
        if _usable_odd(row_odds[col])
    ]
    if len(valid) < 2:
        return []
    fair = remove_vig([odd for _, odd in valid])
    return [(cls_idx, odd, p) for (cls_idx, odd), p in zip(valid, fair)]


def _value_bets(
    probs: np.ndarray, actuals: np.ndarray, odds: pd.DataFrame, threshold: float
) -> list[tuple[float, float, bool]]:
    """(odd, edge, won) for every outcome the model rates > threshold above the fair price."""
    bets = []
    for i in range(len(actuals)):
        for cls_idx, odd, implied in _fair_market(odds.iloc[i]):
            edge = probs[i][cls_idx] - implied
            if edge > threshold:
                bets.append((odd, edge, actuals[i] == cls_idx))
    return bets


def _flat_profit_curve(bets: list[tuple[float, float, bool]]) -> list[float]:
    """Cumulative profit of 1-unit stakes, one point per bet."""
    return list(accumulate(odd - 1.0 if won else -1.0 for odd, _, won in bets))


def _kelly_profit(bets: list[tuple[float, float, bool]], bankroll: float = 100.0) -> float:
    """Profit of quarter-Kelly stakes compounding on bankroll."""
    profit = 0.0
    for odd, edge, won in bets:
        stake = bankroll * max(0.0, 0.25 * (edge / (odd - 1.0)))
        delta = stake * (odd - 1.0) if won else -stake
        profit += delta
        bankroll += delta
    return profit


def simulate_roi(
    probs: np.ndarray,
    actuals: np.ndarray,
    odds: pd.DataFrame,
    threshold: float = 0.08,
) -> dict:
    bets = _value_bets(probs, actuals, odds, threshold)
    profit_curve = _flat_profit_curve(bets)
    roi_pct = (profit_curve[-1] / len(bets) * 100) if bets else 0.0
    return {
        "roi_pct": round(roi_pct, 2),
        "n_bets": len(bets),
        "max_drawdown": round(_compute_drawdown(profit_curve), 4),
        "max_losing_streak": _compute_max_streak([won for _, _, won in bets], False),
        "profit_curve": profit_curve,
        "kelly_roi_pct": round(_kelly_profit(bets) / 100.0 * 100, 2),
    }


def walk_forward_backtest(
    df: pd.DataFrame,
    target: str,
    variant: str,
    feature_cols: list[str],
    output_path: Path | None = None,
) -> dict:
    df = df.copy()
    df["match_date"] = pd.to_datetime(df["match_date"])

    folds_results = []
    for i, fold in enumerate(season_folds(df), 1):
        train = labelled_rows(df[df["match_date"] < fold.train_end], target)
        test = labelled_rows(
            df[(df["match_date"] >= fold.test_start) & (df["match_date"] < fold.test_end)], target
        )
        if len(train) < 50 or len(test) < 10:
            logger.warning("Fold %d skipped: train=%d, test=%d", i, len(train), len(test))
            continue

        fold_metrics = evaluate_fold(train, test, target, feature_cols)
        fold_metrics["fold"] = i
        fold_metrics["train_end"] = fold.train_end.strftime("%Y-%m-%d")
        fold_metrics["test_season"] = fold.label
        folds_results.append(fold_metrics)
        logger.info("Fold %d (%s): accuracy=%.3f", i, fold.label, fold_metrics["accuracy"])

    result = {"folds": folds_results, **_summarize(folds_results)}
    if output_path:
        _merge_into_json(output_path, f"{variant}_{target}", result)
    return result


# Fold metric -> decimals of its cross-fold mean. ROI means need every fold to have ROI.
_MEAN_DECIMALS = {"accuracy": 4, "log_loss": 4}
_ROI_MEAN_DECIMALS = {"roi_pct": 2, "max_drawdown": 4, "max_losing_streak": 2, "kelly_roi_pct": 2}


def _summarize(folds: list[dict]) -> dict:
    if not folds:
        return {}
    decimals = dict(_MEAN_DECIMALS)
    if all("roi_pct" in f for f in folds):
        decimals.update(_ROI_MEAN_DECIMALS)
    return {
        f"mean_{key}": round(float(np.mean([f[key] for f in folds])), places)
        for key, places in decimals.items()
    }


def _merge_into_json(path: Path, key: str, value: dict) -> None:
    existing = json.loads(path.read_text()) if path.exists() else {}
    existing[key] = value
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(existing, indent=2))
