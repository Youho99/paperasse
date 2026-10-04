"""Recurring invoicing rules: "every month, invoice this client X".

The app never issues anything by itself: it reminds you and pre-fills a draft that you review and issue.
"""
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from . import account as account_mod
from . import db, documents
from .money import MONTHS_FR, to_decimal

PERIOD_MODES = {
    "previous_month": "le mois précédent (facturation à terme échu)",
    "current_month": "le mois en cours",
}


@dataclass
class Rule:
    client_id: int
    description: str
    quantity: Decimal = Decimal("1")
    unit: str = "lump"
    unit_price: Decimal = Decimal("0")
    period_mode: str = "previous_month"
    remind_day: int = 1
    active: bool = True
    id: int | None = None

    @property
    def amount(self) -> Decimal:
        return documents.Line(self.description, self.quantity, self.unit, self.unit_price).total


@dataclass
class Due:
    rule: Rule
    period: str  # "2026-09"
    start: date
    end: date

    @property
    def label(self) -> str:
        return f"{MONTHS_FR[self.start.month - 1]} {self.start.year}"


def _from_row(r) -> Rule:
    return Rule(r["client_id"], r["description"], Decimal(r["quantity"]), r["unit"], Decimal(r["unit_price"]),
                r["period_mode"], r["remind_day"], bool(r["active"]), r["id"])


def list_rules(client_id: int | None = None) -> list[Rule]:
    query, params = "SELECT * FROM recurring_rules", ()
    if client_id is not None:
        query, params = query + " WHERE client_id = ?", (client_id,)
    with db.connect() as conn:
        return [_from_row(r) for r in conn.execute(query + " ORDER BY id", params)]


def save_rule(rule: Rule) -> int:
    values = (rule.client_id, rule.description, str(to_decimal(rule.quantity)), rule.unit,
              str(to_decimal(rule.unit_price)), rule.period_mode, rule.remind_day, int(rule.active))
    with db.transaction() as conn:
        if rule.id is None:
            cur = conn.execute(
                "INSERT INTO recurring_rules (client_id, description, quantity, unit, unit_price, period_mode, "
                "remind_day, active, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (*values, db.now_iso()))
            rule.id = cur.lastrowid
        else:
            conn.execute(
                "UPDATE recurring_rules SET client_id = ?, description = ?, quantity = ?, unit = ?, unit_price = ?, "
                "period_mode = ?, remind_day = ?, active = ? WHERE id = ?", (*values, rule.id))
        db.log(conn, "recurring.save", {"id": rule.id})
    return rule.id


def delete_rule(rule_id: int) -> None:
    with db.transaction() as conn:
        conn.execute("DELETE FROM recurring_rules WHERE id = ?", (rule_id,))
        db.log(conn, "recurring.delete", {"id": rule_id})


def _period(rule: Rule, today: date) -> tuple[str, date, date]:
    first = today.replace(day=1)
    if rule.period_mode == "previous_month":
        end = first - timedelta(days=1)
        start = end.replace(day=1)
    else:
        start = first
        end = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    return f"{start.year}-{start.month:02d}", start, end


def due(today: date | None = None) -> list[Due]:
    """Active rules whose invoice for the current period has not been prepared yet."""
    today = today or date.today()
    with db.connect() as conn:
        done = {(r["rule_id"], r["period"]) for r in conn.execute("SELECT rule_id, period FROM recurring_runs")}
    out = []
    for rule in list_rules():
        if not rule.active or today.day < rule.remind_day:
            continue
        key, start, end = _period(rule, today)
        if (rule.id, key) not in done:
            out.append(Due(rule, key, start, end))
    return out


def create_draft(item: Due) -> int:
    """Pre-filled draft for this rule and period. Deleting the draft brings the reminder back."""
    rule = item.rule
    doc = documents.Document(
        kind="invoice", client_id=rule.client_id, service_start=item.start, service_end=item.end,
        payment_days=account_mod.load().payment_days,
        lines=[documents.Line(rule.description, rule.quantity, rule.unit, rule.unit_price)],
    )
    doc_id = documents.save_draft(doc)
    with db.transaction() as conn:
        conn.execute("INSERT INTO recurring_runs (rule_id, period, document_id, created_at) VALUES (?, ?, ?, ?)",
                     (rule.id, item.period, doc_id, db.now_iso()))
    return doc_id


def skip(item: Due) -> None:
    """Nothing to invoice this period (e.g. holidays): silence the reminder without creating a draft."""
    with db.transaction() as conn:
        conn.execute("INSERT INTO recurring_runs (rule_id, period, document_id, created_at) VALUES (?, ?, NULL, ?)",
                     (item.rule.id, item.period, db.now_iso()))
