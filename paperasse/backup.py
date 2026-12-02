"""Backups: one zip with a consistent copy of the database and every issued PDF."""
import io
import os
import re
import sqlite3
import stat
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from . import config, db


def create_backup() -> Path:
    db.init_db()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = config.backups_dir() / f"paperasse_{stamp}.zip"
    with tempfile.TemporaryDirectory() as tmp:
        # SQLite backup API: safe copy even if the app is running
        db_copy = Path(tmp) / "paperasse.sqlite3"
        src, dst = sqlite3.connect(config.db_path()), sqlite3.connect(db_copy)
        try:
            src.backup(dst)
        finally:
            src.close()
            dst.close()
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(db_copy, "paperasse.sqlite3")
            for folder in (config.documents_dir(), config.data_dir() / "quotes", config.data_dir() / "closures"):
                for pdf in sorted(folder.rglob("*.pdf")):
                    zf.write(pdf, pdf.relative_to(config.data_dir()).as_posix())
    return target


def list_backups() -> list[Path]:
    return sorted(config.backups_dir().glob("paperasse_*.zip"), reverse=True)


# Paths a backup may contain: the database, and PDFs in the archive folders (never "..", never absolute).
_ALLOWED = re.compile(r"^(?:paperasse\.sqlite3|(?:documents|quotes|closures)/(?:[\w .()'-]+/)*[\w .()'-]+\.pdf)$")


def can_restore() -> bool:
    """Restoring replaces everything: only allowed while nothing has been issued or drafted yet."""
    with db.connect() as conn:
        return not any(conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
                       for table in ("documents", "quotes", "clients"))


def restore(data: bytes) -> None:
    """Replace the (empty) data with a backup zip made by create_backup(). Raises ValueError with a French message."""
    if not can_restore():
        raise ValueError("Paperasse contient déjà des clients ou des factures : la restauration les écraserait.")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        names = [n for n in zf.namelist() if not n.endswith("/")]
    except zipfile.BadZipFile as err:
        raise ValueError("Ce fichier n'est pas une sauvegarde Paperasse (zip illisible).") from err
    if "paperasse.sqlite3" not in names or any(not _ALLOWED.match(n) or ".." in n for n in names):
        raise ValueError("Ce fichier n'est pas une sauvegarde Paperasse (contenu inattendu).")
    with tempfile.TemporaryDirectory() as tmp:
        candidate = Path(tmp) / "paperasse.sqlite3"
        candidate.write_bytes(zf.read("paperasse.sqlite3"))
        try:
            conn = sqlite3.connect(candidate)
            try:
                version = conn.execute("PRAGMA user_version").fetchone()[0]
                ok = conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                has_settings = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'settings'").fetchone()
            finally:
                conn.close()
        except sqlite3.DatabaseError as err:
            raise ValueError("La base contenue dans la sauvegarde est illisible.") from err
        if not (ok and has_settings and 1 <= version):
            raise ValueError("La base contenue dans la sauvegarde est abîmée ou n'est pas celle de Paperasse.")
        if version > db.SCHEMA_VERSION:
            raise ValueError("Cette sauvegarde vient d'une version plus récente de Paperasse : mets l'app à jour.")
        target = config.db_path()
        for suffix in ("", "-wal", "-shm", "-journal"):
            Path(f"{target}{suffix}").unlink(missing_ok=True)
        target.write_bytes(candidate.read_bytes())
    for name in names:
        if name == "paperasse.sqlite3":
            continue
        dest = config.data_dir() / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            os.chmod(dest, stat.S_IWRITE)
        dest.write_bytes(zf.read(name))
        os.chmod(dest, stat.S_IREAD)  # archived PDFs are read-only, as when issued
    db._initialized.discard(str(config.db_path()))
    db.init_db()  # migrate an older backup to the current schema
