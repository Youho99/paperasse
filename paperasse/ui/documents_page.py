from datetime import date, timedelta
from decimal import Decimal

import streamlit as st

from paperasse import account, clients, config, documents, mail, reminders, rules
from paperasse.money import fmt_eur, period_label
from paperasse.ui.widgets import email_panel, lines_editor, rows_to_lines



def _doc_title(doc: documents.Document) -> str:
    client = doc.buyer["name"] if doc.buyer else clients.get(doc.client_id).name
    ref = doc.number or f"brouillon #{doc.id}"
    return f"{doc.label} {ref} — {client} — {fmt_eur(doc.total)} ({doc.state()})"


def _previous_month() -> tuple[date, date]:
    end = date.today().replace(day=1) - timedelta(days=1)
    return end.replace(day=1), end


def render():
    st.title("Factures")
    all_clients = clients.list_clients()
    if not all_clients:
        st.info("Ajoute d'abord un client dans la page « Clients ».")
        return

    docs = documents.list_documents()
    if docs:
        st.dataframe(
            [{
                "N°": d.number or "—",
                "Type": d.label,
                "Client": d.buyer["name"] if d.buyer else clients.get(d.client_id).name,
                "Date": d.issue_date.strftime("%d/%m/%Y") if d.issue_date else "",
                "Total": fmt_eur(d.total),
                "Reste dû": fmt_eur(d.balance) if not d.is_draft and d.kind == "invoice" else "",
                "État": d.state(),
                "Envoyée": d.sent_on.strftime("%d/%m/%Y") if d.sent_on else ("—" if d.is_draft else "non"),
            } for d in docs],
            hide_index=True, width="stretch",
        )

    c1, c2 = st.columns([4, 1], vertical_alignment="bottom")
    if c2.button("Nouvelle facture", icon=":material/add:", type="primary", width="stretch"):
        start, end = _previous_month()
        st.session_state["doc_id"] = documents.save_draft(documents.Document(
            kind="invoice", client_id=all_clients[0].id, service_start=start, service_end=end,
            payment_days=account.load().payment_days,
            lines=[documents.Line("", Decimal("1"), "unit", Decimal("0"))],
        ))
        st.rerun()
    if not docs:
        c1.info("Pas encore de facture. Clique sur « Nouvelle facture » pour créer la première.",
                icon=":material/receipt_long:")
        return

    ids = [d.id for d in docs]
    by_id = {d.id: d for d in docs}
    current = st.session_state.get("doc_id")
    doc_id = c1.selectbox("Document", ids, ids.index(current) if current in ids else 0,
                          format_func=lambda i: _doc_title(by_id[i]))
    st.session_state["doc_id"] = doc_id
    doc = documents.get(doc_id)

    st.divider()
    if doc.is_draft:
        _render_draft(doc, all_clients)
    else:
        _render_issued(doc)


