from datetime import date
from unittest.mock import MagicMock, patch

import httpx
import pytest

from backend.etl.downloader import download_season_csv, season_csv_url, seasons_to_fetch


@pytest.mark.parametrize(
    "division, start_year, expected",
    [
        ("SP1", 2026, "https://football-data.co.uk/mmz4281/2627/SP1.csv"),
        ("E0", 2025, "https://football-data.co.uk/mmz4281/2526/E0.csv"),
        ("D1", 1999, "https://football-data.co.uk/mmz4281/9900/D1.csv"),
    ],
)
def test_season_csv_url_names_the_season_by_two_digit_years(division, start_year, expected):
    assert season_csv_url(division, start_year) == expected


@pytest.mark.parametrize(
    "today, expected",
    [
        (date(2026, 12, 13), (2025, 2026)),
        (date(2026, 7, 1), (2025, 2026)),
        (date(2026, 6, 30), (2024, 2025)),
    ],
)
def test_seasons_to_fetch_are_previous_and_current(today, expected):
    assert seasons_to_fetch(today) == expected


def test_download_season_csv_strips_the_byte_order_mark():
    response = MagicMock(content="﻿Div,Date\nSP1,15/08/2026\n".encode())
    with patch("backend.etl.downloader.get_with_retry", return_value=response) as get:
        text = download_season_csv("SP1", 2026)

    get.assert_called_once()
    assert get.call_args.args[0] == "https://football-data.co.uk/mmz4281/2627/SP1.csv"
    assert text.startswith("Div,Date")
    assert get.call_args.kwargs["follow_redirects"] is True


def test_download_season_csv_raises_when_the_file_is_missing():
    request = httpx.Request("GET", "https://example.test")
    error = httpx.HTTPStatusError(
        "404", request=request, response=httpx.Response(404, request=request)
    )
    with patch("backend.etl.downloader.get_with_retry", side_effect=error):
        with pytest.raises(httpx.HTTPStatusError):
            download_season_csv("SP1", 2026)
