"""'Mon compte': read-only cards, one per section, each with its own edit mode."""
from dataclasses import dataclass, field

from datetime import date

import streamlit as st

from paperasse import account, checklist, mailer, microsoft, rules, sirene
from paperasse.validators import format_iban, format_siret

FREQUENCIES = {"monthly": "Mensuelle", "quarterly": "Trimestrielle"}


@dataclass
class Field:
    attr: str
    label: str
    kind: str = "text"  # text | int | rate | bool | category | frequency
    help: str = ""
    display: callable = field(default=None)


SECTIONS = {
    "company": (":material/business:", "Entreprise", [
        Field("name", "Nom et prénom"),
        Field("legal_form", "Mention", help="« EI » ou « Entrepreneur individuel » : obligatoire à côté du nom."),
        Field("trade_name", "Nom commercial"),
        Field("address_line1", "Adresse"),
        Field("address_line2", "Complément d'adresse"),
        Field("postcode", "Code postal"),
        Field("city", "Ville"),
        Field("country_code", "Pays (code)"),
        Field("siret", "SIRET", display=format_siret),
        Field("vat_number", "N° TVA intracommunautaire",
              help="Pas obligatoire en franchise, mais attendu pour la facturation électronique."),
        Field("email", "Email"),
        Field("phone", "Téléphone"),
        Field("registration_note", "Mention d'immatriculation",
              help="Ex. « Dispensé d'immatriculation au RCS et au RM » si c'est ton cas."),
    ]),
    "bank": (":material/account_balance:", "Banque", [
        Field("bank_holder", "Titulaire"),
        Field("iban", "IBAN", display=format_iban),
        Field("bic", "BIC"),
    ]),
    "invoicing": (":material/receipt_long:", "Facturation", [
        Field("payment_days", "Délai de paiement (jours)", "int", help="60 jours maximum entre professionnels.",
              display=lambda v: f"{v} jours"),
    ]),
    "urssaf": (":material/assured_workload:", "URSSAF", [
        Field("category", "Catégorie d'activité", "category", display=lambda v: rules.CATEGORIES[v].label),
        Field("declaration_frequency", "Déclaration du CA", "frequency", display=FREQUENCIES.get),
        Field("social_rate", "Cotisations sociales", "rate", display=lambda v: f"{v:.1f} %"),
        Field("cfp_rate", "Formation professionnelle (CFP)", "rate", display=lambda v: f"{v:.1f} %"),
        Field("versement_liberatoire", "Versement libératoire de l'impôt", "bool",
              display=lambda v: "Oui" if v else "Non"),
        Field("vl_rate", "Taux du versement libératoire", "rate", display=lambda v: f"{v:.1f} %"),
        Field("activity_start", "Début d'activité", "date",
              display=lambda v: date.fromisoformat(v).strftime("%d/%m/%Y") if v else ""),
        Field("acre", "ACRE (aide à la création)", "bool", help="Cotisations sociales réduites au début de l'activité.",
              display=lambda v: "Oui" if v else "Non"),
    ]),
}


def _show_value(f: Field, value) -> str:
    if value in ("", None):
        return ":gray[—]"
    return str(f.display(value) if f.display else value)


def _input(f: Field, value, key: str):
    if f.kind == "int":
        return st.number_input(f.label, 0, 60, int(value), help=f.help or None, key=key)
    if f.kind == "rate":
        return st.number_input(f"{f.label} (%)", 0.0, 50.0, float(value), 0.1, help=f.help or None, key=key)
    if f.kind == "date":
        return st.date_input(f.label, date.fromisoformat(value) if value else None, format="DD/MM/YYYY", key=key)
    if f.kind == "bool":
        return st.toggle(f.label, bool(value), key=key)
    if f.kind == "category":
        keys = list(rules.CATEGORIES)
        return st.selectbox(f.label, keys, keys.index(value), format_func=lambda k: rules.CATEGORIES[k].label, key=key)
    if f.kind == "frequency":
        return st.segmented_control(f.label, list(FREQUENCIES), default=value, format_func=FREQUENCIES.get, key=key)
    return st.text_input(f.label, value, help=f.help or None, key=key)


