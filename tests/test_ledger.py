import sqlite3
from datetime import date

from paperasse import account, config, db, documents, ledger


def test_due_declaration_can_be_marked_done(make_draft):
    invoice = documents.issue(make_draft(), date(2026, 9, 10))
    documents.add_payment(invoice.id, date(2026, 9, 20), "350", "transfer")
    today = date(2026, 10, 4)
    due = ledger.due_declarations(today)
    september = next(p for p in due if p.key == "2026-09")
    assert str(september.turnover) == "350.00"
    ledger.mark_declared(september.key, today, september.turnover)
    assert all(p.key != "2026-09" for p in ledger.due_declarations(today))
    assert next(p for p in ledger.declaration_periods(2026) if p.key == "2026-09").status(today) == "Déclarée"
    ledger.unmark_declared("2026-09")
    assert any(p.key == "2026-09" for p in ledger.due_declarations(today))


def test_migration_from_v1_keeps_data():
    path = config.db_path()
    conn = sqlite3.connect(path)
    conn.executescript("BEGIN;" + db.SCHEMA + "PRAGMA user_version = 1; COMMIT;")
    conn.execute("INSERT INTO clients (name, created_at) VALUES ('Old', 'x')")
    conn.commit()
    conn.close()
    db._initialized.clear()
    with db.connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        assert conn.execute("SELECT name FROM clients").fetchone()[0] == "Old"
        conn.execute("SELECT * FROM declarations")


def test_declared_without_details_and_no_presumption(my_account):
    today = date(2026, 10, 4)
    periods = {p.key: p for p in ledger.declaration_periods(2026)}
    assert periods["2026-05"].status(today) == "Non renseignée"  # past, no info: not "late"
    assert periods["2026-09"].status(today) == "À déclarer"
    assert periods["2026-10"].status(today) == "En cours"
    ledger.mark_declared("2026-05")  # no date, no amount
    may = next(p for p in ledger.declaration_periods(2026) if p.key == "2026-05")
    assert may.status(today) == "Déclarée" and may.declared_on is None and may.declared_amount is None


def test_tax_summary(make_draft, my_account):
    from decimal import Decimal
    invoice = documents.issue(make_draft(amount="10000"), date(2026, 9, 10))
    documents.add_payment(invoice.id, date(2026, 9, 20), "10000", "transfer")
    t = ledger.tax_summary(2026)
    assert (t.box, t.turnover, t.taxable) == ("5HQ", Decimal("10000.00"), Decimal("6600.00"))
    my_account.versement_liberatoire = True
    from paperasse import account
    account.save(my_account)
    assert ledger.tax_summary(2026).box == "5TE"


def test_declaration_guide_names_the_form_field(make_draft, my_account):
    from paperasse import account
    invoice = documents.issue(make_draft(), date(2026, 9, 10))
    documents.add_payment(invoice.id, date(2026, 9, 20), "350.40", "transfer")
    my_account.category = "bic_services"
    account.save(my_account)
    september = next(p for p in ledger.declaration_periods(2026) if p.key == "2026-09")
    text = "\n".join(ledger.declaration_guide(september))
    assert "« Montant BIC prestations »" in text and "350,40" in text and "350 €" in text
    assert "« Montant BNC »" in text and "« Montant LMTC »" in text  # the other fields stay at 0
    assert "chambre consulaire" in text
    assert [e.number for e in ledger.period_entries(september)] == [invoice.number]
    august = next(p for p in ledger.declaration_periods(2026) if p.key == "2026-08")
    assert "Même à 0 €" in "\n".join(ledger.declaration_guide(august))


def test_no_declaration_without_or_before_activity_start(my_account):
    my_account.activity_start = ""
    account.save(my_account)
    assert ledger.declaration_periods(2026) == [] and ledger.due_declarations(date(2026, 12, 2)) == []
    my_account.activity_start = "2026-03-01"
    account.save(my_account)
    keys = [p.key for p in ledger.declaration_periods(2026)]
    assert keys[0] == "2026-05" and "2026-02" not in keys  # 01/03 + 90 days = 30/05: March to May grouped


def test_first_declaration_groups_the_first_months():
    # service-public.gouv.fr F36232 example: monthly, start in September, first declaration in January
    assert ledger.first_period_end(date(2025, 9, 15), "monthly") == date(2025, 12, 31)
    assert ledger.first_period_end(date(2025, 9, 15), "quarterly") == date(2025, 12, 31)
    assert ledger.first_period_end(date(2026, 1, 1), "quarterly") == date(2026, 3, 31)  # 01/01 + 90 = 01/04
    assert ledger.first_period_end(date(2026, 1, 2), "quarterly") == date(2026, 6, 30)


def test_first_declaration_across_years(my_account, make_draft):
    my_account.activity_start = "2025-11-10"
    account.save(my_account)
    doc = documents.issue(make_draft(), date(2025, 12, 1))
    documents.add_payment(doc.id, date(2025, 12, 20), doc.total, "transfer")
    assert ledger.declaration_periods(2025) == []
    first = ledger.declaration_periods(2026)[0]
    assert (first.key, first.start, first.end, first.deadline) == ("2026-02", date(2025, 11, 10), date(2026, 2, 28),
                                                                   date(2026, 3, 31))
    assert first.turnover == doc.total and "1re déclaration" in first.label
    ledger.mark_declared("2026-02")
    assert ledger.declaration_periods(2026)[0].declared


def test_guide_shows_start_year_when_first_period_spans_years(my_account):
    my_account.activity_start = "2025-11-10"
    account.save(my_account)
    steps = ledger.declaration_guide(ledger.declaration_periods(2026)[0])
    assert "du 10/11/2025 au 28/02/2026" in steps[1] and steps[1].startswith("Case")
    my_account.activity_start = "2025-06-01"
    account.save(my_account)
    assert "du 01/09 au 30/09/2026" in ledger.declaration_guide(
        next(p for p in ledger.declaration_periods(2026) if p.key == "2026-09"))[1]
