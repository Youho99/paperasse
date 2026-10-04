"""Backups: one zip with a consistent copy of the database and every issued PDF."""
import sqlite3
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
