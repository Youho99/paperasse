from datetime import date
from decimal import Decimal

import streamlit as st

from paperasse import account, documents, ledger
from paperasse.money import fmt_eur

ALERT_RENDERERS = {"error": st.error, "warning": st.warning, "info": st.info, "success": st.success}


def declaration_card(period: ledger.Period, key_prefix: str) -> None:
    """Due URSSAF declaration with a button to confirm it was done."""
    with st.container(border=True):
        st.markdown(f"**:material/assignment: Déclaration URSSAF — {period.label}**")
        st.markdown(
            f"À faire avant le **{period.deadline:%d/%m/%Y}** sur autoentrepreneur.urssaf.fr · "
            f"CA à déclarer : **{fmt_eur(period.turnover)}** · cotisations estimées : {fmt_eur(period.contributions)}"
        )
        if period.turnover == 0:
            st.caption("Même à 0 €, la déclaration est obligatoire.")
        with st.container(horizontal=True, vertical_alignment="bottom"):
            declared_on = st.date_input("Déclarée le", date.today(), max_value=date.today(), format="DD/MM/YYYY",
                                        key=f"{key_prefix}_date_{period.key}", width=160)
            if st.button("Marquer comme déclarée", icon=":material/task_alt:", key=f"{key_prefix}_btn_{period.key}"):
                ledger.mark_declared(period, declared_on)
                st.rerun()


def render():
    today = date.today()
    acc = account.load()
    st.title(f"Bonjour{' ' + acc.name.split()[0] if acc.name else ''}")

    year_ca = ledger.turnover(date(today.year, 1, 1), today)
    month_ca = ledger.turnover(today.replace(day=1), today)
    pending = sum((d.balance for d in documents.list_documents()
                   if d.kind == "invoice" and not d.is_draft and d.balance > 0), Decimal("0"))
    contributions = year_ca * Decimal(str(acc.total_rate)) / 100

    with st.container(horizontal=True):
        st.metric(f"CA encaissé {today.year}", fmt_eur(year_ca), border=True)
        st.metric("CA encaissé ce mois", fmt_eur(month_ca), border=True)
        st.metric("En attente de paiement", fmt_eur(pending), border=True)
        st.metric(f"Cotisations estimées {today.year}", fmt_eur(contributions), border=True,
                  help=f"{acc.total_rate:.1f} % du CA encaissé")

    st.subheader("À surveiller")
    due = ledger.due_declarations(today)
    for period in due:
        declaration_card(period, "dash")
    alerts = ledger.alerts(today)
    if not alerts and not due:
        st.success("Rien à signaler.")
    for alert in alerts:
        ALERT_RENDERERS[alert.level](alert.message)
