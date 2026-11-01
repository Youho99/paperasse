"""Entry point: `python -m paperasse` (or `streamlit run app.py`)."""
from pathlib import Path

import streamlit as st

from paperasse.ui import nav

ASSETS = Path(__file__).parent / "assets"

st.set_page_config(page_title="Paperasse", page_icon=":material/task:", layout="wide")
st.logo(str(ASSETS / "logo.svg"), size="large", icon_image=str(ASSETS / "icon.svg"))
st.navigation(nav.PAGES).run()