def _card(section: str, acc: account.Account) -> None:
    icon, title, fields_ = SECTIONS[section]
    editing = st.session_state.get("account_edit") == section
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"#### {icon} {title}")
            st.space("stretch")
            if not editing and st.button("Modifier", icon=":material/edit:", key=f"edit_{section}"):
                st.session_state["account_edit"] = section
                st.rerun()

        if not editing:
            for f in fields_:
                c1, c2 = st.columns([2, 3])
                c1.caption(f.label)
                c2.markdown(_show_value(f, getattr(acc, f.attr)))
            if section == "urssaf":
                st.caption(f"Prélèvement total estimé : **{acc.total_rate:.1f} %** du CA encaissé. "
                           "Taux 2026 indicatifs, à vérifier sur autoentrepreneur.urssaf.fr.")
                if acc.acre and not acc.activity_start:
                    st.warning("Indique la date de début d'activité pour appliquer l'ACRE.")
                elif acc.acre_end():
                    st.caption(f"ACRE : cotisations sociales réduites de {acc.acre_reduction():.0%} jusqu'au "
                               f"{acc.acre_end():%d/%m/%Y} (taux total {acc.rate_on(acc.acre_end()):.1f} %).")
                _category_check(acc)
            return

        with st.form(f"form_{section}", border=False):
            values = {f.attr: _input(f, getattr(acc, f.attr), f"in_{section}_{f.attr}") for f in fields_}
            reset = False
            if section == "urssaf":
                reset = st.checkbox("Remettre les taux par défaut de la catégorie choisie")
            with st.container(horizontal=True):
                save = st.form_submit_button("Enregistrer", type="primary", icon=":material/save:")
                cancel = st.form_submit_button("Annuler")
        if cancel:
            st.session_state.pop("account_edit", None)
            st.rerun()
        if save:
            for attr, value in values.items():
                if isinstance(value, str):
                    value = value.strip()
                elif isinstance(value, date):
                    value = value.isoformat()
                elif value is None and attr == "activity_start":
                    value = ""
                setattr(acc, attr, value if value is not None else getattr(acc, attr))
            acc.iban, acc.bic = acc.iban.upper(), acc.bic.upper()
            if section == "urssaf":
                acc.frequency_confirmed = True
            if section == "urssaf" and acc.category != account.load().category:
                _confirm_category(acc.category, "choisie dans Mon compte")
            if reset:
                cat = rules.CATEGORIES[acc.category]
                acc.social_rate, acc.cfp_rate, acc.vl_rate = cat.social_rate, cat.cfp_rate, cat.vl_rate
            account.save(acc)
            st.session_state.pop("account_edit", None)
            st.toast("Enregistré", icon=":material/check:")
            st.rerun()


