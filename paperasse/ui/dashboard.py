from datetime import date
from decimal import Decimal

import streamlit as st

from paperasse import account, documents, ledger
from paperasse.money import fmt_eur

ALERT_RENDERERS = {"error": st.error, "warning": st.warning, "info": st.info, "success": st.success}


def render():
    today = date.today()
    acc = account.load()
    st.title(f"Bonjour{' ' + acc.name.split()[0] if acc.name else ''} 👋")

    year_ca = ledger.turnover(date(today.year, 1, 1), today)
    month_ca = ledger.turnover(today.replace(day=1), today)
    pending = sum((d.balance for d in documents.list_documents()
                   if d.kind == "invoice" and not d.is_draft and d.balance > 0), Decimal("0"))
    contributions = year_ca * Decimal(str(acc.total_rate)) / 100

    c1, c2, c3, c4 = st.columns(4)
    c1.metric(f"CA encaissé {today.year}", fmt_eur(year_ca))
    c2.metric("CA encaissé ce mois", fmt_eur(month_ca))
    c3.metric("En attente de paiement", fmt_eur(pending))
    c4.metric(f"Cotisations estimées {today.year}", fmt_eur(contributions), help=f"{acc.total_rate:.1f} % du CA encaissé")

    st.subheader("À surveiller")
    alerts = ledger.alerts(today)
    if not alerts:
        st.success("Rien à signaler.")
    for alert in alerts:
        ALERT_RENDERERS[alert.level](alert.message)
