import streamlit as st

from paperasse import checklist


def render():
    st.title("Obligations")
    states = checklist.states()
    done_count = sum(1 for item in checklist.ITEMS if states.get(item.key, {}).get("done"))
    st.progress(done_count / len(checklist.ITEMS), text=f"{done_count} / {len(checklist.ITEMS)} faits")

    for item in checklist.ITEMS:
        state = states.get(item.key, {"done": False, "note": "", "done_at": None})
        with st.container(border=True):
            done = st.checkbox(f"**{item.title}**", state["done"], key=f"done_{item.key}")
            st.caption(item.why)
            if item.link:
                st.markdown(f"[{item.link}]({item.link})")
            note = st.text_input("Note", state["note"], key=f"note_{item.key}", label_visibility="collapsed",
                                 placeholder="Note (ex. plateforme choisie, date…)")
            if state["done"] and state["done_at"]:
                st.caption(f"Fait le {state['done_at'][:10]}")
            if done != state["done"] or note != state["note"]:
                checklist.set_state(item.key, done, note)
                st.rerun()
