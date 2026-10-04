"""Figures that change over time (legal interest rate, thresholds) and how fresh they are.

Built-in defaults live in rules.py (checked for rules.DEFAULTS_YEAR). The user can override or complete
them from the "Taux & seuils" page; overrides are stored in the settings table and win over defaults.
"""
import json
from dataclasses import replace
from datetime import date

from . import db, rules

THRESHOLD_FIELDS = {
    "vat_threshold": "Seuil de franchise de TVA",
    "vat_threshold_high": "Seuil majoré de franchise de TVA",
    "micro_ceiling": "Plafond de CA micro-entreprise",
}


def _load() -> dict:
    with db.connect() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = 'figures'").fetchone()
    data = json.loads(row["value"]) if row else {}
    data.setdefault("legal_rates", {})
    data.setdefault("thresholds", {})
    data.setdefault("verified_year", {})
    return data


def _save(data: dict) -> None:
    with db.transaction() as conn:
        conn.execute("INSERT INTO settings (key, value) VALUES ('figures', ?) "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (json.dumps(data),))
        db.log(conn, "figures.save")


# ---------------------------------------------------------------- legal interest rate


def semester_of(day: date) -> tuple[int, int]:
    return day.year, 1 if day.month <= 6 else 2


def legal_rates() -> dict[tuple[int, int], tuple[float, str]]:
    """All known rates: {(year, semester): (rate, source)} with source 'Paperasse' or 'toi'."""
    out = {key: (rate, "Paperasse") for key, rate in rules.LEGAL_INTEREST_RATES.items()}
    for key, rate in _load()["legal_rates"].items():
        year, sem = key.split("-")
        out[(int(year), int(sem))] = (float(rate), "toi")
    return dict(sorted(out.items()))


def legal_rate(on: date) -> tuple[float, bool]:
    """Rate in force on that date, and whether it is actually known (else: latest known one)."""
    rates = legal_rates()
    key = semester_of(on)
    if key in rates:
        return rates[key][0], True
    return rates[max(rates)][0], False


def set_legal_rate(year: int, semester: int, rate: float) -> None:
    data = _load()
    data["legal_rates"][f"{year}-{semester}"] = rate
    _save(data)


# ---------------------------------------------------------------- thresholds


def category(key: str) -> rules.Category:
    """Category figures with the user's overrides applied."""
    overrides = _load()["thresholds"].get(key, {})
    return replace(rules.CATEGORIES[key], **{k: int(v) for k, v in overrides.items() if k in THRESHOLD_FIELDS})


def set_thresholds(key: str, values: dict[str, int]) -> None:
    data = _load()
    defaults = rules.CATEGORIES[key]
    data["thresholds"][key] = {k: int(v) for k, v in values.items() if int(v) != getattr(defaults, k)}
    _save(data)


# ---------------------------------------------------------------- freshness


def verified_year(kind: str) -> int:
    """Last year for which the user (or the built-in defaults) confirmed these figures. kind: urssaf|thresholds."""
    return int(_load()["verified_year"].get(kind, rules.DEFAULTS_YEAR))


def mark_verified(kind: str, year: int) -> None:
    data = _load()
    data["verified_year"][kind] = year
    _save(data)


def stale(today: date | None = None) -> list[str]:
    """What needs to be checked now, as short messages."""
    today = today or date.today()
    out = []
    if not legal_rate(today)[1]:
        year, sem = semester_of(today)
        out.append(f"Taux d'intérêt légal du {sem}{'er' if sem == 1 else 'e'} semestre {year} à renseigner "
                   "(sert au calcul des pénalités de retard).")
    if verified_year("urssaf") < today.year:
        out.append(f"Taux de cotisations URSSAF {today.year} à vérifier.")
    if verified_year("thresholds") < today.year:
        out.append(f"Seuils {today.year} (franchise de TVA, plafond micro) à vérifier.")
    return out
