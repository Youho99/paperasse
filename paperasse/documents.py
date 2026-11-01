"""Invoices and credit notes ("avoirs").

Lifecycle: draft (editable, no number) -> issued (numbered, PDF archived, locked forever).
A mistake on an issued invoice is fixed with a credit note, never by editing it.
"""
import hashlib
import json
import os
import stat
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from . import account as account_mod
from . import clients as clients_mod
from . import config, db, rules
from .money import parse_date, round_cents, to_decimal

KIND_LABELS = {"invoice": "Facture", "credit_note": "Avoir"}


@dataclass
class Line:
    description: str
    quantity: Decimal = Decimal("1")
    unit: str = "unit"
    unit_price: Decimal = Decimal("0")

    @property
    def total(self) -> Decimal:
        return round_cents(to_decimal(self.quantity) * to_decimal(self.unit_price))


@dataclass
class Payment:
    id: int
    document_id: int
    date: date
    amount: Decimal
    method: str
    reference: str = ""


@dataclass
class Document:
    kind: str
    client_id: int
    service_start: date
    service_end: date
    payment_days: int
    lines: list[Line] = field(default_factory=list)
    notes: str = ""
    credited_id: int | None = None
    id: int | None = None
    status: str = "draft"
    number: str | None = None
    issue_date: date | None = None
    due_date: date | None = None
    issued_total: Decimal | None = None
    seller: dict | None = None
    buyer: dict | None = None
    pdf_path: str | None = None
    pdf_sha256: str | None = None
    payments: list[Payment] = field(default_factory=list)
    credited_number: str | None = None
    credited_issue_date: date | None = None
    credit_total: Decimal = Decimal("0")  # sum of issued credit notes on this invoice
    sent_on: date | None = None  # last time it was sent to the client
    invoice_type: str = "standard"  # or "deposit" (facture d'acompte)
    quote_id: int | None = None
    deposit_ids: list[int] = field(default_factory=list)  # deposit invoices deducted by this (final) invoice
    deposits: list[tuple[str, date, Decimal]] = field(default_factory=list)  # (number, issue date, total)
    issued_prepaid: Decimal | None = None

    @property
    def label(self) -> str:
        if self.is_deposit:
            return "Facture d'acompte"
        return KIND_LABELS[self.kind]

    @property
    def is_deposit(self) -> bool:
        return self.kind == "invoice" and self.invoice_type == "deposit"

    @property
    def prepaid(self) -> Decimal:
        """Deposits already invoiced and deducted from this final invoice."""
        if self.issued_prepaid is not None:
            return self.issued_prepaid
        return sum((total for _, _, total in self.deposits), Decimal("0"))

    @property
    def net_due(self) -> Decimal:
        return self.total - self.prepaid

    @property
    def is_draft(self) -> bool:
        return self.status == "draft"

    @property
    def total(self) -> Decimal:
        if self.issued_total is not None:
            return self.issued_total
        return sum((line.total for line in self.lines), Decimal("0"))

    @property
    def paid(self) -> Decimal:
        return sum((p.amount for p in self.payments), Decimal("0"))

    @property
    def balance(self) -> Decimal:
        """Amount still expected from the client (invoice) or to refund (credit note)."""
        if self.kind == "invoice":
            return self.total - self.prepaid - self.credit_total - self.paid
        return self.total - self.paid

    def state(self, today: date | None = None) -> str:
        today = today or date.today()
        if self.is_draft:
            return "Brouillon"
        if self.kind == "credit_note":
            return "Remboursé" if self.balance <= 0 else "Émis"
        if self.credit_total and self.credit_total >= self.net_due:
            return "Annulée (avoir)"
        if self.balance <= 0:
            return "Payée"
        if self.due_date and today > self.due_date:
            return "En retard"
        if self.paid > 0:
            return "Partiellement payée"
        return "Émise"


# ---------------------------------------------------------------- reading


def _load_lines(conn, doc_id: int) -> list[Line]:
    rows = conn.execute(
        "SELECT * FROM document_lines WHERE document_id = ? ORDER BY position", (doc_id,)
    ).fetchall()
    return [Line(r["description"], Decimal(r["quantity"]), r["unit"], Decimal(r["unit_price"])) for r in rows]


def _load_payments(conn, doc_id: int) -> list[Payment]:
    rows = conn.execute("SELECT * FROM payments WHERE document_id = ? ORDER BY date, id", (doc_id,)).fetchall()
    return [
        Payment(r["id"], r["document_id"], parse_date(r["date"]), Decimal(r["amount"]), r["method"], r["reference"])
        for r in rows
    ]


