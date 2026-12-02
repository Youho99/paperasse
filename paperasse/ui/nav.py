"""Page registry, shared by app.py and by buttons that jump to another page."""
import streamlit as st

from paperasse import account

from . import (account_page, backup_page, bank_page, checklist_page, figures_page, clients_page, dashboard, documents_page, ledger_page,
               onboarding_page, quotes_page)

DASHBOARD = st.Page(dashboard.render, title="Tableau de bord", icon=":material/dashboard:", url_path="dashboard",
                    default=True)
INVOICES = st.Page(documents_page.render, title="Factures", icon=":material/receipt_long:", url_path="factures")
QUOTES = st.Page(quotes_page.render, title="Devis", icon=":material/request_quote:", url_path="devis")
CLIENTS = st.Page(clients_page.render, title="Clients", icon=":material/group:", url_path="clients")
LEDGER = st.Page(ledger_page.render, title="Recettes & URSSAF", icon=":material/account_balance:", url_path="recettes")
BANK = st.Page(bank_page.render, title="Import bancaire", icon=":material/upload_file:", url_path="banque")
CHECKLIST = st.Page(checklist_page.render, title="Obligations", icon=":material/checklist:", url_path="obligations")
BACKUP = st.Page(backup_page.render, title="Sauvegarde & clôture", icon=":material/backup:", url_path="sauvegarde")
FIGURES = st.Page(figures_page.render, title="Taux & seuils", icon=":material/percent:", url_path="taux")
ACCOUNT = st.Page(account_page.render, title="Mon compte", icon=":material/person:", url_path="compte")

ONBOARDING = st.Page(onboarding_page.render, title="Premiers pas", icon=":material/waving_hand:",
                     url_path="premiers-pas", default=True)

PAGES = {
    "": [DASHBOARD, INVOICES, QUOTES, CLIENTS, LEDGER, BANK],
    "Administratif": [CHECKLIST, FIGURES, BACKUP, ACCOUNT],
}
# Until the account has the minimum (identity, start of activity, bank), only these pages exist: nothing else
# would make sense (invoices could not be issued, URSSAF figures would be wrong). Both default pages open at "/",
# so the dashboard takes over as soon as the setup is done.
SETUP_PAGES = [ONBOARDING, ACCOUNT, BACKUP]


def pages():
    if account.load().setup_missing() or st.session_state.get(onboarding_page.FINISH_KEY):
        return SETUP_PAGES
    return PAGES


def open_document(doc_id: int) -> None:
    st.session_state["doc_id"] = doc_id
    st.switch_page(INVOICES)


def open_quote(quote_id: int) -> None:
    st.session_state["quote_id"] = quote_id
    st.switch_page(QUOTES)
