"""Smoke tests: every page renders without exception, on empty and populated data."""
from datetime import date

import pytest
from streamlit.testing.v1 import AppTest

from paperasse import documents

PAGES = ["dashboard", "documents_page", "quotes_page", "clients_page", "ledger_page", "bank_page", "checklist_page", "figures_page", "backup_page", "account_page", "onboarding_page"]


def _run(page: str) -> AppTest:
    at = AppTest.from_string(f"from paperasse.ui import {page}\n{page}.render()", default_timeout=30)
    return at.run()


@pytest.mark.parametrize("page", PAGES)
def test_pages_render_empty(page):
    assert not _run(page).exception


@pytest.mark.parametrize("page", PAGES)
def test_pages_render_with_data(page, make_draft):
    invoice = documents.issue(make_draft(), date(2026, 10, 3))
    documents.add_payment(invoice.id, date(2026, 10, 3), "100", "transfer")
    documents.new_credit_note(invoice.id)
    make_draft()
    from decimal import Decimal
    from paperasse import recurring
    recurring.save_rule(recurring.Rule(client_id=invoice.client_id, description="Maintenance", unit_price=Decimal("50")))
    assert not _run(page).exception


def test_account_edit_and_save(my_account):
    at = AppTest.from_string("from paperasse.ui import account_page\naccount_page.render()", default_timeout=30).run()
    at.button(key="edit_bank").click().run()
    at.text_input(key="in_bank_bic").set_value("ccbpfrpp")
    save = next(b for b in at.button if b.label == "Enregistrer")
    save.click().run()
    assert not at.exception
    from paperasse import account
    assert account.load().bic == "CCBPFRPP"


def test_full_app_navigation(make_draft):
    """The real entry point with st.navigation renders."""
    at = AppTest.from_file("../app.py", default_timeout=60).run()
    assert not at.exception


def test_issued_invoice_view(make_draft):
    invoice = documents.issue(make_draft(), date(2026, 10, 3))
    documents.add_payment(invoice.id, date(2026, 10, 3), "100", "transfer")
    at = AppTest.from_string("from paperasse.ui import documents_page\ndocuments_page.render()", default_timeout=30)
    at.session_state["doc_id"] = invoice.id
    at.run()
    assert not at.exception
    assert any("Préparer l'email" in e.label for e in at.expander)


def test_overdue_invoice_shows_reminders(make_draft):
    invoice = documents.issue(make_draft(), date(2026, 7, 1))
    at = AppTest.from_string("from paperasse.ui import documents_page\ndocuments_page.render()", default_timeout=30)
    at.session_state["doc_id"] = invoice.id
    at.run()
    assert not at.exception
    assert any(s.value == "Relance" for s in at.subheader)
    dash = AppTest.from_string("from paperasse.ui import dashboard\ndashboard.render()", default_timeout=30).run()
    assert not dash.exception and any(b.label == "Relancer" for b in dash.button)


def test_account_urssaf_acre_edit(my_account):
    at = AppTest.from_string("from paperasse.ui import account_page\naccount_page.render()", default_timeout=30).run()
    at.button(key="edit_urssaf").click().run()
    at.date_input(key="in_urssaf_activity_start").set_value(date(2026, 8, 15))
    at.toggle(key="in_urssaf_acre").set_value(True)
    next(b for b in at.button if b.label == "Enregistrer").click().run()
    assert not at.exception
    from paperasse import account
    acc = account.load()
    assert acc.activity_start == "2026-08-15" and acc.acre and acc.acre_end() == date(2027, 6, 30)


def test_issued_quote_view(my_account, client_id):
    from decimal import Decimal
    from paperasse import quotes
    qid = quotes.save_draft(quotes.Quote(client_id=client_id, lines=[documents.Line("x", Decimal("1"), "unit", Decimal("100"))]))
    quotes.issue(qid, date(2026, 10, 1))
    at = AppTest.from_string("from paperasse.ui import quotes_page\nquotes_page.render()", default_timeout=30)
    at.session_state["quote_id"] = qid
    at.run()
    assert not at.exception and any(b.label == "Accepté" for b in at.button)


def test_official_comparison_apply(my_account, monkeypatch):
    from paperasse import account, figures, official
    fake = official.Official("0.0.0", {"bnc": 26.0, "bic_services": 21.2, "bic_sales": 12.3},
                             {"bnc": 85000, "bic_services": 85000, "bic_sales": 203100})
    monkeypatch.setattr(official, "download", lambda: ("0.0.0", {}))
    monkeypatch.setattr(official, "figures_on", lambda data, on, version="": fake)
    at = AppTest.from_string("from paperasse.ui import figures_page\nfigures_page.render()", default_timeout=30).run()
    next(b for b in at.button if b.label.startswith("Comparer")).click().run()
    next(b for b in at.button if b.label.startswith("Appliquer")).click().run()
    assert not at.exception
    assert account.load().social_rate == 26.0 and figures.category("bnc").micro_ceiling == 85000


def test_invoice_next_steps(make_draft):
    from paperasse.ui.documents_page import _next_step

    draft = documents.get(make_draft())
    assert _next_step(draft)[0] == "Émettre"
    invoice = documents.issue(draft.id, date(2026, 10, 3))
    assert _next_step(invoice)[0] == "Envoyer"
    documents.mark_sent(invoice.id, date(2026, 10, 3))
    assert _next_step(documents.get(invoice.id))[0] in ("Attendre le paiement", "Relancer")
    documents.add_payment(invoice.id, date(2026, 10, 4), str(invoice.total), "transfer")
    assert _next_step(documents.get(invoice.id)) == ("", "")


def test_blank_draft_reuses_last_invoice(make_draft):
    invoice = documents.issue(make_draft(), date(2026, 10, 3))
    blank = documents.save_draft(documents.Document(
        kind="invoice", client_id=invoice.client_id, service_start=date(2026, 10, 1),
        service_end=date(2026, 10, 31), payment_days=30, lines=[documents.Line("")]))
    at = AppTest.from_string("from paperasse.ui import documents_page\ndocuments_page.render()", default_timeout=30)
    at.session_state["doc_id"] = blank
    at.run()
    at.button(key=f"reuse_{blank}").click().run()
    assert not at.exception
    reused = documents.get(blank)
    assert [(l.description, l.unit_price) for l in reused.lines] == [
        (l.description, l.unit_price) for l in invoice.lines]
