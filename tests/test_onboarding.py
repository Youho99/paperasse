"""'Premiers pas': restricted menu until the account is complete, guided setup, backup restore."""
import io
import zipfile
from datetime import date

import pytest
from streamlit.testing.v1 import AppTest

from paperasse import account, backup, config, documents, sirene


def _app() -> AppTest:
    return AppTest.from_file("../app.py", default_timeout=60)



def test_empty_app_opens_on_premiers_pas():
    at = _app().run()
    assert not at.exception
    assert at.title[0].value == "Bienvenue dans Paperasse"
    assert any("restaurer une sauvegarde" in e.label for e in at.expander)


def test_complete_account_opens_dashboard(my_account):
    at = _app().run()
    assert not at.exception and at.title[0].value.startswith("Bonjour")


def test_missing_start_date_sends_back_to_urssaf_step(my_account):
    my_account.activity_start = ""
    account.save(my_account)
    at = _app().run()
    assert at.title[0].value == "Premiers pas"
    assert "Étape 2 sur 4" in at.get("progress")[0].proto.text


def test_guided_setup(monkeypatch):
    company = sirene.Company("732829320", "JEANNE EXEMPLE", "1 Rue de la Paix", "", "75002", "Paris", True,
                             created="2026-03-16", naf="63.11Z", vat_number="FR44732829320")
    monkeypatch.setattr(sirene, "search", lambda query, limit=5, timeout=8.0: [company])
    at = _app().run()
    at.text_input(key="ob_siret").input("73282932000074")
    next(b for b in at.button if b.label == "Rechercher").click().run()
    acc = account.load()
    assert (acc.name, acc.city, acc.activity_start, acc.vat_number) == ("Jeanne Exemple", "Paris", "2026-03-16",
                                                                        "FR44732829320")
    assert acc.category == "bic_services"  # 63.xx: deduced from the APE code
    at.button[-1].click().run()  # Continuer (form)
    assert not at.exception and "Étape 2 sur 4" in at.get("progress")[0].proto.text

    next(b for b in at.button if b.label == "Continuer").click().run()
    assert any("fréquence" in e.value for e in at.error)  # frequency has no default: must be chosen
    at.segmented_control(key="ob_frequency").set_value("quarterly").run()
    assert any("première déclaration" in i.value for i in at.info)
    next(b for b in at.button if b.label == "Continuer").click().run()
    assert account.load().frequency_confirmed and "Étape 3 sur 4" in at.get("progress")[0].proto.text

    at.text_input[1].input("FR76 3000 6000 0112 3456 7890 189")
    at.text_input[2].input("agrifrpp")
    at.button[-1].click().run()
    assert not at.exception and not account.load().setup_missing()
    assert "Étape 4 sur 4" in at.get("progress")[0].proto.text  # summary still shown
    next(b for b in at.button if b.label == "Ouvrir Paperasse").click().run()
    assert at.title[0].value.startswith("Bonjour")


def test_backup_restore_roundtrip(make_draft, tmp_path, monkeypatch):
    doc = documents.issue(make_draft(), date(2026, 10, 3))
    data = backup.create_backup().read_bytes()
    monkeypatch.setenv("PAPERASSE_DATA_DIR", str(tmp_path / "fresh"))
    assert backup.can_restore()
    backup.restore(data)
    restored = documents.get(doc.id)
    assert restored.number == doc.number and documents.verify_pdf(restored)
    assert not account.load().setup_missing()
    with pytest.raises(ValueError, match="écraserait"):
        backup.restore(data)


@pytest.mark.parametrize("names", [["evil.txt"], ["paperasse.sqlite3", "../x.pdf"], ["documents/a.pdf"]])
def test_restore_rejects_foreign_zips(names):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for n in names:
            zf.writestr(n, b"x")
    with pytest.raises(ValueError):
        backup.restore(buf.getvalue())
    assert not (config.data_dir().parent / "x.pdf").exists()


def test_category_must_be_chosen_when_ape_is_inconclusive(monkeypatch):
    company = sirene.Company("732829320", "JEANNE EXEMPLE", "1 Rue de la Paix", "", "75002", "Paris", True,
                             created="2026-03-16", naf="62.01Z")
    monkeypatch.setattr(sirene, "search", lambda query, limit=5, timeout=8.0: [company])
    at = _app().run()
    at.text_input(key="ob_siret").input("73282932000074")
    next(b for b in at.button if b.label == "Rechercher").click().run()
    at.button[-1].click().run()
    assert at.selectbox[0].value is None
    at.segmented_control(key="ob_frequency").set_value("monthly").run()
    next(b for b in at.button if b.label == "Continuer").click().run()
    assert any("ton activité" in e.value for e in at.error)


def test_directory_start_date_is_the_current_establishment(monkeypatch):
    """An individual keeps one SIREN for life: a restarted activity starts with its new establishment."""
    import json
    import urllib.request

    payload = {"results": [{"siren": "123456782", "nom_complet": "X", "etat_administratif": "A",
                            "date_creation": "2021-08-20", "siege": {"date_creation": "2025-11-17"}}]}

    class Resp:
        def __enter__(self): return self
        def __exit__(self, *e): return False
        def read(self, *a): return json.dumps(payload).encode()

    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: Resp())
    assert sirene.search("123456782")[0].created == "2025-11-17"


def test_urssaf_step_finds_start_date_from_siret(my_account, monkeypatch):
    my_account.activity_start = ""
    account.save(my_account)
    company = sirene.Company("732829320", "X", "", "", "", "", True, created="2025-11-17")
    monkeypatch.setattr(sirene, "search", lambda query, limit=5, timeout=8.0: [company])
    at = _app().run()
    next(b for b in at.button if b.label == "Retrouver avec mon SIRET").click().run()
    assert not at.exception and account.load().activity_start == "2025-11-17"
    assert at.title[0].value == "Premiers pas"  # the guide stays open until it is finished
    assert at.date_input[0].value == date(2025, 11, 17)


def test_existing_account_must_confirm_frequency(my_account):
    my_account.frequency_confirmed = False
    account.save(my_account)
    at = _app().run()
    assert at.title[0].value == "Premiers pas" and "Étape 2 sur 4" in at.get("progress")[0].proto.text
    at.segmented_control(key="ob_frequency").set_value("monthly").run()
    if at.selectbox[0].value is None:  # activity not confirmed yet in this test account
        at.selectbox[0].set_value("bnc").run()
    next(b for b in at.button if b.label == "Continuer").click().run()
    assert not at.exception and account.load().frequency_confirmed
    assert "Étape 4 sur 4" in at.get("progress")[0].proto.text  # bank already filled: straight to the summary
