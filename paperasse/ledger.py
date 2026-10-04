"""Livre des recettes (mandatory cash-in register), URSSAF declarations and threshold alerts.

Micro-entrepreneurs declare and pay contributions on what was CASHED during the period,
not on what was invoiced.
"""
import calendar
import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from . import account as account_mod
from . import db, documents, rules
from .money import MONTHS_FR, fmt_eur, parse_date, round_cents


@dataclass
class Entry:
    date: date
    number: str
    client: str
    nature: str
    amount: Decimal  # negative for refunds
    method: str
    reference: str


def entries(year: int | None = None) -> list[Entry]:
    query = (
        "SELECT p.date, p.amount, p.method, p.reference, d.kind, d.number, d.buyer_snapshot "
        "FROM payments p JOIN documents d ON d.id = p.document_id"
    )
    params: tuple = ()
    if year is not None:
        query += " WHERE p.date LIKE ?"
        params = (f"{year}-%",)
    out = []
    with db.connect() as conn:
        for r in conn.execute(query + " ORDER BY p.date, p.id", params):
            sign = -1 if r["kind"] == "credit_note" else 1
            out.append(Entry(
                date=parse_date(r["date"]),
                number=r["number"],
                client=json.loads(r["buyer_snapshot"])["name"],
                nature="Prestation de services" if sign > 0 else "Remboursement (avoir)",
                amount=sign * Decimal(r["amount"]),
                method=rules.PAYMENT_METHODS.get(r["method"], r["method"]),
                reference=r["reference"],
            ))
    return out


def turnover(start: date, end: date) -> Decimal:
    return sum((e.amount for e in entries() if start <= e.date <= end), Decimal("0"))


def monthly_totals(year: int) -> list[tuple[str, Decimal]]:
    totals = [Decimal("0")] * 12
    for e in entries(year):
        totals[e.date.month - 1] += e.amount
    return [(MONTHS_FR[i].capitalize(), totals[i]) for i in range(12)]


@dataclass
class Period:
    label: str
    start: date
    end: date
    deadline: date
    turnover: Decimal
    contributions: Decimal


def _month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def declaration_periods(year: int, acc: account_mod.Account | None = None) -> list[Period]:
    acc = acc or account_mod.load()
    rate = Decimal(str(acc.total_rate)) / 100
    if acc.declaration_frequency == "quarterly":
        bounds = [(f"T{q} {year}", date(year, 3 * q - 2, 1), _month_end(year, 3 * q)) for q in range(1, 5)]
    else:
        bounds = [(f"{MONTHS_FR[m - 1].capitalize()} {year}", date(year, m, 1), _month_end(year, m)) for m in range(1, 13)]
    periods = []
    for label, start, end in bounds:
        next_month = end.month % 12 + 1
        next_year = end.year + (1 if end.month == 12 else 0)
        deadline = _month_end(next_year, next_month)  # end of the month following the period
        ca = turnover(start, end)
        periods.append(Period(label, start, end, deadline, ca, round_cents(ca * rate)))
    return periods


def current_declaration(today: date | None = None) -> Period | None:
    """The period whose declaration is due next (the last closed period)."""
    today = today or date.today()
    candidates = declaration_periods(today.year) + declaration_periods(today.year - 1)
    closed = [p for p in candidates if p.end < today <= p.deadline]
    return closed[0] if closed else None


@dataclass
class Alert:
    level: str  # "error", "warning", "info", "success"
    message: str


def alerts(today: date | None = None) -> list[Alert]:
    today = today or date.today()
    acc = account_mod.load()
    cat = rules.CATEGORIES[acc.category]
    out: list[Alert] = []

    problems = acc.problems()
    if problems:
        out.append(Alert("error", "Mon compte incomplet : " + ", ".join(problems)))

    year_ca = turnover(date(today.year, 1, 1), date(today.year, 12, 31))
    last_year_ca = turnover(date(today.year - 1, 1, 1), date(today.year - 1, 12, 31))

    if year_ca > cat.vat_threshold_high:
        out.append(Alert("error", f"CA {today.year} au-dessus du seuil majoré de franchise TVA "
                                  f"({fmt_eur(cat.vat_threshold_high)}) : TVA due dès le jour du dépassement."))
    elif year_ca > cat.vat_threshold:
        out.append(Alert("warning", f"CA {today.year} au-dessus du seuil de franchise TVA ({fmt_eur(cat.vat_threshold)}). "
                                    "Si l'année précédente l'était aussi, la franchise est perdue."))
    elif year_ca > Decimal(cat.vat_threshold) * Decimal("0.8"):
        out.append(Alert("info", f"CA à plus de 80 % du seuil de franchise TVA ({fmt_eur(cat.vat_threshold)})."))

    if year_ca > cat.micro_ceiling:
        out.append(Alert("warning", f"CA au-dessus du plafond micro-entreprise ({fmt_eur(cat.micro_ceiling)})."))

    if year_ca > rules.CFE_EXEMPTION_LIMIT:
        out.append(Alert("info", f"CA > {fmt_eur(rules.CFE_EXEMPTION_LIMIT)} : la CFE sera due (avis en fin d'année)."))

    if year_ca > rules.DEDICATED_ACCOUNT_LIMIT and last_year_ca > rules.DEDICATED_ACCOUNT_LIMIT:
        out.append(Alert("info", "CA > 10 000 € deux années de suite : compte bancaire dédié obligatoire."))

    all_entries = entries()
    if all_entries:
        last = max(e.date for e in all_entries if e.amount > 0) if any(e.amount > 0 for e in all_entries) else None
        if last:
            months = (today.year - last.year) * 12 + today.month - last.month
            if months >= 18:
                out.append(Alert("warning", f"Aucun encaissement depuis {months} mois : radiation automatique "
                                            f"après {rules.INACTIVITY_MONTHS} mois sans CA."))

    for doc in documents.list_documents():
        if doc.kind == "invoice" and doc.state(today) == "En retard":
            out.append(Alert("warning", f"Facture {doc.number} en retard ({fmt_eur(doc.balance)} restant, "
                                        f"échéance {doc.due_date:%d/%m/%Y})."))
        if not doc.is_draft and not documents.verify_pdf(doc):
            out.append(Alert("error", f"Le PDF archivé de {doc.number} est manquant ou a été modifié !"))

    current = current_declaration(today)
    if current:
        out.append(Alert("info", f"Déclaration URSSAF {current.label} à faire avant le "
                                 f"{current.deadline:%d/%m/%Y} : {fmt_eur(current.turnover)} encaissés "
                                 f"(≈ {fmt_eur(current.contributions)} de cotisations)."))
    return out
