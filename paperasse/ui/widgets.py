"""Small UI building blocks shared by several pages."""
import streamlit as st

from paperasse import config, mail


def email_panel(doc, draft: mail.Draft, key: str) -> None:
    """Editable email + the two ways to send it (.eml draft with the PDF attached, or mailto link)."""
    to = st.text_input("Destinataire", draft.to, key=f"{key}_to",
                       placeholder="Ajoute l'email du client dans sa fiche pour le pré-remplir")
    subject = st.text_input("Objet", draft.subject, key=f"{key}_subject")
    body = st.text_area("Message", draft.body, height=220, key=f"{key}_body")
    edited = mail.Draft(to, subject, body)
    pdf = config.data_dir() / doc.pdf_path
    with st.container(horizontal=True):
        st.download_button(
            "Brouillon d'email avec PDF (.eml)", mail.eml(edited, doc.seller.get("email", ""), pdf.read_bytes(), pdf.name),
            file_name=f"{pdf.stem}.eml", mime="message/rfc822", icon=":material/attach_email:", key=f"{key}_eml",
            help="S'ouvre dans Outlook / Thunderbird / Mail avec la facture déjà jointe.",
        )
        st.link_button("Ouvrir ma messagerie", mail.mailto(edited), icon=":material/mail:",
                       help="Texte pré-rempli ; pense à joindre le PDF (bouton « Télécharger le PDF »).")
