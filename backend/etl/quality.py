import pandas as pd


def same_day_duplicates(matches: pd.DataFrame) -> list[tuple]:
    """Opponents facing two differently named teams in one division on one day.

    A club cannot play twice a day, so this signals one club under two names.
    """
    found = []
    for side, other in (("home_team", "away_team"), ("away_team", "home_team")):
        groups = matches.groupby(["division", "match_date", other])[side]
        for (division, match_date, opponent), names in groups:
            if names.nunique() > 1:
                found.append((division, str(match_date), opponent, tuple(sorted(names.unique()))))
    return sorted(found)


def unseen_teams(current: pd.DataFrame, history: pd.DataFrame) -> list[str]:
    """Team names in the current matches that never appear in the history."""
    known = set(history["home_team"]) | set(history["away_team"])
    names = set(current["home_team"]) | set(current["away_team"])
    return sorted(names - known)
