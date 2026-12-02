"""Email drafts. Direct sending through the user's mail server lives in `mailer.py`; the fallbacks here need
no server or password:

- .eml file: a ready-to-send draft with the PDF attached (opens in Outlook, Thunderbird, Apple Mail...).
- Gmail compose link: opens the right Gmail account with the text pre-filled (PDF attached by hand).
- mailto: link: opens the default mail app with the text pre-filled (the PDF must be attached by hand).
"""
import urllib.parse
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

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
    label = {"Facture": "la facture", "Avoir": "l'avoir", "Facture d'acompte": "la facture d'acompte"}[doc.label]
    body = (
        "Bonjour,\n\n"
        f"Veuillez trouver ci-joint {label} n° {doc.number} d'un montant de {fmt_eur(doc.total)}, "
        f"relative à la période : {period_label(doc.service_start, doc.service_end)}.\n"
    )
    if doc.kind == "invoice" and doc.prepaid:
        body += f"Après déduction des acomptes déjà versés, le reste à payer est de {fmt_eur(doc.net_due)}.\n"
    if doc.kind == "invoice":
        body += (f"Elle est payable par virement avant le {fmt_date(doc.due_date)}. "
                 "Les coordonnées bancaires et un QR code de paiement figurent sur la facture.\n")
    body += f"\nBien cordialement,\n{_signature(seller)}"
    subject = f"{doc.label} {doc.number} - {seller['name']}"
    return Draft(buyer.get("email", ""), subject, body)


def quote_draft(quote) -> Draft:
    seller = quote.seller
    subject_line = f" : {quote.title}" if quote.title else ""
    body = (
        "Bonjour,\n\n"
        f"Veuillez trouver ci-joint mon devis n° {quote.number}{subject_line}, d'un montant de "
        f"{fmt_eur(quote.total)} (TVA non applicable), valable jusqu'au {fmt_date(quote.valid_until)}.\n"
        "Pour l'accepter, il suffit de me le renvoyer daté et signé avec la mention « Bon pour accord », "
        "ou de me confirmer votre accord par retour de mail.\n"
        "Je reste à votre disposition pour toute question.\n"
        f"\nBien cordialement,\n{_signature(seller)}"
    )
    return Draft(quote.buyer.get("email", ""), f"Devis {quote.number} - {seller['name']}", body)


def message(draft: Draft, sender: str, attachment: bytes | None = None, filename: str = "") -> EmailMessage:
    msg = EmailMessage()
    msg["To"] = draft.to
    if sender:
        msg["From"] = sender
    msg["Subject"] = draft.subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=sender.rpartition("@")[2] or None)
    msg.set_content(draft.body)
    if attachment is not None:
        msg.add_attachment(attachment, maintype="application", subtype="pdf", filename=filename)
    return msg


def eml(draft: Draft, sender: str, attachment: bytes, filename: str) -> bytes:
    msg = message(draft, sender, attachment, filename)
    msg["X-Unsent"] = "1"  # Outlook opens it as an editable draft
    return bytes(msg)


def mailto(draft: Draft) -> str:
    """mailto: cannot choose the sender: the mail app opens its default account."""
    query = urllib.parse.urlencode({"subject": draft.subject, "body": draft.body}, quote_via=urllib.parse.quote)
    return f"mailto:{urllib.parse.quote(draft.to, safe='@,')}?{query}"


def gmail_compose(draft: Draft, sender: str) -> str:
    """Gmail web compose window, opened in the `sender` account (authuser accepts an email address)."""
    params = {"view": "cm", "fs": "1", "to": draft.to, "su": draft.subject, "body": draft.body}
    if sender:
        params = {"authuser": sender, **params}
    return "https://mail.google.com/mail/?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
