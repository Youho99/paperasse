from datetime import date
from decimal import Decimal

from paperasse import bank, documents

N26_CSV = (
    '"Booking Date","Value Date","Partner Name","Partner Iban",Type,"Payment Reference","Account Name",'
    '"Amount (EUR)","Original Amount","Original Currency","Exchange Rate"\n'
    '2026-10-04,2026-10-04,"EXEMPLE CONSEIL SAS",FR7612345,Credit Transfer,"Facture 2026-001",'
    'Main Account,350.00,,,\n'
    '2026-10-11,2026-10-11,"Boulangerie",,Presentment,"",Main Account,-4.20,,,\n'
).encode()

FR_CSV = "Date;Libellé;Montant\n12/10/2026;VIR ACME SAS;1 234,50\n".encode("cp1252")


def test_n26_csv_detection_and_incoming_only():
    headers, rows = bank.read_csv(N26_CSV)
    cols = bank.guess_columns(headers)
    assert headers[cols["date"]] == "Booking Date" and headers[cols["amount"]] == "Amount (EUR)"
    assert headers[cols["label"]] == "Partner Name" and headers[cols["reference"]] == "Payment Reference"
    [tx] = bank.incoming(rows, cols)
    assert (tx.date, tx.amount) == (date(2026, 10, 4), Decimal("350.00"))
    assert "2026-001" in tx.label


def test_french_csv_amounts():
    headers, rows = bank.read_csv(FR_CSV)
    [tx] = bank.incoming(rows, bank.guess_columns(headers))
    assert tx.amount == Decimal("1234.50") and tx.date == date(2026, 10, 12)
    assert bank.parse_amount("1.234,56") == Decimal("1234.56") and bank.parse_amount("1,234.56") == Decimal("1234.56")


def test_suggest_and_record(make_draft):
    invoice = documents.issue(make_draft(), date(2026, 10, 3))
    headers, rows = bank.read_csv(N26_CSV)
    [tx] = bank.incoming(rows, bank.guess_columns(headers))
    assert bank.suggest(tx, bank.open_invoices()).id == invoice.id  # number + amount
    bank.record(tx, invoice.id)
    assert documents.get(invoice.id).state() == "Payée"
    assert tx.fingerprint in bank.already_handled()
