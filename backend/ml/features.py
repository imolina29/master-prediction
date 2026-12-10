import logging

import pandas as pd

logger = logging.getLogger(__name__)

RESULT_MAP = {"H": 0, "D": 1, "A": 2}

_TEAM_ROLLING_COLS = [
    "goals_scored_avg",
    "goals_conceded_avg",
    "shots_target_avg",
    "corners_avg",
    "win_rate",
    "draw_rate",
    "btts_rate",
    "over25_rate",
    "xg_for_avg",
    "xg_against_avg",
    "xg_diff_avg",
    "xg_overperformance",
    "goals_scored_avg_3",
    "goals_conceded_avg_3",
    "win_rate_3",
    "goals_scored_avg_10",
    "goals_conceded_avg_10",
    "win_rate_10",
    "rest_days",
    "venue_win_rate",
    "venue_goals_avg",
    "league_pos",
    "h2h_win_rate",
    "h2h_avg_goals",
    "h2h_matches",
]

_MATCH_MERGE_COLS = [
    "home_elo",
    "away_elo",
    "odd_home",
    "odd_draw",
    "odd_away",
    "odd_over25",
    "odd_under25",
    "ft_home_goals",
    "ft_away_goals",
    "ft_result",
]


def build_match_features(team_features: pd.DataFrame, matches: pd.DataFrame) -> pd.DataFrame:
    """Join home+away team-level rows into a single match row, then merge Elo and odds.

    Args:
        team_features: DataFrame with two rows per match (one home, one away).
        matches: DataFrame with match-level data from Supabase (Elo, odds, results).

    Returns:
        DataFrame with one row per match containing prefixed home/away rolling
        features, Elo columns, odds columns, elo_diff, and target columns.
    """
    team_features = team_features.copy()
    matches = matches.copy()

    team_features["match_date"] = pd.to_datetime(team_features["match_date"])
    matches["match_date"] = pd.to_datetime(matches["match_date"])

    home = team_features[team_features["venue"] == "home"].copy()
    away = team_features[team_features["venue"] == "away"].copy()

    home_rename = {col: f"home_{col}" for col in _TEAM_ROLLING_COLS}
    away_rename = {col: f"away_{col}" for col in _TEAM_ROLLING_COLS}
    home = home.rename(columns=home_rename)
    away = away.rename(columns=away_rename)

    home_cols = ["division", "match_date", "team", "opponent"] + list(home_rename.values())
    away_cols = ["division", "match_date", "team", "opponent"] + list(away_rename.values())
    home = home[[c for c in home_cols if c in home.columns]]
    away = away[[c for c in away_cols if c in away.columns]]

    # Join: home.team == away.opponent AND home.opponent == away.team
    # (same division + match_date)
    merged = home.merge(
        away,
        left_on=["division", "match_date", "team", "opponent"],
        right_on=["division", "match_date", "opponent", "team"],
        suffixes=("", "_drop"),
    )

    # Drop duplicate key columns introduced by the merge
    drop_cols = [c for c in merged.columns if c.endswith("_drop")]
    merged = merged.drop(columns=drop_cols, errors="ignore")

    merged = merged.rename(columns={"team": "home_team", "opponent": "away_team"})

    # Merge match-level data (Elo, odds, goals, result) from the matches DataFrame
    available_match_cols = ["division", "match_date", "home_team", "away_team"] + [
        c for c in _MATCH_MERGE_COLS if c in matches.columns
    ]
    merged = merged.merge(
        matches[available_match_cols],
        on=["division", "match_date", "home_team", "away_team"],
        how="left",
    )

    merged["elo_diff"] = merged["home_elo"] - merged["away_elo"]
    merged["league_pos_diff"] = merged["home_league_pos"] - merged["away_league_pos"]

    merged = add_trend_features(merged)
    merged = _add_targets(merged)

    logger.info("Built %d match-level feature rows", len(merged))
    return merged


def add_trend_features(df: pd.DataFrame) -> pd.DataFrame:
    """Short (3) vs long (10) window form per side. Used by training AND serving.

    form_trend = win_rate_3 - win_rate_10
    goal_diff_trend = (scored_3 - conceded_3) - (scored_10 - conceded_10)
    """
    trends = {}
    for side in ("home", "away"):
        p = f"{side}_"
        trends[f"{p}form_trend"] = df[f"{p}win_rate_3"] - df[f"{p}win_rate_10"]
        trends[f"{p}goal_diff_trend"] = (
            df[f"{p}goals_scored_avg_3"] - df[f"{p}goals_conceded_avg_3"]
        ) - (df[f"{p}goals_scored_avg_10"] - df[f"{p}goals_conceded_avg_10"])
    return df.assign(**trends)


def _add_targets(df: pd.DataFrame) -> pd.DataFrame:
    """Targets come from the final score; an unplayed match has none (NaN), never 0."""
    home, away = df["ft_home_goals"], df["ft_away_goals"]
    played = home.notna() & away.notna()
    return df.assign(
        target_1x2=df["ft_result"].map(RESULT_MAP),
        target_over25=((home + away) > 2.5).astype(float).where(played),
        target_btts=((home > 0) & (away > 0)).astype(float).where(played),
    )
