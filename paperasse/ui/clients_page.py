from decimal import Decimal

import streamlit as st

from paperasse import clients, recurring, rules, sirene
from paperasse.money import fmt_eur, fmt_qty
from paperasse.validators import format_siren

KINDS = {"company": "Professionnel", "individual": "Particulier"}
UNIT_LABELS = {k: v[0] for k, v in rules.UNITS.items()}


def _client_form(client: clients.Client, key: str) -> None:
    with st.form(key, border=False):
        client.kind = st.segmented_control("Type", list(KINDS), default=client.kind, format_func=KINDS.get) or client.kind
        client.name = st.text_input("Raison sociale / nom *", client.name)
        client.address_line1 = st.text_input("Adresse", client.address_line1)
        client.address_line2 = st.text_input("Complément d'adresse", client.address_line2)
        c1, c2, c3 = st.columns([1, 2, 1])
        client.postcode = c1.text_input("Code postal", client.postcode)
        client.city = c2.text_input("Ville", client.city)
        client.country_code = c3.text_input("Pays (code)", client.country_code)
        c1, c2 = st.columns(2)
        client.siren = c1.text_input("SIREN", client.siren, help="Obligatoire pour un client professionnel français.")
        client.vat_number = c2.text_input("N° TVA intracommunautaire", client.vat_number)
        client.email = st.text_input("Email", client.email)
        client.notes = st.text_area("Notes internes", client.notes)
        if st.form_submit_button("Enregistrer", type="primary", icon=":material/save:"):
            if not client.name.strip():
                st.error("Le nom est obligatoire.")
                return
            st.session_state["client_id"] = clients.save(client)
            st.toast("Client enregistré", icon=":material/check:")
            for k in ("client_prefill", "sirene_results"):
                st.session_state.pop(k, None)
            st.rerun()


def _company_search() -> None:
    """Optional lookup in the public company directory to pre-fill the form."""
    with st.container(horizontal=True, vertical_alignment="bottom"):
        query = st.text_input("Rechercher l'entreprise (SIREN, SIRET ou nom)", key="sirene_query",
                              help="Annuaire public gratuit recherche-entreprises.api.gouv.fr (connexion Internet).")
        if st.button("Rechercher", icon=":material/search:") and query.strip():
            try:
                st.session_state["sirene_results"] = sirene.search(query)
            except (OSError, ValueError) as err:
                st.error(f"Recherche impossible : {err}")
    results = st.session_state.get("sirene_results")
    if results == []:
        st.info("Aucune entreprise trouvée.")
    elif results:
        with st.container(horizontal=True, vertical_alignment="bottom"):
            index = st.selectbox("Résultats", range(len(results)), format_func=lambda i: results[i].label)
            if st.button("Utiliser", icon=":material/done:", type="primary"):
                st.session_state["client_prefill"] = results[index]
                st.session_state.pop("sirene_results", None)
                st.rerun(scope="fragment")


@st.dialog("Nouveau client", width="large")
def _new_client_dialog():
    _company_search()
    client = clients.Client(name="")
    found = st.session_state.get("client_prefill")
    if found:
        client.name, client.siren = found.name, found.siren
        client.address_line1, client.address_line2 = found.address_line1, found.address_line2
        client.postcode, client.city = found.postcode, found.city
        st.success("Formulaire pré-rempli : vérifie et complète (email, n° TVA…).")
    st.divider()
    _client_form(client, "new_client")


@st.dialog("Modifier le client", width="large")
def _edit_client_dialog(client_id: int):
    _client_form(clients.get(client_id), f"edit_client_{client_id}")


@st.dialog("Facturation récurrente", width="large")
def _rule_dialog(client_id: int, rule_id: int | None = None):
    rule = next((r for r in recurring.list_rules(client_id) if r.id == rule_id), None) or recurring.Rule(
        client_id=client_id, description="")
    st.caption("Chaque mois, Paperasse te rappelle de faire cette facture et la pré-remplit. "
               "Tu la relis et tu l'émets toi-même : rien n'est envoyé automatiquement.")
    with st.form("rule_form", border=False):
        rule.description = st.text_input("Désignation *", rule.description)
        c1, c2, c3 = st.columns(3)
        qty = c1.number_input("Quantité", 0.0, value=float(rule.quantity), step=0.5)
        unit = c2.selectbox("Unité", list(UNIT_LABELS), list(UNIT_LABELS).index(rule.unit), format_func=UNIT_LABELS.get)
        price = c3.number_input("Prix unitaire HT (€)", 0.0, value=float(rule.unit_price), step=10.0, format="%.2f")
        modes = list(recurring.PERIOD_MODES)
        rule.period_mode = st.radio("La facture porte sur", modes, modes.index(rule.period_mode),
                                    format_func=recurring.PERIOD_MODES.get)
        rule.remind_day = st.number_input("Me le rappeler à partir du jour", 1, 28, rule.remind_day,
                                          help="Jour du mois à partir duquel le rappel apparaît dans « À faire ».")
        rule.active = st.toggle("Active", rule.active)
        if st.form_submit_button("Enregistrer", type="primary", icon=":material/save:"):
            if not rule.description.strip() or price <= 0 or qty <= 0:
                st.error("Désignation, quantité et prix sont obligatoires.")
                return
            rule.quantity, rule.unit, rule.unit_price = Decimal(str(qty)), unit, Decimal(str(price))
            recurring.save_rule(rule)
            st.toast("Facture récurrente enregistrée", icon=":material/check:")
            st.rerun()


