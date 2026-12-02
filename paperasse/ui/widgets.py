"""Small UI building blocks shared by several pages."""
from decimal import Decimal

import streamlit as st

from paperasse import config, mail, mailer, rules
from paperasse.documents import Line

UNIT_LABELS = {k: v[0] for k, v in rules.UNITS.items()}
UNIT_KEYS = {v: k for k, v in UNIT_LABELS.items()}


def lines_editor(lines: list[Line], key: str) -> list[dict]:
    """Editable table of lines. Returns raw rows: convert them with rows_to_lines() on submit."""
    st.markdown("**Lignes**")
    return st.data_editor(
        [{"Désignation": l.description, "Quantité": float(l.quantity), "Unité": UNIT_LABELS.get(l.unit, l.unit),
          "Prix unitaire HT": float(l.unit_price)} for l in lines],
        num_rows="dynamic", width="stretch", key=key,
        column_config={
            "Désignation": st.column_config.TextColumn(width="large", required=True),
            "Quantité": st.column_config.NumberColumn(min_value=0, step=0.25, required=True, default=1.0),
            "Unité": st.column_config.SelectboxColumn(options=list(UNIT_KEYS), required=True, default="unité"),
            "Prix unitaire HT": st.column_config.NumberColumn(min_value=0, step=0.01, format="%.2f €",
                                                              required=True, default=0.0),
        },
    )


def rows_to_lines(rows: list[dict]) -> list[Line]:
    return [
        Line(r["Désignation"] or "", Decimal(str(r["Quantité"] or 0)), UNIT_KEYS.get(r["Unité"], "unit"),
             Decimal(str(r["Prix unitaire HT"] or 0)))
        for r in rows if (r.get("Désignation") or "").strip()
    ]


def email_panel(doc, draft: mail.Draft, key: str, on_sent=None) -> None:
    """Editable email, sent directly with the PDF attached when sending is set up, plus manual fallbacks.
    `on_sent()` runs after a successful direct send (e.g. mark the invoice as sent)."""
    to = st.text_input("Destinataire", draft.to, key=f"{key}_to",
                       placeholder="Ajoute l'email du client dans sa fiche pour le pré-remplir",
                       help="Plusieurs adresses : sépare-les par des virgules.")
    subject = st.text_input("Objet", draft.subject, key=f"{key}_subject")
    body = st.text_area("Message", draft.body, height=220, key=f"{key}_body")
    edited = mail.Draft(to, subject, body)
    pdf = config.data_dir() / doc.pdf_path
    sender = doc.seller.get("email", "")
    settings = mailer.load()
    if settings.configured:
        shown = settings.username if settings.oauth else sender or settings.username
        if st.button(f"Envoyer avec le PDF depuis {shown}", type="primary",
                     icon=":material/send:", key=f"{key}_send", disabled=not mailer.recipients(to)):
            try:
                with st.spinner("Envoi en cours…"):
                    mailer.send(edited, sender, pdf.read_bytes(), pdf.name, settings)
            except mailer.MailError as err:
                st.error(str(err), icon=":material/error:")
            else:
                if on_sent:
                    on_sent()
                st.toast(f"Email envoyé à {', '.join(mailer.recipients(to))}", icon=":material/check:")
                st.rerun()
        st.caption("Autres façons d'envoyer :")
    else:
        st.caption("Pour envoyer directement depuis Paperasse, PDF joint, configure ta messagerie dans "
                   "**Mon compte → Envoi des emails**. En attendant :")
    with st.container(horizontal=True):
        st.download_button(
            "Brouillon d'email avec PDF (.eml)", mail.eml(edited, sender, pdf.read_bytes(), pdf.name),
            file_name=f"{pdf.stem}.eml", mime="message/rfc822", icon=":material/attach_email:", key=f"{key}_eml",
            help="S'ouvre dans Outlook / Thunderbird / Mail avec la facture déjà jointe.",
        )
        st.link_button("Ouvrir dans Gmail", mail.gmail_compose(edited, sender), icon=":material/mail:",
                       help=f"Ouvre Gmail sur le compte {sender or '(email absent de ta fiche)'}, texte pré-rempli ; "
                            "pense à joindre le PDF (bouton « Télécharger le PDF »).")
        st.link_button("Ouvrir ma messagerie", mail.mailto(edited), icon=":material/forward_to_inbox:",
                       help="Messagerie par défaut de l'ordinateur : l'expéditeur est son compte par défaut, "
                            "vérifie-le avant d'envoyer. Pense à joindre le PDF.")
