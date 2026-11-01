from datetime import date

import streamlit as st

from paperasse import clients, config, mail, quotes
from paperasse.money import fmt_eur
from paperasse.ui.widgets import email_panel, lines_editor, rows_to_lines


def _open_invoice(doc_id: int) -> None:
    from paperasse.ui import nav  # local import: nav imports this module

    nav.open_document(doc_id)


def _client_name(q: quotes.Quote) -> str:
    return q.buyer["name"] if q.buyer else clients.get(q.client_id).name


def render():
    st.title("Devis")
    all_clients = clients.list_clients()
    if not all_clients:
        st.info("Ajoute d'abord un client dans la page « Clients ».")
        return

    items = quotes.list_quotes()
    if items:
        st.dataframe(
            [{"N°": q.number or "—", "Client": _client_name(q), "Objet": q.title,
              "Date": q.issue_date.strftime("%d/%m/%Y") if q.issue_date else "",
              "Total": fmt_eur(q.total), "État": q.state()} for q in items],
            hide_index=True, width="stretch",
        )

    c1, c2 = st.columns([4, 1], vertical_alignment="bottom")
    if c2.button("Nouveau devis", icon=":material/add:", type="primary", width="stretch"):
        st.session_state["quote_id"] = quotes.save_draft(quotes.Quote(
            client_id=all_clients[0].id, lines=[quotes.Line("", 1, "unit", 0)]))
        st.rerun()
    if not items:
        c1.info("Pas encore de devis. Clique sur « Nouveau devis » pour en créer un.", icon=":material/request_quote:")
        return

    ids = [q.id for q in items]
    by_id = {q.id: q for q in items}
    current = st.session_state.get("quote_id")

    def title(i: int) -> str:
        q = by_id[i]
        return f"{q.number or f'brouillon #{i}'} — {_client_name(q)} — {fmt_eur(q.total)} ({q.state()})"

    quote_id = c1.selectbox("Devis", ids, ids.index(current) if current in ids else 0, format_func=title)
    st.session_state["quote_id"] = quote_id
    q = quotes.get(quote_id)
    st.divider()
    if q.is_draft:
        _render_draft(q, all_clients)
    else:
        _render_issued(q)


def _render_draft(q: quotes.Quote, all_clients) -> None:
    st.subheader(f"Devis — brouillon #{q.id}")
    client_ids = [c.id for c in all_clients]
    names = {c.id: c.name for c in all_clients}
    with st.form(f"quote_{q.id}"):
        c1, c2 = st.columns([3, 1])
        q.client_id = c1.selectbox("Client", client_ids,
                                   client_ids.index(q.client_id) if q.client_id in client_ids else 0,
                                   format_func=names.get)
        q.validity_days = c2.number_input("Validité (jours)", 1, 365, q.validity_days)
        q.title = st.text_input("Objet", q.title, placeholder="Ex. Développement d'un module de détection")
        rows = lines_editor(q.lines, f"quote_lines_{q.id}")
        q.notes = st.text_area("Notes imprimées sur le devis (optionnel)", q.notes)
        if st.form_submit_button("Enregistrer le brouillon", type="primary"):
            q.lines = rows_to_lines(rows)
            quotes.save_draft(q)
            st.toast("Brouillon enregistré", icon=":material/check:")
            st.rerun()
    st.metric("Total", fmt_eur(q.total))

    st.subheader("Émettre")
    st.caption("À l'émission : numéro définitif, PDF archivé, devis verrouillé.")
    problems = quotes.issue_problems(q)
    if problems:
        st.warning("À corriger avant d'émettre :\n\n- " + "\n- ".join(problems))
    c1, c2 = st.columns(2)
    if c1.button("Émettre le devis", type="primary", icon=":material/lock:", disabled=bool(problems)):
        quotes.issue(q.id)
        st.toast("Devis émis", icon=":material/check:")
        st.rerun()
    if c2.button("Supprimer le brouillon", icon=":material/delete:"):
        quotes.delete_draft(q.id)
        st.toast("Brouillon supprimé", icon=":material/check:")
        st.session_state.pop("quote_id", None)
        st.rerun()


def _render_issued(q: quotes.Quote) -> None:
    st.subheader(f"Devis n° {q.number} — {q.state()}")
    with st.container(horizontal=True):
        st.metric("Total", fmt_eur(q.total), border=True)
        st.metric("Émis le", f"{q.issue_date:%d/%m/%Y}", border=True)
        st.metric("Valable jusqu'au", f"{q.valid_until:%d/%m/%Y}", border=True)
    pdf = config.data_dir() / q.pdf_path
    if quotes.verify_pdf(q):
        st.download_button("Télécharger le PDF", pdf.read_bytes(), file_name=pdf.name, mime="application/pdf",
                           icon=":material/download:")
    else:
        st.error("Le PDF archivé est manquant ou a été modifié !")

    with st.expander("Préparer l'email", icon=":material/mail:", expanded=q.status == "issued"):
        email_panel(q, mail.quote_draft(q), f"quote_mail_{q.id}")

    st.subheader("Réponse du client")
    if q.status == "issued":
        with st.container(horizontal=True, vertical_alignment="bottom"):
            on = st.date_input("Date de la réponse", date.today(), max_value=date.today(), format="DD/MM/YYYY",
                               width=170)
            if st.button("Accepté", icon=":material/thumb_up:", type="primary"):
                quotes.decide(q.id, True, on)
                st.toast("Devis accepté", icon=":material/check:")
                st.rerun()
            if st.button("Refusé", icon=":material/thumb_down:"):
                quotes.decide(q.id, False, on)
                st.toast("Devis refusé", icon=":material/check:")
                st.rerun()
        return

    st.markdown(f"**{q.state()}** le {q.decided_on:%d/%m/%Y}")
    if q.status == "accepted":
        if q.invoice_id:
            if st.button("Voir la facture", icon=":material/receipt_long:"):
                _open_invoice(q.invoice_id)
        else:
            with st.container(horizontal=True, vertical_alignment="bottom"):
                pct = st.number_input("Acompte (%)", 1, 100, 30, width=130)
                if st.button("Facture d'acompte", icon=":material/payments:",
                             help="Brouillon de facture d'acompte, à déduire ensuite de la facture finale."):
                    from decimal import Decimal
                    _open_invoice(quotes.to_deposit(q.id, Decimal(pct), date.today()))
            st.caption("Transforme le devis en brouillon de facture finale (lignes reprises, acomptes déduits), "
                       "à relire puis émettre.")
            with st.container(horizontal=True, vertical_alignment="bottom"):
                start = st.date_input("Début de la prestation", q.decided_on, format="DD/MM/YYYY", width=170)
                end = st.date_input("Fin de la prestation", date.today(), format="DD/MM/YYYY", width=170)
                if st.button("Créer la facture", icon=":material/receipt_long:", type="primary"):
                    _open_invoice(quotes.to_invoice(q.id, start, end))
    if not q.invoice_id and st.button("Annuler la réponse", icon=":material/undo:", type="tertiary"):
        quotes.reopen(q.id)
        st.toast("Réponse annulée", icon=":material/check:")
        st.rerun()
