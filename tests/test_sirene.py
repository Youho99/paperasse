import io
import json

from paperasse import sirene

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
