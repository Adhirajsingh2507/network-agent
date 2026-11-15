"""Gmail REST API: drafts, send, thread reading. OAuth desktop flow, token in data/ (gitignored).

Setup once: put the Google Cloud OAuth client file at data/gmail_client.json, then
`network-agent gmail-login` and sign in as the profile email.
"""
import base64
import json
import mimetypes
import os
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr
from pathlib import Path

import httpx
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from agent import db

SCOPES = ["https://www.googleapis.com/auth/gmail.compose", "https://www.googleapis.com/auth/gmail.readonly"]
CLIENT = db.ROOT / "data/gmail_client.json"
TOKEN = db.ROOT / "data/gmail_token.json"
API = "https://gmail.googleapis.com/gmail/v1/users/me"


class GmailError(RuntimeError):
    pass


def connected() -> bool:
    return TOKEN.exists()


def login(expected_email: str) -> str:
    from google_auth_oauthlib.flow import InstalledAppFlow
    if not CLIENT.exists():
        raise GmailError(f"Missing {CLIENT}. Download the OAuth client (Desktop app) JSON from Google Cloud.")
    creds = InstalledAppFlow.from_client_secrets_file(str(CLIENT), SCOPES).run_local_server(port=0)
    _save(creds)
    me = profile_email()
    if me.lower() != expected_email.lower():
        TOKEN.unlink()
        raise GmailError(f"Signed in as {me}, but emails must go from {expected_email}. Token discarded; try again.")
    return me


def _save(creds: Credentials) -> None:
    TOKEN.parent.mkdir(parents=True, exist_ok=True)
    TOKEN.write_text(creds.to_json())
    os.chmod(TOKEN, 0o600)


def _creds() -> Credentials:
    if not TOKEN.exists():
        raise GmailError("Gmail not connected (run `network-agent gmail-login`).")
    creds = Credentials.from_authorized_user_info(json.loads(TOKEN.read_text()), SCOPES)
    if not creds.valid:
        try:
            creds.refresh(Request())
        except Exception as e:  # revoked, or 7-day expiry while the OAuth app is in "Testing"
            raise GmailError(f"Gmail login expired; run `network-agent gmail-login` ({e})") from e
        _save(creds)
    return creds


def _api(method: str, path: str, **kw) -> dict:
    r = httpx.request(method, API + path, headers={"Authorization": f"Bearer {_creds().token}"}, timeout=30, **kw)
    if r.status_code >= 400:
        raise GmailError(f"Gmail {method} {path}: {r.status_code} {r.text[:300]}")
    return r.json() if r.content else {}


def profile_email() -> str:
    return _api("GET", "/profile")["emailAddress"]


def build(*, sender_name: str, sender: str, to: str, subject: str, body: str,
          attachments: list[tuple[Path, str]] = (), in_reply_to: str | None = None) -> EmailMessage:
    """attachments: (file, filename shown to recipient)."""
    m = EmailMessage()
    m["From"] = formataddr((sender_name, sender))
    m["To"] = to
    m["Subject"] = subject
    m["Message-ID"] = make_msgid(domain=sender.split("@")[1])
    if in_reply_to:
        m["In-Reply-To"] = m["References"] = in_reply_to
    m.set_content(body)
    for path, name in attachments:
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        main, sub = ctype.split("/")
        m.add_attachment(Path(path).read_bytes(), maintype=main, subtype=sub, filename=name)
    return m


def _raw(m: EmailMessage) -> str:
    return base64.urlsafe_b64encode(m.as_bytes()).decode()


def create_draft(m: EmailMessage, thread_id: str | None = None) -> str:
    msg = {"raw": _raw(m)} | ({"threadId": thread_id} if thread_id else {})
    return _api("POST", "/drafts", json={"message": msg})["id"]


def update_draft(draft_id: str, m: EmailMessage, thread_id: str | None = None) -> None:
    msg = {"raw": _raw(m)} | ({"threadId": thread_id} if thread_id else {})
    _api("PUT", f"/drafts/{draft_id}", json={"id": draft_id, "message": msg})


def send_draft(draft_id: str) -> tuple[str, str]:
    r = _api("POST", "/drafts/send", json={"id": draft_id})
    return r["id"], r["threadId"]


def delete_draft(draft_id: str) -> None:
    _api("DELETE", f"/drafts/{draft_id}")


def thread(thread_id: str) -> list[dict]:
    """Messages oldest first: {id, from, subject, message_id, date, text}."""
    out = []
    for msg in _api("GET", f"/threads/{thread_id}", params={"format": "full"}).get("messages", []):
        h = {x["name"].lower(): x["value"] for x in msg["payload"].get("headers", [])}
        out.append({"id": msg["id"], "from": parseaddr(h.get("from", ""))[1].lower(), "subject": h.get("subject", ""),
                    "message_id": h.get("message-id"), "date": h.get("date", ""),
                    "auto": h.get("auto-submitted", "no").lower() != "no" or "x-autoreply" in h,
                    "labels": msg.get("labelIds", []), "text": _text(msg["payload"]) or msg.get("snippet", "")})
    return out


def _text(part: dict) -> str:
    if part.get("mimeType") == "text/plain" and part.get("body", {}).get("data"):
        return base64.urlsafe_b64decode(part["body"]["data"]).decode(errors="replace")
    for sub in part.get("parts", []) or []:
        if t := _text(sub):
            return t
    return ""


if __name__ == "__main__":
    # Self-check (offline): MIME with attachments + reply headers.
    import tempfile
    pdf = Path(tempfile.mkdtemp()) / "letter.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    m = build(sender_name="Alex Example", sender="a@gmail.com", to="x@uni.example", subject="Hi", body="Hello",
              attachments=[(pdf, "LoR.pdf")], in_reply_to="<abc@x>")
    assert m["In-Reply-To"] == "<abc@x>" and m.is_multipart()
    assert [p.get_filename() for p in m.iter_attachments()] == ["LoR.pdf"]
    assert base64.urlsafe_b64decode(_raw(m)).startswith(b"From:") or b"From:" in base64.urlsafe_b64decode(_raw(m))
    print("ok")
