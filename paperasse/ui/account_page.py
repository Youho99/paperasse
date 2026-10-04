import streamlit as st

from paperasse import account, rules


def render():
    st.title("Mon compte")
    st.caption("Ces informations sont imprimées sur chaque facture. Une facture déjà émise garde "
               "les informations du jour de son émission.")
    acc = account.load()

    with st.form("account"):
        st.subheader("Entreprise")
        c1, c2 = st.columns([3, 1])
        acc.name = c1.text_input("Nom et prénom", acc.name)
        acc.legal_form = c2.text_input("Mention", acc.legal_form, help="« EI » ou « Entrepreneur individuel » : obligatoire à côté du nom.")
        acc.trade_name = st.text_input("Nom commercial (optionnel)", acc.trade_name)
        acc.address_line1 = st.text_input("Adresse", acc.address_line1)
        acc.address_line2 = st.text_input("Complément d'adresse", acc.address_line2)
        c1, c2, c3 = st.columns([1, 2, 1])
        acc.postcode = c1.text_input("Code postal", acc.postcode)
        acc.city = c2.text_input("Ville", acc.city)
        acc.country_code = c3.text_input("Pays (code)", acc.country_code)
        c1, c2 = st.columns(2)
        acc.siret = c1.text_input("SIRET", acc.siret)
        acc.vat_number = c2.text_input("N° TVA intracommunautaire (optionnel)", acc.vat_number,
                                       help="Pas obligatoire en franchise, mais attendu pour la facturation électronique.")
        c1, c2 = st.columns(2)
        acc.email = c1.text_input("Email", acc.email)
        acc.phone = c2.text_input("Téléphone", acc.phone)
        acc.registration_note = st.text_input(
            "Mention d'immatriculation (optionnel)", acc.registration_note,
            help="Ex. « Dispensé d'immatriculation au RCS et au RM » si c'est ton cas.",
        )

        st.subheader("Banque")
        acc.bank_holder = st.text_input("Titulaire du compte", acc.bank_holder)
        c1, c2 = st.columns([3, 1])
        acc.iban = c1.text_input("IBAN", acc.iban)
        acc.bic = c2.text_input("BIC", acc.bic)

        st.subheader("Facturation")
        acc.payment_days = st.number_input("Délai de paiement par défaut (jours)", 0, 60, acc.payment_days,
                                           help="60 jours maximum entre professionnels.")

        st.subheader("URSSAF")
        keys = list(rules.CATEGORIES)
        acc.category = st.selectbox("Catégorie d'activité", keys, keys.index(acc.category),
                                    format_func=lambda k: rules.CATEGORIES[k].label)
        acc.declaration_frequency = st.radio(
            "Déclaration du CA", ["monthly", "quarterly"],
            ["monthly", "quarterly"].index(acc.declaration_frequency),
            format_func={"monthly": "Mensuelle", "quarterly": "Trimestrielle"}.get, horizontal=True,
        )
        cat = rules.CATEGORIES[acc.category]
        c1, c2, c3 = st.columns(3)
        acc.social_rate = c1.number_input("Cotisations sociales (%)", 0.0, 50.0, float(acc.social_rate), 0.1,
                                          help=f"Défaut {cat.label} : {cat.social_rate} %")
        acc.cfp_rate = c2.number_input("Formation pro. CFP (%)", 0.0, 5.0, float(acc.cfp_rate), 0.1,
                                       help=f"Défaut : {cat.cfp_rate} %")
        acc.vl_rate = c3.number_input("Versement libératoire (%)", 0.0, 5.0, float(acc.vl_rate), 0.1,
                                      help=f"Défaut : {cat.vl_rate} %")
        acc.versement_liberatoire = st.checkbox("J'ai opté pour le versement libératoire de l'impôt", acc.versement_liberatoire)
        reset_rates = st.checkbox("Remettre les taux par défaut de la catégorie choisie")

        if st.form_submit_button("Enregistrer", type="primary"):
            if reset_rates:
                cat = rules.CATEGORIES[acc.category]
                acc.social_rate, acc.cfp_rate, acc.vl_rate = cat.social_rate, cat.cfp_rate, cat.vl_rate
            acc.iban = acc.iban.strip().upper()
            acc.bic = acc.bic.strip().upper()
            account.save(acc)
            st.toast("Enregistré", icon=":material/check:")

    problems = acc.problems()
    if problems:
        st.warning("Pour pouvoir émettre des factures :\n\n- " + "\n- ".join(problems))
    else:
        st.success(f"Profil complet. Taux de prélèvement estimé : {acc.total_rate:.1f} % du CA encaissé.")
    st.caption("Taux indicatifs 2026, à vérifier sur autoentrepreneur.urssaf.fr.")
