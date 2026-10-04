from datetime import date

from paperasse.money import fmt_eur, period_label
from paperasse.validators import is_valid_fr_vat, is_valid_iban, is_valid_siren, is_valid_siret


def test_siret_siren():
    assert is_valid_siret("732 829 320 00074")
    assert not is_valid_siret("732 829 320 00075")
    assert is_valid_siren("732829320")


def test_iban():
    assert is_valid_iban("FR76 3000 6000 0112 3456 7890 189")
    assert not is_valid_iban("FR76 3000 6000 0112 3456 7890 188")


def test_fr_vat():
    assert is_valid_fr_vat("FR44732829320")
    assert not is_valid_fr_vat("FR45732829320")


def test_formatting():
    assert fmt_eur("1234.5") == "1 234,50 €"
    assert period_label(date(2026, 9, 1), date(2026, 9, 30)) == "septembre 2026"
    assert period_label(date(2026, 9, 1), date(2026, 9, 15)) == "du 01/09/2026 au 15/09/2026"
