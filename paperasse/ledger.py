"""Livre des recettes (mandatory cash-in register), URSSAF declarations and threshold alerts.

Micro-entrepreneurs declare and pay contributions on what was CASHED during the period,
not on what was invoiced.
"""
import calendar
import json
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from . import account as account_mod
from . import checklist, db, documents, figures, rules
from .money import MONTHS_FR, fmt_eur, parse_date, round_cents

# Entry point of the personal space (redirects to login). Deeper login URLs are per-session and expire.
DECLARATION_URL = "https://www.autoentrepreneur.urssaf.fr/services/"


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
    key: str  # "2026-09" (monthly) or "2026-T3" (quarterly)
    label: str
    start: date
    end: date
    deadline: date
    turnover: Decimal
    contributions: Decimal
    declared: bool = False
    declared_on: date | None = None  # optional: the user may not remember it
    declared_amount: Decimal | None = None  # optional, what was actually declared

    def status(self, today: date) -> str:
        if self.declared:
            return "Déclarée"
        if self.end >= today:
            return "En cours"
        if today <= self.deadline:
            return "À déclarer"
        return "Non renseignée"  # past deadline, no info: do not presume it was missed


def _month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def _declarations() -> dict[str, tuple[date | None, Decimal | None]]:
    with db.connect() as conn:
        rows = conn.execute("SELECT period, declared_on, amount FROM declarations").fetchall()
    return {
        r["period"]: (parse_date(r["declared_on"]), Decimal(r["amount"]) if r["amount"] is not None else None)
        for r in rows
    }


FIRST_DECLARATION_DELAY_DAYS = 90  # service-public.gouv.fr F36232: first declaration at least 90 days after start


def _regular_bounds(year: int, frequency: str) -> list[tuple[str, str, date, date]]:
    if frequency == "quarterly":
        return [(f"{year}-T{q}", f"T{q} {year}", date(year, 3 * q - 2, 1), _month_end(year, 3 * q))
                for q in range(1, 5)]
    return [(f"{year}-{m:02d}", f"{MONTHS_FR[m - 1].capitalize()} {year}", date(year, m, 1), _month_end(year, m))
            for m in range(1, 13)]


def deadline_for(period_end: date) -> date:
    """End of the month following the period (monthly and quarterly alike)."""
    return _month_end(period_end.year + (period_end.month == 12), period_end.month % 12 + 1)


def first_period_end(activity_start: date, frequency: str) -> date:
    """End of the first declaration: it groups every period from the start of activity until the first period
    that can be declared at least 90 days after the start (e.g. monthly, start 15/09 -> 15/09 to 31/12, declared
    in January, as in the service-public example). The exact date is shown in the URSSAF personal space."""
    earliest = activity_start + timedelta(days=FIRST_DECLARATION_DELAY_DAYS)
    year = activity_start.year
    while True:
        for _, _, _, end in _regular_bounds(year, frequency):
            if end >= activity_start and end + timedelta(days=1) >= earliest:
                return end
        year += 1


def declaration_periods(year: int, acc: account_mod.Account | None = None) -> list[Period]:
    """Declaration periods ending in `year`. None before the start of activity (nor without a start date); the
    first one starts on the start date and may span several months, or even the previous year."""
    acc = acc or account_mod.load()
    if not acc.activity_start:
        return []
    activity_start = date.fromisoformat(acc.activity_start)
    first_end = first_period_end(activity_start, acc.declaration_frequency)
    declared = _declarations()
    cashed = entries()
    periods = []
    for key, label, start, end in _regular_bounds(year, acc.declaration_frequency):
        if end < first_end:
            continue
        merged_keys = [key]
        if end == first_end:
            merged_keys = [k for y in range(activity_start.year, year + 1)
                           for k, _, _, e in _regular_bounds(y, acc.declaration_frequency)
                           if activity_start <= e <= end or k == key]
            start = activity_start
            label = (f"Du {start:%d/%m/%Y} au {end:%d/%m/%Y} (1re déclaration)"
                     if len(merged_keys) > 1 or start.day != 1 else label)
        deadline = deadline_for(end)
        ca = sum((e.amount for e in cashed if start <= e.date <= end), Decimal("0"))
        rate = Decimal(str(acc.rate_on(start))) / 100
        found = next((k for k in [key, *merged_keys] if k in declared), None)
        declared_on, declared_amount = declared.get(found, (None, None))
        periods.append(Period(key, label, start, end, deadline, ca, round_cents(ca * rate),
                              found is not None, declared_on, declared_amount))
    return periods


def due_declarations(today: date | None = None) -> list[Period]:
    """Closed periods whose deadline has not passed yet and that are not declared."""
    today = today or date.today()
    candidates = declaration_periods(today.year - 1) + declaration_periods(today.year)
    return [p for p in candidates if p.end < today <= p.deadline and not p.declared]


# Field names on the URSSAF declaration form (autoentrepreneur.urssaf.fr, December 2026). The form shows every
# field; only the one matching the category gets the turnover, the others stay at 0.
FORM_FIELDS = {
    "bic_sales": "Montant BIC ventes",
    "bic_services": "Montant BIC prestations",
    "bnc": "Montant BNC",
}
OTHER_FORM_FIELDS = ("Montant LMTC",)  # furnished tourist rentals, never filled by Paperasse users


