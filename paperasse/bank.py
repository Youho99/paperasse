"""Bank statement CSV import: detect columns, keep incoming transfers, suggest the matching invoice."""
import csv
import hashlib
import io
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from . import db, documents
from .money import round_cents

# Header keywords used to guess columns (lowercase, accents removed). First match wins.
DATE_KEYS = ["booking date", "date de comptabilisation", "date operation", "date d'operation", "date", "value date"]
AMOUNT_KEYS = ["amount (eur)", "montant (eur)", "amount", "montant", "credit"]
LABEL_KEYS = ["partner name", "payee", "libelle", "description", "beneficiaire", "label", "payment reference",
              "reference"]
REFERENCE_KEYS = ["payment reference", "reference", "communication", "motif"]


@dataclass
class Tx:
    date: date
    amount: Decimal
    label: str

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(f"{self.date}|{self.amount}|{self.label}".encode()).hexdigest()


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return text.strip().lower()


def read_csv(data: bytes) -> tuple[list[str], list[list[str]]]:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(cell.strip() for cell in r)]
    if not rows:
        raise ValueError("Fichier vide.")
    return rows[0], rows[1:]


def guess_columns(headers: list[str]) -> dict[str, int | None]:
    normalized = [_norm(h) for h in headers]

    def find(keys: list[str], exclude: set[int] = frozenset()) -> int | None:
        for key in keys:
            for i, h in enumerate(normalized):
                if i not in exclude and (h == key or h.startswith(key)):
                    return i
        for key in keys:
            for i, h in enumerate(normalized):
                if i not in exclude and key in h:
                    return i
        return None

    date_col = find(DATE_KEYS)
    amount_col = find(AMOUNT_KEYS, {date_col})
    label_col = find(LABEL_KEYS, {date_col, amount_col})
    ref_col = find(REFERENCE_KEYS, {date_col, amount_col, label_col})
    return {"date": date_col, "amount": amount_col, "label": label_col, "reference": ref_col}


def parse_amount(text: str) -> Decimal | None:
    text = (text or "").replace(" ", "").replace(" ", "").replace("€", "").replace("EUR", "")
    if not text:
        return None
    if "," in text and "." in text:  # 1.234,56 or 1,234.56
        text = text.replace(".", "").replace(",", ".") if text.rfind(",") > text.rfind(".") else text.replace(",", "")
    else:
        text = text.replace(",", ".")
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def parse_date(text: str) -> date | None:
    text = (text or "").strip()[:10]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def incoming(rows: list[list[str]], columns: dict[str, int | None]) -> list[Tx]:
    """Positive amounts only (money received)."""
    out = []
    for row in rows:
        def cell(name):
            i = columns.get(name)
            return row[i] if i is not None and i < len(row) else ""
        when, amount = parse_date(cell("date")), parse_amount(cell("amount"))
        if when is None or amount is None or amount <= 0:
            continue
        label = " — ".join(x.strip() for x in (cell("label"), cell("reference")) if x.strip())
        out.append(Tx(when, round_cents(amount), label))
    return out


def already_handled() -> set[str]:
    with db.connect() as conn:
        return {r[0] for r in conn.execute("SELECT fingerprint FROM bank_transactions")}


def open_invoices() -> list[documents.Document]:
    return [d for d in documents.list_documents() if d.kind == "invoice" and not d.is_draft and d.balance > 0]


def suggest(tx: Tx, invoices: list[documents.Document]) -> documents.Document | None:
    """Best matching open invoice, or None when nothing is convincing."""
    label = _norm(tx.label)
    best, best_score = None, 0
    for doc in invoices:
        score = 0
        if doc.number and doc.number in tx.label:
            score += 3
        if tx.amount == doc.balance:
            score += 2
        name_words = [w for w in re.split(r"\W+", _norm(doc.buyer["name"])) if len(w) > 3]
        if name_words and any(w in label for w in name_words):
            score += 1
        if doc.issue_date and tx.date < doc.issue_date:
            score -= 3
        if score > best_score:
            best, best_score = doc, score
    return best if best_score >= 2 else None


def record(tx: Tx, document_id: int | None) -> None:
    """Match (creates the payment) or ignore a transaction."""
    if document_id is not None:
        documents.add_payment(document_id, tx.date, tx.amount, "transfer", tx.label[:120])
    with db.transaction() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO bank_transactions (fingerprint, date, amount, label, status, document_id, imported_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (tx.fingerprint, tx.date.isoformat(), str(tx.amount), tx.label,
             "matched" if document_id is not None else "ignored", document_id, db.now_iso()),
        )
