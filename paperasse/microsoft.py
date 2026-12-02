"""Sending through a Microsoft account (Outlook.com / Hotmail / Microsoft 365), which no longer accepts SMTP
passwords: one browser sign-in (OAuth 2.0 via MSAL), then mails go through Microsoft Graph `sendMail`.

The sign-in tokens are cached in an encrypted file (DPAPI on Windows, Keychain on macOS, libsecret on Linux)
through msal-extensions; no password is ever seen by the app.
"""
import base64
import json
import urllib.error
import urllib.request

from . import config

# Application (client) ID of the "Paperasse" app registered in Microsoft Entra ("personal accounts + any
# organization", public client, redirect http://localhost, delegated Mail.Send). Not a secret.
# Empty until registered: users can also paste the ID of their own registration in Mon compte.
DEFAULT_CLIENT_ID = ""
AUTHORITY = "https://login.microsoftonline.com/common"
SCOPES = ["Mail.Send", "User.Read"]
GRAPH_SEND = "https://graph.microsoft.com/v1.0/me/sendMail"


class MicrosoftError(Exception):
    """User-facing (French) error."""


def _app(client_id: str):
    import msal
    import msal_extensions

    if not client_id:
        raise MicrosoftError("ID d'application Microsoft manquant (Mon compte → Envoi des emails).")
    try:
        persistence = msal_extensions.build_encrypted_persistence(str(config.data_dir() / "microsoft_token.bin"))
    except Exception as err:  # no OS-level encryption available
        raise MicrosoftError(f"Impossible de protéger la connexion Microsoft sur cet ordinateur : {err}") from err
    cache = msal_extensions.PersistedTokenCache(persistence)
    return msal.PublicClientApplication(client_id, authority=AUTHORITY, token_cache=cache)


def sign_in(client_id: str, login_hint: str = "") -> str:
    """Open the browser on Microsoft's sign-in page; return the signed-in address."""
    result = _app(client_id).acquire_token_interactive(SCOPES, prompt="select_account",
                                                       login_hint=login_hint or None, timeout=300)
    if "access_token" not in result:
        raise MicrosoftError(f"Connexion Microsoft refusée ou abandonnée : "
                             f"{result.get('error_description') or result.get('error') or 'raison inconnue'}")
    claims = result.get("id_token_claims") or {}
    return claims.get("preferred_username") or claims.get("email") or login_hint


def signed_in(client_id: str, username: str) -> bool:
    try:
        return bool(client_id and _app(client_id).get_accounts(username=username))
    except MicrosoftError:
        return False


def sign_out(client_id: str, username: str) -> None:
    try:
        app = _app(client_id)
    except MicrosoftError:
        return
    for acc in app.get_accounts(username=username):
        app.remove_account(acc)


def _token(client_id: str, username: str) -> str:
    app = _app(client_id)
    accounts = app.get_accounts(username=username)
    result = app.acquire_token_silent(SCOPES, account=accounts[0]) if accounts else None
    if not result or "access_token" not in result:
        raise MicrosoftError("Connexion Microsoft expirée : reconnecte-toi dans Mon compte → Envoi des emails.")
    return result["access_token"]


def payload(to: list[str], subject: str, body: str, attachment: bytes | None, filename: str) -> dict:
    message = {
        "subject": subject,
        "body": {"contentType": "Text", "content": body},
        "toRecipients": [{"emailAddress": {"address": a}} for a in to],
    }
    if attachment is not None:
        message["attachments"] = [{
            "@odata.type": "#microsoft.graph.fileAttachment", "name": filename, "contentType": "application/pdf",
            "contentBytes": base64.b64encode(attachment).decode("ascii"),
        }]
    return {"message": message, "saveToSentItems": True}


def send(client_id: str, username: str, to: list[str], subject: str, body: str,
         attachment: bytes | None = None, filename: str = "") -> None:
    """Send from the signed-in account; Microsoft files a copy in "Sent Items"."""
    data = json.dumps(payload(to, subject, body, attachment, filename)).encode("utf-8")
    req = urllib.request.Request(GRAPH_SEND, data=data, method="POST", headers={
        "Authorization": f"Bearer {_token(client_id, username)}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            if resp.status != 202:
                raise MicrosoftError(f"Réponse inattendue de Microsoft ({resp.status}).")
    except urllib.error.HTTPError as err:
        try:
            detail = json.loads(err.read())["error"]["message"]
        except (ValueError, KeyError):
            detail = err.reason
        if err.code in (401, 403):
            raise MicrosoftError(f"Microsoft refuse l'envoi ({detail}). Reconnecte-toi dans Mon compte.") from err
        raise MicrosoftError(f"Microsoft a refusé l'envoi : {detail}") from err
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        raise MicrosoftError("Impossible de joindre Microsoft (connexion internet ?)") from err