def _mail_card(acc: account.Account) -> None:
    """SMTP settings: the app sends invoices itself, from the user's own address, PDF attached."""
    s = mailer.load()
    editing = st.session_state.get("account_edit") == "mail"
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown("#### :material/outgoing_mail: Envoi des emails")
            st.space("stretch")
            if not editing and st.button("Modifier" if s.configured else "Configurer", icon=":material/edit:",
                                         key="edit_mail"):
                st.session_state["account_edit"] = "mail"
                st.rerun()
        if not editing:
            if not s.configured:
                st.caption("Non configuré : les factures s'envoient à la main (brouillon .eml, lien Gmail…). "
                           "Configure ta messagerie pour les envoyer en un clic, PDF joint, depuis ton adresse.")
                return
            if s.oauth:
                rows = [("Messagerie", s.label), ("Compte", s.username),
                        ("Connexion", "active" if microsoft.signed_in(s.ms_client_id, s.username)
                         else ":red[à refaire (bouton Modifier)]"),
                        ("Copie", "dans « Éléments envoyés »")]
            else:
                rows = [("Messagerie", s.label), ("Identifiant", s.username),
                        ("Serveur", f"{s.host}:{s.port} ({'SSL' if s.security == 'ssl' else 'STARTTLS'})"),
                        ("Mot de passe", "enregistré dans le coffre Windows" if mailer.get_password(s.username)
                         else ":red[manquant]"),
                        ("Copie à moi-même", "Oui" if s.bcc_self else "Non")]
            for label, value in rows:
                c1, c2 = st.columns([2, 3])
                c1.caption(label)
                c2.markdown(value)
            if acc.email and acc.email.lower() != s.username.lower():
                st.warning(f"Les emails partent avec l'adresse de ta fiche ({acc.email}), mais tu te connectes "
                           f"avec {s.username} : le serveur risque de refuser ou de modifier l'expéditeur.")
            if st.button("Envoyer un email de test", icon=":material/send:", key="mail_test"):
                try:
                    with st.spinner("Envoi en cours…"):
                        mailer.send_test(acc.email or s.username, s)
                    st.success(f"Email de test envoyé à {acc.email or s.username} : vérifie ta boîte de réception.")
                except mailer.MailError as err:
                    st.error(str(err), icon=":material/error:")
            return

        keys = list(mailer.PROVIDERS)
        provider = st.selectbox("Messagerie", keys, keys.index(s.provider) if s.provider in keys else 0,
                                format_func=lambda k: mailer.PROVIDERS[k].label, key="mail_provider")
        preset = mailer.PROVIDERS[provider]
        st.caption(preset.help)
        if preset.oauth:
            _microsoft_setup(acc, s)
            return
        if provider == "custom":
            c1, c2, c3 = st.columns([3, 1, 2])
            host = c1.text_input("Serveur SMTP", s.host, placeholder="smtp.exemple.fr", key="mail_host")
            port = c2.number_input("Port", 1, 65535, int(s.port), key="mail_port")
            security = c3.segmented_control("Sécurité", ["ssl", "starttls"], default=s.security, key="mail_security",
                                            format_func={"ssl": "SSL (465)", "starttls": "STARTTLS (587)"}.get)
        else:
            host, port, security = preset.host, preset.port, preset.security
        username = st.text_input("Identifiant (adresse email)", s.username or acc.email, key="mail_username")
        has_password = bool(s.username and mailer.get_password(s.username))
        password = st.text_input("Mot de passe" + (" d'application" if provider == "gmail" else ""), type="password",
                                 key="mail_password",
                                 placeholder="Laisser vide pour garder celui enregistré" if has_password else "")
        bcc = st.toggle("M'envoyer une copie de chaque email", s.bcc_self if s.provider else not preset.saves_sent,
                        key="mail_bcc", help="Utile si ta messagerie ne range pas les emails envoyés par Paperasse "
                                             "dans « Envoyés » (Gmail le fait déjà).")
        st.caption("Le mot de passe est rangé dans le gestionnaire d'identification de Windows, "
                   "jamais dans les fichiers de Paperasse.")
        with st.container(horizontal=True):
            save = st.button("Enregistrer", type="primary", icon=":material/save:", key="mail_save")
            cancel = st.button("Annuler", key="mail_cancel")
            st.space("stretch")
            remove = s.configured and st.button("Supprimer la configuration", icon=":material/delete:",
                                                type="tertiary", key="mail_forget")
        if cancel:
            st.session_state.pop("account_edit", None)
            st.rerun()
        if remove:
            mailer.forget(s)
            st.session_state.pop("account_edit", None)
            st.toast("Configuration supprimée", icon=":material/delete:")
            st.rerun()
        if save:
            username = username.strip()
            if not (host and username and security):
                st.error("Serveur, sécurité et identifiant sont obligatoires.")
                return
            password = password.replace(" ", "") if provider == "gmail" else password
            try:
                if password:
                    mailer.set_password(username, password)
                elif not mailer.get_password(username):
                    st.error("Indique le mot de passe.")
                    return
                if s.username and s.username != username:
                    mailer.set_password(s.username, "")
            except mailer.MailError as err:
                st.error(str(err))
                return
            if s.oauth:
                microsoft.sign_out(s.ms_client_id, s.username)
            mailer.save(mailer.Settings(provider, host.strip(), int(port), security, username, bcc))
            st.session_state.pop("account_edit", None)
            st.toast("Envoi des emails configuré : fais un email de test", icon=":material/check:")
            st.rerun()