def _from_row(conn, row) -> Document:
    doc = Document(
        kind=row["kind"],
        client_id=row["client_id"],
        service_start=parse_date(row["service_start"]),
        service_end=parse_date(row["service_end"]),
        payment_days=row["payment_days"],
        notes=row["notes"],
        credited_id=row["credited_id"],
        id=row["id"],
        status=row["status"],
        number=row["number"],
        issue_date=parse_date(row["issue_date"]),
        due_date=parse_date(row["due_date"]),
        issued_total=Decimal(row["total"]) if row["total"] is not None else None,
        seller=json.loads(row["seller_snapshot"]) if row["seller_snapshot"] else None,
        buyer=json.loads(row["buyer_snapshot"]) if row["buyer_snapshot"] else None,
        pdf_path=row["pdf_path"],
        pdf_sha256=row["pdf_sha256"],
        invoice_type=row["invoice_type"],
        quote_id=row["quote_id"],
        issued_prepaid=Decimal(row["prepaid"]) if row["prepaid"] is not None else None,
    )
    doc.lines = _load_lines(conn, doc.id)
    doc.payments = _load_payments(conn, doc.id)
    sent = conn.execute("SELECT MAX(sent_on) FROM document_sendings WHERE document_id = ? AND kind = 'sent'", (doc.id,)).fetchone()[0]
    doc.sent_on = parse_date(sent)
    if doc.credited_id:
        ref = conn.execute("SELECT number, issue_date FROM documents WHERE id = ?", (doc.credited_id,)).fetchone()
        doc.credited_number, doc.credited_issue_date = ref["number"], parse_date(ref["issue_date"])
    deposits = conn.execute(
        "SELECT d.id, d.number, d.issue_date, d.total FROM deposit_deductions x "
        "JOIN documents d ON d.id = x.deposit_id WHERE x.final_id = ? ORDER BY d.number", (doc.id,)).fetchall()
    doc.deposit_ids = [r["id"] for r in deposits]
    doc.deposits = [(r["number"], parse_date(r["issue_date"]), Decimal(r["total"])) for r in deposits]
    if doc.kind == "invoice" and doc.id:
        credits = conn.execute(
            "SELECT total FROM documents WHERE credited_id = ? AND status = 'issued'", (doc.id,)
        ).fetchall()
        doc.credit_total = sum((Decimal(r["total"]) for r in credits), Decimal("0"))
    return doc


def get(doc_id: int) -> Document:
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
        if row is None:
            raise KeyError(f"Document {doc_id} not found")
        return _from_row(conn, row)


def list_documents() -> list[Document]:
    """Drafts first, then issued documents, newest first."""
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM documents ORDER BY status = 'issued', issue_date DESC, number DESC, id DESC"
        ).fetchall()
        return [_from_row(conn, r) for r in rows]


def get_by_number(number: str) -> Document:
    with db.connect() as conn:
        row = conn.execute("SELECT id FROM documents WHERE number = ?", (number,)).fetchone()
    if row is None:
        raise KeyError(f"Document {number} not found")
    return get(row["id"])


# ---------------------------------------------------------------- drafts


def _write_lines(conn, doc_id: int, lines: list[Line]) -> None:
    conn.execute("DELETE FROM document_lines WHERE document_id = ?", (doc_id,))
    for pos, line in enumerate(lines, start=1):
        conn.execute(
            "INSERT INTO document_lines (document_id, position, description, quantity, unit, unit_price) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (doc_id, pos, line.description, str(to_decimal(line.quantity)), line.unit, str(to_decimal(line.unit_price))),
        )


def save_draft(doc: Document) -> int:
    """Create or update a draft."""
    if doc.service_end < doc.service_start:
        raise ValueError("La fin de la période de prestation est avant son début.")
    if doc.is_deposit and doc.deposit_ids:
        raise ValueError("Une facture d'acompte ne peut pas déduire d'autres acomptes.")
    values = (
        doc.kind, doc.client_id, doc.credited_id, doc.service_start.isoformat(), doc.service_end.isoformat(),
        doc.payment_days, doc.notes, doc.invoice_type, doc.quote_id,
    )
    with db.transaction() as conn:
        if doc.id is None:
            cur = conn.execute(
                "INSERT INTO documents (kind, client_id, credited_id, service_start, service_end, payment_days, "
                "notes, invoice_type, quote_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (*values, db.now_iso()),
            )
            doc.id = cur.lastrowid
            db.log(conn, "document.create_draft", {"id": doc.id, "kind": doc.kind})
        else:
            conn.execute(
                "UPDATE documents SET kind = ?, client_id = ?, credited_id = ?, service_start = ?, service_end = ?, "
                "payment_days = ?, notes = ?, invoice_type = ?, quote_id = ? WHERE id = ?",
                (*values, doc.id),
            )
        _write_lines(conn, doc.id, doc.lines)
        conn.execute("DELETE FROM deposit_deductions WHERE final_id = ?", (doc.id,))
        for deposit_id in doc.deposit_ids:
            conn.execute("INSERT INTO deposit_deductions (final_id, deposit_id) VALUES (?, ?)", (doc.id, deposit_id))
    return doc.id


