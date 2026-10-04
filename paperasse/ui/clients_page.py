import streamlit as st

from paperasse import clients

NEW = "new"


def render():
    st.title("Clients")
    show_archived = st.toggle("Afficher les clients archivés")
    all_clients = clients.list_clients(include_archived=show_archived)

    if all_clients:
        st.dataframe(
            [{"Nom": c.name, "Ville": c.city, "SIREN": c.siren, "Email": c.email,
              "Archivé": "oui" if c.archived else ""} for c in all_clients],
            hide_index=True, width="stretch",
        )

    options = [NEW] + [c.id for c in all_clients]
    by_id = {c.id: c for c in all_clients}
    choice = st.selectbox(
        "Client à modifier", options,
        format_func=lambda o: "➕ Nouveau client" if o == NEW else by_id[o].name,
    )
    client = clients.Client(name="") if choice == NEW else by_id[choice]

    with st.form(f"client_{choice}"):
        client.kind = st.radio("Type", ["company", "individual"], ["company", "individual"].index(client.kind),
                               format_func={"company": "Professionnel", "individual": "Particulier"}.get,
                               horizontal=True)
        client.name = st.text_input("Raison sociale / nom", client.name)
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
        if st.form_submit_button("Enregistrer", type="primary"):
            if not client.name.strip():
                st.error("Le nom est obligatoire.")
            else:
                clients.save(client)
                st.toast("Client enregistré", icon=":material/check:")
                st.rerun()

    if choice != NEW:
        problems = client.problems()
        if problems:
            st.warning("Ce client ne pourra pas être facturé tant que :\n\n- " + "\n- ".join(problems))
        c1, c2 = st.columns(2)
        if c1.button("Désarchiver" if client.archived else "Archiver"):
            client.archived = not client.archived
            clients.save(client)
            st.rerun()
        if c2.button("Supprimer", help="Impossible si le client a des factures."):
            try:
                clients.delete(client.id)
                st.rerun()
            except ValueError as err:
                st.error(str(err))