def _render_draft(doc: documents.Document, all_clients):
    st.subheader(f"{doc.label} — brouillon #{doc.id}")
    if doc.kind == "credit_note":
        st.caption(f"Avoir sur la facture n° {doc.credited_number}")
    client_ids = [c.id for c in all_clients]
    names = {c.id: c.name for c in all_clients}

    with st.form(f"draft_{doc.id}"):
        if doc.kind == "invoice":
            c1, c2 = st.columns([3, 2])
            doc.client_id = c1.selectbox("Client", client_ids,
                                         client_ids.index(doc.client_id) if doc.client_id in client_ids else 0,
                                         format_func=names.get)
            doc.invoice_type = c2.segmented_control(
                "Type", ["standard", "deposit"], default=doc.invoice_type,
                format_func={"standard": "Facture", "deposit": "Facture d'acompte"}.get) or doc.invoice_type
        c1, c2, c3 = st.columns(3)
        doc.service_start = c1.date_input("Début de la prestation", doc.service_start, format="DD/MM/YYYY")
        doc.service_end = c2.date_input("Fin de la prestation", doc.service_end, format="DD/MM/YYYY")
        if doc.kind == "invoice":
            doc.payment_days = c3.number_input("Délai de paiement (jours)", 0, 60, doc.payment_days)

        rows = lines_editor(doc.lines, f"lines_{doc.id}")
        if doc.kind == "invoice" and not doc.is_deposit:
            deposits = documents.available_deposits(doc.client_id, doc.id)
            if deposits:
                labels = {d.id: f"{d.number} du {d.issue_date:%d/%m/%Y} — {fmt_eur(d.total)}" for d in deposits}
                doc.deposit_ids = st.multiselect(
                    "Acomptes à déduire", list(labels), [i for i in doc.deposit_ids if i in labels],
                    format_func=labels.get, help="Factures d'acompte déjà émises pour ce client.")
        doc.notes = st.text_area("Notes imprimées sur la facture (optionnel)", doc.notes)
        if st.form_submit_button("Enregistrer le brouillon", type="primary"):
            doc.lines = rows_to_lines(rows)
            try:
                documents.save_draft(doc)
                st.toast("Brouillon enregistré", icon=":material/check:")
                st.rerun()
            except ValueError as err:
                st.error(str(err))

    with st.container(horizontal=True):
        st.metric("Total", fmt_eur(doc.total), border=True)
        if doc.prepaid:
            st.metric("Acomptes déduits", fmt_eur(doc.prepaid), border=True)
            st.metric("Net à payer", fmt_eur(doc.net_due), border=True)
    st.caption(f"Période : {period_label(doc.service_start, doc.service_end)} — {rules.VAT_EXEMPTION_TEXT}")

    st.subheader("Émettre")
    st.caption("À l'émission : numéro définitif attribué, PDF Factur-X archivé, document verrouillé. "
               "Pour corriger ensuite, il faudra faire un avoir.")
    issue_date = st.date_input("Date d'émission", date.today(), format="DD/MM/YYYY", max_value=date.today())
    problems = documents.issue_problems(doc, issue_date)
    if problems:
        st.warning("À corriger avant d'émettre :\n\n- " + "\n- ".join(problems))
    confirm = st.checkbox("J'ai relu : ce document ne pourra plus être modifié.", disabled=bool(problems))
    c1, c2 = st.columns(2)
    if c1.button("Émettre", type="primary", disabled=bool(problems) or not confirm, icon=":material/lock:"):
        try:
            issued = documents.issue(doc.id, issue_date)
            st.toast(f"{issued.label} {issued.number} émise", icon=":material/check:")
            st.rerun()
        except ValueError as err:
            st.error(str(err))
    if c2.button("Supprimer le brouillon", icon=":material/delete:"):
        documents.delete_draft(doc.id)
        st.toast("Brouillon supprimé", icon=":material/delete:")
        st.session_state.pop("doc_id", None)
        st.rerun()


