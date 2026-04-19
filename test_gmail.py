"""
First-run: opens browser for OAuth consent.
After consent, saves token.json so future runs skip browser.
Lists 5 most recent emails (subject + sender).
"""

import os
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
]

BASE = os.path.dirname(os.path.abspath(__file__))
CRED_FILE = os.path.join(BASE, "credentials.json")
TOKEN_FILE = os.path.join(BASE, "token.json")


def get_service():
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CRED_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())

    return build("gmail", "v1", credentials=creds)


def header(headers, name):
    for h in headers:
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


def main():
    service = get_service()

    resp = service.users().messages().list(
        userId="me", maxResults=5, labelIds=["INBOX"]
    ).execute()
    msgs = resp.get("messages", [])

    if not msgs:
        print("No emails found.")
        return

    print(f"Last {len(msgs)} emails:\n")
    for i, m in enumerate(msgs, 1):
        full = service.users().messages().get(
            userId="me", id=m["id"],
            format="metadata",
            metadataHeaders=["From", "Subject", "Date"],
        ).execute()
        h = full["payload"]["headers"]
        print(f"{i}. From:    {header(h, 'From')}")
        print(f"   Subject: {header(h, 'Subject')}")
        print(f"   Date:    {header(h, 'Date')}\n")

    print("✅ Gmail API working.")


if __name__ == "__main__":
    main()
