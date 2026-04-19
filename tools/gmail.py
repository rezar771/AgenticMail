import base64
import mimetypes
import os
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

import config

_service = None


def get_service():
    global _service
    if _service is not None:
        return _service

    creds = None
    if os.path.exists(config.TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(
            config.TOKEN_FILE, config.GMAIL_SCOPES
        )

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(
                config.CRED_FILE, config.GMAIL_SCOPES
            )
            creds = flow.run_local_server(port=0)
        with open(config.TOKEN_FILE, "w") as f:
            f.write(creds.to_json())

    _service = build("gmail", "v1", credentials=creds)
    return _service


def _header(headers, name):
    for h in headers:
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


def _extract_body(payload):
    if payload.get("body", {}).get("data"):
        data = payload["body"]["data"]
        return base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")

    for part in payload.get("parts", []):
        if part.get("mimeType") == "text/plain" and part.get("body", {}).get("data"):
            return base64.urlsafe_b64decode(
                part["body"]["data"]
            ).decode("utf-8", errors="replace")

    for part in payload.get("parts", []):
        body = _extract_body(part)
        if body:
            return body

    return ""


def _summarize_msg(msg_full):
    h = msg_full["payload"]["headers"]
    return {
        "id": msg_full["id"],
        "thread_id": msg_full["threadId"],
        "sender": _header(h, "From"),
        "subject": _header(h, "Subject"),
        "date": _header(h, "Date"),
        "snippet": msg_full.get("snippet", ""),
    }


def list_emails(query="", n=10, unread_only=False):
    svc = get_service()

    q = query
    if unread_only:
        q = (q + " is:unread").strip()

    kwargs = {"userId": "me", "maxResults": n}
    if q:
        kwargs["q"] = q
    else:
        kwargs["labelIds"] = ["INBOX"]

    resp = svc.users().messages().list(**kwargs).execute()
    ids = resp.get("messages", [])

    out = []
    for m in ids:
        full = svc.users().messages().get(
            userId="me",
            id=m["id"],
            format="metadata",
            metadataHeaders=["From", "Subject", "Date"],
        ).execute()
        out.append(_summarize_msg(full))
    return out


def _has_attachments(payload):
    for p in _walk_parts(payload):
        if p.get("filename") and p.get("body", {}).get("attachmentId"):
            return True
    return False


def get_email(msg_id):
    svc = get_service()
    full = svc.users().messages().get(
        userId="me", id=msg_id, format="full"
    ).execute()
    meta = _summarize_msg(full)
    meta["body"] = _extract_body(full["payload"])
    headers = full["payload"]["headers"]
    meta["message_id_header"] = _header(headers, "Message-ID")
    meta["has_attachments"] = _has_attachments(full["payload"])
    return meta


def _attach_file(msg, path):
    ctype, _ = mimetypes.guess_type(path)
    if ctype is None:
        ctype = "application/octet-stream"
    main, sub = ctype.split("/", 1)
    with open(path, "rb") as f:
        data = f.read()
    part = MIMEBase(main, sub)
    part.set_payload(data)
    encoders.encode_base64(part)
    part.add_header(
        "Content-Disposition",
        f'attachment; filename="{os.path.basename(path)}"',
    )
    msg.attach(part)


def send_email(to, subject, body, thread_id=None, in_reply_to=None, attachments=None):
    svc = get_service()
    attachments = attachments or []

    if attachments:
        msg = MIMEMultipart()
        msg.attach(MIMEText(body, "plain"))
        for p in attachments:
            if os.path.exists(p):
                _attach_file(msg, p)
    else:
        msg = MIMEText(body)

    msg["to"] = to
    msg["subject"] = subject
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to

    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    send_body = {"raw": raw}
    if thread_id:
        send_body["threadId"] = thread_id

    sent = svc.users().messages().send(userId="me", body=send_body).execute()

    with open(config.SENT_LOG, "a") as f:
        f.write(f"{sent.get('id')}\t{to}\t{subject}\n")

    return sent


def _walk_parts(payload):
    if payload.get("parts"):
        for p in payload["parts"]:
            yield from _walk_parts(p)
    else:
        yield payload


def get_attachments(msg_id, images_only=False):
    svc = get_service()
    full = svc.users().messages().get(
        userId="me", id=msg_id, format="full"
    ).execute()
    payload = full["payload"]

    items = []
    for p in _walk_parts(payload):
        fname = p.get("filename") or ""
        body = p.get("body", {})
        att_id = body.get("attachmentId")
        mime = p.get("mimeType", "")
        if not (att_id and fname):
            continue
        if images_only and not mime.startswith("image/"):
            continue
        att = svc.users().messages().attachments().get(
            userId="me", messageId=msg_id, id=att_id
        ).execute()
        data = base64.urlsafe_b64decode(att["data"])
        items.append({"filename": fname, "mime": mime, "data": data})
    return items
