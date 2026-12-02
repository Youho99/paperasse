"""'Premiers pas': the only page (with Mon compte and Sauvegarde) until the account has the minimum the app needs.

Four short steps, saved one by one: company (pre-filled from the SIRET via the public directory), URSSAF, bank,
then a summary. Restoring a backup is offered first, for a reinstall on a new computer.
"""
from datetime import date

import streamlit as st

from paperasse import account, backup, checklist, ledger, rules, sirene
from paperasse.validators import format_iban

STEPS = ["Ton entreprise", "URSSAF", "Banque", "C'est prêt"]
FREQUENCIES = {"monthly": "Tous les mois", "quarterly": "Tous les trimestres"}
# Set while the guide is open: the menu must not switch to the full app in the middle of it (e.g. as soon as the
# start date is found), only on "Ouvrir Paperasse".
FINISH_KEY = "onboarding_active"


def _first_step(acc: account.Account) -> int:
    if any(not str(getattr(acc, f)).strip() for f in ("name", "address_line1", "postcode", "city", "siret")):
        return 0
    if not (acc.activity_start and acc.frequency_confirmed):
        return 1
    return 2 if acc.setup_missing() else 3


def _go(step: int) -> None:
    st.session_state["onboarding_step"] = step
    st.rerun()


def _progress(step: int) -> None:
    st.progress((step + 1) / len(STEPS), text=f"Étape {step + 1} sur {len(STEPS)} — {STEPS[step]}")


def _restore_box() -> None:
    with st.expander("J'utilisais déjà Paperasse : restaurer une sauvegarde", icon=":material/settings_backup_restore:"):
        st.caption("Choisis le fichier `paperasse_AAAAMMJJ_HHMMSS.zip` créé depuis la page « Sauvegarde & clôture ». "
                   "Toutes tes données (compte, clients, factures, PDF) seront remises en place.")
        upload = st.file_uploader("Sauvegarde", type="zip", label_visibility="collapsed", key="onboarding_restore")
        if upload and st.button("Restaurer cette sauvegarde", type="primary", icon=":material/restore:"):
            try:
                backup.restore(upload.getvalue())
            except ValueError as err:
                st.error(str(err), icon=":material/error:")
                return
            st.session_state.pop("onboarding_step", None)
            st.toast("Sauvegarde restaurée", icon=":material/check:")
            st.rerun()


def _company_step(acc: account.Account) -> None:
    st.markdown("Commence par ton **SIRET** : Paperasse retrouve le reste dans l'annuaire public des entreprises "
                "(nom, adresse, activité, date de création). Tu pourras tout corriger.")
    with st.container(horizontal=True, vertical_alignment="bottom"):
        siret = st.text_input("SIRET (14 chiffres)", acc.siret, key="ob_siret", max_chars=17)
        lookup = st.button("Rechercher", icon=":material/search:", type="primary" if not acc.name else "secondary")
    if lookup:
        try:
            found = sirene.search(siret, 1)
        except (OSError, ValueError):
            found = None
            st.error("Annuaire des entreprises injoignable : remplis les champs à la main, ou réessaie plus tard.")
        if found == []:
            st.warning("SIRET introuvable dans l'annuaire : vérifie-le, ou remplis les champs à la main.")
        elif found:
            c = found[0]
            acc.siret = siret.strip()
            acc.name = acc.name or sirene.nice_case(c.name)
            for attr in ("address_line1", "address_line2", "postcode", "city", "vat_number"):
                setattr(acc, attr, getattr(c, attr) or getattr(acc, attr))
            if c.created and not acc.activity_start:
                acc.activity_start = c.created
            likely = rules.likely_category(c.naf, c.artisan) if c.naf else None
            if likely:
                cat = rules.CATEGORIES[likely]
                acc.category, acc.social_rate, acc.cfp_rate, acc.vl_rate = (likely, cat.social_rate, cat.cfp_rate,
                                                                          cat.vl_rate)
                checklist.set_state("urssaf_category", True, f"{cat.label} (d'après le code APE {c.naf})")
            account.save(acc)
            for key in [k for k in st.session_state if k.startswith("ob_")]:
                del st.session_state[key]  # show the found values in the inputs
            st.toast("Informations trouvées : vérifie-les", icon=":material/check:")
            st.rerun()

    with st.form("ob_company", border=False):
        c1, c2 = st.columns([3, 1])
        name = c1.text_input("Nom et prénom *", acc.name)
        legal_form = c2.text_input("Mention *", acc.legal_form or "EI",
                                   help="« EI » ou « Entrepreneur individuel » : obligatoire à côté du nom.")
        trade_name = st.text_input("Nom commercial", acc.trade_name)
        address1 = st.text_input("Adresse *", acc.address_line1)
        address2 = st.text_input("Complément d'adresse", acc.address_line2)
        c1, c2 = st.columns([1, 3])
        postcode = c1.text_input("Code postal *", acc.postcode)
        city = c2.text_input("Ville *", acc.city)
        c1, c2 = st.columns(2)
        email = c1.text_input("Email", acc.email, help="Celui avec lequel tu envoies tes factures.")
        phone = c2.text_input("Téléphone", acc.phone)
        vat = st.text_input("N° TVA intracommunautaire", acc.vat_number,
                            help="Pas obligatoire en franchise, mais attendu pour la facturation électronique.")
        submitted = st.form_submit_button("Continuer", type="primary", icon=":material/arrow_forward:")
    if submitted:
        acc.siret = st.session_state.get("ob_siret", acc.siret).strip()
        values = dict(name=name, legal_form=legal_form, trade_name=trade_name, address_line1=address1,
                      address_line2=address2, postcode=postcode, city=city, email=email, phone=phone, vat_number=vat)
        for attr, value in values.items():
            setattr(acc, attr, value.strip())
        missing = [label for attr, label in [("name", "nom"), ("legal_form", "mention"), ("siret", "SIRET"),
                                             ("address_line1", "adresse"), ("postcode", "code postal"),
                                             ("city", "ville")] if not getattr(acc, attr)]
        errors = [p for p in acc.problems() if "SIRET invalide" in p or "TVA invalide" in p]
        account.save(acc)
        if missing or errors:
            st.error("À compléter : " + ", ".join(missing + errors))
        else:
            _go(1)


