"""French micro-entreprise rules and figures.

These numbers change over time: check them yearly on urssaf.fr / impots.gouv.fr.
Last checked: October 2026.
"""

DEFAULTS_YEAR = 2026  # the figures below were checked for this year (see figures.stale())
from dataclasses import dataclass

VAT_EXEMPTION_TEXT = "TVA non applicable, art. 293 B du CGI"
VAT_EXEMPTION_CODE = "VATEX-FR-FRANCHISE"  # code used in e-invoices (Factur-X)

LATE_PAYMENT_TEXT = (
    "En cas de retard de paiement : pénalités au taux de 3 fois le taux d'intérêt légal."
)
RECOVERY_FEE_TEXT = (
    "Indemnité forfaitaire pour frais de recouvrement de 40 € (art. L441-10 du Code de commerce)."
)
NO_DISCOUNT_TEXT = "Pas d'escompte pour paiement anticipé."

# Taux de l'intérêt légal, "autres cas" (creditor is a professional), per (year, semester).
# Published each semester by ministerial order. Late-payment penalties between professionals are
# at least 3 times this rate (that is what the invoices state).
LEGAL_INTEREST_RATES = {
    (2026, 2): 2.75,
}
LATE_PENALTY_MULTIPLIER = 3
RECOVERY_FEE = 40  # € per unpaid invoice, business clients only

# ACRE: reduced social contributions until the end of the 3rd civil quarter after the start of activity.
# Reduction is 50 % for activities started before 01/07/2026, 25 % from that date.
ACRE_REFORM_DATE = (2026, 7, 1)
ACRE_REDUCTION_BEFORE = 0.50
ACRE_REDUCTION_AFTER = 0.25

CFE_EXEMPTION_LIMIT = 5_000  # no CFE when annual turnover <= this amount
DEDICATED_ACCOUNT_LIMIT = 10_000  # dedicated bank account required above this, 2 years in a row
INACTIVITY_MONTHS = 24  # automatic deregistration after this many months without turnover


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    social_rate: float  # % of cashed turnover
    cfp_rate: float  # "contribution à la formation professionnelle", %
    vl_rate: float  # optional "versement libératoire" of income tax, %
    micro_ceiling: int  # max annual turnover to stay micro
    vat_threshold: int  # VAT franchise base threshold
    vat_threshold_high: int  # VAT franchise increased threshold (immediate loss above)
    tax_box: str  # 2042-C-PRO box for the yearly turnover (regime micro, without versement libératoire)
    tax_box_vl: str  # same, with versement libératoire
    abatement: float  # flat-rate allowance applied by the tax office (%)


CATEGORIES = {
    "bnc": Category(
        "bnc", "BNC - prestations de services libérales", 25.6, 0.2, 2.2, 83_600, 37_500, 41_250, "5HQ", "5TE", 34
    ),
    "bic_services": Category(
        "bic_services", "BIC - prestations de services commerciales/artisanales", 21.2, 0.1, 1.7,
        83_600, 37_500, 41_250, "5KP", "5TB", 50,
    ),
    "bic_sales": Category(
        "bic_sales", "BIC - vente de marchandises", 12.3, 0.1, 1.0, 203_100, 85_000, 93_500, "5KO", "5TA", 71
    ),
}

MIN_ABATEMENT = 305  # € minimum flat-rate allowance

# Likely category from the APE code's division (2 first digits), only where the link is clear-cut. The URSSAF
# decides: its declaration form says "En lien avec votre activité commerciale / artisanale / libérale". Divisions
# that can go either way (e.g. 62, IT consulting) are left out on purpose.
NAF_CATEGORIES = {
    **dict.fromkeys(("45", "46", "47", "55", "56"), "bic_sales"),  # trade, accommodation, catering
    # building, transport, data processing and hosting, repairs, personal services
    **dict.fromkeys(("41", "42", "43", "49", "63", "95", "96"), "bic_services"),
    # legal and accounting, engineering, design/photo/translation, teaching, health, arts
    **dict.fromkeys(("69", "71", "74", "85", "86", "90"), "bnc"),
}


def likely_category(naf: str, artisan: bool) -> str | None:
    """Category suggested by the APE code, or None when it cannot tell."""
    return NAF_CATEGORIES.get(naf[:2]) or ("bic_services" if artisan else None)

PAYMENT_METHODS = {
    "transfer": "Virement",
    "card": "Carte",
    "check": "Chèque",
    "cash": "Espèces",
    "other": "Autre",
}

# UN/ECE Recommendation 20 unit codes used in Factur-X
UNITS = {
    "unit": ("unité", "C62"),
    "hour": ("heure", "HUR"),
    "day": ("jour", "DAY"),
    "month": ("mois", "MON"),
    "lump": ("forfait", "C62"),
}
