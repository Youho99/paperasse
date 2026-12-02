import base64
import json
import smtplib
import urllib.request
from datetime import date

import pytest

from paperasse import config, documents, mail, mailer, microsoft


class FakeSMTP:
    sent = []
    fail_login = False

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port, self.tls = host, port, False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        self.tls = True

    def login(self, user, password):
        if FakeSMTP.fail_login:
            raise smtplib.SMTPAuthenticationError(535, b"bad")
        self.login_as = (user, password)

    def send_message(self, msg, from_addr, to_addrs):
        FakeSMTP.sent.append((self, msg, from_addr, to_addrs))


@pytest.fixture
def fake_smtp(monkeypatch):
    FakeSMTP.sent, FakeSMTP.fail_login = [], False
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    return FakeSMTP


def _gmail(bcc=False):
    p = mailer.PROVIDERS["gmail"]
    s = mailer.Settings("gmail", p.host, p.port, p.security, "pro@example.com", bcc)
    mailer.save(s)
    mailer.set_password(s.username, "abcdabcdabcdabcd")
    return s


def test_settings_roundtrip_and_password_outside_db(memory_keyring):
    assert not mailer.load().configured
    s = _gmail()
    assert mailer.load() == s
    assert memory_keyring.store == {("paperasse-smtp", "pro@example.com"): "abcdabcdabcdabcd"}
    assert b"abcdabcd" not in config.db_path().read_bytes()
    mailer.forget(s)
    assert not mailer.load().configured and not memory_keyring.store


def test_send_invoice_with_pdf(make_draft, fake_smtp):
    _gmail(bcc=True)
    doc = documents.issue(make_draft(), date(2026, 10, 3))
    pdf = config.data_dir() / doc.pdf_path
    draft = mail.Draft("a@b.fr; c@d.fr", "Facture", "Bonjour")
    mailer.send(draft, "pro@example.com", pdf.read_bytes(), pdf.name)
    [(server, msg, sender, to)] = fake_smtp.sent
    assert (server.host, server.port, server.login_as[0]) == ("smtp.gmail.com", 465, "pro@example.com")
    assert sender == "pro@example.com" and to == ["a@b.fr", "c@d.fr", "pro@example.com"]
    assert msg["From"] == "pro@example.com" and "Bcc" not in msg and "X-Unsent" not in msg
    [att] = [p for p in msg.walk() if p.get_filename()]
    assert att.get_payload(decode=True) == pdf.read_bytes()


def test_starttls_and_errors(fake_smtp):
    s = mailer.Settings("custom", "smtp.x.fr", 587, "starttls", "me@x.fr")
    with pytest.raises(mailer.MailError, match="Mot de passe absent"):
        mailer.send(mail.Draft("a@b.fr", "s", "b"), "me@x.fr", settings=s)
    mailer.set_password("me@x.fr", "pw")
    with pytest.raises(mailer.MailError, match="destinataire"):
        mailer.send(mail.Draft(" , ", "s", "b"), "me@x.fr", settings=s)
    mailer.send(mail.Draft("a@b.fr", "s", "b"), "me@x.fr", settings=s)
    assert fake_smtp.sent[0][0].tls
    fake_smtp.fail_login = True
    with pytest.raises(mailer.MailError, match="refusé"):
        mailer.send(mail.Draft("a@b.fr", "s", "b"), "me@x.fr", settings=s)
    with pytest.raises(mailer.MailError, match="pas configuré"):
        mailer.send(mail.Draft("a@b.fr", "s", "b"), "me@x.fr")


def test_microsoft_payload():
    p = microsoft.payload(["a@b.fr"], "Objet", "Corps", b"%PDF-1", "F.pdf")
    assert p["saveToSentItems"] is True
    assert p["message"]["toRecipients"] == [{"emailAddress": {"address": "a@b.fr"}}]
    [att] = p["message"]["attachments"]
    assert att["name"] == "F.pdf" and base64.b64decode(att["contentBytes"]) == b"%PDF-1"
    assert "attachments" not in microsoft.payload(["a@b.fr"], "s", "b", None, "")["message"]


def test_microsoft_send_through_graph(monkeypatch, fake_smtp):
    calls = []
    monkeypatch.setattr(microsoft, "_token", lambda cid, user: calls.append((cid, user)) or "TOKEN")

    class Resp:
        status = 202
        def __enter__(self): return self
        def __exit__(self, *e): return False

    def urlopen(req, timeout=None):
        calls.append((req.full_url, req.get_header("Authorization"), json.loads(req.data)))
        return Resp()

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    s = mailer.Settings("microsoft", username="me@hotmail.fr", client_id="my-app-id")
    assert s.configured and s.oauth
    mailer.save(s)
    mailer.send(mail.Draft("a@b.fr", "Objet", "Corps"), "fiche@example.com", b"%PDF", "F.pdf")
    assert calls[0] == ("my-app-id", "me@hotmail.fr")
    url, auth, body = calls[1]
    assert url == microsoft.GRAPH_SEND and auth == "Bearer TOKEN" and body["message"]["subject"] == "Objet"
    assert not fake_smtp.sent


def test_microsoft_errors_become_mail_errors(monkeypatch):
    real_token = microsoft._token

    def boom(*a):
        raise microsoft.MicrosoftError("Connexion Microsoft expirée")
    monkeypatch.setattr(microsoft, "_token", boom)
    with pytest.raises(mailer.MailError, match="expirée"):
        mailer.send(mail.Draft("a@b.fr", "s", "b"), "", settings=mailer.Settings("microsoft", username="me@x.fr",
                                                                                  client_id="id"))
    monkeypatch.setattr(microsoft, "_token", real_token)  # undo() would also drop the data-dir sandbox
    with pytest.raises(mailer.MailError, match="ID d'application"):
        mailer.send(mail.Draft("a@b.fr", "s", "b"), "", settings=mailer.Settings("microsoft", username="me@x.fr"))
