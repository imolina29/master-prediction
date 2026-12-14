import json

import pytest

import webapp.data
from webapp.pages import calibracion


@pytest.fixture
def supabase_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(webapp.data, "get_supabase_client", lambda: calls.append(1))
    return calls


def test_load_results_reads_the_committed_backtest_json(monkeypatch, tmp_path, supabase_calls):
    path = tmp_path / "backtest_results.json"
    path.write_text(json.dumps({"base_1x2": {"mean_accuracy": 0.5}}))
    monkeypatch.setattr(calibracion, "BACKTEST_PATH", path)
    assert calibracion._load_results() == {"base_1x2": {"mean_accuracy": 0.5}}
    assert supabase_calls == []


def test_load_results_is_empty_without_the_json(monkeypatch, tmp_path, supabase_calls):
    monkeypatch.setattr(calibracion, "BACKTEST_PATH", tmp_path / "missing.json")
    assert calibracion._load_results() == {}
    assert supabase_calls == []