def _start_from_siret(acc: account.Account) -> None:
    """Start of activity = creation of the current establishment in the public directory (not the first invoice)."""
    if acc.activity_start or not acc.siret:
        return
    with st.container(horizontal=True, vertical_alignment="center"):
        st.caption("Ce n'est pas la date de ta première facture : c'est le démarrage officiel de ta micro-entreprise "
                   "(INSEE / URSSAF).", width="stretch")
        if not st.button("Retrouver avec mon SIRET", icon=":material/search:", type="primary"):
            return
    try:
        found = sirene.search(acc.siret, 1)
    except (OSError, ValueError):
        st.error("Annuaire des entreprises injoignable : saisis la date à la main.")
        return
    if not (found and found[0].created):
        st.warning("Date introuvable dans l'annuaire : elle figure sur ton avis de situation SIRENE (INSEE) "
                   "ou ton attestation d'immatriculation URSSAF.")
        return
    acc.activity_start = found[0].created
    account.save(acc)
    # Streamlit keeps a widget's value when only its default changes: set the input itself
    st.session_state["ob_start"] = date.fromisoformat(acc.activity_start)
    st.toast(f"Date trouvée : {date.fromisoformat(acc.activity_start):%d/%m/%Y}", icon=":material/check:")
    st.rerun()


def _urssaf_step(acc: account.Account) -> None:
    st.markdown("Ces réglages servent à calculer tes cotisations et à te rappeler tes déclarations.")
    _start_from_siret(acc)
    if "ob_start" not in st.session_state:
        st.session_state["ob_start"] = date.fromisoformat(acc.activity_start) if acc.activity_start else None
    start = st.date_input("Date de début d'activité *", key="ob_start", format="DD/MM/YYYY", max_value=date.today(),
                          min_value=date(2000, 1, 1),
                          help="Démarrage officiel de ta micro-entreprise, pas ta première facture. Elle figure "
                               "sur ton avis de situation SIRENE (INSEE) ou ton attestation URSSAF. Si tu as déjà eu "
                               "une activité avant, c'est la date de la reprise (création de ton établissement "
                               "actuel), pas celle de ton numéro SIREN.")
    keys = list(rules.CATEGORIES)
    known = checklist.is_done("urssaf_category")  # from the APE code, or confirmed by the user
    category = st.selectbox("Activité *", keys, keys.index(acc.category) if known else None,
                            format_func=lambda k: rules.CATEGORIES[k].label, placeholder="Choisis ton activité",
                            help="Pré-choisie d'après ton code APE quand c'est possible. Le formulaire de déclaration "
                                 "URSSAF commence par « En lien avec votre activité commerciale / artisanale / "
                                 "libérale » : c'est la même information.")
    frequency = st.segmented_control(
        "Tu déclares ton chiffre d'affaires… *", list(FREQUENCIES), format_func=FREQUENCIES.get,
        default=acc.declaration_frequency if acc.frequency_confirmed else None, key="ob_frequency")
    st.caption("Paperasse ne peut pas le savoir tout seul : c'est le choix fait à ton inscription. Pour le retrouver, "
               "connecte-toi sur [autoentrepreneur.urssaf.fr](https://www.autoentrepreneur.urssaf.fr) : les échéances "
               "proposées sont mensuelles ou trimestrielles. Changement possible une fois par an, en le demandant "
               "avant le 31 octobre pour le 1er janvier suivant.")
    acre = st.toggle("J'ai l'ACRE (cotisations réduites au début de l'activité)", acc.acre)
    vl = st.toggle("J'ai opté pour le versement libératoire de l'impôt sur le revenu", acc.versement_liberatoire,
                   help="Option choisie à l'inscription : l'impôt est payé avec les cotisations, en % du CA.")
    if start and frequency:
        end = ledger.first_period_end(start, frequency)
        deadline = ledger.deadline_for(end)
        st.info(f"Ta **première déclaration** regroupera ton chiffre d'affaires du **{start:%d/%m/%Y}** au "
                f"**{end:%d/%m/%Y}**, à faire avant le **{deadline:%d/%m/%Y}** (au moins 90 jours après ton "
                "début d'activité). La date exacte est indiquée dans ton espace URSSAF.", icon=":material/event:")
    with st.container(horizontal=True):
        if st.button("Retour", icon=":material/arrow_back:"):
            _go(0)
        if st.button("Continuer", type="primary", icon=":material/arrow_forward:"):
            if not (start and frequency and category):
                st.error("Indique ta date de début d'activité, ton activité et ta fréquence de déclaration.")
                return
            if category != acc.category:
                cat = rules.CATEGORIES[category]
                acc.category, acc.social_rate, acc.cfp_rate, acc.vl_rate = (category, cat.social_rate, cat.cfp_rate,
                                                                          cat.vl_rate)
            checklist.set_state("urssaf_category", True, f"{rules.CATEGORIES[category].label} (choisie à l'accueil)")
            acc.activity_start, acc.declaration_frequency, acc.frequency_confirmed = start.isoformat(), frequency, True
            acc.acre, acc.versement_liberatoire = acre, vl
            account.save(acc)
            _go(2 if acc.setup_missing() else 3)  # bank already filled (existing account): straight to the summary


