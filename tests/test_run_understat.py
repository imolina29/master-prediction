from datetime import date
from unittest.mock import patch

import pytest

from scripts.run_understat import main


def _run(argv, result, today=date(2026, 12, 10)):
    with patch("backend.etl.understat.scrape_all", return_value=result) as scrape:
        main(argv, today=today)
    return scrape


def test_current_fetches_current_and_previous_season():
    scrape = _run(["--current"], {"scraped": 10, "loaded": 10, "failed": []})
    scrape.assert_called_once_with(start_season=2025, end_season=2026)


def test_exits_non_zero_when_nothing_loaded():
    with pytest.raises(SystemExit) as exc:
        _run(["--current"], {"scraped": 0, "loaded": 0, "failed": []})
    assert exc.value.code != 0


def test_exits_non_zero_when_any_league_season_failed():
    result = {"scraped": 10, "loaded": 10, "failed": [("EPL", 2026)]}
    with pytest.raises(SystemExit) as exc:
        _run(["--current"], result)
    assert exc.value.code != 0