def available_deposits(client_id: int, final_id: int | None = None) -> list[Document]:
    """Issued deposit invoices of this client not yet deducted by another invoice."""
    with db.connect() as conn:
        used = {r[0] for r in conn.execute("SELECT deposit_id FROM deposit_deductions WHERE final_id IS NOT ?",
                                           (final_id,))}
    return [d for d in list_documents() if d.is_deposit and not d.is_draft and d.client_id == client_id
            and d.id not in used and d.credit_total < d.total]


def last_invoice(client_id: int) -> Document | None:
    """Most recent issued standard invoice of this client: a starting point for the next one."""
    return next((d for d in list_documents() if d.kind == "invoice" and not d.is_draft and not d.is_deposit
                 and d.client_id == client_id), None)


def delete_draft(doc_id: int) -> None:
    with db.transaction() as conn:
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))  # trigger blocks issued docs
        db.log(conn, "document.delete_draft", {"id": doc_id})


def new_credit_note(invoice_id: int) -> int:
    """Draft credit note that fully cancels the remaining (not yet credited) amount of an invoice."""
    invoice = get(invoice_id)
    if invoice.kind != "invoice" or invoice.is_draft:
        raise ValueError("Un avoir ne peut porter que sur une facture émise.")
    remaining = invoice.total - invoice.credit_total
    if remaining <= 0:
        raise ValueError("Cette facture est déjà entièrement annulée par des avoirs.")
    if invoice.credit_total == 0:
        lines = [Line(l.description, l.quantity, l.unit, l.unit_price) for l in invoice.lines]
    else:
        lines = [Line(f"Annulation du solde de la facture {invoice.number}", Decimal("1"), "lump", remaining)]
    credit = Document(
        kind="credit_note",
        client_id=invoice.client_id,
        credited_id=invoice.id,
        service_start=invoice.service_start,
        service_end=invoice.service_end,
        payment_days=0,
        lines=lines,
        notes=f"Avoir sur la facture n° {invoice.number}.",
    )
    return save_draft(credit)


# ---------------------------------------------------------------- issuing


def issue_problems(doc: Document, issue_date: date) -> list[str]:
    """Everything that would make the issued document invalid. Empty list = OK to issue."""
    problems = []
    acc = account_mod.load()
    problems += [f"Mon compte : {p}" for p in acc.problems()]
    client = clients_mod.get(doc.client_id)
    problems += [f"Client : {p}" for p in client.problems()]
    if not doc.lines:
        problems.append("Aucune ligne")
    for i, line in enumerate(doc.lines, start=1):
        if not line.description.strip():
            problems.append(f"Ligne {i} : désignation vide")
        if to_decimal(line.quantity) <= 0 or to_decimal(line.unit_price) < 0:
            problems.append(f"Ligne {i} : quantité ou prix invalide")
    if doc.total <= 0:
        problems.append("Le total doit être positif")
    if doc.prepaid > doc.total:
        problems.append("Les acomptes déduits dépassent le total de la facture")
    if issue_date > date.today():
        problems.append("La date d'émission ne peut pas être dans le futur")
    last = _last_issue_date()
    if last and issue_date < last:
        problems.append(f"La date d'émission doit être postérieure ou égale à la dernière émise ({last:%d/%m/%Y})")
    if doc.kind == "credit_note":
        invoice = get(doc.credited_id)
        if doc.total > invoice.total - invoice.credit_total:
            problems.append("Le montant de l'avoir dépasse le montant restant de la facture")
    return problems


def _last_issue_date() -> date | None:
    with db.connect() as conn:
        row = conn.execute("SELECT MAX(issue_date) FROM documents WHERE status = 'issued'").fetchone()
    return parse_date(row[0])


def _next_number(conn, year: int) -> str:
    """Gapless sequence per year, shared by invoices and credit notes: 2026-001, 2026-002, ..."""
    row = conn.execute(
        "SELECT MAX(CAST(substr(number, 6) AS INTEGER)) FROM documents WHERE number LIKE ?", (f"{year}-%",)
    ).fetchone()
    return f"{year}-{(row[0] or 0) + 1:03d}"