MS_REGISTRATION_STEPS = """
Microsoft demande que chaque application qui envoie des emails soit déclarée chez lui. Cette déclaration
donne un **ID d'application** : ce n'est pas un mot de passe, il ne donne accès à rien tout seul.

**Qui peut le faire ?** Il faut un compte Microsoft 365 **d'entreprise ou d'école** (ou demander à son
administrateur, qui fait cette déclaration). Avec un compte Hotmail / Outlook.com **personnel**, Microsoft refuse
(erreur `AADSTS90123`) tant qu'on n'a pas ouvert un compte Azure, qui demande une carte bancaire.

**1. Ouvrir le centre Microsoft Entra**
- Va sur [entra.microsoft.com](https://entra.microsoft.com) et connecte-toi avec ton compte Microsoft 365.

**2. Créer l'application**
- Menu de gauche : **Applications** → **Inscriptions d'applications** → bouton **+ Nouvelle inscription**.
- **Nom** : `Paperasse`.
- **Types de comptes pris en charge** : la ligne qui contient **« et comptes Microsoft personnels »**
  (« Comptes dans un annuaire organisationnel … et comptes Microsoft personnels »).
- **URI de redirection** : dans la liste, choisis **Client public/natif (mobile et bureau)**, et tape
  `http://localhost` dans la case à côté.
- Clique sur **S'inscrire**.

**3. Autoriser l'envoi d'emails**
- Dans l'application créée, menu de gauche : **Autorisations de l'API** → **+ Ajouter une autorisation**.
- Choisis **Microsoft Graph** → **Autorisations déléguées**.
- Tape `Mail.Send` dans la recherche, coche **Mail.Send**, puis clique sur **Ajouter des autorisations**.

**4. Copier l'ID**
- Menu de gauche : **Vue d'ensemble**.
- Copie la valeur **ID d'application (client)** (le bouton de copie apparaît au survol) et colle-la dans la
  case ci-dessus.
"""


def _microsoft_setup(acc: account.Account, s: mailer.Settings) -> None:
    """Microsoft accounts: one sign-in in the browser, no password stored."""
    username = st.text_input("Adresse Microsoft", s.username or acc.email, key="ms_username",
                             help="Pré-remplit la page de connexion Microsoft.")
    current_id = s.client_id or microsoft.DEFAULT_CLIENT_ID
    if microsoft.DEFAULT_CLIENT_ID:
        with st.expander("Avancé : ID d'application Microsoft"):
            client_id = st.text_input("ID d'application (client)", current_id, key="ms_client_id",
                                      help="Seulement si ton organisation impose sa propre déclaration d'application.")
    else:
        client_id = st.text_input("ID d'application (client)", current_id, key="ms_client_id",
                                  placeholder="00000000-0000-0000-0000-000000000000")
        with st.expander("Comment obtenir cet ID ? (une seule fois, environ 10 minutes)",
                         icon=":material/help:", expanded=not current_id):
            st.markdown(MS_REGISTRATION_STEPS)
    st.caption("Une page Microsoft s'ouvre dans ton navigateur : connecte-toi et accepte que Paperasse envoie des "
               "emails en ton nom. Reviens ensuite ici.")
    st.caption(":orange[Fonction expérimentale : pas encore testée avec un vrai compte Microsoft. "
               "Fais un email de test avant de t'en servir pour une facture.]")
    with st.container(horizontal=True):
        connect = st.button("Se connecter à Microsoft", type="primary", icon=":material/login:", key="ms_connect",
                            disabled=not client_id.strip())
        cancel = st.button("Annuler", key="mail_cancel")
        st.space("stretch")
        remove = s.configured and st.button("Supprimer la configuration", icon=":material/delete:",
                                            type="tertiary", key="mail_forget")
    if cancel:
        st.session_state.pop("account_edit", None)
        st.rerun()
    if remove:
        mailer.forget(s)
        st.session_state.pop("account_edit", None)
        st.toast("Configuration supprimée", icon=":material/delete:")
        st.rerun()
    if connect:
        client_id = client_id.strip()
        try:
            with st.spinner("En attente de la connexion dans le navigateur (5 minutes maximum)…"):
                signed = microsoft.sign_in(client_id, username.strip())
        except microsoft.MicrosoftError as err:
            st.error(str(err), icon=":material/error:")
            return
        if s.configured and not s.oauth:
            mailer.set_password(s.username, "")  # drop the old SMTP password
        elif s.oauth and s.username.lower() != signed.lower():
            microsoft.sign_out(s.ms_client_id, s.username)
        mailer.save(mailer.Settings("microsoft", username=signed,
                                    client_id="" if client_id == microsoft.DEFAULT_CLIENT_ID else client_id))
        st.session_state.pop("account_edit", None)
        st.toast(f"Connecté à Microsoft ({signed}) : fais un email de test", icon=":material/check:")
        st.rerun()


