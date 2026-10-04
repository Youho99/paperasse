"""Entry point: `python -m paperasse` (or `streamlit run app.py`)."""
from pathlib import Path

import pandas  # noqa: F401  # preload heavy libs once at startup so the first page switch is not slow
import streamlit as st

from paperasse import render  # noqa: F401  # same (reportlab, factur-x, lxml)
from paperasse.ui import account_page, backup_page, checklist_page, clients_page, dashboard, documents_page, ledger_page

ASSETS = Path(__file__).parent / "assets"

st.set_page_config(page_title="Paperasse", page_icon=":material/task:", layout="wide")
st.logo(str(ASSETS / "logo.svg"), size="large", icon_image=str(ASSETS / "icon.svg"))

pages = {
    "": [
        st.Page(dashboard.render, title="Tableau de bord", icon=":material/dashboard:", url_path="dashboard", default=True),
        st.Page(documents_page.render, title="Factures", icon=":material/receipt_long:", url_path="factures"),
        st.Page(clients_page.render, title="Clients", icon=":material/group:", url_path="clients"),
        st.Page(ledger_page.render, title="Recettes & URSSAF", icon=":material/account_balance:", url_path="recettes"),
    ],
    "Administratif": [
        st.Page(checklist_page.render, title="Obligations", icon=":material/checklist:", url_path="obligations"),
        st.Page(backup_page.render, title="Sauvegarde", icon=":material/backup:", url_path="sauvegarde"),
        st.Page(account_page.render, title="Mon compte", icon=":material/person:", url_path="compte"),
    ],
}
st.navigation(pages).run()
