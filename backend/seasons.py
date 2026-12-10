from datetime import date

SEASON_START_MONTH = 7  # a season runs Jul 1 -> Jun 30


def season_start_year(day: date) -> int:
    """A season is named by the year it starts (2026/27 -> 2026). Accepts pd.Timestamp too."""
    return day.year if day.month >= SEASON_START_MONTH else day.year - 1
