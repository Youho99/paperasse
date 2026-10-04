"""Email drafts, without any mail server or password.

- .eml file: a ready-to-send draft with the PDF attached (opens in Outlook, Thunderbird, Apple Mail...).
- mailto: link: opens the default mail app with the text pre-filled (the PDF must be attached by hand).
"""
import urllib.parse
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formatdate

from .money import fmt_date, fmt_eur, period_label


@dataclass
class Draft:
    to: str
    subject: str
    body: str


def _signature(seller: dict) -> str:
    lines = [f"{seller['name']} {seller['legal_form']}".strip()]
    lines += [v for v in (seller.get("phone"), seller.get("email")) if v]
    return "\n".join(lines)


def invoice_draft(doc) -> Draft:
    seller, buyer = doc.seller, doc.buyer
    label = "la facture" if doc.kind == "invoice" else "l'avoir"
    body = (
        "Bonjour,\n\n"
        f"Veuillez trouver ci-joint {label} n° {doc.number} d'un montant de {fmt_eur(doc.total)}, "
        f"relative à la période : {period_label(doc.service_start, doc.service_end)}.\n"
    )
    if doc.kind == "invoice":
        body += (f"Elle est payable par virement avant le {fmt_date(doc.due_date)}. "
                 "Les coordonnées bancaires et un QR code de paiement figurent sur la facture.\n")
    body += f"\nBien cordialement,\n{_signature(seller)}"
    subject = f"{doc.label} {doc.number} - {seller['name']}"
    return Draft(buyer.get("email", ""), subject, body)


def eml(draft: Draft, sender: str, attachment: bytes, filename: str) -> bytes:
    msg = EmailMessage()
    msg["To"] = draft.to
    if sender:
        msg["From"] = sender
    msg["Subject"] = draft.subject
    msg["Date"] = formatdate(localtime=True)
    msg["X-Unsent"] = "1"  # Outlook opens it as an editable draft
    msg.set_content(draft.body)
    msg.add_attachment(attachment, maintype="application", subtype="pdf", filename=filename)
    return bytes(msg)


def mailto(draft: Draft) -> str:
    query = urllib.parse.urlencode({"subject": draft.subject, "body": draft.body}, quote_via=urllib.parse.quote)
    return f"mailto:{urllib.parse.quote(draft.to, safe='@,')}?{query}"
