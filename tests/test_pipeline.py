from datetime import date
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from backend.etl.pipeline import run_pipeline
from scripts.run_etl import main

FIXTURE_TEXT = (
    (Path(__file__).parent / "fixtures" / "football_data_sp1_2627.csv")
    .read_bytes()
    .decode("utf-8-sig")
)
TODAY = date(2026, 12, 13)


def _not_found(division: str, season: int) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", f"https://example.test/{season}/{division}.csv")
    return httpx.HTTPStatusError("404", request=request, response=httpx.Response(404))


def _run(download):
    with (
        patch("backend.etl.pipeline.download_season_csv", side_effect=download) as get,
        patch("backend.etl.pipeline.load_matches", side_effect=lambda rows, **_: len(rows)) as load,
    ):
        result = run_pipeline(today=TODAY)
    return result, get, load


def test_fetches_previous_and_current_season_of_each_league_and_loads_them():
    result, get, load = _run(lambda division, season: FIXTURE_TEXT)

    fetched = {call.args for call in get.call_args_list}
    assert fetched == {(d, s) for d in ("E0", "SP1", "D1", "I1", "F1") for s in (2025, 2026)}
    assert result == {"parsed": 30, "loaded": 30, "failed": []}
    load.assert_called_once()


def test_a_failed_division_is_reported_and_the_rest_still_load():
    def download(division, season):
        if division == "D1" and season == 2026:
            raise _not_found(division, season)
        return FIXTURE_TEXT

    result, _, _ = _run(download)

    assert result["failed"] == ["D1 2026"]
    assert result["loaded"] == 27


def _main(result):
    with patch("backend.etl.pipeline.run_pipeline", return_value=result):
        main()


def test_run_etl_exits_non_zero_when_a_division_failed():
    with pytest.raises(SystemExit) as exc:
        _main({"parsed": 27, "loaded": 27, "failed": ["D1 2026"]})
    assert exc.value.code != 0


def test_run_etl_exits_non_zero_when_nothing_loaded():
    with pytest.raises(SystemExit) as exc:
        _main({"parsed": 0, "loaded": 0, "failed": []})
    assert exc.value.code != 0


def test_run_etl_succeeds_when_every_division_loaded():
    _main({"parsed": 30, "loaded": 30, "failed": []})
