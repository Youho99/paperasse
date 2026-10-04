import streamlit as st

from paperasse import backup, config


def render():
    st.title("Sauvegarde")
    st.markdown(
        "Les factures doivent être conservées **10 ans**. Toutes tes données sont dans "
        f"`{config.data_dir()}`.\n\n"
        "Crée une sauvegarde puis **copie-la hors du PC** (clé USB, Google Drive, mail à toi-même…)."
    )
    if st.button("Créer une sauvegarde maintenant", type="primary", icon=":material/backup:"):
        path = backup.create_backup()
        st.success(f"Sauvegarde créée : {path.name}")

    for path in backup.list_backups()[:10]:
        c1, c2 = st.columns([3, 1], vertical_alignment="center")
        c1.write(f"{path.name} ({path.stat().st_size / 1024:.0f} Ko)")
        c2.download_button("Télécharger", path.read_bytes(), file_name=path.name, mime="application/zip",
                           key=path.name, icon=":material/download:")
