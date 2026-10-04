"""Company lookup in the free public French directory (recherche-entreprises.api.gouv.fr).

This is the only feature that talks to the Internet, and only when the user clicks "Rechercher".
"""
import json
import urllib.parse
import urllib.request
from dataclasses import dataclass

from .validators import digits

API_URL = "https://recherche-entreprises.api.gouv.fr/search"


@dataclass
class Company:
    siren: str
    name: str
    address_line1: str
    address_line2: str
    postcode: str
    city: str
    active: bool

    @property
    def label(self) -> str:
        status = "" if self.active else " (fermée)"
        return f"{self.name} — {self.postcode} {self.city} — SIREN {self.siren}{status}"


SMALL_WORDS = {"de", "du", "des", "la", "le", "les", "et", "sur", "sous", "en", "aux", "au"}


def nice_case(text: str) -> str:
    """'3 RUE DES LILAS' -> '3 Rue des Lilas'."""
    words = (text or "").lower().split()
    out = []
    for i, word in enumerate(words):
        if i and word in SMALL_WORDS:
            out.append(word)
        elif word.startswith(("d'", "l'")) and len(word) > 2:
            out.append(word[:2] + word[2:].capitalize())
        else:
            out.append("-".join(part.capitalize() for part in word.split("-")))
    return " ".join(out)


def _address(siege: dict) -> str:
    parts = [siege.get("numero_voie"), siege.get("indice_repetition"), siege.get("type_voie"), siege.get("libelle_voie")]
    return nice_case(" ".join(str(p) for p in parts if p))


def search(query: str, limit: int = 5, timeout: float = 8.0) -> list[Company]:
    """Search by SIREN, SIRET or name. Raises OSError/ValueError on network problems."""
    query = query.strip()
    if len(digits(query)) in (9, 14) and len(digits(query)) == len(query.replace(" ", "")):
        query = digits(query)[:9]  # SIRET -> SIREN
    url = f"{API_URL}?{urllib.parse.urlencode({'q': query, 'page': 1, 'per_page': limit})}"
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "paperasse"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.load(response)
    out = []
    for r in data.get("results", []):
        siege = r.get("siege") or {}
        out.append(Company(
            siren=r.get("siren", ""),
            name=r.get("nom_raison_sociale") or r.get("nom_complet") or "",
            address_line1=_address(siege),
            address_line2=nice_case(siege.get("complement_adresse") or ""),
            postcode=siege.get("code_postal") or "",
            city=nice_case(siege.get("libelle_commune") or ""),
            active=r.get("etat_administratif") == "A",
        ))
    return out
