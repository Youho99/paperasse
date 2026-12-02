from datetime import date
from decimal import Decimal

import streamlit as st

from paperasse import account, clients, config, documents, figures, ledger, quotes, recurring, updates
from paperasse.money import fmt_eur
from paperasse.ui import charts

ALERT_RENDERERS = {"error": st.error, "warning": st.warning, "info": st.info, "success": st.success}


def nav_page(name: str):
    from paperasse.ui import nav  # local import: nav imports this module

    return getattr(nav, name)


def _open(doc_id: int) -> None:
    from paperasse.ui import nav  # local import: nav imports this module

    nav.open_document(doc_id)


def _todo_card(icon: str, title: str, text: str):
    """Bordered card; returns a horizontal container for its action buttons."""
    card = st.container(border=True)
    card.markdown(f"**{icon} {title}**")
    if text:
        card.markdown(text)
    return card.container(horizontal=True, vertical_alignment="bottom")


def declaration_help(period: ledger.Period) -> None:
    """Numbered steps to fill the URSSAF form, then the cash-ins that make up the amount."""
    st.markdown("\n".join(f"{i}. {step}" for i, step in enumerate(ledger.declaration_guide(period), 1)))
    cashed = ledger.period_entries(period)
    if cashed:
        st.caption("Encaissements compris dans ce montant :")
        st.dataframe([{"Date": e.date.strftime("%d/%m/%Y"), "Facture": e.number, "Client": e.client,
                       "Montant": fmt_eur(e.amount)} for e in cashed], hide_index=True, width="stretch")
    else:
        st.caption("Aucun encaissement saisi dans Paperasse sur cette période. Si tu as reçu un paiement, "
                   "enregistre-le d'abord sur sa facture.")


def declaration_card(period: ledger.Period, key_prefix: str) -> None:
    """The amount to declare, then one primary action (declaring happens on the URSSAF site) and a secondary one
    to record it here. The date sits in a popover: it is today nearly every time."""
    card = st.container(border=True)
    card.markdown(f"**:material/assignment: Déclaration URSSAF — {period.label}**")
    card.markdown(
        f"À faire avant le **{period.deadline:%d/%m/%Y}** · cotisations estimées : {fmt_eur(period.contributions)}"
        + (" · même à 0 €, la déclaration est obligatoire." if period.turnover == 0 else ""))
    # The help sits next to the line it explains, not among the actions.
    with card.container(horizontal=True, vertical_alignment="center", gap="small"):
        st.markdown(f"Case « {ledger.FORM_FIELDS[account.load().category]} » : **{fmt_eur(period.turnover)}**, "
                    "0 dans les autres.", width="content")
        with st.popover("Comment remplir ?", icon=":material/help:", type="tertiary",
                        key=f"{key_prefix}_help_{period.key}"):
            declaration_help(period)
    with card.container(horizontal=True, vertical_alignment="bottom"):
        st.link_button("Ouvrir l'URSSAF", ledger.DECLARATION_URL, icon=":material/open_in_new:", type="primary")
        with st.popover("Marquer comme déclarée", icon=":material/task_alt:"):
            declared_on = st.date_input("Déclarée le", date.today(), max_value=date.today(), format="DD/MM/YYYY",
                                        key=f"{key_prefix}_date_{period.key}")
            if st.button("Confirmer", icon=":material/check:", type="primary", key=f"{key_prefix}_btn_{period.key}"):
                ledger.mark_declared(period.key, declared_on, period.turnover)
                st.toast(f"Déclaration {period.label} enregistrée", icon=":material/check:")
                st.rerun()


