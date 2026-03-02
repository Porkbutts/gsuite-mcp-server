"""Shared OAuth2 credentials and Google API service builders."""

import os

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build


SCOPES = [
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/documents",
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/calendar",
]


def get_credentials() -> Credentials:
    """Build OAuth 2.0 credentials from environment variables."""
    client_id = os.environ.get("GSUITE_CLIENT_ID")
    client_secret = os.environ.get("GSUITE_CLIENT_SECRET")
    refresh_token = os.environ.get("GSUITE_REFRESH_TOKEN")

    if not all([client_id, client_secret, refresh_token]):
        raise ValueError(
            "Missing required environment variables. Set all of: "
            "GSUITE_CLIENT_ID, GSUITE_CLIENT_SECRET, GSUITE_REFRESH_TOKEN"
        )

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        client_id=client_id,
        client_secret=client_secret,
        token_uri="https://oauth2.googleapis.com/token",
    )
    creds.refresh(Request())
    return creds


def drive_service():
    """Return an authenticated Google Drive v3 service client."""
    return build("drive", "v3", credentials=get_credentials())


def docs_service():
    """Return an authenticated Google Docs v1 service client."""
    return build("docs", "v1", credentials=get_credentials())


def sheets_service():
    """Return an authenticated Google Sheets v4 service client."""
    return build("sheets", "v4", credentials=get_credentials())


def gmail_service():
    """Return an authenticated Gmail v1 service client."""
    return build("gmail", "v1", credentials=get_credentials())


def calendar_service():
    """Return an authenticated Google Calendar v3 service client."""
    return build("calendar", "v3", credentials=get_credentials())
