# Paperasse - notes for Claude Code

Local Streamlit app for a French micro-entrepreneur (VAT franchise, services): invoices (Factur-X EN 16931),
livre des recettes, URSSAF, admin checklist. Public GitHub repo.

## Rules
- Code and comments in English; UI text and README in French.
- NEVER commit personal data. Everything personal lives in `.data/` (git-ignored). Tests use a temp dir
  (`PAPERASSE_DATA_DIR`, see `tests/conftest.py`). Check `git status` before any commit.
- Legal invariants (do not weaken):
  - issued documents are immutable (SQLite triggers in `db.py`), corrections go through credit notes;
  - gapless yearly numbering shared by invoices and credit notes, issue dates never go back in time;
  - seller/buyer info is snapshotted at issue time; archived PDF + SHA-256.
- Money is `Decimal`, stored as text. Never float for amounts.
- Yearly figures: defaults in `paperasse/rules.py` (bump `DEFAULTS_YEAR` when re-checked), user overrides via `paperasse/figures.py`. Always read thresholds/legal rate through `figures`, never `rules` directly.
- App binds to localhost only (`.streamlit/config.toml`).
- Until `Account.setup_missing()` is empty, `nav.pages()` only exposes Premiers pas / Mon compte / Sauvegarde.
  A new required account field must be added there AND collected by `ui/onboarding_page.py`.
- Secrets (SMTP password...) go to the OS credential store via `keyring` (`mailer.py`), never in `.data/`, the DB
  or the repo. Exception: the Microsoft token cache (`microsoft.py`) is an OS-encrypted file
  (`.data/microsoft_token.bin`, DPAPI via msal-extensions), too big for the Windows vault. Tests swap in an in-memory keyring (`tests/conftest.py`), never touch the real vault.
- Keep README in sync with behavior changes.

## Commands
- Run: `.venv/Scripts/python -m paperasse` (or double-click `Paperasse.bat`)
- Streamlit skill for Claude: `.venv/Scripts/streamlit skills` (installs into git-ignored `.claude/skills/`)
- Tests: `.venv/Scripts/python -m pytest`
- Schema changes: bump `SCHEMA_VERSION` in `db.py` and add a migration step (never edit the v1 schema in place
  once real data exists).
