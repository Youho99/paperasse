import csv
import io
from datetime import date

import streamlit as st

from paperasse import account, ledger
from paperasse.money import fmt_eur


def _csv(entries) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(["Date", "Référence facture", "Client", "Nature", "Montant", "Mode de règlement", "Référence"])
    for e in entries:
        writer.writerow([e.date.strftime("%d/%m/%Y"), e.number, e.client, e.nature,
                         f"{e.amount:.2f}".replace(".", ","), e.method, e.reference])
    return buf.getvalue().encode("utf-8-sig")  # BOM so Excel opens accents correctly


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

    acc = account.load()
    freq = "mensuelle" if acc.declaration_frequency == "monthly" else "trimestrielle"
    st.subheader(f"Déclarations URSSAF ({freq})")
    st.caption(f"Montant à déclarer = CA encaissé sur la période. Cotisations estimées à {acc.total_rate:.1f} %. "
               "Déclaration sur autoentrepreneur.urssaf.fr, même si le CA est de 0 €.")
    today = date.today()
    st.dataframe(
        [{"Période": p.label, "CA à déclarer": fmt_eur(p.turnover), "Cotisations estimées": fmt_eur(p.contributions),
          "Date limite": p.deadline.strftime("%d/%m/%Y"),
          "Statut": "en cours" if p.end >= today else ("à déclarer" if today <= p.deadline else "échue")}
         for p in ledger.declaration_periods(year, acc) if p.start <= today],
        hide_index=True, width="stretch",
    )
