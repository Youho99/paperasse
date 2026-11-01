import io
import json

from paperasse import rules, sirene

SAMPLE = {"results": [{
    "siren": "123456782", "nom_complet": "EXEMPLE CONSEIL SAS",
    "nom_raison_sociale": "EXEMPLE CONSEIL SAS", "etat_administratif": "A",
    "siege": {"numero_voie": "3", "type_voie": "RUE", "libelle_voie": "DES LILAS", "code_postal": "75011",
              "libelle_commune": "PARIS", "complement_adresse": None},
}]}


def test_search_parses_api_response(monkeypatch):
    calls = []

    def fake_urlopen(request, timeout):
        calls.append(request.full_url)
        return io.BytesIO(json.dumps(SAMPLE).encode())

    monkeypatch.setattr(sirene.urllib.request, "urlopen", fake_urlopen)
    [company] = sirene.search("123 456 782 00035")
    assert "q=123456782" in calls[0]  # SIRET reduced to SIREN
    assert (company.name, company.address_line1, company.postcode, company.city) == (
        "EXEMPLE CONSEIL SAS", "3 Rue des Lilas", "75011", "Paris")


def test_nice_case():
    assert sirene.nice_case("AVENUE DE L'EUROPE") == "Avenue de l'Europe"
    assert sirene.nice_case("SAINT-JEAN-DE-LUZ") == "Saint-Jean-De-Luz"


def test_activity_and_likely_category(monkeypatch):
    sample = {"results": [{"siren": "987654324", "activite_principale": "63.11Z",
                           "siege": {"activite_principale": "63.11Z", "activite_principale_registre_metier": None}}]}
    monkeypatch.setattr(sirene.urllib.request, "urlopen",
                        lambda request, timeout: io.BytesIO(json.dumps(sample).encode()))
    found = sirene.activity("987 654 324 00011")
    assert found == sirene.Activity("63.11Z", False)
    assert rules.likely_category(found.naf, found.artisan) == "bic_services"
    assert rules.likely_category("47.91B", False) == "bic_sales"
    assert rules.likely_category("74.10Z", False) == "bnc"
    assert rules.likely_category("62.02A", False) is None  # IT consulting: can go either way
    assert rules.likely_category("62.02A", True) == "bic_services"  # artisans are BIC services
