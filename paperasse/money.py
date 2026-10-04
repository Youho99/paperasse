"""Money and date helpers. Amounts are Decimal everywhere (never float) and stored as text."""
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")

MONTHS_FR = [
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
]


def to_decimal(value) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if value is None or value == "":
        return Decimal("0")
    return Decimal(str(value).replace(",", ".").replace(" ", ""))


def round_cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def fmt_eur(amount) -> str:
    """Format 1234.5 as '1 234,50 €' (French style)."""
    amount = round_cents(to_decimal(amount))
    return f"{amount:,.2f} €".replace(",", " ").replace(".", ",")


def fmt_qty(qty) -> str:
    """Format 1.50 as '1,5'."""
    text = f"{to_decimal(qty).normalize():f}"
    return text.replace(".", ",")


def fmt_date(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def parse_date(value) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)


def period_label(start: date, end: date) -> str:
    """Human label for a service period: 'septembre 2026' when it covers a whole month."""
    if start.day == 1 and start.year == end.year and start.month == end.month:
        next_month = date(end.year + end.month // 12, end.month % 12 + 1, 1)
        if (next_month - end).days == 1:
            return f"{MONTHS_FR[start.month - 1]} {start.year}"
    if start == end:
        return fmt_date(start)
    return f"du {fmt_date(start)} au {fmt_date(end)}"
