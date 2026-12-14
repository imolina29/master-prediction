import json
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest

import scripts.run_training as run_training
from backend.ml.config import MIN_PREMIUM_ROWS


@pytest.fixture
def pipeline(monkeypatch, tmp_path):
    """Stub I/O around run_training.main; return what it trained, backtested and wrote."""
    seen = {"backtests": [], "trained": None}
    client = MagicMock()
    results_path = tmp_path / "backtest_results.json"

    def fake_backtest(df, target, variant, features, output_path):
        seen["backtests"].append((variant, target, len(df)))
        data = json.loads(output_path.read_text()) if output_path.exists() else {}
        data[f"{variant}_{target}"] = {"mean_accuracy": 0.5}
        output_path.write_text(json.dumps(data))

    monkeypatch.setattr("backend.ml.config.BACKTEST_RESULTS_PATH", results_path)
    monkeypatch.setattr("backend.db.client.get_supabase", lambda: client)
    monkeypatch.setattr("backend.db.helpers.fetch_all", lambda c, table: [])
    monkeypatch.setattr(pd, "read_parquet", lambda path: pd.DataFrame())
    monkeypatch.setattr(
        "backend.ml.train.train_all",
        lambda base, premium: seen.update(trained=(len(base), len(premium))),
    )
    monkeypatch.setattr("backend.ml.evaluate.walk_forward_backtest", fake_backtest)

    def run(n_xg: int, n_without: int) -> dict:
        xg = [(1.0, 1.0)] * n_xg + [(np.nan, np.nan)] * n_without
        frame = pd.DataFrame(xg, columns=["home_xg_for_avg", "away_xg_for_avg"])
        monkeypatch.setattr("backend.ml.features.build_match_features", lambda tf, m: frame)
        run_training.main()
        seen["written"] = set(json.loads(results_path.read_text()))
        seen["tables_touched"] = [c.args[0] for c in client.table.call_args_list]
        return seen

    return run


def test_main_trains_and_backtests_base_and_premium(pipeline):
    seen = pipeline(n_xg=MIN_PREMIUM_ROWS + 1, n_without=50)
    assert seen["trained"] == (MIN_PREMIUM_ROWS + 51, MIN_PREMIUM_ROWS + 1)
    variants = {(v, n) for v, _, n in seen["backtests"]}
    assert variants == {("base", MIN_PREMIUM_ROWS + 51), ("premium", MIN_PREMIUM_ROWS + 1)}
    assert len(seen["written"]) == 6
    assert seen["tables_touched"] == []


def test_main_skips_premium_backtest_with_too_few_xg_rows(pipeline):
    seen = pipeline(n_xg=MIN_PREMIUM_ROWS, n_without=50)
    assert {v for v, _, _ in seen["backtests"]} == {"base"}
    assert seen["written"] == {"base_1x2", "base_over25", "base_btts"}
