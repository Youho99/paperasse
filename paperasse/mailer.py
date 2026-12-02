"""Sending emails directly from the app, from the user's own address: SMTP for most providers, Microsoft Graph
for Microsoft accounts (see `microsoft.py`).

Settings (server, login...) live in the settings table; the SMTP password never touches the database or the
repo: it is kept in the OS credential store (Windows Credential Manager) through `keyring`.
"""
import json
import smtplib
import socket
import ssl
from dataclasses import asdict, dataclass, fields

import keyring
import keyring.errors

from . import db, mail, microsoft

KEYRING_SERVICE = "paperasse-smtp"


@dataclass(frozen=True)
class Provider:
    label: str
    host: str = ""
    port: int = 465
    security: str = "ssl"  # "ssl" (implicit TLS, usually 465) or "starttls" (usually 587)
    saves_sent: bool = False  # the provider files SMTP-sent mails in "Sent" by itself
    help: str = ""
    oauth: bool = False  # browser sign-in instead of a password (Microsoft)


PROVIDERS = {
    "gmail": Provider("Gmail / Google Workspace", "smtp.gmail.com", saves_sent=True,
                      help="Il faut la validation en deux étapes sur le compte Google, puis un mot de passe "
                           "d'application créé sur https://myaccount.google.com/apppasswords (16 lettres)."),
    "microsoft": Provider("Outlook / Microsoft 365 (expérimental)", saves_sent=True, oauth=True,
                          help="Connexion une seule fois sur la page Microsoft : Paperasse ne voit jamais "
                               "ton mot de passe. Une copie de chaque email est rangée dans « Éléments envoyés »."),
    "ovh": Provider("OVHcloud", "ssl0.ovh.net", help="Mot de passe de la boîte mail OVH."),
    "infomaniak": Provider("Infomaniak", "mail.infomaniak.com",
                           help="Mot de passe d'application à créer dans le Manager Infomaniak."),
    "ionos": Provider("IONOS", "smtp.ionos.fr", help="Mot de passe de la boîte mail IONOS."),
    "orange": Provider("Orange", "smtp.orange.fr", help="Mot de passe du compte Orange."),
    "free": Provider("Free", "smtp.free.fr", help="Mot de passe de la boîte Free (envoi SMTP à activer "
                                                  "dans les paramètres du webmail)."),
    "laposte": Provider("La Poste", "smtp.laposte.net", help="Mot de passe de la boîte laposte.net."),
    "custom": Provider("Autre (je saisis le serveur)",
                       help="Les paramètres SMTP figurent dans l'aide de ton fournisseur de messagerie."),
}


class MailError(Exception):
    """Sending failed; the message is user-facing (French)."""


@dataclass
class Settings:
    provider: str = ""  # "" = not configured
    host: str = ""
    port: int = 465
    security: str = "ssl"
    username: str = ""  # login, usually the email address itself
    bcc_self: bool = False  # keep a copy in the inbox when the provider does not file it in "Sent"
    client_id: str = ""  # Microsoft only: own app registration, overrides microsoft.DEFAULT_CLIENT_ID

    @property
    def oauth(self) -> bool:
        return self.provider in PROVIDERS and PROVIDERS[self.provider].oauth

    @property
    def ms_client_id(self) -> str:
        return self.client_id or microsoft.DEFAULT_CLIENT_ID

    @property
    def configured(self) -> bool:
        return bool(self.provider and self.username and (self.host or self.oauth))

    @property
    def label(self) -> str:
        return PROVIDERS[self.provider].label if self.provider in PROVIDERS else self.host


def load() -> Settings:
    with db.connect() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = 'mail'").fetchone()
    if row is None:
        return Settings()
    known = {f.name for f in fields(Settings)}
    return Settings(**{k: v for k, v in json.loads(row["value"]).items() if k in known})


