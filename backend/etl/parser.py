import csv
import io
from datetime import datetime

# football-data.co.uk codes loaded by the CSV path. Never "EC": there it is the
# English National League, while in this project EC is the Champions League.
CSV_DIVISIONS = ("E0", "SP1", "D1", "I1", "F1")

# football-data.co.uk column -> matches column. The odds columns are the ones the
# retired xgabora dataset used (Avg*, Max*, AHh, B365AH*), checked row by row.
# Columns the source lacks (home_elo, form) are absent, so the loader leaves them alone.
FOOTBALL_DATA_TO_FIELD = {
    "Div": "division",
    "Date": "match_date",
    "Time": "match_time",
    "HomeTeam": "home_team",
    "AwayTeam": "away_team",
    "FTHG": "ft_home_goals",
    "FTAG": "ft_away_goals",
    "FTR": "ft_result",
    "HTHG": "ht_home_goals",
    "HTAG": "ht_away_goals",
    "HTR": "ht_result",
    "HS": "home_shots",
    "AS": "away_shots",
    "HST": "home_shots_target",
    "AST": "away_shots_target",
    "HF": "home_fouls",
    "AF": "away_fouls",
    "HC": "home_corners",
    "AC": "away_corners",
    "HY": "home_yellow",
    "AY": "away_yellow",
    "HR": "home_red",
    "AR": "away_red",
    "AvgH": "odd_home",
    "AvgD": "odd_draw",
    "AvgA": "odd_away",
    "MaxH": "odd_max_home",
    "MaxD": "odd_max_draw",
    "MaxA": "odd_max_away",
    "Avg>2.5": "odd_over25",
    "Avg<2.5": "odd_under25",
    "Max>2.5": "odd_max_over25",
    "Max<2.5": "odd_max_under25",
    "AHh": "odd_handi_size",
    "B365AHH": "odd_handi_home",
    "B365AHA": "odd_handi_away",
}

TEXT_FIELDS = {"division", "home_team", "away_team", "ft_result", "ht_result"}
INT_FIELDS = {
    "ft_home_goals",
    "ft_away_goals",
    "ht_home_goals",
    "ht_away_goals",
    "home_shots",
    "away_shots",
    "home_shots_target",
    "away_shots_target",
    "home_fouls",
    "away_fouls",
    "home_corners",
    "away_corners",
    "home_yellow",
    "away_yellow",
    "home_red",
    "away_red",
}


def _parse_value(raw: str | None, field: str) -> str | int | float | None:
    stripped = (raw or "").strip()
    if not stripped:
        return None
    if field == "match_date":
        return datetime.strptime(stripped, "%d/%m/%Y").strftime("%Y-%m-%d")
    if field == "match_time":
        return f"{stripped}:00"
    if field in TEXT_FIELDS:
        return stripped
    if field in INT_FIELDS:
        return int(float(stripped))
    return float(stripped)


def parse_football_data_csv(text: str) -> list[dict]:
    """Parse one football-data.co.uk season file into `matches` rows (None = empty cell)."""
    rows = []
    for raw in csv.DictReader(io.StringIO(text)):
        if (raw.get("Div") or "").strip() not in CSV_DIVISIONS:
            continue
        rows.append(
            {
                field: _parse_value(raw.get(column), field)
                for column, field in FOOTBALL_DATA_TO_FIELD.items()
            }
        )
    return rows
