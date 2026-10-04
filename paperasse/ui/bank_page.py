import streamlit as st

from paperasse import bank
from paperasse.money import fmt_eur

LATER = "— À traiter plus tard"
IGNORE = "— Ignorer (pas une facture)"


def render():
    st.title("Import bancaire")
    st.caption("Exporte ton relevé en CSV depuis ta banque (N26 : Compte → Relevés → CSV), puis dépose-le ici. "
               "Seuls les virements reçus sont proposés ; tu choisis à quelle facture chacun correspond. "
               "Le fichier reste sur ton ordinateur.")
    uploaded = st.file_uploader("Relevé CSV", type=["csv"])
    if uploaded is None:
        return
    try:
        headers, rows = bank.read_csv(uploaded.getvalue())
    except ValueError as err:
        st.error(str(err))
        return

    guessed = bank.guess_columns(headers)
    options = [None, *range(len(headers))]
    with st.expander("Colonnes du fichier", icon=":material/table_view:", expanded=None in
                     (guessed["date"], guessed["amount"])):
        c1, c2, c3, c4 = st.columns(4)
        fmt = lambda i: "—" if i is None else headers[i]  # noqa: E731
        columns = {
            "date": c1.selectbox("Date", options, options.index(guessed["date"]), format_func=fmt),
            "amount": c2.selectbox("Montant", options, options.index(guessed["amount"]), format_func=fmt),
            "label": c3.selectbox("Libellé", options, options.index(guessed["label"]), format_func=fmt),
            "reference": c4.selectbox("Référence", options, options.index(guessed["reference"]), format_func=fmt),
        }
    if columns["date"] is None or columns["amount"] is None:
        st.warning("Indique au moins les colonnes Date et Montant.")
        return

    handled = bank.already_handled()
    txs = [tx for tx in bank.incoming(rows, columns) if tx.fingerprint not in handled]
    if not txs:
        st.success("Aucun nouveau virement reçu à traiter dans ce fichier.", icon=":material/check_circle:")
        return

    invoices = bank.open_invoices()
    labels = {f"{d.number} · {d.buyer['name']} · reste {fmt_eur(d.balance)}": d.id for d in invoices}
    by_id = {v: k for k, v in labels.items()}
    choices = [LATER, IGNORE, *labels]
    st.markdown(f"**{len(txs)} virement(s) reçu(s) à traiter.** Les suggestions sont pré-remplies : vérifie-les.")
    with st.form("bank_match"):
        edited = st.data_editor(
            [{"Date": tx.date, "Montant": fmt_eur(tx.amount), "Libellé": tx.label,
              "Facture": by_id.get(getattr(bank.suggest(tx, invoices), "id", None), LATER)} for tx in txs],
            hide_index=True, width="stretch", disabled=["Date", "Montant", "Libellé"],
            column_config={
                "Date": st.column_config.DateColumn(format="DD/MM/YYYY"),
                "Libellé": st.column_config.TextColumn(width="large"),
                "Facture": st.column_config.SelectboxColumn(options=choices, required=True, width="large"),
            },
        )
        if st.form_submit_button("Enregistrer", type="primary", icon=":material/save:"):
            done, errors = 0, []
            for tx, row in zip(txs, edited):
                choice = row["Facture"]
                if choice == LATER:
                    continue
                try:
                    bank.record(tx, labels.get(choice))
                    done += 1
                except Exception as err:  # e.g. closed year
                    errors.append(f"{tx.date:%d/%m/%Y} {fmt_eur(tx.amount)} : {err}")
            for e in errors:
                st.error(e)
            if not errors:
                st.toast(f"{done} ligne(s) enregistrée(s)", icon=":material/check:")
                st.rerun()
