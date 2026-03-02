"""Gmail tools for the GSuite MCP server.

Ported from the TypeScript gmail-mcp-server to Python/FastMCP.
"""

import base64
import html
import json
import mimetypes
import os
import re
import time
import random
from typing import Optional

from pydantic import BaseModel, Field, ConfigDict

from ..auth import gmail_service
from ..errors import handle_error


# ---------------------------------------------------------------------------
# Input models
# ---------------------------------------------------------------------------


class ListMessagesInput(BaseModel):
    """Input for listing Gmail messages."""
    model_config = ConfigDict(str_strip_whitespace=True)

    query: Optional[str] = Field(default=None, description="Gmail search query (e.g. 'is:unread', 'from:alice subject:meeting')")
    max_results: Optional[int] = Field(default=20, description="Max messages to return (default 20, max 100)", ge=1, le=100)
    page_token: Optional[str] = Field(default=None, description="Page token for pagination (from previous response's nextPageToken)")
    label_ids: Optional[list[str]] = Field(default=None, description="Filter by label IDs (e.g. ['INBOX', 'UNREAD'])")


class GetMessageInput(BaseModel):
    """Input for getting a full message."""
    model_config = ConfigDict(str_strip_whitespace=True)

    message_id: str = Field(..., description="The message ID (from gmail_list_messages)", min_length=1)


class DownloadAttachmentInput(BaseModel):
    """Input for downloading an attachment."""
    model_config = ConfigDict(str_strip_whitespace=True)

    message_id: str = Field(..., description="The message ID containing the attachment", min_length=1)
    attachment_id: str = Field(..., description="The attachment ID (from gmail_get_message attachments array)", min_length=1)
    filename: str = Field(..., description="Filename for the saved attachment", min_length=1)
    save_path: Optional[str] = Field(default=None, description="Absolute path to save the file (defaults to /tmp/<filename>)")


class SendMessageInput(BaseModel):
    """Input for sending an email."""
    model_config = ConfigDict(str_strip_whitespace=True)

    to: str = Field(..., description="Recipient email address(es), comma-separated for multiple", min_length=1)
    subject: str = Field(..., description="Email subject line", min_length=1)
    body: str = Field(..., description="Email body text (plain text)", min_length=1)
    cc: Optional[str] = Field(default=None, description="CC recipients, comma-separated")
    bcc: Optional[str] = Field(default=None, description="BCC recipients, comma-separated")
    attachments: Optional[list[str]] = Field(default=None, description="Absolute file paths to attach")


class CreateDraftInput(BaseModel):
    """Input for creating a draft."""
    model_config = ConfigDict(str_strip_whitespace=True)

    to: str = Field(..., description="Recipient email address(es), comma-separated for multiple", min_length=1)
    subject: str = Field(..., description="Email subject line", min_length=1)
    body: str = Field(..., description="Email body text (plain text)", min_length=1)
    cc: Optional[str] = Field(default=None, description="CC recipients, comma-separated")
    bcc: Optional[str] = Field(default=None, description="BCC recipients, comma-separated")
    attachments: Optional[list[str]] = Field(default=None, description="Absolute file paths to attach")


class ReplyToMessageInput(BaseModel):
    """Input for replying to a message."""
    model_config = ConfigDict(str_strip_whitespace=True)

    message_id: str = Field(..., description="The message ID to reply to (from gmail_list_messages or gmail_get_message)", min_length=1)
    body: str = Field(..., description="Reply body text (plain text)", min_length=1)
    attachments: Optional[list[str]] = Field(default=None, description="Absolute file paths to attach")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _decode_base64url(data: str) -> str:
    """Decode base64url-encoded string to UTF-8 text."""
    padded = data + "=" * (4 - len(data) % 4)
    return base64.urlsafe_b64decode(padded).decode("utf-8", errors="replace")


def _encode_base64url(data: str) -> str:
    """Encode a string as base64url (no padding)."""
    return base64.urlsafe_b64encode(data.encode("utf-8")).decode("ascii").rstrip("=")


