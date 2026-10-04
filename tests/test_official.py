import json
from datetime import date

import pytest

from paperasse import official

RULES = {
    official.COTISATIONS: {"avec": {
        "service BNC": {"avec": {"taux": {"variations": [
            {"si": "date >= 01/2026", "alors": "25.6%"}, {"si": "date >= 01/2025", "alors": "24.6%"}, {"sinon": "22%"}]}}},
        "service BIC": {"avec": {"taux": {"variations": [{"si": "date >= 10/2022", "alors": "21.2%"}, {"sinon": "22%"}]}}},
        "vente restauration hébergement": {"avec": {"taux": {"variations": [{"sinon": "12.3%"}]}}},
    }},
    "entreprise . chiffre d'affaires . seuil micro . libérale": {
        "variations": [{"si": "date < 01/2026", "alors": "77700 €/an"}, {"sinon": "83600 €/an"}]},
    "entreprise . chiffre d'affaires . seuil micro . total": {"variations": [{"sinon": "203100 €/an"}]},
}


def test_parse_and_evaluate_by_date():
    source = "export const json = /*@__PURE__*/ " + json.dumps(json.dumps(RULES)) + ";\n"
    rules = official.parse_package(source)
    now = official.figures_on(rules, date(2026, 10, 4))
    assert now.social_rate == {"bnc": 25.6, "bic_services": 21.2, "bic_sales": 12.3}
    assert now.micro_ceiling["bnc"] == 83600
    before = official.figures_on(rules, date(2025, 6, 1))
    assert before.social_rate["bnc"] == 24.6 and before.micro_ceiling["bnc"] == 77700


def test_unexpected_shape_is_an_error_not_a_guess():
    broken = json.loads(json.dumps(RULES))
    broken[official.COTISATIONS]["avec"]["service BNC"]["avec"]["taux"] = {"formule": "x * 2"}
    with pytest.raises(official.OfficialFormatError):
        official.figures_on(broken, date(2026, 10, 4))