def save(s: Settings) -> None:
    with db.transaction() as conn:
        conn.execute("INSERT INTO settings (key, value) VALUES ('mail', ?) "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (json.dumps(asdict(s)),))
        db.log(conn, "mail.settings", {"provider": s.provider, "host": s.host})


def forget(s: Settings) -> None:
    """Remove the settings and the stored password."""
    if s.oauth:
        microsoft.sign_out(s.ms_client_id, s.username)
    elif s.username:
        set_password(s.username, "")
    with db.transaction() as conn:
        conn.execute("DELETE FROM settings WHERE key = 'mail'")
        db.log(conn, "mail.forget")


def get_password(username: str) -> str:
    try:
        return keyring.get_password(KEYRING_SERVICE, username) or ""
    except keyring.errors.KeyringError:
        return ""


def set_password(username: str, password: str) -> None:
    """Store (or delete, when empty) the password in the OS credential store."""
    try:
        if password:
            keyring.set_password(KEYRING_SERVICE, username, password)
        else:
            keyring.delete_password(KEYRING_SERVICE, username)
    except keyring.errors.PasswordDeleteError:
        pass
    except keyring.errors.KeyringError as err:
        raise MailError(f"Impossible d'enregistrer le mot de passe dans le coffre de l'ordinateur : {err}") from err


def recipients(to: str) -> list[str]:
    return [a.strip() for a in to.replace(";", ",").split(",") if a.strip()]


def send(draft: mail.Draft, sender: str, attachment: bytes | None = None, filename: str = "",
         settings: Settings | None = None) -> None:
    """Send the draft from `sender`, with the PDF attached. Raises MailError with a readable message."""
    s = settings or load()
    if not s.configured:
        raise MailError("L'envoi d'emails n'est pas configuré (Mon compte → Envoi des emails).")
    to = recipients(draft.to)
    if not to:
        raise MailError("Indique l'adresse email du destinataire.")
    if s.oauth:
        try:
            microsoft.send(s.ms_client_id, s.username, to, draft.subject, draft.body, attachment, filename)
        except microsoft.MicrosoftError as err:
            raise MailError(str(err)) from err
        return
    password = get_password(s.username)
    if not password:
        raise MailError("Mot de passe absent : renseigne-le dans Mon compte → Envoi des emails.")
    msg = mail.message(draft, sender or s.username, attachment, filename)
    envelope = to + ([sender or s.username] if s.bcc_self else [])
    context = ssl.create_default_context()
    try:
        if s.security == "ssl":
            server = smtplib.SMTP_SSL(s.host, s.port, timeout=30, context=context)
        else:
            server = smtplib.SMTP(s.host, s.port, timeout=30)
        with server:
            if s.security == "starttls":
                server.starttls(context=context)
            server.login(s.username, password)
            server.send_message(msg, from_addr=sender or s.username, to_addrs=envelope)
    except smtplib.SMTPAuthenticationError as err:
        hint = " Pour Gmail, il faut un mot de passe d'application, pas le mot de passe habituel." \
            if s.provider == "gmail" else ""
        raise MailError(f"Identifiant ou mot de passe refusé par {s.label}.{hint}") from err
    except smtplib.SMTPRecipientsRefused as err:
        raise MailError(f"Adresse refusée par le serveur : {', '.join(err.recipients)}") from err
    except smtplib.SMTPException as err:
        raise MailError(f"Le serveur {s.host} a refusé l'envoi : {err}") from err
    except (socket.gaierror, TimeoutError, ConnectionError, OSError) as err:
        raise MailError(f"Impossible de joindre {s.host}:{s.port} (connexion internet, serveur ou port ?)") from err


def send_test(sender: str, settings: Settings | None = None) -> None:
    s = settings or load()
    to = sender or s.username
    send(mail.Draft(to, "Paperasse : test d'envoi",
                    "Ce message confirme que Paperasse peut envoyer tes factures depuis cette adresse."),
         to, settings=s)
