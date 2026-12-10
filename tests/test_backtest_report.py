import json

import numpy as np
import pandas as pd

from backend.ml.config import BASE_FEATURES, MIN_PREMIUM_ROWS, PREMIUM_FEATURES
from scripts.run_backtest_report import build_variants, format_table, run_report
from tests.test_ml_evaluate import _make_multiyear_data


def test_run_report_writes_every_variant_and_target(tmp_path):
    df = _make_multiyear_data(n_per_year=60)
    out = tmp_path / "report.json"
    report = run_report({"base": (df, BASE_FEATURES)}, out)
    assert set(report) == {"base_1x2", "base_over25", "base_btts"}
    assert json.loads(out.read_text()) == report
    assert report["base_1x2"]["folds"][-1]["test_season"] == "2024/25"


def test_run_report_overwrites_previous_report(tmp_path):
    out = tmp_path / "report.json"
    out.write_text(json.dumps({"stale_model": {}}))
    df = _make_multiyear_data(n_per_year=60)
    run_report({"base": (df, BASE_FEATURES)}, out)
    assert "stale_model" not in json.loads(out.read_text())


def test_format_table_shows_one_row_per_fold_with_baselines():
    report = {
        "base_1x2": {
            "folds": [
                {
                    "test_season": "2024/25",
                    "n_test": 1500,
                    "accuracy": 0.512,
                    "log_loss": 0.998,
                    "draw_pct": 0.04,
                    "baseline_always_home": 0.44,
                    "baseline_elo_only": 0.49,
                }
            ]
        },
        "base_over25": {
            "folds": [
                {"test_season": "2024/25", "n_test": 1500, "accuracy": 0.55, "log_loss": 0.68}
            ]
        },
    }
    table = format_table(report)
    lines = table.splitlines()
    row_1x2 = next(line for line in lines if line.startswith("base_1x2"))
    assert "2024/25" in row_1x2
    assert "51.2" in row_1x2
    assert "0.998" in row_1x2
    assert "4.0" in row_1x2
    assert "44.0" in row_1x2
    assert "49.0" in row_1x2
    row_over = next(line for line in lines if line.startswith("base_over25"))
    assert "55.0" in row_over


def _frame_with_xg(n_xg: int, n_half: int, n_none: int) -> pd.DataFrame:
    xg = [(1.2, 0.9)] * n_xg + [(1.2, np.nan)] * n_half + [(np.nan, np.nan)] * n_none
    return pd.DataFrame(xg, columns=["home_xg_for_avg", "away_xg_for_avg"])


def test_build_variants_premium_is_rows_with_xg_for_both_teams(monkeypatch):
    frame = _frame_with_xg(n_xg=150, n_half=20, n_none=30)
    monkeypatch.setattr("backend.ml.features.build_match_features", lambda tf, m: frame)
    variants = build_variants(pd.DataFrame(), pd.DataFrame())
    base_df, base_features = variants["base"]
    premium_df, premium_features = variants["premium"]
    assert len(base_df) == 200 and base_features == BASE_FEATURES
    assert len(premium_df) == 150 and premium_features == PREMIUM_FEATURES
    assert premium_df.notna().all().all()


def test_build_variants_drops_premium_with_too_few_xg_rows(monkeypatch):
    frame = _frame_with_xg(n_xg=MIN_PREMIUM_ROWS, n_half=0, n_none=50)
    monkeypatch.setattr("backend.ml.features.build_match_features", lambda tf, m: frame)
    assert set(build_variants(pd.DataFrame(), pd.DataFrame())) == {"base"}
