import sqlite3
from datetime import date

import pytest

from paperasse import closure, documents


def test_close_year_freezes_cash_ins(make_draft):
    invoice = documents.issue(make_draft(), date(2025, 11, 3))
    documents.add_payment(invoice.id, date(2025, 12, 1), "100", "transfer")
    c = closure.close_year(2025)
    assert c.verify() and closure.is_closed(2025)
    with pytest.raises(sqlite3.IntegrityError):
        documents.add_payment(invoice.id, date(2025, 12, 2), "10", "transfer")
    with pytest.raises(sqlite3.IntegrityError):
        documents.delete_payment(documents.get(invoice.id).payments[0].id)
    documents.add_payment(invoice.id, date(2026, 1, 5), "180", "transfer")  # next year is still open
    with pytest.raises(ValueError, match="déjà clôturée"):
        closure.close_year(2025)


def test_cannot_close_current_year_or_with_drafts(make_draft):
    with pytest.raises(ValueError, match="terminée"):
        closure.close_year(date.today().year)
    make_draft()  # service period in 2026
    assert closure.build_report(2026).startswith(b"%PDF")
