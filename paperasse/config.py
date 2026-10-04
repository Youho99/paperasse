"""Paths and constants.

All personal data lives in a single hidden folder (`.data/` at the repo root by default),
which is git-ignored. Override it with the PAPERASSE_DATA_DIR environment variable.
"""
import os
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    path = Path(os.environ.get("PAPERASSE_DATA_DIR", REPO_DIR / ".data"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    return data_dir() / "paperasse.sqlite3"


def documents_dir() -> Path:
    """Issued PDFs, one sub-folder per year."""
    path = data_dir() / "documents"
    path.mkdir(exist_ok=True)
    return path


def backups_dir() -> Path:
    path = data_dir() / "backups"
    path.mkdir(exist_ok=True)
    return path