def period_entries(period: Period) -> list[Entry]:
    return [e for e in entries(period.start.year) if period.start <= e.date <= period.end]


def declaration_guide(period: Period, acc: account_mod.Account | None = None) -> list[str]:
    """Step-by-step help to fill the URSSAF form for this period, as Markdown (one string per step)."""
    acc = acc or account_mod.load()
    whole = period.turnover.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    if whole == period.turnover:
        amount = f"**{whole} €**"
    else:
        amount = f"**{fmt_eur(period.turnover)}** (ou **{whole} €** si le formulaire n'accepte que des euros entiers)"
    others = ", ".join(f"« {v} »" for k, v in FORM_FIELDS.items() if k != acc.category)
    others += "".join(f", « {v} »" for v in OTHER_FORM_FIELDS)
    computed = ["la formation professionnelle"]
    if acc.category != "bnc":
        computed.append("la taxe pour frais de chambre consulaire")
    if acc.versement_liberatoire:
        computed.append("l'impôt (versement libératoire)")
    computed_text = ", ".join(computed[:-1]) + " et " + computed[-1] if len(computed) > 1 else computed[0]
    acre_end = acc.acre_end()
    rate = (f"{acc.rate_on(period.start):.1f} %".replace(".", ",")
            + (", ACRE incluse" if acre_end and period.start <= acre_end else ""))
    return [
        f"Connecte-toi sur [autoentrepreneur.urssaf.fr]({DECLARATION_URL}), menu **Déclarer et payer**, "
        f"échéance **{period.label}**.",
        f"Case **« {FORM_FIELDS[acc.category]} »** : saisis {amount}. C'est le CA **encaissé** du "
        f"{period.start.strftime('%d/%m' if period.start.year == period.end.year else '%d/%m/%Y')} "
        f"au {period.end:%d/%m/%Y} (sommes reçues, pas les factures émises)."
        + (" Même à 0 €, saisis 0 et valide : la déclaration est obligatoire." if period.turnover == 0 else ""),
        f"Laisse **0** dans les autres cases : {others}.",
        f"Rien d'autre à saisir : {computed_text}, l'URSSAF {'les calcule' if len(computed) > 1 else 'la calcule'} "
        "à partir de ce CA.",
        f"Contrôle : le total affiché devrait être proche de **{fmt_eur(period.contributions)}** ({rate})"
        + (", un peu plus avec la taxe de chambre consulaire. " if acc.category != "bnc" else ". ") +
        "Quelques euros d'écart = arrondis ; un gros écart = vérifier la catégorie et les taux dans Mon compte.",
        f"Valide, puis paie avant le **{period.deadline:%d/%m/%Y}** (prélèvement SEPA à l'échéance, ou carte) "
        "et télécharge le justificatif.",
        "Reviens ici : **Marquer comme déclarée**.",
    ]


def mark_declared(period_key: str, declared_on: date | None = None, amount: Decimal | None = None) -> None:
    with db.transaction() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO declarations (period, declared_on, amount, created_at) VALUES (?, ?, ?, ?)",
            (period_key, declared_on.isoformat() if declared_on else None,
             str(amount) if amount is not None else None, db.now_iso()),
        )
        db.log(conn, "declaration.mark", {"period": period_key, "amount": str(amount)})


def unmark_declared(period_key: str) -> None:
    with db.transaction() as conn:
        conn.execute("DELETE FROM declarations WHERE period = ?", (period_key,))
        db.log(conn, "declaration.unmark", {"period": period_key})


@dataclass
class TaxSummary:
    year: int
    turnover: Decimal
    box: str
    abatement_pct: float
    taxable: Decimal  # estimated taxable income after the flat-rate allowance (if no versement libératoire)
    versement_liberatoire: bool


def tax_summary(year: int, acc: account_mod.Account | None = None) -> TaxSummary:
    """What to report on the 2042-C-PRO (filed in spring of year + 1)."""
    acc = acc or account_mod.load()
    cat = figures.category(acc.category)
    ca = sum((e.amount for e in entries(year)), Decimal("0"))
    allowance = max(round_cents(ca * Decimal(cat.abatement) / 100), Decimal(rules.MIN_ABATEMENT))
    taxable = max(ca - allowance, Decimal("0"))
    box = cat.tax_box_vl if acc.versement_liberatoire else cat.tax_box
    return TaxSummary(year, ca, box, cat.abatement, taxable, acc.versement_liberatoire)


@dataclass
class Alert:
    level: str  # "error", "warning", "info", "success"
    message: str


def alerts(today: date | None = None) -> list[Alert]:
    today = today or date.today()
    acc = account_mod.load()
    cat = figures.category(acc.category)
    out: list[Alert] = []

    problems = acc.problems()
    if problems:
        out.append(Alert("error", "Mon compte incomplet : " + ", ".join(problems)))
    if not checklist.is_done("urssaf_category"):
        out.append(Alert("warning", f"Catégorie URSSAF à confirmer (actuellement : {cat.label}, réglage par défaut). "
                                    "Mon compte → URSSAF → Vérifier avec mon SIRET."))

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
        if not doc.is_draft and not documents.verify_pdf(doc):
            out.append(Alert("error", f"Le PDF archivé de {doc.number} est manquant ou a été modifié !"))

    return out