def _todos(today: date) -> int:
    count = 0
    names = {c.id: c.name for c in clients.list_clients(include_archived=True)}

    for item in recurring.due(today):
        count += 1
        rule = item.rule
        actions = _todo_card(":material/event_repeat:", f"Facture récurrente — {names.get(rule.client_id, '?')}",
                             f"{rule.description} · **{fmt_eur(rule.amount)}** pour **{item.label}**")
        with actions:
            if st.button("Préparer la facture", icon=":material/edit_document:", type="primary",
                         key=f"rec_{rule.id}_{item.period}"):
                _open(recurring.create_draft(item))
            if st.button("Rien à facturer cette fois", key=f"skip_{rule.id}_{item.period}"):
                recurring.skip(item)
                st.toast(f"Rien à facturer pour {item.label}", icon=":material/check:")
                st.rerun()

    docs = documents.list_documents()
    for doc in docs:
        client = doc.buyer["name"] if doc.buyer else names.get(doc.client_id, "?")
        if doc.is_draft:
            count += 1
            with _todo_card(":material/draft:", f"Brouillon à finaliser — {client}",
                            f"{doc.label} de **{fmt_eur(doc.total)}**, pas encore émise."):
                if st.button("Ouvrir", icon=":material/open_in_new:", key=f"draft_{doc.id}"):
                    _open(doc.id)
        elif doc.kind == "invoice" and doc.state(today) == "En retard":
            count += 1
            days = (today - doc.due_date).days
            with _todo_card(":material/notification_important:", f"Facture {doc.number} en retard — {client}",
                            f"**{fmt_eur(doc.balance)}** restant dû, échéance dépassée de **{days} jours**."):
                if st.button("Relancer", icon=":material/forward_to_inbox:", type="primary", key=f"late_{doc.id}"):
                    _open(doc.id)
        elif doc.sent_on is None and doc.kind == "invoice" and doc.credit_total < doc.total:
            count += 1
            with _todo_card(":material/send:", f"Facture {doc.number} à envoyer — {client}",
                            f"**{fmt_eur(doc.total)}**, émise le {doc.issue_date:%d/%m/%Y}. "
                            "Télécharge le PDF et envoie-le au client, puis marque-la comme envoyée."):
                pdf = config.data_dir() / doc.pdf_path
                if pdf.exists():
                    st.download_button("PDF", pdf.read_bytes(), file_name=pdf.name, mime="application/pdf",
                                       icon=":material/download:", key=f"pdf_{doc.id}")
                if st.button("Marquer comme envoyée", icon=":material/mark_email_read:", key=f"sent_{doc.id}"):
                    documents.mark_sent(doc.id, date.today())
                    st.toast(f"Facture {doc.number} marquée comme envoyée", icon=":material/check:")
                    st.rerun()

    for q in quotes.list_quotes():
        client = q.buyer["name"] if q.buyer else names.get(q.client_id, "?")
        if q.is_draft:
            title, text = f"Devis brouillon à finaliser — {client}", f"**{fmt_eur(q.total)}**, pas encore émis."
        elif q.state(today) == "Expiré":
            title = f"Devis {q.number} expiré sans réponse — {client}"
            text = f"**{fmt_eur(q.total)}**, valable jusqu'au {q.valid_until:%d/%m/%Y}. Relance le client ou classe-le."
        else:
            continue
        count += 1
        with _todo_card(":material/request_quote:", title, text):
            if st.button("Ouvrir", icon=":material/open_in_new:", key=f"quote_{q.id}"):
                from paperasse.ui import nav

                nav.open_quote(q.id)

    for period in ledger.due_declarations(today):
        count += 1
        declaration_card(period, "dash")
    return count


def render():
    today = date.today()
    acc = account.load()
    st.title(f"Bonjour{' ' + acc.name.split()[0] if acc.name else ''}")

    year_ca = ledger.turnover(date(today.year, 1, 1), today)
    month_ca = ledger.turnover(today.replace(day=1), today)
    pending = sum((d.balance for d in documents.list_documents()
                   if d.kind == "invoice" and not d.is_draft and d.balance > 0), Decimal("0"))
    contributions = sum((p.contributions for p in ledger.declaration_periods(today.year, acc) if p.start <= today),
                        Decimal("0"))

    with st.container(horizontal=True):
        st.metric(f"CA encaissé {today.year}", fmt_eur(year_ca), border=True)
        st.metric("CA encaissé ce mois", fmt_eur(month_ca), border=True)
        st.metric("En attente de paiement", fmt_eur(pending), border=True)
        st.metric(f"Cotisations estimées {today.year}", fmt_eur(contributions), border=True,
                  help=f"{acc.total_rate:.1f} % du CA encaissé" + (" (réduit pendant l'ACRE)" if acc.acre_end() else ""))

    left, right = st.columns(2)
    with left:
        st.markdown(f"**CA encaissé par mois — {today.year}**")
        charts.monthly_turnover(today.year)
    with right:
        st.markdown(f"**CA cumulé {today.year} et seuil de franchise de TVA**")
        charts.cumulative_vs_threshold(today.year, acc.category)

    st.subheader("À faire")
    if not _todos(today):
        st.success("Rien à faire pour le moment.", icon=":material/check_circle:")

    alerts = ledger.alerts(today)
    stale = figures.stale(today)
    if alerts or stale:
        st.subheader("À surveiller")
    if stale:
        with st.container(border=True):
            st.markdown("**:material/update: Chiffres à mettre à jour**")
            for message in stale:
                st.markdown(f"- {message}")
            st.page_link(nav_page("FIGURES"), label="Ouvrir Taux & seuils (avec la marche à suivre)",
                         icon=":material/arrow_forward:")
    if alerts:
        for alert in alerts:
            ALERT_RENDERERS[alert.level](alert.message)

    behind = updates.cached_commits_behind()
    if behind:
        st.info(f"Une nouvelle version de Paperasse est disponible ({behind} changement(s)). Ferme la console "
                "Paperasse puis relance **Paperasse.bat** : la mise à jour s'installe toute seule.",
                icon=":material/system_update:")
