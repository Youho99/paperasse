"""SQLite storage. Legal rules (locked issued documents) are enforced by triggers,
so they hold even if the Python code has a bug."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from . import config

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL              -- JSON
);

CREATE TABLE clients (
    id            INTEGER PRIMARY KEY,
    kind          TEXT NOT NULL DEFAULT 'company' CHECK (kind IN ('company', 'individual')),
    name          TEXT NOT NULL,
    address_line1 TEXT NOT NULL DEFAULT '',
    address_line2 TEXT NOT NULL DEFAULT '',
    postcode      TEXT NOT NULL DEFAULT '',
    city          TEXT NOT NULL DEFAULT '',
    country_code  TEXT NOT NULL DEFAULT 'FR',
    siren         TEXT NOT NULL DEFAULT '',
    vat_number    TEXT NOT NULL DEFAULT '',
    email         TEXT NOT NULL DEFAULT '',
    notes         TEXT NOT NULL DEFAULT '',
    archived      INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);

-- Invoices and credit notes share one gapless numbering sequence per year.
CREATE TABLE documents (
    id                  INTEGER PRIMARY KEY,
    kind                TEXT NOT NULL CHECK (kind IN ('invoice', 'credit_note')),
    status              TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'issued')),
    number              TEXT UNIQUE,                 -- NULL while draft
    client_id           INTEGER NOT NULL REFERENCES clients(id) ON DELETE RESTRICT,
    credited_id         INTEGER REFERENCES documents(id) ON DELETE RESTRICT,
    service_start       TEXT NOT NULL,
    service_end         TEXT NOT NULL,
    payment_days        INTEGER NOT NULL,
    notes               TEXT NOT NULL DEFAULT '',
    -- Filled at issue time, then frozen:
    issue_date          TEXT,
    due_date            TEXT,
    total               TEXT,
    seller_snapshot     TEXT,                        -- JSON, company info as of issue date
    buyer_snapshot      TEXT,                        -- JSON, client info as of issue date
    pdf_path            TEXT,                        -- relative to the data dir
    pdf_sha256          TEXT,
    created_at          TEXT NOT NULL,
    issued_at           TEXT,
    CHECK (status = 'draft' OR (number IS NOT NULL AND issue_date IS NOT NULL AND total IS NOT NULL))
);

CREATE TABLE document_lines (
    id          INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,
    description TEXT NOT NULL,
    quantity    TEXT NOT NULL,
    unit        TEXT NOT NULL DEFAULT 'unit',
    unit_price  TEXT NOT NULL
);

-- Money actually received (or refunded, for credit notes). Feeds the "livre des recettes".
CREATE TABLE payments (
    id          INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE RESTRICT,
    date        TEXT NOT NULL,
    amount      TEXT NOT NULL,                       -- always positive, sign comes from document kind
    method      TEXT NOT NULL,
    reference   TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);

CREATE TABLE checklist (
    key     TEXT PRIMARY KEY,
    done    INTEGER NOT NULL DEFAULT 0,
    done_at TEXT,
    note    TEXT NOT NULL DEFAULT ''
);

CREATE TABLE audit_log (
    id      INTEGER PRIMARY KEY,
    at      TEXT NOT NULL,
    action  TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT ''
);

-- Legal lock: an issued document can never be modified or deleted.
-- Corrections go through a credit note ("avoir").
CREATE TRIGGER documents_lock_update BEFORE UPDATE ON documents
WHEN OLD.status = 'issued'
BEGIN
    SELECT RAISE(ABORT, 'Issued documents are locked and cannot be modified');
END;

CREATE TRIGGER documents_lock_delete BEFORE DELETE ON documents
WHEN OLD.status = 'issued'
BEGIN
    SELECT RAISE(ABORT, 'Issued documents are locked and cannot be deleted');
END;

CREATE TRIGGER lines_lock_insert BEFORE INSERT ON document_lines
WHEN (SELECT status FROM documents WHERE id = NEW.document_id) = 'issued'
BEGIN
    SELECT RAISE(ABORT, 'Issued documents are locked and cannot be modified');
END;

CREATE TRIGGER lines_lock_update BEFORE UPDATE ON document_lines
WHEN (SELECT status FROM documents WHERE id = OLD.document_id) = 'issued'
BEGIN
    SELECT RAISE(ABORT, 'Issued documents are locked and cannot be modified');
END;

CREATE TRIGGER lines_lock_delete BEFORE DELETE ON document_lines
WHEN (SELECT status FROM documents WHERE id = OLD.document_id) = 'issued'
BEGIN
    SELECT RAISE(ABORT, 'Issued documents are locked and cannot be modified');
END;

-- Payments only make sense on issued documents.
CREATE TRIGGER payments_require_issued BEFORE INSERT ON payments
WHEN (SELECT status FROM documents WHERE id = NEW.document_id) != 'issued'
BEGIN
    SELECT RAISE(ABORT, 'Payments can only be recorded on issued documents');
END;
"""


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, isolation_level=None)  # autocommit; explicit BEGIN for transactions
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(path: Path | None = None) -> None:
    path = path or config.db_path()
    conn = _connect(path)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            conn.executescript("BEGIN;" + SCHEMA + f"PRAGMA user_version = {SCHEMA_VERSION}; COMMIT;")
        elif version > SCHEMA_VERSION:
            raise RuntimeError(f"Database version {version} is newer than this app ({SCHEMA_VERSION})")
        # Future migrations: `if version < 2: ...`
    finally:
        conn.close()


@contextmanager
def connect():
    """Plain connection (autocommit)."""
    init_db()
    conn = _connect(config.db_path())
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction():
    """Connection inside a write transaction: everything is committed, or nothing."""
    init_db()
    conn = _connect(config.db_path())
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def log(conn: sqlite3.Connection, action: str, details: dict | str = "") -> None:
    if isinstance(details, dict):
        details = json.dumps(details, ensure_ascii=False)
    conn.execute("INSERT INTO audit_log (at, action, details) VALUES (?, ?, ?)", (now_iso(), action, details))
