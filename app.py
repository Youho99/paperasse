"""Entry point: `python -m paperasse` (or `streamlit run app.py`)."""
from pathlib import Path

import streamlit as st

from paperasse.ui import nav

ASSETS = Path(__file__).parent / "assets"

st.set_page_config(page_title="Paperasse", page_icon=":material/task:", layout="wide")
st.logo(str(ASSETS / "logo.svg"), size="large", icon_image=str(ASSETS / "icon.svg"))
# Every toast confirms a success: green so it stands out from the page (Streamlit has no toast color option).
st.html("<style>.stToast { background-color: #16a34a; } .stToast, .stToast * { color: #ffffff; }</style>")
st.navigation(nav.PAGES).run()
