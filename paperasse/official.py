"""Read official figures from the URSSAF's open-source rules ("modele-social", used by mon-entreprise.urssaf.fr).

Only figures stored as simple date-based variations are read (micro social contribution rates and micro
turnover ceilings). Anything with an unexpected shape raises OfficialFormatError instead of guessing.
"""
import json
import re
import urllib.request
from dataclasses import dataclass
from datetime import date

LATEST_URL = "https://registry.npmjs.org/modele-social/latest"
PACKAGE_URL = "https://cdn.jsdelivr.net/npm/modele-social@{version}/dist/index.js"

COTISATIONS = "dirigeant . auto-entrepreneur . cotisations et contributions . cotisations"
SOCIAL_RATE_RULES = {  # our category -> sub-rule of COTISATIONS holding the rate
    "bnc": "service BNC",
    "bic_services": "service BIC",
    "bic_sales": "vente restauration hébergement",
}
CEILING_RULES = {
    "bnc": "entreprise . chiffre d'affaires . seuil micro . libérale",
    "bic_services": "entreprise . chiffre d'affaires . seuil micro . libérale",
    "bic_sales": "entreprise . chiffre d'affaires . seuil micro . total",
}


class OfficialFormatError(ValueError):
    """The official rules changed shape: a human must look."""


@dataclass
class Official:
    version: str
    social_rate: dict[str, float]  # category -> %
    micro_ceiling: dict[str, int]  # category -> €/year


def _get(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "paperasse"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def download(timeout: float = 20.0) -> tuple[str, dict]:
    version = json.loads(_get(LATEST_URL, timeout))["version"]
    source = _get(PACKAGE_URL.format(version=version), timeout).decode("utf-8")
    return version, parse_package(source)


def parse_package(source: str) -> dict:
    match = re.search(r'export const json = /\*@__PURE__\*/ (".*?");\s*$', source, re.S | re.M)
    if not match:
        raise OfficialFormatError("Format du paquet modele-social inattendu")
    return json.loads(json.loads(match.group(1)))


def _condition_holds(condition: str, on: date) -> bool:
    m = re.fullmatch(r"\s*date\s*(>=|<=|<|>)\s*(\d{2})/(\d{4})\s*", condition)
    if not m:
        raise OfficialFormatError(f"Condition non reconnue : {condition!r}")
    op, month, year = m.group(1), int(m.group(2)), int(m.group(3))
    ref = (year, month)
    cur = (on.year, on.month)
    return {">=": cur >= ref, "<=": cur <= ref, "<": cur < ref, ">": cur > ref}[op]


def _number(text: str) -> float:
    m = re.fullmatch(r"\s*([\d.]+)\s*(%|€/an)?\s*", str(text))
    if not m:
        raise OfficialFormatError(f"Valeur non reconnue : {text!r}")
    return float(m.group(1))


def evaluate_variations(rule: dict, on: date) -> float:
    variations = rule.get("variations") if isinstance(rule, dict) else None
    if not isinstance(variations, list):
        raise OfficialFormatError("Règle sans 'variations'")
    for branch in variations:
        if "si" in branch:
            if not isinstance(branch["si"], str):
                raise OfficialFormatError(f"Condition complexe : {branch['si']!r}")
            if _condition_holds(branch["si"], on):
                return _number(branch["alors"])
        elif "sinon" in branch:
            return _number(branch["sinon"])
    raise OfficialFormatError("Aucune branche applicable")


def figures_on(rules: dict, on: date, version: str = "") -> Official:
    try:
        cotisations = rules[COTISATIONS]["avec"]
        social = {cat: evaluate_variations(cotisations[name]["avec"]["taux"], on)
                  for cat, name in SOCIAL_RATE_RULES.items()}
        ceilings = {cat: int(evaluate_variations(rules[name], on)) for cat, name in CEILING_RULES.items()}
    except (KeyError, TypeError) as err:
        raise OfficialFormatError(f"Règle introuvable : {err}") from err
    return Official(version, social, ceilings)
