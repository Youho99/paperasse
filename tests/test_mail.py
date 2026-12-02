import email
from datetime import date

from paperasse import config, documents, mail


def test_invoice_email_draft_and_eml(make_draft):
    doc = documents.issue(make_draft(), date(2026, 10, 3))
    draft = mail.invoice_draft(doc)
    assert "2026-001" in draft.subject and "350,00 €" in draft.body and "02/11/2026" in draft.body
    pdf = (config.data_dir() / doc.pdf_path).read_bytes()
    msg = email.message_from_bytes(mail.eml(draft, "me@example.com", pdf, "Facture_2026-001.pdf"))
    assert msg["X-Unsent"] == "1"
    [attachment] = [p for p in msg.walk() if p.get_filename()]
    assert attachment.get_payload(decode=True) == pdf
    assert mail.mailto(mail.Draft("a@b.fr", "Objet é", "x y")).startswith("mailto:a@b.fr?subject=Objet%20%C3%A9")


def test_gmail_compose_targets_sender_account():
    url = mail.gmail_compose(mail.Draft("a@b.fr", "Objet é", "x y"), "pro@example.com")
    assert url.startswith("https://mail.google.com/mail/?authuser=pro%40example.com&view=cm")
    assert "to=a%40b.fr" in url and "su=Objet%20%C3%A9" in url and "body=x%20y" in url
    assert "authuser" not in mail.gmail_compose(mail.Draft("a@b.fr", "s", "b"), "")
