from datetime import date

import streamlit as st

from paperasse import backup, config


def render():
    st.title("Sauvegarde & clôture")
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

    if backup.can_restore():
        _restore_section()
    _closure_section()


def _restore_section() -> None:
    st.subheader("Restaurer une sauvegarde")
    st.caption("Possible tant que Paperasse ne contient ni client ni facture (nouvelle installation) : la sauvegarde "
               "remplace tout.")
    upload = st.file_uploader("Fichier paperasse_….zip", type="zip", key="restore_upload")
    if upload and st.button("Restaurer cette sauvegarde", icon=":material/restore:"):
        try:
            backup.restore(upload.getvalue())
        except ValueError as err:
            st.error(str(err), icon=":material/error:")
            return
        st.toast("Sauvegarde restaurée", icon=":material/check:")
        st.rerun()


def _closure_section() -> None:
    from paperasse import closure  # local import: pulls reportlab, kept off the app's startup path

    st.subheader("Clôture annuelle")
    st.caption("Une fois l'année terminée et ses déclarations faites, la clôture archive un rapport PDF "
               "(livre des recettes, factures avec leurs empreintes, déclarations) et fige les encaissements "
               "de l'année. C'est définitif.")
    closures = closure.list_closures()
    for c in closures:
        path = config.data_dir() / c.report_path
        with st.container(horizontal=True, vertical_alignment="center"):
            ok = c.verify()
            st.markdown(f":material/lock: **{c.year}** clôturée le {c.closed_at[:10]} · "
                        + ("intégrité vérifiée" if ok else ":red[rapport manquant ou modifié !]"))
            st.space("stretch")
            if path.exists():
                st.download_button("Rapport", path.read_bytes(), file_name=path.name, mime="application/pdf",
                                   icon=":material/download:", key=f"closure_{c.year}")

    closed = {c.year for c in closures}
    this_year = date.today().year
    years = [y for y in range(this_year, this_year - 11, -1) if y not in closed]
    with st.container(horizontal=True, vertical_alignment="bottom"):
        year = st.selectbox("Année", years, width=140)
        st.download_button("Aperçu du rapport", closure.build_report(year), file_name=f"Apercu_cloture_{year}.pdf",
                           mime="application/pdf", icon=":material/preview:")
    if year >= this_year:
        st.caption(f"{year} n'est pas terminée : aperçu seulement, la clôture sera possible en {year + 1}.")
        return
    confirm = st.checkbox(f"Je confirme vouloir clôturer {year} définitivement.")
    if st.button(f"Clôturer {year}", icon=":material/lock:", disabled=not confirm):
        try:
            closure.close_year(year)
            st.toast(f"{year} clôturée", icon=":material/check:")
            st.rerun()
        except ValueError as err:
            st.error(str(err))
