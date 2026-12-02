"""Entry point: `python -m paperasse` (or `streamlit run app.py`)."""
from pathlib import Path

import streamlit as st

from paperasse.ui import nav

ASSETS = Path(__file__).parent / "assets"

st.set_page_config(page_title="Paperasse", page_icon=":material/task:", layout="wide")
st.logo(str(ASSETS / "logo.svg"), size="large", icon_image=str(ASSETS / "icon.svg"))
# Every toast confirms a success: green so it stands out from the page (Streamlit has no toast color option).
# The bar at the bottom empties over the toast's 4 s ("short" duration) and pauses on hover, like the timer.
st.html("""<style>
.stToast { background-color: #16a34a; position: relative; overflow: hidden; }
.stToast, .stToast * { color: #ffffff; }
.stToast::after {
    content: ""; position: absolute; left: 0; bottom: 0; height: 4px; width: 100%;
    background: rgba(255, 255, 255, 0.75); transform-origin: left;
    animation: toast-timer 4s linear forwards;
}
.stToastContainer:hover .stToast::after { animation-play-state: paused; }
@keyframes toast-timer { from { transform: scaleX(1); } to { transform: scaleX(0); } }
</style>""")
st.navigation(nav.pages()).run()
