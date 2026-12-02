"""The user's own business info ("Mon compte"), stored as JSON in the settings table."""
import json
from dataclasses import asdict, dataclass, fields
from datetime import date

from . import db, rules
from .validators import is_valid_bic, is_valid_fr_vat, is_valid_iban, is_valid_siret


@dataclass
class Account:
    # Identity
    name: str = ""
    legal_form: str = "EI"  # "EI" or "Entrepreneur individuel" must appear next to the name
    trade_name: str = ""
    address_line1: str = ""
    address_line2: str = ""
    postcode: str = ""
    city: str = ""
    country_code: str = "FR"
    siret: str = ""
    vat_number: str = ""  # intra-EU VAT number, optional in franchise but needed for e-invoicing
    email: str = ""
    phone: str = ""
    registration_note: str = ""  # e.g. "Dispensé d'immatriculation au RCS et au RM"
    # Bank
    bank_holder: str = ""
    iban: str = ""
    bic: str = ""
    # Invoicing defaults
    payment_days: int = 30
    # URSSAF
    category: str = "bnc"
    declaration_frequency: str = "monthly"  # or "quarterly"
    frequency_confirmed: bool = False  # chosen by the user, not just the default (Premiers pas asks for it)
    social_rate: float = rules.CATEGORIES["bnc"].social_rate
    cfp_rate: float = rules.CATEGORIES["bnc"].cfp_rate
    versement_liberatoire: bool = False
    vl_rate: float = rules.CATEGORIES["bnc"].vl_rate
    activity_start: str = ""  # ISO date, needed for ACRE
    acre: bool = False

    @property
    def siren(self) -> str:
        return "".join(c for c in self.siret if c.isdigit())[:9]

    @property
    def display_name(self) -> str:
        return f"{self.name} {self.legal_form}".strip()

    @property
    def total_rate(self) -> float:
        """Full rate, without ACRE."""
        rate = self.social_rate + self.cfp_rate
        if self.versement_liberatoire:
            rate += self.vl_rate
        return rate

    def acre_end(self) -> date | None:
        """Last day of ACRE: end of the 3rd civil quarter following the quarter of the start of activity."""
        if not (self.acre and self.activity_start):
            return None
        start = date.fromisoformat(self.activity_start)
        quarter = (start.month - 1) // 3 + 3  # 0-based quarter index, +3 quarters
        year, q = start.year + quarter // 4, quarter % 4
        end_month = 3 * q + 3
        return date(year, end_month, 31 if end_month in (3, 12) else 30)

    def acre_reduction(self) -> float:
        if not (self.acre and self.activity_start):
            return 0.0
        start = date.fromisoformat(self.activity_start)
        return rules.ACRE_REDUCTION_BEFORE if start < date(*rules.ACRE_REFORM_DATE) else rules.ACRE_REDUCTION_AFTER

    def rate_on(self, day: date) -> float:
        """Total rate applicable to turnover cashed on that day (ACRE only reduces social contributions)."""
        end = self.acre_end()
        if end and day <= end:
            return self.total_rate - self.social_rate * self.acre_reduction()
        return self.total_rate

    def problems(self) -> list[str]:
        """Blocking issues that prevent issuing a valid invoice."""
        out = []
        for attr, label in [
            ("name", "Nom"), ("address_line1", "Adresse"), ("postcode", "Code postal"),
            ("city", "Ville"), ("siret", "SIRET"), ("iban", "IBAN"), ("bic", "BIC"),
            ("bank_holder", "Titulaire du compte"),
        ]:
            if not str(getattr(self, attr)).strip():
                out.append(f"{label} manquant")
        if self.siret and not is_valid_siret(self.siret):
            out.append("SIRET invalide (clé de contrôle)")
        if self.iban and not is_valid_iban(self.iban):
            out.append("IBAN invalide (clé de contrôle)")
        if self.bic and not is_valid_bic(self.bic):
            out.append("BIC invalide (format)")
        if self.vat_number and self.vat_number.upper().startswith("FR") and not is_valid_fr_vat(self.vat_number):
            out.append("N° de TVA invalide (clé de contrôle)")
        return out

    def setup_missing(self) -> list[str]:
        """What is still needed before the app opens all its pages ("Premiers pas")."""
        out = self.problems()
        if not self.activity_start:
            out.append("Date de début d'activité manquante")
        if not self.frequency_confirmed:
            out.append("Fréquence de déclaration URSSAF (mensuelle ou trimestrielle) à choisir")
        return out


def load() -> Account:
    with db.connect() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = 'account'").fetchone()
    if row is None:
        return Account()
    data = json.loads(row["value"])
    known = {f.name for f in fields(Account)}
    return Account(**{k: v for k, v in data.items() if k in known})


def save(account: Account) -> None:
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES ('account', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (json.dumps(asdict(account), ensure_ascii=False),),
        )
        db.log(conn, "account.save")


def snapshot(account: Account) -> dict:
    """Frozen copy stored inside each issued document."""
    return asdict(account)