def _client_card(client: clients.Client) -> None:
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"#### :material/apartment: {client.name}")
            st.space("stretch")
            if st.button("Modifier", icon=":material/edit:", key="edit_client"):
                _edit_client_dialog(client.id)
            if st.button("Désarchiver" if client.archived else "Archiver", icon=":material/archive:"):
                client.archived = not client.archived
                clients.save(client)
                st.toast("Client désarchivé" if not client.archived else "Client archivé", icon=":material/check:")
                st.rerun()
            if st.button("Supprimer", icon=":material/delete:", help="Impossible si le client a des factures."):
                try:
                    clients.delete(client.id)
                    st.session_state.pop("client_id", None)
                    st.toast("Client supprimé", icon=":material/delete:")
                    st.rerun()
                except ValueError as err:
                    st.error(str(err))

        address = ", ".join(x for x in [client.address_line1, client.address_line2,
                                        f"{client.postcode} {client.city}".strip()] if x)
        info = [
            ("Type", KINDS[client.kind]),
            ("Adresse", address + ("" if client.country_code == "FR" else f" ({client.country_code})")),
            ("SIREN", format_siren(client.siren)),
            ("N° TVA", client.vat_number),
            ("Email", client.email),
            ("Notes", client.notes),
        ]
        for label, value in info:
            c1, c2 = st.columns([1, 4])
            c1.caption(label)
            c2.markdown(value or ":gray[—]")
        problems = client.problems()
        if problems:
            st.warning("Ce client ne pourra pas être facturé tant que :\n\n- " + "\n- ".join(problems))

    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown("#### :material/event_repeat: Facturation récurrente")
            st.space("stretch")
            if st.button("Ajouter une règle", icon=":material/add:"):
                _rule_dialog(client.id)
        client_rules = recurring.list_rules(client.id)
        if not client_rules:
            st.caption("Aucune règle. Exemple : « tous les mois, facturer 350 € de prestation ».")
        for rule in client_rules:
            with st.container(horizontal=True, vertical_alignment="center"):
                status = "" if rule.active else " · :gray[en pause]"
                st.markdown(
                    f"Tous les mois : **{rule.description}** — {fmt_qty(rule.quantity)} {UNIT_LABELS[rule.unit]} × "
                    f"{fmt_eur(rule.unit_price)} = **{fmt_eur(rule.amount)}** "
                    f"({'mois précédent' if rule.period_mode == 'previous_month' else 'mois en cours'}, "
                    f"rappel dès le {rule.remind_day}){status}"
                )
                st.space("stretch")
                if st.button("Modifier", icon=":material/edit:", key=f"edit_rule_{rule.id}", type="tertiary"):
                    _rule_dialog(client.id, rule.id)
                if st.button("Supprimer", icon=":material/delete:", key=f"del_rule_{rule.id}", type="tertiary"):
                    recurring.delete_rule(rule.id)
                    st.toast("Facture récurrente supprimée", icon=":material/delete:")
                    st.rerun()


def render():
    with st.container(horizontal=True, vertical_alignment="center"):
        st.title("Clients")
        st.space("stretch")
        if st.button("Ajouter un client", icon=":material/person_add:", type="primary"):
            _new_client_dialog()

    show_archived = st.toggle("Afficher les clients archivés")
    all_clients = clients.list_clients(include_archived=show_archived)
    if not all_clients:
        st.info("Pas encore de client. Clique sur « Ajouter un client ».", icon=":material/group:")
        return

    st.caption("Clique sur une ligne pour voir la fiche du client.")
    event = st.dataframe(
        [{"Nom": c.name, "Ville": c.city, "SIREN": format_siren(c.siren), "Email": c.email,
          "Archivé": "oui" if c.archived else ""} for c in all_clients],
        hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row", key="clients_table",
    )
    ids = [c.id for c in all_clients]
    if event.selection.rows:
        st.session_state["client_id"] = ids[event.selection.rows[0]]
    selected = st.session_state.get("client_id")
    if selected not in ids:
        selected = ids[0]
    _client_card(next(c for c in all_clients if c.id == selected))