def issue(doc_id: int, issue_date: date | None = None) -> Document:
    """Assign the number, freeze seller/buyer info, generate and archive the Factur-X PDF, lock."""
    from . import render  # local import: render depends on this module

    issue_date = issue_date or date.today()
    doc = get(doc_id)
    if not doc.is_draft:
        raise ValueError("Ce document est déjà émis.")
    problems = issue_problems(doc, issue_date)
    if problems:
        raise ValueError("Impossible d'émettre :\n- " + "\n- ".join(problems))

    pdf_file = None
    with db.transaction() as conn:
        doc.number = _next_number(conn, issue_date.year)
        doc.issue_date = issue_date
        doc.due_date = issue_date + timedelta(days=doc.payment_days)
        doc.issued_total = doc.total
        doc.issued_prepaid = doc.prepaid if doc.deposits else None
        doc.seller = account_mod.snapshot(account_mod.load())
        doc.buyer = clients_mod.snapshot(clients_mod.get(doc.client_id))
        doc.status = "issued"

        pdf_bytes = render.build_pdf(doc)
        rel_path = f"documents/{issue_date.year}/{render.pdf_filename(doc)}"
        pdf_file = config.data_dir() / rel_path
        pdf_file.parent.mkdir(parents=True, exist_ok=True)
        if pdf_file.exists():
            raise FileExistsError(f"{pdf_file} already exists")
        try:
            pdf_file.write_bytes(pdf_bytes)
            os.chmod(pdf_file, stat.S_IREAD)  # read-only on disk, as a reminder
            doc.pdf_path, doc.pdf_sha256 = rel_path, hashlib.sha256(pdf_bytes).hexdigest()
            conn.execute(
                "UPDATE documents SET status = 'issued', number = ?, issue_date = ?, due_date = ?, total = ?, "
                "seller_snapshot = ?, buyer_snapshot = ?, pdf_path = ?, pdf_sha256 = ?, issued_at = ?, prepaid = ? "
                "WHERE id = ?",
                (
                    doc.number, doc.issue_date.isoformat(), doc.due_date.isoformat(), str(doc.issued_total),
                    json.dumps(doc.seller, ensure_ascii=False), json.dumps(doc.buyer, ensure_ascii=False),
                    doc.pdf_path, doc.pdf_sha256, db.now_iso(),
                    str(doc.issued_prepaid) if doc.issued_prepaid is not None else None, doc.id,
                ),
            )
            db.log(conn, "document.issue", {"id": doc.id, "number": doc.number, "sha256": doc.pdf_sha256})
        except BaseException:
            if pdf_file.exists():
                os.chmod(pdf_file, stat.S_IWRITE)
                pdf_file.unlink()
            raise
    return get(doc_id)


def verify_pdf(doc: Document) -> bool:
    """True if the archived PDF still matches the hash recorded at issue time."""
    path = config.data_dir() / doc.pdf_path
    return path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == doc.pdf_sha256


# ---------------------------------------------------------------- sending


def mark_sent(doc_id: int, sent_on: date, channel: str = "") -> None:
    with db.transaction() as conn:
        status = conn.execute("SELECT status FROM documents WHERE id = ?", (doc_id,)).fetchone()["status"]
        if status != "issued":
            raise ValueError("Seul un document émis peut être envoyé.")
        conn.execute("INSERT INTO document_sendings (document_id, sent_on, channel, created_at) VALUES (?, ?, ?, ?)",
                     (doc_id, sent_on.isoformat(), channel, db.now_iso()))
        db.log(conn, "document.sent", {"id": doc_id, "sent_on": sent_on.isoformat()})


def unmark_sent(doc_id: int) -> None:
    with db.transaction() as conn:
        conn.execute("DELETE FROM document_sendings WHERE document_id = ? AND kind = 'sent'", (doc_id,))
        db.log(conn, "document.unsent", {"id": doc_id})


# ---------------------------------------------------------------- payments


def add_payment(doc_id: int, when: date, amount, method: str, reference: str = "") -> None:
    amount = round_cents(to_decimal(amount))
    if amount <= 0:
        raise ValueError("Le montant doit être positif.")
    if method not in rules.PAYMENT_METHODS:
        raise ValueError(f"Moyen de paiement inconnu : {method}")
    if when > date.today():
        raise ValueError("La date d'encaissement ne peut pas être dans le futur.")
    doc = get(doc_id)
    if doc.issue_date and when < doc.issue_date - timedelta(days=365):
        raise ValueError("Date d'encaissement incohérente.")
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO payments (document_id, date, amount, method, reference, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (doc_id, when.isoformat(), str(amount), method, reference, db.now_iso()),
        )
        db.log(conn, "payment.add", {"document": doc.number, "amount": str(amount), "date": when.isoformat()})


def delete_payment(payment_id: int) -> None:
    with db.transaction() as conn:
        row = conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone()
        conn.execute("DELETE FROM payments WHERE id = ?", (payment_id,))
        db.log(conn, "payment.delete", dict(row) if row else {"id": payment_id})
