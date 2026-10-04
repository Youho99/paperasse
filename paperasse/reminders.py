"""Payment reminders ("relances") and late-payment penalties for overdue invoices."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from . import db, rules
from .mail import Draft, _signature
from .money import fmt_date, fmt_eur, parse_date, round_cents

LEVELS = {
    1: "Relance amiable",
    2: "Deuxième relance",
    3: "Mise en demeure",
}
# Suggested minimum days late for each level
LEVEL_DAYS = {1: 1, 2: 15, 3: 30}


@dataclass
class Penalties:
    days_late: int
    rate: float  # annual %, already multiplied
    rate_known: bool  # False if the legal rate for that semester is not in rules.py yet
    interest: Decimal
    recovery_fee: Decimal

    @property
    def total(self) -> Decimal:
        return self.interest + self.recovery_fee


def legal_rate(on: date) -> tuple[float, bool]:
    """Legal interest rate in force on that date. Falls back to the latest known one."""
    key = (on.year, 1 if on.month <= 6 else 2)
    if key in rules.LEGAL_INTEREST_RATES:
        return rules.LEGAL_INTEREST_RATES[key], True
    return rules.LEGAL_INTEREST_RATES[max(rules.LEGAL_INTEREST_RATES)], False


def penalties(doc, today: date | None = None) -> Penalties:
    today = today or date.today()
    days = max((today - doc.due_date).days, 0)
    base, known = legal_rate(doc.due_date)
    rate = base * rules.LATE_PENALTY_MULTIPLIER
    interest = round_cents(doc.balance * Decimal(str(rate)) / 100 * days / 365) if days else Decimal("0")
    fee = Decimal(rules.RECOVERY_FEE) if days and doc.buyer.get("kind") == "company" else Decimal("0")
    return Penalties(days, rate, known, interest, fee)


def history(doc_id: int) -> list[tuple[int, date]]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT kind, sent_on FROM document_sendings WHERE document_id = ? AND kind LIKE 'reminder%' "
            "ORDER BY sent_on", (doc_id,)).fetchall()
    return [(int(r["kind"][-1]), parse_date(r["sent_on"])) for r in rows]


def suggested_level(doc, today: date | None = None) -> int:
    today = today or date.today()
    days = (today - doc.due_date).days
    done = max((level for level, _ in history(doc.id)), default=0)
    by_delay = max(level for level, min_days in LEVEL_DAYS.items() if days >= min_days)
    return min(max(done + 1, by_delay), 3)


def record(doc_id: int, level: int, when: date) -> None:
    with db.transaction() as conn:
        conn.execute("INSERT INTO document_sendings (document_id, sent_on, channel, kind, created_at) "
                     "VALUES (?, ?, '', ?, ?)", (doc_id, when.isoformat(), f"reminder{level}", db.now_iso()))
        db.log(conn, "document.reminder", {"id": doc_id, "level": level})


def draft(doc, level: int, today: date | None = None) -> Draft:
    today = today or date.today()
    p = penalties(doc, today)
    seller, buyer = doc.seller, doc.buyer
    facts = (f"la facture n° {doc.number} du {fmt_date(doc.issue_date)}, d'un montant restant dû de "
             f"{fmt_eur(doc.balance)}, arrivée à échéance le {fmt_date(doc.due_date)}")
    if level == 1:
        body = (f"Bonjour,\n\nSauf erreur de ma part, {facts}, n'a pas encore été réglée.\n"
                "Il s'agit peut-être d'un simple oubli : je vous remercie de bien vouloir procéder au virement "
                "dans les meilleurs délais (coordonnées bancaires sur la facture, ci-jointe).\n"
                "Si le paiement a été effectué entre-temps, merci de ne pas tenir compte de ce message.\n")
    elif level == 2:
        body = (f"Bonjour,\n\nMalgré ma précédente relance, {facts}, reste impayée à ce jour "
                f"({p.days_late} jours de retard).\n"
                "Je vous remercie de procéder au règlement sous 8 jours.\n"
                f"Pour rappel, conformément à nos conditions et à l'article L441-10 du Code de commerce, "
                f"des pénalités de retard ({p.rate:.2f} % par an) et une indemnité forfaitaire de "
                f"{rules.RECOVERY_FEE} € sont exigibles.\n")
    else:
        body = (f"Madame, Monsieur,\n\nPar la présente, je vous mets en demeure de régler {facts}.\n\n"
                f"À ce jour ({fmt_date(today)}), {p.days_late} jours de retard, les sommes dues sont :\n"
                f"- principal : {fmt_eur(doc.balance)}\n"
                f"- pénalités de retard ({p.rate:.2f} % par an) : {fmt_eur(p.interest)}\n"
                + (f"- indemnité forfaitaire pour frais de recouvrement : {fmt_eur(p.recovery_fee)}\n"
                   if p.recovery_fee else "")
                + f"soit un total de {fmt_eur(doc.balance + p.total)}.\n\n"
                "À défaut de paiement sous 8 jours à compter de la réception de ce courrier, je me réserverai "
                "le droit d'engager une procédure de recouvrement (injonction de payer).\n")
    body += f"\nCordialement,\n{_signature(seller)}"
    subject = f"{LEVELS[level]} - facture {doc.number} - {seller['name']}"
    return Draft(buyer.get("email", ""), subject, body)
