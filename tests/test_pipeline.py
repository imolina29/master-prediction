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
        if division == "D1" and season == 2025:
            raise _not_found(division, season)
        return FIXTURE_TEXT

    result, _, _ = _run(download)

    assert result["failed"] == ["D1 2025"]
    assert result["loaded"] == 27


def test_current_season_404_is_season_not_started_when_previous_loaded():
    """Jul-Aug: the new season's file is not published yet."""

    def download(division, season):
        if season == 2026:
            raise _not_found(division, season)
        return FIXTURE_TEXT

    result, _, _ = _run(download)

    assert result["failed"] == []
    assert result["loaded"] == 15


def test_current_season_404_fails_when_previous_season_also_failed():
    def download(division, season):
        if division == "E0":
            raise _not_found(division, season)
        return FIXTURE_TEXT

    result, _, _ = _run(download)

    assert result["failed"] == ["E0 2025", "E0 2026"]


def test_previous_season_404_fails():
    def download(division, season):
        if division == "I1" and season == 2025:
            raise _not_found(division, season)
        return FIXTURE_TEXT

    result, _, _ = _run(download)

    assert result["failed"] == ["I1 2025"]


def test_current_season_server_error_fails():
    def download(division, season):
        if division == "F1" and season == 2026:
            request = httpx.Request("GET", "https://example.test")
            raise httpx.HTTPStatusError("503", request=request, response=httpx.Response(503))
        return FIXTURE_TEXT

    result, _, _ = _run(download)

    assert result["failed"] == ["F1 2026"]


def test_current_season_connection_error_fails():
    def download(division, season):
        if division == "SP1" and season == 2026:
            raise httpx.ConnectError("DNS")
        return FIXTURE_TEXT

    result, _, _ = _run(download)

    assert result["failed"] == ["SP1 2026"]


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