def _bank_step(acc: account.Account) -> None:
    st.markdown("Le compte bancaire imprimé sur tes factures, avec un QR code de paiement.")
    with st.form("ob_bank", border=False):
        holder = st.text_input("Titulaire du compte *", acc.bank_holder or acc.name)
        iban = st.text_input("IBAN *", format_iban(acc.iban) if acc.iban else "")
        bic = st.text_input("BIC *", acc.bic)
        days = st.number_input("Délai de paiement de tes factures (jours)", 0, 60, int(acc.payment_days),
                               help="60 jours maximum entre professionnels.")
        c1, c2 = st.columns(2)
        back = c1.form_submit_button("Retour", icon=":material/arrow_back:")
        submitted = c2.form_submit_button("Continuer", type="primary", icon=":material/arrow_forward:")
    if back:
        _go(1)
    if submitted:
        acc.bank_holder, acc.iban, acc.bic, acc.payment_days = holder.strip(), iban.strip().upper(), \
            bic.strip().upper(), int(days)
        account.save(acc)
        problems = acc.setup_missing()
        if problems:
            st.error("À corriger :\n\n- " + "\n- ".join(problems))
            return
        _go(3)


def _done_step(acc: account.Account) -> None:
    st.success(f"Tout est prêt, {acc.name.split()[0] if acc.name else ''} !", icon=":material/celebration:")
    st.markdown(
        "- Tu peux maintenant créer tes **clients**, tes **devis** et tes **factures**.\n"
        "- Le **tableau de bord** te rappellera tes déclarations URSSAF et les factures à envoyer ou à relancer.\n"
        "- Pour envoyer tes factures par email en un clic, PDF joint : **Mon compte → Envoi des emails**.\n"
        "- Pense aux **sauvegardes** (page « Sauvegarde & clôture ») : les factures se gardent 10 ans.")
    if st.button("Ouvrir Paperasse", type="primary", icon=":material/rocket_launch:"):
        st.session_state.pop(FINISH_KEY, None)
        st.session_state.pop("onboarding_step", None)
        st.rerun()  # full menu; this page was the default one, so the dashboard (new default) opens


def render():
    acc = account.load()
    st.title("Bienvenue dans Paperasse" if not acc.name else "Premiers pas")
    st.session_state[FINISH_KEY] = True
    step = st.session_state.setdefault("onboarding_step", _first_step(acc))
    if step == 0 and not acc.name:
        st.markdown("Paperasse t'aide à faire tes **factures**, tenir ton **livre des recettes** et ne rater aucune "
                    "**déclaration URSSAF**. Tout reste sur ton ordinateur.\n\n"
                    "Quelques informations d'abord : elles sont imprimées sur chaque facture.")
        _restore_box()
    elif step < 3:
        st.caption("Il manque quelques informations avant d'ouvrir tout Paperasse.")
    _progress(step)
    [_company_step, _urssaf_step, _bank_step, _done_step][step](acc)
