import pytest

from backend.services.teams import TeamNormalizer


def test_normalize_known_alias():
    tn = TeamNormalizer()
    assert tn.normalize("Man United") == "Manchester United"
    assert tn.normalize("Man City") == "Manchester City"
    assert tn.normalize("Ath Madrid") == "Atletico Madrid"
    assert tn.normalize("Ath Bilbao") == "Athletic Bilbao"


def test_normalize_already_canonical():
    tn = TeamNormalizer()
    assert tn.normalize("Arsenal") == "Arsenal"
    assert tn.normalize("Barcelona") == "Barcelona"


def test_normalize_duplicate_variants():
    tn = TeamNormalizer()
    assert tn.normalize("MGladbach") == tn.normalize("M'gladbach")
    assert tn.normalize("Nott'm Forest") == tn.normalize("Nottm Forest")


@pytest.mark.parametrize(
    "api_name, canonical",
    [
        ("Borussia Dortmund", "Dortmund"),
        ("SV 07 Elversberg", "Elversberg"),
        ("FC Schalke 04", "Schalke 04"),
        ("SC Paderborn 07", "Paderborn"),
        ("ES Troyes AC", "Troyes"),
        ("Le Mans FC", "Le Mans"),
        ("AC Monza", "Monza"),
        ("Frosinone Calcio", "Frosinone"),
        ("Venezia FC", "Venezia"),
        ("RC Deportivo La Coruña", "Deportivo La Coruna"),
        ("Málaga CF", "Malaga CF"),
        ("Real Racing Club de Santander", "Santander"),
        ("Real Oviedo", "Oviedo"),
    ],
)
def test_football_data_org_names_map_to_historic_names(api_name, canonical):
    assert TeamNormalizer().normalize(api_name) == canonical


@pytest.mark.parametrize(
    "csv_name, canonical",
    [
        ("Malaga", "Malaga CF"),
        ("La Coruna", "Deportivo La Coruna"),
        ("Santander", "Santander"),
        ("Dortmund", "Dortmund"),
        ("Paderborn", "Paderborn"),
        ("Elversberg", "Elversberg"),
        ("Le Mans", "Le Mans"),
        ("Oviedo", "Oviedo"),
    ],
)
def test_football_data_co_uk_names_map_to_stored_names(csv_name, canonical):
    assert TeamNormalizer().normalize(csv_name) == canonical


def test_normalize_unknown_passes_through():
    tn = TeamNormalizer()
    assert tn.normalize("Some Unknown FC") == "Some Unknown FC"


def test_get_all_aliases():
    tn = TeamNormalizer()
    aliases = tn.get_aliases("Manchester United")
    assert "Man United" in aliases


def test_all_teams_list():
    tn = TeamNormalizer()
    teams = tn.all_canonical()
    assert "Manchester United" in teams
    assert "Barcelona" in teams
    assert len(teams) > 50
