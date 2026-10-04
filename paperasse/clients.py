"""Client directory."""
from dataclasses import asdict, dataclass, fields

from . import db
from .validators import is_valid_fr_vat, is_valid_siren


@dataclass
class Client:
    name: str
    kind: str = "company"  # "company" or "individual"
    address_line1: str = ""
    address_line2: str = ""
    postcode: str = ""
    city: str = ""
    country_code: str = "FR"
    siren: str = ""
    vat_number: str = ""
    email: str = ""
    notes: str = ""
    archived: bool = False
    id: int | None = None

    @property
    def is_business(self) -> bool:
        return self.kind == "company"

    def problems(self) -> list[str]:
        """Blocking issues that prevent issuing an invoice to this client."""
        out = []
        if not self.name.strip():
            out.append("Nom manquant")
        if not (self.address_line1.strip() and self.postcode.strip() and self.city.strip()):
            out.append("Adresse incomplète")
        if self.is_business and self.country_code == "FR":
            if not self.siren.strip():
                out.append("SIREN manquant (obligatoire pour un client professionnel français)")
            elif not is_valid_siren(self.siren):
                out.append("SIREN invalide (clé de contrôle)")
        if self.vat_number.upper().startswith("FR") and not is_valid_fr_vat(self.vat_number):
            out.append("N° de TVA invalide (clé de contrôle)")
        return out


_COLUMNS = [f.name for f in fields(Client) if f.name != "id"]


def _from_row(row) -> Client:
    data = {k: row[k] for k in _COLUMNS}
    data["archived"] = bool(data["archived"])
    return Client(**data, id=row["id"])


def list_clients(include_archived: bool = False) -> list[Client]:
    query = "SELECT * FROM clients"
    if not include_archived:
        query += " WHERE archived = 0"
    with db.connect() as conn:
        return [_from_row(r) for r in conn.execute(query + " ORDER BY name COLLATE NOCASE")]


def get(client_id: int) -> Client:
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
    if row is None:
        raise KeyError(f"Client {client_id} not found")
    return _from_row(row)


def save(client: Client) -> int:
    values = [getattr(client, c) for c in _COLUMNS]
    with db.transaction() as conn:
        if client.id is None:
            cur = conn.execute(
                f"INSERT INTO clients ({', '.join(_COLUMNS)}, created_at) "
                f"VALUES ({', '.join('?' * len(_COLUMNS))}, ?)",
                [*values, db.now_iso()],
            )
            client.id = cur.lastrowid
            db.log(conn, "client.create", {"id": client.id, "name": client.name})
        else:
            conn.execute(
                f"UPDATE clients SET {', '.join(f'{c} = ?' for c in _COLUMNS)} WHERE id = ?",
                [*values, client.id],
            )
            db.log(conn, "client.update", {"id": client.id})
    return client.id


def delete(client_id: int) -> None:
    """Only possible if the client has no document. Otherwise, archive it."""
    with db.transaction() as conn:
        used = conn.execute("SELECT COUNT(*) FROM documents WHERE client_id = ?", (client_id,)).fetchone()[0]
        if used:
            raise ValueError("Ce client a des factures : archive-le plutôt que de le supprimer.")
        conn.execute("DELETE FROM clients WHERE id = ?", (client_id,))
        db.log(conn, "client.delete", {"id": client_id})


def snapshot(client: Client) -> dict:
    data = asdict(client)
    data.pop("archived")
    return data
