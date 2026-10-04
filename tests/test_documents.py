import sqlite3
from datetime import date, timedelta
from decimal import Decimal

import facturx
from lxml import etree
import pytest

from paperasse import config, db, documents, ledger

DAY = date(2026, 10, 3)


def test_draft_has_no_number(make_draft):
    doc = documents.get(make_draft())
    assert doc.is_draft and doc.number is None
    assert doc.total == Decimal("350.00")


def test_issue_assigns_gapless_numbers(make_draft):
    a = documents.issue(make_draft(), DAY)
    b = documents.issue(make_draft(), DAY)
    assert (a.number, b.number) == ("2026-001", "2026-002")
    assert a.due_date == DAY + timedelta(days=30)


def test_numbering_restarts_each_year(make_draft):
    assert documents.issue(make_draft(), date(2025, 12, 31)).number == "2025-001"
    assert documents.issue(make_draft(), date(2026, 1, 2)).number == "2026-001"


def test_issue_date_cannot_go_back_in_time(make_draft):
    documents.issue(make_draft(), DAY)
    with pytest.raises(ValueError, match="postérieure"):
        documents.issue(make_draft(), DAY - timedelta(days=1))


def test_issued_document_is_locked(make_draft):
    doc = documents.issue(make_draft(), DAY)
    with pytest.raises(sqlite3.IntegrityError):
        documents.save_draft(doc)
    with pytest.raises(sqlite3.IntegrityError):
        documents.delete_draft(doc.id)
    with db.connect() as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE document_lines SET unit_price = '1' WHERE document_id = ?", (doc.id,))


def test_issue_archives_valid_facturx_pdf(make_draft):
    doc = documents.issue(make_draft(), DAY)
    path = config.data_dir() / doc.pdf_path
    assert path.name == "Facture_2026-001.pdf"
    assert documents.verify_pdf(doc)
    filename, xml = facturx.get_xml_from_pdf(path.read_bytes(), check_xsd=True)
    assert filename == "factur-x.xml"
    assert b"<ram:ID>2026-001</ram:ID>" in xml
    assert b"VATEX-FR-FRANCHISE" in xml
    assert facturx.get_level(etree.fromstring(xml)) == "en16931"


def test_snapshot_is_frozen(make_draft, my_account):
    from paperasse import account
    doc = documents.issue(make_draft(), DAY)
    my_account.iban = "FR14 2004 1010 0505 0001 3M02 606"
    account.save(my_account)
    assert documents.get(doc.id).seller["iban"] == "FR76 3000 6000 0112 3456 7890 189"


def test_issue_blocked_when_account_incomplete(client_id):
    doc = documents.Document(
        kind="invoice", client_id=client_id, service_start=DAY, service_end=DAY, payment_days=30,
        lines=[documents.Line("x", Decimal("1"), "unit", Decimal("10"))],
    )
    with pytest.raises(ValueError, match="Mon compte"):
        documents.issue(documents.save_draft(doc), DAY)


def test_credit_note_cancels_invoice(make_draft):
    invoice = documents.issue(make_draft(), DAY)
    credit = documents.issue(documents.new_credit_note(invoice.id), DAY)
    assert credit.kind == "credit_note" and credit.number == "2026-002"
    assert credit.credited_number == "2026-001"
    invoice = documents.get(invoice.id)
    assert invoice.state() == "Annulée (avoir)" and invoice.balance == 0
    with pytest.raises(ValueError, match="déjà entièrement"):
        documents.new_credit_note(invoice.id)


def test_payment_flow_and_ledger(make_draft):
    invoice = documents.issue(make_draft(), DAY)
    documents.add_payment(invoice.id, DAY, "100", "transfer")
    assert documents.get(invoice.id).state(DAY) == "Partiellement payée"
    documents.add_payment(invoice.id, DAY, "250", "transfer")
    assert documents.get(invoice.id).state(DAY) == "Payée"
    entries = ledger.entries(2026)
    assert sum(e.amount for e in entries) == Decimal("350.00")
    assert entries[0].client == "ACME SAS"


def test_payment_refused_on_draft(make_draft):
    with pytest.raises(sqlite3.IntegrityError):
        documents.add_payment(make_draft(), DAY, "10", "transfer")


def test_epc_qr_payload(make_draft):
    from paperasse.render import epc_payload
    doc = documents.issue(make_draft(amount="450", qty="3"), DAY)
    lines = epc_payload(doc).split("\n")
    assert lines[:4] == ["BCD", "002", "1", "SCT"]
    assert lines[5:8] == ["Jeanne Exemple", "FR7630006000011234567890189", "EUR1350.00"]
    assert lines[-1] == "Facture 2026-001"