def _confirm_category(key: str, how: str) -> None:
    checklist.set_state("urssaf_category", True, f"{rules.CATEGORIES[key].label} ({how})")


def _apply_category(acc: account.Account, key: str, naf: str) -> None:
    cat = rules.CATEGORIES[key]
    acc.category, acc.social_rate, acc.cfp_rate, acc.vl_rate = key, cat.social_rate, cat.cfp_rate, cat.vl_rate
    account.save(acc)
    _confirm_category(key, f"d'après le code APE {naf}")


def _category_check(acc: account.Account) -> None:
    """Compare the category with the APE code from the public directory (network only on click)."""
    if not acc.siren:
        return
    confirmed = checklist.is_done("urssaf_category")
    if st.button("Vérifier avec mon SIRET", icon=":material/fact_check:", key="check_category",
                 type="tertiary" if confirmed else "secondary"):
        try:
            st.session_state["sirene_activity"] = sirene.activity(acc.siren) or "unknown"
        except (OSError, ValueError):
            st.error("Annuaire des entreprises injoignable, réessaie plus tard.")
    found = st.session_state.get("sirene_activity")
    if not found:
        return
    form_tip = ("Pour trancher : sur autoentrepreneur.urssaf.fr, le formulaire de déclaration commence par "
                "« En lien avec votre activité commerciale / artisanale / libérale ».")
    if found == "unknown":
        st.info(f"SIRET introuvable dans l'annuaire des entreprises. {form_tip}")
        return
    current = rules.CATEGORIES[acc.category]
    likely = rules.likely_category(found.naf, found.artisan)
    origin = f"Code APE **{found.naf}**" + (" (inscrit au répertoire des métiers)" if found.artisan else "")
    if likely is None:
        st.info(f"{origin} : ce code ne suffit pas à déduire la catégorie. {form_tip}")
        if not confirmed and st.button(f"Je confirme : {current.label}", key="keep_category"):
            _confirm_category(acc.category, "confirmée")
            st.toast("Catégorie confirmée", icon=":material/check:")
            st.rerun()
    elif likely == acc.category:
        if not confirmed:
            _confirm_category(acc.category, f"d'après le code APE {found.naf}")
        st.success(f"{origin} : catégorie **{current.label}** cohérente.", icon=":material/check_circle:")
    else:
        suggested = rules.CATEGORIES[likely]
        st.warning(f"{origin} : ta catégorie est probablement **{suggested.label}**, "
                   f"mais Paperasse est réglé sur {current.label}. {form_tip}")
        with st.container(horizontal=True):
            if st.button(f"Passer en {suggested.label}", type="primary", key="apply_category",
                         help="Change la catégorie et remet ses taux par défaut."):
                _apply_category(acc, likely, found.naf)
                st.session_state.pop("sirene_activity", None)
                st.toast("Catégorie mise à jour", icon=":material/check:")
                st.rerun()
            if st.button(f"Garder {current.label}", key="keep_category"):
                _confirm_category(acc.category, "confirmée malgré le code APE")
                st.session_state.pop("sirene_activity", None)
                st.toast("Catégorie confirmée", icon=":material/check:")
                st.rerun()


def render():
    st.title("Mon compte")
    st.caption("Ces informations sont imprimées sur chaque facture. Une facture déjà émise garde "
               "celles du jour de son émission.")
    acc = account.load()

    problems = acc.problems()
    if problems:
        st.warning("Pour pouvoir émettre des factures :\n\n- " + "\n- ".join(problems))

    left, right = st.columns(2)
    with left:
        _card("company", acc)
        _mail_card(acc)
    with right:
        _card("bank", acc)
        _card("invoicing", acc)
        _card("urssaf", acc)
