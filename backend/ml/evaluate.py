import json
import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss
from xgboost import XGBClassifier

from backend.betting.value import remove_vig
from backend.ml.config import BASE_PARAMS, TARGETS

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Fold:
    """One walk-forward fold: train on everything before train_end, test on one season."""

    label: str
    train_end: pd.Timestamp
    test_start: pd.Timestamp
    test_end: pd.Timestamp


def _season_start_year(date: pd.Timestamp) -> int:
    """A season runs Jul 1 -> Jun 30 and is named by the year it starts."""
    return date.year if date.month >= 7 else date.year - 1


def season_folds(df: pd.DataFrame, first_test_season: int = 2019) -> list[Fold]:
    """One fold per season from first_test_season up to the latest season present in df."""
    last_season = _season_start_year(pd.to_datetime(df["match_date"]).max())
    folds = []
    for year in range(first_test_season, last_season + 1):
        start = pd.Timestamp(year, 7, 1)
        label = f"{year}/{(year + 1) % 100:02d}"
        folds.append(Fold(label, start, start, pd.Timestamp(year + 1, 7, 1)))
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


def _valid_rows(df: pd.DataFrame, label: str, feature_cols: list[str]) -> pd.DataFrame:
    mask = df[label].notna() & df[feature_cols].notna().all(axis=1)
    return df[mask]


def temporal_holdout(df: pd.DataFrame, frac: float = 0.1) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split df by date: the latest ~frac of matches (whole days) become the holdout."""
    ordered = df.sort_values("match_date", kind="stable")
    cutoff = ordered["match_date"].iloc[int(len(ordered) * (1 - frac))]
    return ordered[ordered["match_date"] < cutoff], ordered[ordered["match_date"] >= cutoff]


def evaluate_fold(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    target: str,
    feature_cols: list[str],
) -> dict:
    target_cfg = TARGETS[target]
    params = {**BASE_PARAMS, **target_cfg}

    label = f"target_{target}"
    train = _valid_rows(train_df, label, feature_cols)
    test = _valid_rows(test_df, label, feature_cols)
    fit, early = temporal_holdout(train)

    model = XGBClassifier(**params, early_stopping_rounds=20)
    model.fit(
        fit[feature_cols],
        fit[label].astype(int),
        eval_set=[(early[feature_cols], early[label].astype(int))],
        verbose=False,
    )

    x_test = test[feature_cols]
    y_test = test[label].astype(int)
    y_pred = model.predict(x_test)
    y_proba = model.predict_proba(x_test)

    metrics = {
        "accuracy": float(accuracy_score(y_test, y_pred)),
        "log_loss": float(log_loss(y_test, y_proba)),
        "n_test": int(len(y_test)),
        "n_train": int(len(train)),
        "n_early_stop": int(len(early)),
    }

    if target != "1x2":
        metrics["brier_score"] = float(brier_score_loss(y_test, y_proba[:, 1]))

    if target == "1x2" and "odd_home" in test_df.columns:
        odds_df = test[["odd_home", "odd_draw", "odd_away"]].reset_index(drop=True)
        roi = simulate_roi(y_proba, y_test.values, odds_df)
        metrics.update(roi)

    return metrics


def simulate_roi(
    probs: np.ndarray,
    actuals: np.ndarray,
    odds: pd.DataFrame,
    threshold: float = 0.08,
) -> dict:
    total_bets = 0
    total_profit = 0.0
    profit_curve: list[float] = []
    win_results: list[bool] = []
    kelly_bankroll = 100.0
    kelly_profit = 0.0

    odd_cols = ["odd_home", "odd_draw", "odd_away"]
    for i in range(len(actuals)):
        row_odds = odds.iloc[i]
        valid = [
            (cls_idx, row_odds[col])
            for cls_idx, col in enumerate(odd_cols)
            if not pd.isna(row_odds[col]) and row_odds[col] > 1.0
        ]
        if len(valid) < 2:
            continue
        mkt_odds = [
            row_odds[col] for col in odd_cols if not pd.isna(row_odds[col]) and row_odds[col] > 1.0
        ]
        fair_probs = remove_vig(mkt_odds)
        fair_map = {cls_idx: fair_probs[j] for j, (cls_idx, _) in enumerate(valid)}
        for cls_idx, odd_val in valid:
            implied_prob = fair_map[cls_idx]
            model_prob = probs[i][cls_idx]
            edge = model_prob - implied_prob
            if edge > threshold:
                total_bets += 1
                won = actuals[i] == cls_idx
                win_results.append(won)
                if won:
                    total_profit += odd_val - 1.0
                else:
                    total_profit -= 1.0
                profit_curve.append(total_profit)

                kelly_f = max(0.0, 0.25 * (edge / (odd_val - 1.0)))
                kelly_stake = kelly_bankroll * kelly_f
                if won:
                    kelly_profit += kelly_stake * (odd_val - 1.0)
                    kelly_bankroll += kelly_stake * (odd_val - 1.0)
                else:
                    kelly_profit -= kelly_stake
                    kelly_bankroll -= kelly_stake

    roi_pct = (total_profit / total_bets * 100) if total_bets > 0 else 0.0
    kelly_roi_pct = (kelly_profit / 100.0 * 100) if total_bets > 0 else 0.0
    return {
        "roi_pct": round(roi_pct, 2),
        "n_bets": total_bets,
        "max_drawdown": round(_compute_drawdown(profit_curve), 4),
        "max_losing_streak": _compute_max_streak(win_results, False),
        "profit_curve": profit_curve,
        "kelly_roi_pct": round(kelly_roi_pct, 2),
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
        train = df[df["match_date"] < fold.train_end]
        test = df[(df["match_date"] >= fold.test_start) & (df["match_date"] < fold.test_end)]
        if len(train) < 50 or len(test) < 10:
            logger.warning("Fold %d skipped: train=%d, test=%d", i, len(train), len(test))
            continue

        fold_metrics = evaluate_fold(train, test, target, feature_cols)
        fold_metrics["fold"] = i
        fold_metrics["train_end"] = fold.train_end.strftime("%Y-%m-%d")
        fold_metrics["test_season"] = fold.label
        folds_results.append(fold_metrics)
        logger.info("Fold %d (%s): accuracy=%.3f", i, fold.label, fold_metrics["accuracy"])

    result = {"folds": folds_results}
    if folds_results:
        result["mean_accuracy"] = round(float(np.mean([f["accuracy"] for f in folds_results])), 4)
        result["mean_log_loss"] = round(float(np.mean([f["log_loss"] for f in folds_results])), 4)
        if all("roi_pct" in f for f in folds_results):
            result["mean_roi_pct"] = round(float(np.mean([f["roi_pct"] for f in folds_results])), 2)
            result["mean_max_drawdown"] = round(
                float(np.mean([f["max_drawdown"] for f in folds_results])), 4
            )
            result["mean_max_losing_streak"] = round(
                float(np.mean([f["max_losing_streak"] for f in folds_results])), 2
            )
            result["mean_kelly_roi_pct"] = round(
                float(np.mean([f["kelly_roi_pct"] for f in folds_results])), 2
            )

    if output_path:
        existing = {}
        if output_path.exists():
            with open(output_path) as f:
                existing = json.load(f)
        existing[f"{variant}_{target}"] = result
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w") as f:
            json.dump(existing, f, indent=2)

    return result
