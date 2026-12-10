"""Honest walk-forward backtest report (read-only: never writes to Supabase).

Builds match features exactly like scripts/run_training.py, runs the
backtest for every variant x target and writes data/backtest_report.json.

Usage: PYTHONPATH=. python scripts/run_backtest_report.py
"""

import json
import logging
from pathlib import Path

import pandas as pd

from backend.ml.config import BASE_FEATURES, PREMIUM_FEATURES, PROJECT_ROOT, TARGETS
from backend.ml.evaluate import walk_forward_backtest

logger = logging.getLogger(__name__)

REPORT_PATH = PROJECT_ROOT / "data" / "backtest_report.json"
MIN_PREMIUM_ROWS = 100  # same threshold as run_training.py

Variants = dict[str, tuple[pd.DataFrame, list[str]]]


def run_report(variants: Variants, output_path: Path) -> dict:
    """Backtest each variant on every target and write the whole report to output_path."""
    report = {
        f"{name}_{target}": walk_forward_backtest(df, target, name, features)
        for name, (df, features) in variants.items()
        for target in TARGETS
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2))
    return report


def _pct(value) -> str:
    return "-" if value is None else f"{value * 100:.1f}"


def _row(model: str, fold: dict) -> str:
    return (
        f"{model:<16}{fold['test_season']:<9}{fold['n_test']:>6}"
        f"{_pct(fold['accuracy']):>8}{fold['log_loss']:>9.3f}"
        f"{_pct(fold.get('draw_pct')):>8}"
        f"{_pct(fold.get('baseline_always_home')):>8}"
        f"{_pct(fold.get('baseline_elo_only')):>8}"
    )


def format_table(report: dict) -> str:
    header = (
        f"{'model':<16}{'season':<9}{'n':>6}{'acc%':>8}{'logloss':>9}"
        f"{'draw%':>8}{'home%':>8}{'elo%':>8}"
    )
    rows = [_row(model, fold) for model, data in report.items() for fold in data["folds"]]
    return "\n".join([header, "-" * len(header), *rows])


def build_variants(team_features: pd.DataFrame, matches: pd.DataFrame) -> Variants:
    """Same frames as scripts/run_training.py: base = all rows, premium = rows with xG."""
    from backend.ml.features import build_match_features

    match_df = build_match_features(team_features, matches)
    has_xg = match_df["home_xg_for_avg"].notna() & match_df["away_xg_for_avg"].notna()
    variants: Variants = {"base": (match_df, BASE_FEATURES)}
    if has_xg.sum() > MIN_PREMIUM_ROWS:
        variants["premium"] = (match_df[has_xg].copy(), PREMIUM_FEATURES)
    return variants


def main() -> None:
    from backend.db.client import get_supabase
    from backend.db.helpers import fetch_all
    from backend.ml.config import FEATURES_PATH

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    team_features = pd.read_parquet(FEATURES_PATH)
    matches = pd.DataFrame(fetch_all(get_supabase(), "matches"))
    logger.info("Loaded %d team-feature rows, %d matches", len(team_features), len(matches))

    report = run_report(build_variants(team_features, matches), REPORT_PATH)
    print(format_table(report))
    logger.info("Report written to %s", REPORT_PATH)


if __name__ == "__main__":
    main()
