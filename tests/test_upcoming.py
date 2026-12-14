from datetime import datetime, timedelta, timezone

from backend.services.upcoming import drop_played, fetch_upcoming_predictions


def _p(home, away, date="2026-12-13"):
    return {"match_date": date, "home_team": home, "away_team": away, "division": "I1"}


def test_drop_played_removes_predictions_whose_match_has_a_result():
    preds = [
        _p("Inter Milan", "Torino"),
        _p("Lazio", "Roma"),
        _p("Juventus", "Genoa", "2026-12-14"),
    ]
    played = [{"match_date": "2026-12-13", "home_team": "Inter Milan", "away_team": "Torino"}]
    assert drop_played(preds, played) == [
        _p("Lazio", "Roma"),
        _p("Juventus", "Genoa", "2026-12-14"),
    ]


def test_drop_played_keeps_same_teams_on_another_date():
    preds = [_p("Lazio", "Roma", "2027-04-01")]
    played = [{"match_date": "2026-12-13", "home_team": "Lazio", "away_team": "Roma"}]
    assert drop_played(preds, played) == preds


class _Query:
    def __init__(self, rows, log):
        self.rows, self.log = rows, log

    def __getattr__(self, name):
        if name == "not_":
            self.log.append(("not_", ()))
            return self

        def call(*args):
            self.log.append((name, args))
            return self

        return call

    def execute(self):
        return type("R", (), {"data": self.rows})()


class _Client:
    def __init__(self, tables):
        self.tables, self.log = tables, []

    def table(self, name):
        self.log.append(("table", (name,)))
        return _Query(self.tables[name], self.log)


def test_fetch_upcoming_predictions_hides_todays_finished_matches_and_caps_count():
    now = datetime(2026, 12, 13, 22, 56, tzinfo=timezone(timedelta(hours=-5)))
    client = _Client(
        {
            "predictions": [
                _p("Inter Milan", "Torino"),
                _p("Lazio", "Roma"),
                _p("A", "B", "2026-12-14"),
            ],
            "matches": [
                {"match_date": "2026-12-13", "home_team": "Inter Milan", "away_team": "Torino"}
            ],
        }
    )
    result = fetch_upcoming_predictions(client, now, limit=1)
    assert result == [_p("Lazio", "Roma")]
    assert ("gte", ("match_date", "2026-12-13")) in client.log
    assert ("lte", ("match_date", "2027-01-03")) in client.log