def _strip_html_tags(html_text: str) -> str:
    """Strip HTML tags and decode entities to plain text."""
    text = re.sub(r"<br\s*/?>", "\n", html_text, flags=re.IGNORECASE)
    text = re.sub(r"</p>", "\n\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</div>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    return text.strip()


def _get_header(headers: list[dict] | None, name: str) -> str:
    """Get a header value by name (case-insensitive)."""
    if not headers:
        return ""
    name_lower = name.lower()
    for h in headers:
        if (h.get("name") or "").lower() == name_lower:
            return h.get("value", "")
    return ""


def _extract_body(payload: dict | None) -> str:
    """Extract plain text body from a Gmail message payload."""
    if not payload:
        return ""

    body = payload.get("body", {})
    if body.get("data"):
        decoded = _decode_base64url(body["data"])
        if payload.get("mimeType") == "text/html":
            return _strip_html_tags(decoded)
        return decoded

    parts = payload.get("parts", [])
    if parts:
        text_part = next((p for p in parts if p.get("mimeType") == "text/plain"), None)
        if text_part and text_part.get("body", {}).get("data"):
            return _decode_base64url(text_part["body"]["data"])

        html_part = next((p for p in parts if p.get("mimeType") == "text/html"), None)
        if html_part and html_part.get("body", {}).get("data"):
            return _strip_html_tags(_decode_base64url(html_part["body"]["data"]))

        for part in parts:
            result = _extract_body(part)
            if result:
                return result

    return ""


def _extract_attachments(payload: dict | None) -> list[dict]:
    """Extract attachment metadata from a Gmail message payload."""
    attachments = []
    if not payload or "parts" not in payload:
        return attachments

    for part in payload["parts"]:
        filename = part.get("filename", "")
        if filename and part.get("body", {}).get("attachmentId"):
            attachments.append({
                "filename": filename,
                "mimeType": part.get("mimeType", "application/octet-stream"),
                "size": part.get("body", {}).get("size", 0),
                "attachmentId": part["body"]["attachmentId"],
            })
        if "parts" in part:
            attachments.extend(_extract_attachments(part))

    return attachments


def _guess_mime_type(filename: str) -> str:
    """Guess the MIME type of a file from its extension."""
    mime, _ = mimetypes.guess_type(filename)
    return mime or "application/octet-stream"


def _build_raw_message(
    to: str,
    subject: str,
    body: str,
    cc: str | None = None,
    bcc: str | None = None,
    in_reply_to: str | None = None,
    references: str | None = None,
    thread_subject: str | None = None,
    attachments: list[str] | None = None,
) -> str:
    """Build an RFC 2822 message and return base64url-encoded."""
    has_attachments = bool(attachments)

    actual_subject = thread_subject or subject

    if not has_attachments:
        lines = []
        lines.append(f"To: {to}")
        if cc:
            lines.append(f"Cc: {cc}")
        if bcc:
            lines.append(f"Bcc: {bcc}")
        lines.append(f"Subject: {actual_subject}")
        lines.append("Content-Type: text/plain; charset=utf-8")
        if in_reply_to:
            lines.append(f"In-Reply-To: {in_reply_to}")
            lines.append(f"References: {references or in_reply_to}")
        lines.append("")
        lines.append(body)
        return _encode_base64url("\r\n".join(lines))

    boundary = f"boundary_{int(time.time())}_{random.randint(0, 999999):06d}"
    lines = []
    lines.append(f"To: {to}")
    if cc:
        lines.append(f"Cc: {cc}")
    if bcc:
        lines.append(f"Bcc: {bcc}")
    lines.append(f"Subject: {actual_subject}")
    lines.append("MIME-Version: 1.0")
    if in_reply_to:
        lines.append(f"In-Reply-To: {in_reply_to}")
        lines.append(f"References: {references or in_reply_to}")
    lines.append(f'Content-Type: multipart/mixed; boundary="{boundary}"')
    lines.append("")

    # Text body part
    lines.append(f"--{boundary}")
    lines.append("Content-Type: text/plain; charset=utf-8")
    lines.append("")
    lines.append(body)
    lines.append("")

    # Attachment parts
    for file_path in attachments:
        filename = os.path.basename(file_path)
        with open(file_path, "rb") as f:
            content = f.read()
        encoded = base64.b64encode(content).decode("ascii")
        mime_type = _guess_mime_type(filename)

        lines.append(f"--{boundary}")
        lines.append(f'Content-Type: {mime_type}; name="{filename}"')
        lines.append("Content-Transfer-Encoding: base64")
        lines.append(f'Content-Disposition: attachment; filename="{filename}"')
        lines.append("")
        # Split base64 into 76-char lines per MIME spec
        for i in range(0, len(encoded), 76):
            lines.append(encoded[i:i + 76])
        lines.append("")

    lines.append(f"--{boundary}--")
    return _encode_base64url("\r\n".join(lines))


# ---------------------------------------------------------------------------
# Tool registration
# ---------------------------------------------------------------------------


def register(mcp):
    """Register all Gmail tools on the given FastMCP instance."""

    @mcp.tool(
        name="gmail_list_messages",
        annotations={
            "title": "List Gmail Messages",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gmail_list_messages(params: ListMessagesInput) -> str:
        """List/search Gmail messages. Supports Gmail search query syntax (e.g. 'from:boss is:unread').

        Returns message summaries with IDs for use with gmail_get_message.
        """
        try:
            service = gmail_service()

            kwargs: dict = {
                "userId": "me",
                "maxResults": params.max_results,
            }
            if params.query:
                kwargs["q"] = params.query
            if params.page_token:
                kwargs["pageToken"] = params.page_token
            if params.label_ids:
                kwargs["labelIds"] = params.label_ids

            resp = service.users().messages().list(**kwargs).execute()

            messages = resp.get("messages", [])
            if not messages:
                return "No messages found."

            summaries = []
            for msg in messages:
                detail = (
                    service.users()
                    .messages()
                    .get(
                        userId="me",
                        id=msg["id"],
                        format="metadata",
                        metadataHeaders=["Subject", "From", "Date"],
                    )
                    .execute()
                )
                headers = detail.get("payload", {}).get("headers", [])
                summaries.append({
                    "id": msg["id"],
                    "threadId": msg.get("threadId"),
                    "snippet": detail.get("snippet", ""),
                    "subject": _get_header(headers, "Subject"),
                    "from": _get_header(headers, "From"),
                    "date": _get_header(headers, "Date"),
                    "labelIds": detail.get("labelIds", []),
                })

            result = {
                "messages": summaries,
                "nextPageToken": resp.get("nextPageToken"),
                "resultSizeEstimate": resp.get("resultSizeEstimate"),
            }

            return json.dumps(result, indent=2)

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gmail_get_message",
        annotations={
            "title": "Get Gmail Message",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gmail_get_message(params: GetMessageInput) -> str:
        """Get full email message by ID. Returns subject, from, to, cc, date, decoded body text, labels, and attachment metadata."""
        try:
            service = gmail_service()

            resp = (
                service.users()
                .messages()
                .get(userId="me", id=params.message_id, format="full")
                .execute()
            )

            headers = resp.get("payload", {}).get("headers", [])
            result = {
                "id": resp.get("id"),
                "threadId": resp.get("threadId"),
                "subject": _get_header(headers, "Subject"),
                "from": _get_header(headers, "From"),
                "to": _get_header(headers, "To"),
                "cc": _get_header(headers, "Cc"),
                "date": _get_header(headers, "Date"),
                "body": _extract_body(resp.get("payload")),
                "labelIds": resp.get("labelIds", []),
                "attachments": _extract_attachments(resp.get("payload")),
            }

            return json.dumps(result, indent=2)

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gmail_download_attachment",
        annotations={
            "title": "Download Email Attachment",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gmail_download_attachment(params: DownloadAttachmentInput) -> str:
        """Download an email attachment to disk. Use attachmentId from gmail_get_message response.

        Returns the saved file path and metadata.
        """
        try:
            service = gmail_service()
            output_path = params.save_path or os.path.join("/tmp", params.filename)

            resp = (
                service.users()
                .messages()
                .attachments()
                .get(userId="me", messageId=params.message_id, id=params.attachment_id)
                .execute()
            )

            data = resp.get("data")
            if not data:
                return "Error: Attachment data is empty."

            padded = data + "=" * (4 - len(data) % 4)
            content = base64.urlsafe_b64decode(padded)

            os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
            with open(output_path, "wb") as f:
                f.write(content)

            result = {
                "filePath": output_path,
                "filename": params.filename,
                "size": len(content),
            }

            return json.dumps(result, indent=2)

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gmail_list_labels",
        annotations={
            "title": "List Gmail Labels",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gmail_list_labels() -> str:
        """List all Gmail labels (INBOX, SENT, custom labels). Useful for discovering label IDs to filter messages."""
        try:
            service = gmail_service()
            resp = service.users().labels().list(userId="me").execute()

            labels = [
                {
                    "id": label.get("id"),
                    "name": label.get("name"),
                    "type": label.get("type"),
                }
                for label in resp.get("labels", [])
            ]

            return json.dumps(labels, indent=2)

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gmail_send_message",
        annotations={
            "title": "Send Email",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": True,
        },
    )
    async def gmail_send_message(params: SendMessageInput) -> str:
        """Send an email via Gmail. Constructs and sends an RFC 2822 message."""
        try:
            service = gmail_service()

            raw = _build_raw_message(
                to=params.to,
                subject=params.subject,
                body=params.body,
                cc=params.cc,
                bcc=params.bcc,
                attachments=params.attachments,
            )

            resp = (
                service.users()
                .messages()
                .send(userId="me", body={"raw": raw})
                .execute()
            )

            result = {
                "id": resp.get("id"),
                "threadId": resp.get("threadId"),
                "labelIds": resp.get("labelIds"),
            }

            return json.dumps(result, indent=2)

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gmail_create_draft",
        annotations={
            "title": "Create Email Draft",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": True,
        },
    )
    async def gmail_create_draft(params: CreateDraftInput) -> str:
        """Create a draft email in Gmail. Returns the draft ID. The draft can be reviewed and sent from the Gmail UI."""
        try:
            service = gmail_service()

            raw = _build_raw_message(
                to=params.to,
                subject=params.subject,
                body=params.body,
                cc=params.cc,
                bcc=params.bcc,
                attachments=params.attachments,
            )

            resp = (
                service.users()
                .drafts()
                .create(userId="me", body={"message": {"raw": raw}})
                .execute()
            )

            result = {
                "id": resp.get("id"),
                "messageId": resp.get("message", {}).get("id"),
            }

            return json.dumps(result, indent=2)

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gmail_reply_to_message",
        annotations={
            "title": "Reply to Email",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": True,
        },
    )
    async def gmail_reply_to_message(params: ReplyToMessageInput) -> str:
        """Reply to an existing email message. Preserves threading so the reply appears in the same conversation."""
        try:
            service = gmail_service()

            # Get the original message for threading headers
            original = (
                service.users()
                .messages()
                .get(
                    userId="me",
                    id=params.message_id,
                    format="metadata",
                    metadataHeaders=["Subject", "From", "Message-ID", "References"],
                )
                .execute()
            )

            headers = original.get("payload", {}).get("headers", [])
            original_message_id = _get_header(headers, "Message-ID")
            references = _get_header(headers, "References")
            subject = _get_header(headers, "Subject")
            from_addr = _get_header(headers, "From")

            raw = _build_raw_message(
                to=from_addr,
                subject=subject,
                body=params.body,
                in_reply_to=original_message_id,
                references=f"{references} {original_message_id}" if references else original_message_id,
                thread_subject=subject if subject.startswith("Re:") else f"Re: {subject}",
                attachments=params.attachments,
            )

            resp = (
                service.users()
                .messages()
                .send(
                    userId="me",
                    body={
                        "raw": raw,
                        "threadId": original.get("threadId"),
                    },
                )
                .execute()
            )

            result = {
                "id": resp.get("id"),
                "threadId": resp.get("threadId"),
                "labelIds": resp.get("labelIds"),
            }

            return json.dumps(result, indent=2)

        except Exception as e:
            return handle_error(e)
