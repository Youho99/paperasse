import csv
import io
from datetime import date, datetime
from decimal import Decimal

import streamlit as st

from paperasse import account, ledger
from paperasse.money import fmt_eur
from paperasse.ui import charts, dashboard


def _csv(entries) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(["Date", "Référence facture", "Client", "Nature", "Montant", "Mode de règlement", "Référence"])
    for e in entries:
        writer.writerow([e.date.strftime("%d/%m/%Y"), e.number, e.client, e.nature,
                         f"{e.amount:.2f}".replace(".", ","), e.method, e.reference])
    return buf.getvalue().encode("utf-8-sig")  # BOM so Excel opens accents correctly


def _clean_date(value) -> date | None:
    """data_editor may return a date, a datetime, an ISO string or nothing."""
    if value is None or value == "" or value != value:  # NaN check
        return None
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def _clean_amount(value) -> float | None:
    if value is None or value == "" or value != value:
        return None
    return float(value)


def render():
    st.title("Recettes & URSSAF")
    year = st.selectbox("Année", list(range(date.today().year, date.today().year - 6, -1)))

    st.subheader("Livre des recettes")
    st.caption("Registre obligatoire des encaissements, rempli automatiquement quand tu enregistres un paiement.")
    entries = ledger.entries(year)
    if entries:
        st.dataframe(
            [{"Date": e.date.strftime("%d/%m/%Y"), "Facture": e.number, "Client": e.client, "Nature": e.nature,
              "Montant": fmt_eur(e.amount), "Règlement": e.method, "Référence": e.reference} for e in entries],
            hide_index=True, width="stretch",
        )
        st.metric(f"Total encaissé {year}", fmt_eur(sum(e.amount for e in entries)))
        st.download_button("Exporter en CSV (Excel)", _csv(entries), file_name=f"livre_des_recettes_{year}.csv",
                           mime="text/csv", icon=":material/download:")
    else:
        st.info("Aucun encaissement enregistré pour cette année.")

    _tax_section(year)

    st.subheader("CA encaissé par client")
    charts.turnover_by_client(year)

    acc = account.load()
    freq = "mensuelle" if acc.declaration_frequency == "monthly" else "trimestrielle"
    st.subheader(f"Déclarations URSSAF ({freq})")
    st.caption(f"Montant à déclarer = CA encaissé sur la période. Cotisations estimées à {acc.total_rate:.1f} %"
               f"{' (réduites pendant l’ACRE)' if acc.acre_end() else ''}. "
               f"Déclaration sur [autoentrepreneur.urssaf.fr]({ledger.DECLARATION_URL}), même si le CA est de 0 €.")
    today = date.today()
    periods = [p for p in ledger.declaration_periods(year, acc) if p.start <= today]
    _declaration_help(periods, today)
    st.caption("Coche les périodes déjà déclarées. La date et le montant sont facultatifs : "
               "laisse-les vides si tu ne t'en souviens pas. Rien n'est supposé à ta place.")
    with st.form(f"declarations_{year}", border=False):
        edited = st.data_editor(
            [{"Période": p.label, "CA encaissé (app)": fmt_eur(p.turnover),
              "Cotisations estimées": fmt_eur(p.contributions), "Date limite": p.deadline,
              "Statut": p.status(today), "Déclarée": p.declared, "Déclarée le": p.declared_on,
              "Montant déclaré": float(p.declared_amount) if p.declared_amount is not None else None}
             for p in periods],
            hide_index=True, width="stretch", key=f"decl_editor_{year}",
            disabled=["Période", "CA encaissé (app)", "Cotisations estimées", "Date limite", "Statut"],
            column_config={
                "Date limite": st.column_config.DateColumn(format="DD/MM/YYYY"),
                "Déclarée": st.column_config.CheckboxColumn(),
                "Déclarée le": st.column_config.DateColumn(format="DD/MM/YYYY", max_value=today),
                "Montant déclaré": st.column_config.NumberColumn(format="%.2f €", min_value=0),
            },
        )
        if st.form_submit_button("Enregistrer", type="primary", icon=":material/save:"):
            for period, row in zip(periods, edited):
                if row["Déclarée"]:
                    amount = _clean_amount(row["Montant déclaré"])
                    declared_on = _clean_date(row["Déclarée le"])
                    if (period.declared, period.declared_on, period.declared_amount) != (
                            True, declared_on, Decimal(str(amount)) if amount is not None else None):
                        ledger.mark_declared(period.key, declared_on,
                                             Decimal(str(amount)) if amount is not None else None)
                elif period.declared:
                    ledger.unmark_declared(period.key)
            st.toast("Déclarations enregistrées", icon=":material/check:")
            st.rerun()


def _declaration_help(periods: list, today: date) -> None:
    """What to type where on the URSSAF form, for a closed period (the one to declare now by default)."""
    closed = [p for p in periods if p.end < today]
    if not closed:
        return
    default = next((i for i, p in enumerate(closed) if p.status(today) == "À déclarer"), len(closed) - 1)
    with st.expander("Aide : quoi remplir sur le formulaire URSSAF", icon=":material/help:",
                     expanded=closed[default].status(today) == "À déclarer"):
        period = st.selectbox("Période", closed, index=default, format_func=lambda p: f"{p.label} — {p.status(today)}")
        dashboard.declaration_help(period)


def _tax_section(year: int) -> None:
    t = ledger.tax_summary(year)
    st.subheader(f"Déclaration de revenus {year} (2042-C-PRO)")
    st.caption(f"À remplir au printemps {year + 1}, avec ta déclaration de revenus sur impots.gouv.fr.")
    with st.container(horizontal=True):
        st.metric("Case à remplir", t.box, border=True)
        st.metric("Montant à reporter", fmt_eur(t.turnover), border=True,
                  help="Le CA encaissé brut : c'est l'administration qui applique l'abattement.")
        if not t.versement_liberatoire:
            st.metric("Revenu imposable estimé", fmt_eur(t.taxable), border=True,
                      help=f"Après abattement forfaitaire de {t.abatement_pct:g} % (minimum 305 €).")
    if t.versement_liberatoire:
        st.caption("Avec le versement libératoire, l'impôt est déjà payé avec tes cotisations : la déclaration "
                   "sert au calcul du revenu fiscal de référence.")
    st.caption("Cases et abattements 2026 à vérifier sur impots.gouv.fr. Le montant ne tient compte que des "
               "encaissements saisis dans Paperasse.")
