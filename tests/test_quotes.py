import sqlite3
from datetime import date
from decimal import Decimal

import pytest

from paperasse import config, documents, quotes


@pytest.fixture
def quote_id(my_account, client_id):
    return quotes.save_draft(quotes.Quote(client_id=client_id, title="Module de détection", validity_days=30,
                                          lines=[documents.Line("Développement", Decimal("5"), "day", Decimal("450"))]))


def test_quote_lifecycle_to_invoice(quote_id):
    q = quotes.issue(quote_id, date(2026, 10, 1))
    assert q.number == "D2026-001" and q.valid_until == date(2026, 10, 31) and q.total == Decimal("2250.00")
    assert quotes.verify_pdf(q) and (config.data_dir() / q.pdf_path).read_bytes().startswith(b"%PDF")
    assert q.state(date(2026, 11, 2)) == "Expiré"
    with pytest.raises(sqlite3.IntegrityError):
        quotes.save_draft(q)  # content locked
    with pytest.raises(ValueError, match="accepté"):
        quotes.to_invoice(quote_id, date(2026, 10, 5), date(2026, 10, 20))
    quotes.decide(quote_id, True, date(2026, 10, 3))
    doc = documents.get(quotes.to_invoice(quote_id, date(2026, 10, 5), date(2026, 10, 20)))
    assert doc.is_draft and doc.total == Decimal("2250.00") and "D2026-001" in doc.notes
    assert quotes.get(quote_id).invoice_id == doc.id


def test_quote_numbering_is_separate_from_invoices(quote_id, make_draft):
    documents.issue(make_draft(), date(2026, 10, 1))
    assert quotes.issue(quote_id, date(2026, 10, 2)).number == "D2026-001"


def test_reopen_and_refuse(quote_id):
    quotes.issue(quote_id, date(2026, 10, 1))
    quotes.decide(quote_id, False, date(2026, 10, 2))
    assert quotes.get(quote_id).state() == "Refusé"
    quotes.reopen(quote_id)
    assert quotes.get(quote_id).status == "issued"
