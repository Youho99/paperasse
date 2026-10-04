"""SQLite storage. Legal rules (locked issued documents) are enforced by triggers,
so they hold even if the Python code has a bug."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from . import config

SCHEMA_VERSION = 8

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


# Schema changes after v1, applied in order. Never edit a released migration: add a new one.
MIGRATIONS = {
    2: """
    -- URSSAF declarations the user has confirmed as done, one row per period ("2026-09" or "2026-T3").
    CREATE TABLE declarations (
        period      TEXT PRIMARY KEY,
        declared_on TEXT NOT NULL,
        amount      TEXT NOT NULL,                   -- turnover declared
        created_at  TEXT NOT NULL
    );
    """,
    3: """
    -- Declarations: date and amount become optional (the user may know a period was declared
    -- without remembering the details). Nothing is presumed for periods without a row.
    CREATE TABLE declarations_v3 (
        period      TEXT PRIMARY KEY,
        declared_on TEXT,
        amount      TEXT,
        created_at  TEXT NOT NULL
    );
    INSERT INTO declarations_v3 SELECT period, declared_on, amount, created_at FROM declarations;
    DROP TABLE declarations;
    ALTER TABLE declarations_v3 RENAME TO declarations;

    -- "Every month, invoice this client X": the app reminds and pre-fills the draft.
    CREATE TABLE recurring_rules (
        id          INTEGER PRIMARY KEY,
        client_id   INTEGER NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
        description TEXT NOT NULL,
        quantity    TEXT NOT NULL,
        unit        TEXT NOT NULL,
        unit_price  TEXT NOT NULL,
        period_mode TEXT NOT NULL DEFAULT 'previous_month' CHECK (period_mode IN ('previous_month', 'current_month')),
        remind_day  INTEGER NOT NULL DEFAULT 1 CHECK (remind_day BETWEEN 1 AND 28),
        active      INTEGER NOT NULL DEFAULT 1,
        created_at  TEXT NOT NULL
    );

    -- One draft per rule and per period. Deleting the draft brings the reminder back.
    -- document_id NULL = period skipped on purpose (nothing to invoice).
    CREATE TABLE recurring_runs (
        rule_id     INTEGER NOT NULL REFERENCES recurring_rules(id) ON DELETE CASCADE,
        period      TEXT NOT NULL,
        document_id INTEGER REFERENCES documents(id) ON DELETE CASCADE,
        created_at  TEXT NOT NULL,
        PRIMARY KEY (rule_id, period)
    );

    -- When an issued document was sent to the client (documents themselves are locked).
    CREATE TABLE document_sendings (
        id          INTEGER PRIMARY KEY,
        document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE RESTRICT,
        sent_on     TEXT NOT NULL,
        channel     TEXT NOT NULL DEFAULT '',
        created_at  TEXT NOT NULL
    );
    """,
    4: """
    -- Sendings now also record payment reminders: 'sent', 'reminder1', 'reminder2', 'reminder3'.
    ALTER TABLE document_sendings ADD COLUMN kind TEXT NOT NULL DEFAULT 'sent';
    """,
    5: """
    -- Closed years: the yearly report is archived with its hash and the year's cash-ins are frozen.
    CREATE TABLE year_closures (
        year          INTEGER PRIMARY KEY,
        closed_at     TEXT NOT NULL,
        report_path   TEXT NOT NULL,
        report_sha256 TEXT NOT NULL
    );

    CREATE TRIGGER payments_closed_insert BEFORE INSERT ON payments
    WHEN CAST(substr(NEW.date, 1, 4) AS INTEGER) IN (SELECT year FROM year_closures)
    BEGIN
        SELECT RAISE(ABORT, 'This year is closed: its cash-ins can no longer change');
    END;

    CREATE TRIGGER payments_closed_update BEFORE UPDATE ON payments
    WHEN CAST(substr(OLD.date, 1, 4) AS INTEGER) IN (SELECT year FROM year_closures)
      OR CAST(substr(NEW.date, 1, 4) AS INTEGER) IN (SELECT year FROM year_closures)
    BEGIN
        SELECT RAISE(ABORT, 'This year is closed: its cash-ins can no longer change');
    END;

    CREATE TRIGGER payments_closed_delete BEFORE DELETE ON payments
    WHEN CAST(substr(OLD.date, 1, 4) AS INTEGER) IN (SELECT year FROM year_closures)
    BEGIN
        SELECT RAISE(ABORT, 'This year is closed: its cash-ins can no longer change');
    END;

    CREATE TRIGGER documents_closed_issue BEFORE UPDATE ON documents
    WHEN NEW.issue_date IS NOT NULL
      AND CAST(substr(NEW.issue_date, 1, 4) AS INTEGER) IN (SELECT year FROM year_closures)
    BEGIN
        SELECT RAISE(ABORT, 'This year is closed: no document can be issued in it');
    END;
    """,
    6: """
    -- Quotes ("devis"): own numbering (D2026-001). Once issued, content is frozen; only the client's
    -- decision (accepted/refused) and the link to the resulting invoice can change.
    CREATE TABLE quotes (
        id              INTEGER PRIMARY KEY,
        status          TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'issued', 'accepted', 'refused')),
        number          TEXT UNIQUE,
        client_id       INTEGER NOT NULL REFERENCES clients(id) ON DELETE RESTRICT,
        title           TEXT NOT NULL DEFAULT '',
        validity_days   INTEGER NOT NULL DEFAULT 30,
        notes           TEXT NOT NULL DEFAULT '',
        issue_date      TEXT,
        valid_until     TEXT,
        total           TEXT,
        seller_snapshot TEXT,
        buyer_snapshot  TEXT,
        pdf_path        TEXT,
        pdf_sha256      TEXT,
        decided_on      TEXT,
        invoice_id      INTEGER REFERENCES documents(id) ON DELETE SET NULL,
        created_at      TEXT NOT NULL
    );

    CREATE TABLE quote_lines (
        id          INTEGER PRIMARY KEY,
        quote_id    INTEGER NOT NULL REFERENCES quotes(id) ON DELETE CASCADE,
        position    INTEGER NOT NULL,
        description TEXT NOT NULL,
        quantity    TEXT NOT NULL,
        unit        TEXT NOT NULL DEFAULT 'unit',
        unit_price  TEXT NOT NULL
    );

    CREATE TRIGGER quotes_lock_update BEFORE UPDATE ON quotes
    WHEN OLD.status != 'draft' AND (
        NEW.number IS NOT OLD.number OR NEW.client_id IS NOT OLD.client_id OR NEW.title IS NOT OLD.title
        OR NEW.notes IS NOT OLD.notes OR NEW.issue_date IS NOT OLD.issue_date
        OR NEW.valid_until IS NOT OLD.valid_until OR NEW.total IS NOT OLD.total
        OR NEW.seller_snapshot IS NOT OLD.seller_snapshot OR NEW.buyer_snapshot IS NOT OLD.buyer_snapshot
        OR NEW.pdf_path IS NOT OLD.pdf_path OR NEW.pdf_sha256 IS NOT OLD.pdf_sha256 OR NEW.status = 'draft')
    BEGIN
        SELECT RAISE(ABORT, 'Issued quotes are locked: only the decision can change');
    END;

    CREATE TRIGGER quotes_lock_delete BEFORE DELETE ON quotes
    WHEN OLD.status != 'draft'
    BEGIN
        SELECT RAISE(ABORT, 'Issued quotes cannot be deleted');
    END;

    CREATE TRIGGER quote_lines_lock_insert BEFORE INSERT ON quote_lines
    WHEN (SELECT status FROM quotes WHERE id = NEW.quote_id) != 'draft'
    BEGIN
        SELECT RAISE(ABORT, 'Issued quotes are locked');
    END;

    CREATE TRIGGER quote_lines_lock_update BEFORE UPDATE ON quote_lines
    WHEN (SELECT status FROM quotes WHERE id = OLD.quote_id) != 'draft'
    BEGIN
        SELECT RAISE(ABORT, 'Issued quotes are locked');
    END;

    CREATE TRIGGER quote_lines_lock_delete BEFORE DELETE ON quote_lines
    WHEN (SELECT status FROM quotes WHERE id = OLD.quote_id) != 'draft'
    BEGIN
        SELECT RAISE(ABORT, 'Issued quotes are locked');
    END;
    """,
    7: """
    -- Bank statement lines already handled (matched to an invoice or ignored), so they are not proposed again.
    CREATE TABLE bank_transactions (
        fingerprint TEXT PRIMARY KEY,                -- hash of date + amount + label
        date        TEXT NOT NULL,
        amount      TEXT NOT NULL,
        label       TEXT NOT NULL,
        status      TEXT NOT NULL CHECK (status IN ('matched', 'ignored')),
        document_id INTEGER REFERENCES documents(id) ON DELETE SET NULL,
        imported_at TEXT NOT NULL
    );
    """,
    8: """
    -- Deposit invoices ("factures d'acompte", Factur-X type 386) and final invoices deducting them.
    ALTER TABLE documents ADD COLUMN invoice_type TEXT NOT NULL DEFAULT 'standard'
        CHECK (invoice_type IN ('standard', 'deposit'));
    ALTER TABLE documents ADD COLUMN quote_id INTEGER REFERENCES quotes(id) ON DELETE SET NULL;
    ALTER TABLE documents ADD COLUMN prepaid TEXT;           -- deposits deducted, frozen at issue time

    CREATE TABLE deposit_deductions (
        final_id   INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
        deposit_id INTEGER NOT NULL UNIQUE REFERENCES documents(id) ON DELETE RESTRICT,
        PRIMARY KEY (final_id, deposit_id)
    );

    CREATE TRIGGER deductions_lock_insert BEFORE INSERT ON deposit_deductions
    WHEN (SELECT status FROM documents WHERE id = NEW.final_id) = 'issued'
    BEGIN
        SELECT RAISE(ABORT, 'Issued documents are locked and cannot be modified');
    END;

    CREATE TRIGGER deductions_lock_delete BEFORE DELETE ON deposit_deductions
    WHEN (SELECT status FROM documents WHERE id = OLD.final_id) = 'issued'
    BEGIN
        SELECT RAISE(ABORT, 'Issued documents are locked and cannot be modified');
    END;
    """,
}

_initialized: set[str] = set()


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
        if version > SCHEMA_VERSION:
            raise RuntimeError(f"Database version {version} is newer than this app ({SCHEMA_VERSION})")
        if version == 0:
            conn.executescript("BEGIN;" + SCHEMA + "PRAGMA user_version = 1; COMMIT;")
            version = 1
        for target in range(version + 1, SCHEMA_VERSION + 1):
            conn.executescript("BEGIN;" + MIGRATIONS[target] + f"PRAGMA user_version = {target}; COMMIT;")
    finally:
        conn.close()
    _initialized.add(str(path))


def _ensure_db() -> None:
    path = config.db_path()
    if str(path) not in _initialized:
        init_db(path)


@contextmanager
def connect():
    """Plain connection (autocommit)."""
    _ensure_db()
    conn = _connect(config.db_path())
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction():
    """Connection inside a write transaction: everything is committed, or nothing."""
    _ensure_db()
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
