"""Company lookup in the free public French directory (recherche-entreprises.api.gouv.fr).

Only called when the user clicks a button ("Rechercher", "Vérifier avec mon SIRET").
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
    created: str = ""  # ISO start of the current activity (see search())
    naf: str = ""  # APE code
    artisan: bool = False  # registered in the Répertoire des métiers
    vat_number: str = ""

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


@dataclass
class Activity:
    naf: str  # APE code, e.g. "63.11Z"
    artisan: bool  # registered in the Répertoire des métiers


def _results(query: str, limit: int, timeout: float) -> list[dict]:
    query = query.strip()
    if len(digits(query)) in (9, 14) and len(digits(query)) == len(query.replace(" ", "")):
        query = digits(query)[:9]  # SIRET -> SIREN
    url = f"{API_URL}?{urllib.parse.urlencode({'q': query, 'page': 1, 'per_page': limit})}"
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "paperasse"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response).get("results", [])


def activity(siren: str, timeout: float = 8.0) -> Activity | None:
    """Registered activity of a SIREN, or None if unknown. Raises OSError/ValueError on network problems."""
    for r in _results(siren, 1, timeout):
        siege = r.get("siege") or {}
        naf = siege.get("activite_principale") or r.get("activite_principale")
        if r.get("siren") == digits(siren)[:9] and naf:
            return Activity(naf, bool(siege.get("activite_principale_registre_metier")))
    return None


def search(query: str, limit: int = 5, timeout: float = 8.0) -> list[Company]:
    """Search by SIREN, SIRET or name. Raises OSError/ValueError on network problems."""
    out = []
    for r in _results(query, limit, timeout):
        siege = r.get("siege") or {}
        out.append(Company(
            siren=r.get("siren", ""),
            name=r.get("nom_raison_sociale") or r.get("nom_complet") or "",
            address_line1=_address(siege),
            address_line2=nice_case(siege.get("complement_adresse") or ""),
            postcode=siege.get("code_postal") or "",
            city=nice_case(siege.get("libelle_commune") or ""),
            active=r.get("etat_administratif") == "A",
            # An individual keeps one SIREN for life: after a previous activity, the company date (unité légale)
            # is the first one ever. The current activity starts with its establishment (siège).
            created=siege.get("date_creation") or r.get("date_creation") or "",
            naf=siege.get("activite_principale") or r.get("activite_principale") or "",
            artisan=bool(siege.get("activite_principale_registre_metier")),
            vat_number=next(iter(r.get("tva") or []), "") or "",
        ))
    return out
