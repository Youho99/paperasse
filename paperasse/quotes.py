"""Quotes ("devis"): draft -> issued (numbered, PDF archived, locked) -> accepted / refused.

An accepted quote can be turned into an invoice draft in one click.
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
from . import config, db, documents
from .documents import Line
from .money import fmt_eur, parse_date, round_cents, to_decimal

STATUS_LABELS = {"draft": "Brouillon", "issued": "En attente de réponse", "accepted": "Accepté", "refused": "Refusé"}


@dataclass
class Quote:
    client_id: int
    title: str = ""
    validity_days: int = 30
    lines: list[Line] = field(default_factory=list)
    notes: str = ""
    id: int | None = None
    status: str = "draft"
    number: str | None = None
    issue_date: date | None = None
    valid_until: date | None = None
    issued_total: Decimal | None = None
    seller: dict | None = None
    buyer: dict | None = None
    pdf_path: str | None = None
    pdf_sha256: str | None = None
    decided_on: date | None = None
    invoice_id: int | None = None

    kind = "quote"
    label = "Devis"

    @property
    def is_draft(self) -> bool:
        return self.status == "draft"

    @property
    def total(self) -> Decimal:
        if self.issued_total is not None:
            return self.issued_total
        return sum((line.total for line in self.lines), Decimal("0"))

    def state(self, today: date | None = None) -> str:
        today = today or date.today()
        if self.status == "issued" and self.valid_until and today > self.valid_until:
            return "Expiré"
        return STATUS_LABELS[self.status]


def _from_row(conn, r) -> Quote:
    q = Quote(
        client_id=r["client_id"], title=r["title"], validity_days=r["validity_days"], notes=r["notes"], id=r["id"],
        status=r["status"], number=r["number"], issue_date=parse_date(r["issue_date"]),
        valid_until=parse_date(r["valid_until"]),
        issued_total=Decimal(r["total"]) if r["total"] is not None else None,
        seller=json.loads(r["seller_snapshot"]) if r["seller_snapshot"] else None,
        buyer=json.loads(r["buyer_snapshot"]) if r["buyer_snapshot"] else None,
        pdf_path=r["pdf_path"], pdf_sha256=r["pdf_sha256"], decided_on=parse_date(r["decided_on"]),
        invoice_id=r["invoice_id"],
    )
    rows = conn.execute("SELECT * FROM quote_lines WHERE quote_id = ? ORDER BY position", (q.id,)).fetchall()
    q.lines = [Line(x["description"], Decimal(x["quantity"]), x["unit"], Decimal(x["unit_price"])) for x in rows]
    return q


def get(quote_id: int) -> Quote:
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM quotes WHERE id = ?", (quote_id,)).fetchone()
        if row is None:
            raise KeyError(f"Quote {quote_id} not found")
        return _from_row(conn, row)


def list_quotes() -> list[Quote]:
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM quotes ORDER BY status != 'draft', issue_date DESC, id DESC").fetchall()
        return [_from_row(conn, r) for r in rows]


def save_draft(q: Quote) -> int:
    values = (q.client_id, q.title, q.validity_days, q.notes)
    with db.transaction() as conn:
        if q.id is None:
            q.id = conn.execute(
                "INSERT INTO quotes (client_id, title, validity_days, notes, created_at) VALUES (?, ?, ?, ?, ?)",
                (*values, db.now_iso())).lastrowid
            db.log(conn, "quote.create_draft", {"id": q.id})
        else:
            conn.execute("UPDATE quotes SET client_id = ?, title = ?, validity_days = ?, notes = ? WHERE id = ?",
                         (*values, q.id))
        conn.execute("DELETE FROM quote_lines WHERE quote_id = ?", (q.id,))
        for pos, line in enumerate(q.lines, start=1):
            conn.execute(
                "INSERT INTO quote_lines (quote_id, position, description, quantity, unit, unit_price) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (q.id, pos, line.description, str(to_decimal(line.quantity)), line.unit, str(to_decimal(line.unit_price))))
    return q.id


def delete_draft(quote_id: int) -> None:
    with db.transaction() as conn:
        conn.execute("DELETE FROM quotes WHERE id = ?", (quote_id,))
        db.log(conn, "quote.delete_draft", {"id": quote_id})


def issue_problems(q: Quote) -> list[str]:
    problems = [f"Mon compte : {p}" for p in account_mod.load().problems()]
    client = clients_mod.get(q.client_id)
    if not client.name.strip() or not client.address_line1.strip():
        problems.append("Client : nom ou adresse manquant")
    if not q.lines or q.total <= 0:
        problems.append("Le devis doit avoir au moins une ligne et un total positif")
    if any(not line.description.strip() for line in q.lines):
        problems.append("Une ligne n'a pas de désignation")
    return problems


def _next_number(conn, year: int) -> str:
    row = conn.execute(
        "SELECT MAX(CAST(substr(number, 7) AS INTEGER)) FROM quotes WHERE number LIKE ?", (f"D{year}-%",)
    ).fetchone()
    return f"D{year}-{(row[0] or 0) + 1:03d}"


def issue(quote_id: int, issue_date: date | None = None) -> Quote:
    from . import render

    issue_date = issue_date or date.today()
    q = get(quote_id)
    if not q.is_draft:
        raise ValueError("Ce devis est déjà émis.")
    problems = issue_problems(q)
    if problems:
        raise ValueError("Impossible d'émettre :\n- " + "\n- ".join(problems))
    with db.transaction() as conn:
        q.number = _next_number(conn, issue_date.year)
        q.issue_date, q.valid_until = issue_date, issue_date + timedelta(days=q.validity_days)
        q.issued_total = q.total
        q.seller = account_mod.snapshot(account_mod.load())
        q.buyer = clients_mod.snapshot(clients_mod.get(q.client_id))
        q.status = "issued"
        pdf = render.build_quote_pdf(q)
        rel_path = f"quotes/{issue_date.year}/Devis_{q.number}.pdf"
        path = config.data_dir() / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            path.write_bytes(pdf)
            os.chmod(path, stat.S_IREAD)
            q.pdf_path, q.pdf_sha256 = rel_path, hashlib.sha256(pdf).hexdigest()
            conn.execute(
                "UPDATE quotes SET status = 'issued', number = ?, issue_date = ?, valid_until = ?, total = ?, "
                "seller_snapshot = ?, buyer_snapshot = ?, pdf_path = ?, pdf_sha256 = ? WHERE id = ?",
                (q.number, q.issue_date.isoformat(), q.valid_until.isoformat(), str(q.issued_total),
                 json.dumps(q.seller, ensure_ascii=False), json.dumps(q.buyer, ensure_ascii=False),
                 q.pdf_path, q.pdf_sha256, q.id))
            db.log(conn, "quote.issue", {"id": q.id, "number": q.number})
        except BaseException:
            if path.exists():
                os.chmod(path, stat.S_IWRITE)
                path.unlink()
            raise
    return get(quote_id)


def decide(quote_id: int, accepted: bool, on: date) -> None:
    with db.transaction() as conn:
        conn.execute("UPDATE quotes SET status = ?, decided_on = ? WHERE id = ? AND status != 'draft'",
                     ("accepted" if accepted else "refused", on.isoformat(), quote_id))
        db.log(conn, "quote.decide", {"id": quote_id, "accepted": accepted})


def reopen(quote_id: int) -> None:
    """Undo a decision recorded by mistake."""
    with db.transaction() as conn:
        conn.execute("UPDATE quotes SET status = 'issued', decided_on = NULL WHERE id = ? AND invoice_id IS NULL "
                     "AND status IN ('accepted', 'refused')", (quote_id,))


def to_deposit(quote_id: int, percent: Decimal, on: date) -> int:
    """Deposit invoice draft ("facture d'acompte") for a share of an accepted quote."""
    q = get(quote_id)
    if q.status != "accepted":
        raise ValueError("Seul un devis accepté peut donner lieu à un acompte.")
    amount = round_cents(q.total * Decimal(percent) / 100)
    subject = f" — {q.title}" if q.title else ""
    doc = documents.Document(
        kind="invoice", invoice_type="deposit", quote_id=q.id, client_id=q.client_id, service_start=on,
        service_end=on, payment_days=account_mod.load().payment_days,
        lines=[Line(f"Acompte de {percent:g} % sur devis n° {q.number}{subject}", Decimal("1"), "lump", amount)],
        notes=f"Acompte sur devis n° {q.number} du {q.issue_date:%d/%m/%Y} (montant total {fmt_eur(q.total)}).",
    )
    return documents.save_draft(doc)


def to_invoice(quote_id: int, service_start: date, service_end: date) -> int:
    """Final invoice draft with the quote's lines, deducting the deposits invoiced for this quote."""
    q = get(quote_id)
    if q.status != "accepted":
        raise ValueError("Seul un devis accepté peut être facturé.")
    deposits = [d.id for d in documents.available_deposits(q.client_id) if d.quote_id == q.id]
    doc = documents.Document(
        kind="invoice", quote_id=q.id, client_id=q.client_id, service_start=service_start, service_end=service_end,
        payment_days=account_mod.load().payment_days,
        lines=[Line(l.description, l.quantity, l.unit, l.unit_price) for l in q.lines],
        notes=f"Selon devis n° {q.number} du {q.issue_date:%d/%m/%Y}.", deposit_ids=deposits,
    )
    doc_id = documents.save_draft(doc)
    with db.transaction() as conn:
        conn.execute("UPDATE quotes SET invoice_id = ? WHERE id = ?", (doc_id, quote_id))
    return doc_id


def verify_pdf(q: Quote) -> bool:
    path = config.data_dir() / q.pdf_path
    return path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == q.pdf_sha256
