from collections.abc import Callable
from dataclasses import dataclass, field

KEY = ("division", "match_date", "home_team", "away_team")
_NEVER_FILLED = {"id", *KEY}


@dataclass
class AliasMergePlan:
    renames: list[tuple[int, dict]] = field(default_factory=list)
    fills: list[tuple[int, dict]] = field(default_factory=list)
    deletes: list[int] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not (self.renames or self.fills or self.deletes)


def _canonical_key(row: dict, normalize: Callable[[str], str]) -> tuple:
    return (
        row["division"],
        str(row["match_date"]),
        normalize(row["home_team"]),
        normalize(row["away_team"]),
    )


def _gaps_filled_by(target: dict, source: dict) -> dict:
    return {
        col: val
        for col, val in source.items()
        if col not in _NEVER_FILLED and val is not None and target.get(col) is None
    }


def plan_alias_merge(rows: list[dict], normalize: Callable[[str], str]) -> AliasMergePlan:
    """Plan how to fold rows stored under alias team names into canonical rows."""
    canonical = {}
    aliased = []
    for row in rows:
        key = _canonical_key(row, normalize)
        if key == (row["division"], str(row["match_date"]), row["home_team"], row["away_team"]):
            canonical[key] = row
        else:
            aliased.append((key, row))

    plan = AliasMergePlan()
    for key, row in aliased:
        twin = canonical.get(key)
        if twin is None:
            plan.renames.append((row["id"], {"home_team": key[2], "away_team": key[3]}))
            canonical[key] = {**row, "home_team": key[2], "away_team": key[3]}
            continue
        gaps = _gaps_filled_by(twin, row)
        if gaps:
            plan.fills.append((twin["id"], gaps))
            twin.update(gaps)
        plan.deletes.append(row["id"])
    return plan
