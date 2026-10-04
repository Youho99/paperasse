import sqlite3
from datetime import date
from decimal import Decimal

import facturx
import pytest

from paperasse import config, db, documents, quotes
from paperasse.render import epc_payload


def _xml(doc) -> bytes:
    _, xml = facturx.get_xml_from_pdf((config.data_dir() / doc.pdf_path).read_bytes(), check_xsd=True)
    return xml


def test_quote_deposit_then_final_invoice(my_account, client_id):
    qid = quotes.save_draft(quotes.Quote(client_id=client_id, title="Module",
                                         lines=[documents.Line("Développement", Decimal("10"), "day", Decimal("450"))]))
    quotes.issue(qid, date(2026, 9, 1))
    quotes.decide(qid, True, date(2026, 9, 2))

    deposit = documents.issue(quotes.to_deposit(qid, Decimal("30"), date(2026, 9, 3)), date(2026, 9, 3))
    assert deposit.is_deposit and deposit.label == "Facture d'acompte" and deposit.total == Decimal("1350.00")
    assert b"<ram:TypeCode>386</ram:TypeCode>" in _xml(deposit)
    documents.add_payment(deposit.id, date(2026, 9, 10), "1350", "transfer")

    final = documents.get(quotes.to_invoice(qid, date(2026, 9, 1), date(2026, 9, 30)))
    assert final.deposit_ids == [deposit.id] and final.net_due == Decimal("3150.00")
    final = documents.issue(final.id, date(2026, 10, 1))
    assert final.prepaid == Decimal("1350.00") and final.balance == Decimal("3150.00")
    xml = _xml(final)
    assert b"<ram:TotalPrepaidAmount>1350.00</ram:TotalPrepaidAmount>" in xml
    assert b"<ram:DuePayableAmount>3150.00</ram:DuePayableAmount>" in xml
    assert b"<ram:GrandTotalAmount>4500.00</ram:GrandTotalAmount>" in xml
    assert "EUR3150.00" in epc_payload(final)

    # locked: deductions cannot change, and the deposit cannot be deducted twice
    with db.connect() as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM deposit_deductions WHERE final_id = ?", (final.id,))
    assert documents.available_deposits(client_id) == []


def test_deposit_cannot_deduct_deposits(make_draft):
    doc = documents.get(make_draft())
    doc.invoice_type, doc.deposit_ids = "deposit", [123]
    with pytest.raises(ValueError, match="acompte"):
        documents.save_draft(doc)
