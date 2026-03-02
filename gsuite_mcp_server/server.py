#!/usr/bin/env python3
"""
Unified MCP Server for Google Workspace (Drive, Gmail, Sheets, Docs, Calendar).

Provides 44 tools across 5 Google APIs using a single OAuth 2.0 token.
"""

import os
import sys

from mcp.server.fastmcp import FastMCP

from .tools import gdrive, gdocs, gsheets, gmail, gcal


# ---------------------------------------------------------------------------
# MCP Server
# ---------------------------------------------------------------------------

mcp = FastMCP("gsuite-mcp-server")

# Register all tool modules
gdrive.register(mcp)
gdocs.register(mcp)
gsheets.register(mcp)
gmail.register(mcp)
gcal.register(mcp)


# ---------------------------------------------------------------------------
# Auth flow
# ---------------------------------------------------------------------------


def _run_auth_flow():
    """Run interactive OAuth flow to obtain a refresh token with all GSuite scopes."""
    from google_auth_oauthlib.flow import InstalledAppFlow
    from .auth import SCOPES

    client_id = os.environ.get("GSUITE_CLIENT_ID")
    client_secret = os.environ.get("GSUITE_CLIENT_SECRET")

    if not client_id or not client_secret:
        print("Error: Set GSUITE_CLIENT_ID and GSUITE_CLIENT_SECRET environment variables first.")
        raise SystemExit(1)

    print(f"Requesting scopes:\n")
    for scope in SCOPES:
        print(f"  - {scope}")
    print()

    client_config = {
        "installed": {
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    }

    flow = InstalledAppFlow.from_client_config(client_config, SCOPES)
    creds = flow.run_local_server(port=0)

    print("\nAuth successful! Set this environment variable:\n")
    print(f"  GSUITE_REFRESH_TOKEN={creds.refresh_token}\n")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


if __name__ == "__main__":
    if "--auth" in sys.argv:
        _run_auth_flow()
    else:
        mcp.run()