def _render_issued(doc: documents.Document):
    st.subheader(f"{doc.label} n° {doc.number} — {doc.state()}")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total", fmt_eur(doc.total))
    if doc.kind == "invoice":
        c2.metric("Encaissé", fmt_eur(doc.paid))
        c3.metric("Avoirs", fmt_eur(doc.credit_total))
        c4.metric("Reste dû", fmt_eur(doc.balance))
    else:
        c2.metric("Remboursé", fmt_eur(doc.paid))
        c3.metric("Facture d'origine", doc.credited_number)
    st.caption(
        f"Client : {doc.buyer['name']} · Émise le {doc.issue_date:%d/%m/%Y}"
        + (f" · Échéance {doc.due_date:%d/%m/%Y}" if doc.kind == "invoice" else "")
        + f" · Période : {period_label(doc.service_start, doc.service_end)}"
    )

    pdf_file = config.data_dir() / doc.pdf_path
    if documents.verify_pdf(doc):
        st.download_button("Télécharger le PDF", pdf_file.read_bytes(), file_name=pdf_file.name,
                           mime="application/pdf", icon=":material/download:")
        st.caption(f"Intégrité vérifiée (SHA-256 {doc.pdf_sha256[:16]}…) · {pdf_file}")
    else:
        st.error("Le PDF archivé est manquant ou a été modifié depuis son émission !")

    st.subheader("Envoi au client")
    with st.expander("Préparer l'email", icon=":material/mail:", expanded=doc.sent_on is None):
        email_panel(doc, mail.invoice_draft(doc), f"mail_{doc.id}")
    if doc.sent_on:
        c1, c2 = st.columns([3, 1], vertical_alignment="center")
        c1.markdown(f":material/mark_email_read: Envoyée le **{doc.sent_on:%d/%m/%Y}**")
        if c2.button("Annuler", key=f"unsent_{doc.id}", help="Si marquée envoyée par erreur"):
            documents.unmark_sent(doc.id)
            st.toast("Envoi annulé", icon=":material/undo:")
            st.rerun()
    else:
        with st.container(horizontal=True, vertical_alignment="bottom"):
            sent_on = st.date_input("Envoyée le", date.today(), max_value=date.today(), format="DD/MM/YYYY",
                                    key=f"sent_date_{doc.id}", width=160)
            if st.button("Marquer comme envoyée", icon=":material/mark_email_read:", key=f"sent_{doc.id}"):
                documents.mark_sent(doc.id, sent_on)
                st.toast(f"{doc.label} {doc.number} : envoi enregistré", icon=":material/check:")
                st.rerun()

    if doc.kind == "invoice" and doc.state() == "En retard":
        _render_reminders(doc)

    st.subheader("Encaissements" if doc.kind == "invoice" else "Remboursements")
    if doc.payments:
        st.dataframe(
            [{"Date": p.date.strftime("%d/%m/%Y"), "Montant": fmt_eur(p.amount),
              "Moyen": rules.PAYMENT_METHODS.get(p.method, p.method), "Référence": p.reference} for p in doc.payments],
            hide_index=True, width="stretch",
        )
    if doc.balance > 0:
        with st.form(f"pay_{doc.id}"):
            c1, c2, c3 = st.columns(3)
            when = c1.date_input("Date de réception sur le compte", date.today(), format="DD/MM/YYYY",
                                 max_value=date.today())
            amount = c2.number_input("Montant", 0.0, float(doc.balance), float(doc.balance), 0.01, format="%.2f")
            method = c3.selectbox("Moyen", list(rules.PAYMENT_METHODS), format_func=rules.PAYMENT_METHODS.get)
            reference = st.text_input("Référence (optionnel)")
            label = "Enregistrer l'encaissement" if doc.kind == "invoice" else "Enregistrer le remboursement"
            if st.form_submit_button(label, type="primary"):
                try:
                    documents.add_payment(doc.id, when, Decimal(str(amount)), method, reference)
                    st.toast("Encaissement enregistré" if doc.kind == "invoice" else "Remboursement enregistré",
                             icon=":material/check:")
                    st.rerun()
                except ValueError as err:
                    st.error(str(err))
    if doc.payments:
        with st.expander("Supprimer un encaissement saisi par erreur"):
            pid = st.selectbox("Encaissement", [p.id for p in doc.payments],
                               format_func=lambda i: next(f"{p.date:%d/%m/%Y} — {fmt_eur(p.amount)}"
                                                          for p in doc.payments if p.id == i))
            if st.button("Supprimer", icon=":material/delete:"):
                documents.delete_payment(pid)
                st.toast("Paiement supprimé", icon=":material/delete:")
                st.rerun()

    if doc.kind == "invoice" and doc.credit_total < doc.total:
        st.subheader("Corriger ou annuler")
        st.caption("Une facture émise ne se modifie pas : on émet un avoir (qui l'annule en tout ou partie), "
                   "puis une nouvelle facture si besoin.")
        if st.button("Créer un avoir", icon=":material/undo:"):
            st.session_state["doc_id"] = documents.new_credit_note(doc.id)
            st.rerun()


def _render_reminders(doc: documents.Document) -> None:
    st.subheader("Relance")
    p = reminders.penalties(doc)
    with st.container(horizontal=True):
        st.metric("Retard", f"{p.days_late} jours", border=True)
        st.metric("Reste dû", fmt_eur(doc.balance), border=True)
        st.metric("Pénalités de retard", fmt_eur(p.interest), border=True, help=f"{p.rate:.2f} % par an")
        if p.recovery_fee:
            st.metric("Indemnité forfaitaire", fmt_eur(p.recovery_fee), border=True)
    if not p.rate_known:
        st.caption("Taux d'intérêt légal de ce semestre absent de rules.py : dernier taux connu utilisé, à vérifier.")
    done = reminders.history(doc.id)
    if done:
        st.caption("Déjà envoyé : " + " · ".join(f"{reminders.LEVELS[l]} le {d:%d/%m/%Y}" for l, d in done))
    levels = list(reminders.LEVELS)
    level = st.segmented_control("Type de relance", levels, default=reminders.suggested_level(doc),
                                 format_func=reminders.LEVELS.get, key=f"rem_level_{doc.id}") or 1
    if level == 3:
        st.info("Une mise en demeure s'envoie idéalement par lettre recommandée avec accusé de réception "
                "(le texte ci-dessous peut servir de courrier).", icon=":material/gavel:")
    email_panel(doc, reminders.draft(doc, level), f"rem_{doc.id}_{level}")
    if st.button("Marquer cette relance comme envoyée", icon=":material/mark_email_read:", key=f"rem_sent_{doc.id}"):
        reminders.record(doc.id, level, date.today())
        st.toast("Relance enregistrée", icon=":material/check:")
        st.rerun()
