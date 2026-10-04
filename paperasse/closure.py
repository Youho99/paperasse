"""Yearly closure: an archived PDF report of the year (cash-in register, documents with hashes,
URSSAF declarations), and the year's cash-ins frozen by database triggers."""
import hashlib
import io
import os
import stat
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from . import account as account_mod
from . import config, db, documents, ledger
from .money import fmt_date, fmt_eur
from .render import BOLD, FONT  # registers the embedded fonts
from .validators import format_siret

TITLE = ParagraphStyle("title", fontName=BOLD, fontSize=16, leading=20)
H2 = ParagraphStyle("h2", fontName=BOLD, fontSize=11, leading=14, spaceBefore=10, spaceAfter=4)
BODY = ParagraphStyle("body", fontName=FONT, fontSize=8.5, leading=11)
CELL = ParagraphStyle("cell", fontName=FONT, fontSize=7.5, leading=9)


@dataclass
class Closure:
    year: int
    closed_at: str
    report_path: str
    report_sha256: str

    def verify(self) -> bool:
        path = config.data_dir() / self.report_path
        return path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == self.report_sha256


def list_closures() -> list[Closure]:
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM year_closures ORDER BY year DESC").fetchall()
    return [Closure(r["year"], r["closed_at"], r["report_path"], r["report_sha256"]) for r in rows]


def is_closed(year: int) -> bool:
    return any(c.year == year for c in list_closures())


def _table(rows: list[list], widths: list[float], align_right: tuple[int, ...] = ()) -> Table:
    data = [[Paragraph(str(v), CELL) for v in row] for row in rows]
    table = Table(data, colWidths=[w * mm for w in widths], repeatRows=1)
    style = [
        ("FONTNAME", (0, 0), (-1, 0), BOLD),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEEEEE")),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#CCCCCC")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]
    for col in align_right:
        style.append(("ALIGN", (col, 0), (col, -1), "RIGHT"))
    table.setStyle(TableStyle(style))
    return table


def build_report(year: int) -> bytes:
    acc = account_mod.load()
    entries = ledger.entries(year)
    docs = [d for d in documents.list_documents() if d.issue_date and d.issue_date.year == year]
    docs.sort(key=lambda d: d.number)
    invoices_total = sum((d.total for d in docs if d.kind == "invoice"), start=Decimal("0"))
    credits_total = sum((d.total for d in docs if d.kind == "credit_note"), start=Decimal("0"))
    cashed = sum((e.amount for e in entries), start=Decimal("0"))

    story = [
        Paragraph(f"Clôture de l'exercice {year}", TITLE),
        Spacer(1, 4),
        Paragraph(f"{acc.name} {acc.legal_form} — SIRET {format_siret(acc.siret)} — "
                  f"{acc.address_line1}, {acc.postcode} {acc.city}", BODY),
        Paragraph(f"Rapport généré le {datetime.now():%d/%m/%Y à %H:%M} par Paperasse.", BODY),
        Paragraph("Synthèse", H2),
        _table([
            ["Indicateur", "Valeur"],
            ["Chiffre d'affaires encaissé (livre des recettes)", fmt_eur(cashed)],
            ["Factures émises", f"{sum(1 for d in docs if d.kind == 'invoice')} — {fmt_eur(invoices_total)}"],
            ["Avoirs émis", f"{sum(1 for d in docs if d.kind == 'credit_note')} — {fmt_eur(credits_total)}"],
        ], [110, 60], align_right=(1,)),
        Paragraph("Livre des recettes", H2),
        _table([["Date", "Pièce", "Client", "Nature", "Montant", "Règlement"]] + [
            [fmt_date(e.date), e.number, e.client, e.nature, fmt_eur(e.amount), e.method] for e in entries
        ] + [["", "", "", "Total", fmt_eur(cashed), ""]], [20, 20, 50, 35, 25, 20], align_right=(4,)),
        Paragraph("Factures et avoirs émis", H2),
        _table([["N°", "Type", "Date", "Client", "Total", "Empreinte SHA-256 du PDF"]] + [
            [d.number, d.label, fmt_date(d.issue_date), d.buyer["name"], fmt_eur(d.total), d.pdf_sha256]
            for d in docs
        ], [18, 18, 20, 36, 24, 64], align_right=(4,)),
        Paragraph("Déclarations URSSAF", H2),
        _table([["Période", "CA encaissé", "Statut", "Déclarée le", "Montant déclaré"]] + [
            [p.label, fmt_eur(p.turnover), p.status(date(year + 1, 12, 31)),
             fmt_date(p.declared_on) if p.declared_on else "", fmt_eur(p.declared_amount)
             if p.declared_amount is not None else ""]
            for p in ledger.declaration_periods(year, acc)
        ], [35, 30, 35, 30, 35], align_right=(1, 4)),
        Spacer(1, 8),
        Paragraph("Les empreintes SHA-256 permettent de vérifier que chaque PDF archivé n'a pas été modifié "
                  "depuis son émission. Conservation des pièces : 10 ans.", BODY),
    ]
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm,
                      bottomMargin=15 * mm, title=f"Clôture {year}", author=acc.name).build(story)
    return buf.getvalue()


def close_year(year: int) -> Closure:
    if year >= date.today().year:
        raise ValueError("On ne peut clôturer qu'une année terminée.")
    if is_closed(year):
        raise ValueError(f"L'année {year} est déjà clôturée.")
    drafts = [d for d in documents.list_documents() if d.is_draft and d.service_end.year <= year]
    if drafts:
        raise ValueError("Il reste des brouillons portant sur cette année : émets-les ou supprime-les d'abord.")
    pdf = build_report(year)
    rel_path = f"closures/Cloture_{year}.pdf"
    path = config.data_dir() / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pdf)
    os.chmod(path, stat.S_IREAD)
    closure = Closure(year, db.now_iso(), rel_path, hashlib.sha256(pdf).hexdigest())
    try:
        with db.transaction() as conn:
            conn.execute("INSERT INTO year_closures (year, closed_at, report_path, report_sha256) VALUES (?, ?, ?, ?)",
                         (closure.year, closure.closed_at, closure.report_path, closure.report_sha256))
            db.log(conn, "year.close", {"year": year, "sha256": closure.report_sha256})
    except BaseException:
        os.chmod(path, stat.S_IWRITE)
        path.unlink()
        raise
    return closure
