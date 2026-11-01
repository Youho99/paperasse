"""Admin obligations checklist. Items are defined here; only their done/note state is stored."""
from dataclasses import dataclass

from . import db


@dataclass(frozen=True)
class Item:
    key: str
    title: str
    why: str
    link: str = ""


ITEMS = [
    Item(
        "reception_platform",
        "Choisir une plateforme agréée pour RECEVOIR les factures électroniques",
        "Obligatoire pour toutes les entreprises depuis le 01/09/2026 (amende 500 €, puis 1 000 €/trimestre). "
        "Plusieurs plateformes proposent une offre gratuite pour les micro-entrepreneurs.",
        "https://www.impots.gouv.fr/je-consulte-la-liste-des-plateformes-agreees",
    ),
    Item(
        "impots_pro",
        "Activer l'espace professionnel sur impots.gouv.fr",
        "Nécessaire pour la CFE, les avis d'imposition pro et l'annuaire de la facturation électronique.",
        "https://www.impots.gouv.fr/professionnel",
    ),
    Item(
        "urssaf_category",
        "Vérifier sa catégorie BIC / BNC dans l'espace URSSAF",
        "Elle fixe le taux de cotisations. « Mon compte → URSSAF → Vérifier avec mon SIRET » la déduit de ton "
        "code APE ; en cas de doute, le formulaire de déclaration URSSAF l'indique en titre "
        "(« En lien avec votre activité commerciale / artisanale / libérale »).",
        "https://autoentrepreneur.urssaf.fr",
    ),
    Item(
        "vat_number",
        "Demander un numéro de TVA intracommunautaire (gratuit, auprès du SIE)",
        "Même en franchise de TVA, il est attendu dans les factures électroniques (EN 16931). "
        "À ajouter ensuite dans « Mon compte ».",
        "https://www.impots.gouv.fr/professionnel",
    ),
    Item(
        "bank_account",
        "Avoir un compte bancaire dédié à l'activité",
        "Obligatoire si le CA dépasse 10 000 € deux années civiles de suite.",
    ),
    Item(
        "offsite_backup",
        "Sauvegarder régulièrement les factures hors du PC",
        "Les factures doivent être conservées 10 ans. Utiliser la page « Sauvegarde ».",
    ),
    Item(
        "emission_2027",
        "Avant le 01/09/2027 : émettre les factures via la plateforme agréée",
        "Les PDF générés sont déjà au format Factur-X EN 16931 : il suffira de les déposer sur la plateforme.",
    ),
]


def states() -> dict[str, dict]:
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM checklist").fetchall()
    return {r["key"]: {"done": bool(r["done"]), "done_at": r["done_at"], "note": r["note"]} for r in rows}


def is_done(key: str) -> bool:
    return states().get(key, {}).get("done", False)


def set_state(key: str, done: bool, note: str) -> None:
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO checklist (key, done, done_at, note) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET done = excluded.done, note = excluded.note, "
            "done_at = CASE WHEN excluded.done AND NOT checklist.done THEN excluded.done_at "
            "WHEN NOT excluded.done THEN NULL ELSE checklist.done_at END",
            (key, int(done), db.now_iso() if done else None, note),
        )
