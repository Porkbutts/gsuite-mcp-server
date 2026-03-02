"""Google Docs tools for the GSuite MCP server."""

from typing import Optional

from pydantic import BaseModel, Field, ConfigDict

from ..auth import docs_service, drive_service
from ..errors import handle_error


# ---------------------------------------------------------------------------
# Input models
# ---------------------------------------------------------------------------


class ListDocumentsInput(BaseModel):
    """Input for listing documents."""
    model_config = ConfigDict(str_strip_whitespace=True)

    page_size: Optional[int] = Field(default=20, description="Number of documents to return (1-100)", ge=1, le=100)
    page_token: Optional[str] = Field(default=None, description="Token for the next page of results")
    query: Optional[str] = Field(default=None, description="Optional search query to filter documents by name (e.g. 'Meeting Notes')")


class GetDocumentInput(BaseModel):
    """Input for getting document metadata."""
    model_config = ConfigDict(str_strip_whitespace=True)

    document_id: str = Field(..., description="The Google Docs document ID (from the URL)", min_length=1)


class ReadDocumentInput(BaseModel):
    """Input for reading document text content."""
    model_config = ConfigDict(str_strip_whitespace=True)

    document_id: str = Field(..., description="The Google Docs document ID", min_length=1)


class CreateDocumentInput(BaseModel):
    """Input for creating a new document."""
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(..., description="Title for the new document", min_length=1, max_length=500)
    body_text: Optional[str] = Field(default=None, description="Optional initial text content to insert into the document body")


class InsertTextInput(BaseModel):
    """Input for inserting text."""
    model_config = ConfigDict(str_strip_whitespace=True)

    document_id: str = Field(..., description="The Google Docs document ID", min_length=1)
    text: str = Field(..., description="The text to insert", min_length=1)
    index: int = Field(..., description="The 1-based character index where text will be inserted. Use 1 to insert at the very beginning of the document body.", ge=1)
    segment_id: Optional[str] = Field(default=None, description="Segment ID for headers/footers. Omit or use empty string for the main document body.")


class ReplaceTextInput(BaseModel):
    """Input for find-and-replace."""
    model_config = ConfigDict(str_strip_whitespace=True)

    document_id: str = Field(..., description="The Google Docs document ID", min_length=1)
    find_text: str = Field(..., description="The text to search for", min_length=1)
    replace_text: str = Field(..., description="The replacement text")
    match_case: Optional[bool] = Field(default=True, description="Whether the search is case-sensitive")


class DeleteContentInput(BaseModel):
    """Input for deleting content."""
    model_config = ConfigDict(str_strip_whitespace=True)

    document_id: str = Field(..., description="The Google Docs document ID", min_length=1)
    start_index: int = Field(..., description="Start index of content to delete (1-based)", ge=1)
    end_index: int = Field(..., description="End index of content to delete (exclusive, 1-based)", ge=2)
    segment_id: Optional[str] = Field(default=None, description="Segment ID for headers/footers. Omit for the main body.")


class FormatTextInput(BaseModel):
    """Input for formatting text."""
    model_config = ConfigDict(str_strip_whitespace=True)

    document_id: str = Field(..., description="The Google Docs document ID", min_length=1)
    start_index: int = Field(..., description="Start index of text to format (1-based)", ge=1)
    end_index: int = Field(..., description="End index of text to format (exclusive, 1-based)", ge=2)
    bold: Optional[bool] = Field(default=None, description="Set bold")
    italic: Optional[bool] = Field(default=None, description="Set italic")
    underline: Optional[bool] = Field(default=None, description="Set underline")
    strikethrough: Optional[bool] = Field(default=None, description="Set strikethrough")
    font_size: Optional[int] = Field(default=None, description="Font size in points", ge=1, le=400)
    font_family: Optional[str] = Field(default=None, description="Font family name (e.g. 'Arial', 'Times New Roman', 'Courier New')")
    foreground_color: Optional[str] = Field(default=None, description="Text color as hex string (e.g. '#FF0000' for red)")
    background_color: Optional[str] = Field(default=None, description="Text highlight/background color as hex string")
    link_url: Optional[str] = Field(default=None, description="URL to link the text to. Use empty string to remove an existing link.")


class FormatParagraphInput(BaseModel):
    """Input for formatting paragraphs."""
    model_config = ConfigDict(str_strip_whitespace=True)

    document_id: str = Field(..., description="The Google Docs document ID", min_length=1)
    start_index: int = Field(..., description="Start index of the paragraph range (1-based)", ge=1)
    end_index: int = Field(..., description="End index of the paragraph range (exclusive, 1-based)", ge=2)
    named_style: Optional[str] = Field(
        default=None,
        description="Named paragraph style: 'NORMAL_TEXT', 'TITLE', 'SUBTITLE', 'HEADING_1' through 'HEADING_6'",
    )
    alignment: Optional[str] = Field(default=None, description="Text alignment: 'START', 'CENTER', 'END', or 'JUSTIFIED'")
    line_spacing: Optional[int] = Field(default=None, description="Line spacing as percentage (100 = single, 150 = 1.5, 200 = double)", ge=50, le=500)
    space_above_pt: Optional[float] = Field(default=None, description="Space above paragraph in points", ge=0)
    space_below_pt: Optional[float] = Field(default=None, description="Space below paragraph in points", ge=0)


class InsertTableInput(BaseModel):
    """Input for inserting a table."""
    model_config = ConfigDict(str_strip_whitespace=True)

    document_id: str = Field(..., description="The Google Docs document ID", min_length=1)
    rows: int = Field(..., description="Number of rows", ge=1, le=100)
    columns: int = Field(..., description="Number of columns", ge=1, le=26)
    index: Optional[int] = Field(default=None, description="Insert position (1-based index). If omitted, the table is appended at the end of the document.")


class InsertImageInput(BaseModel):
    """Input for inserting an inline image."""
    model_config = ConfigDict(str_strip_whitespace=True)

    document_id: str = Field(..., description="The Google Docs document ID", min_length=1)
    image_url: str = Field(..., description="Public URL of the image to insert", min_length=1)
    index: int = Field(..., description="Insert position (1-based index)", ge=1)
    width_pt: Optional[float] = Field(default=None, description="Image width in points (72 points = 1 inch)", ge=1)
    height_pt: Optional[float] = Field(default=None, description="Image height in points", ge=1)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _hex_to_rgb(hex_color: str) -> dict:
    """Convert a hex color string like '#FF0000' to Google Docs RGB dict (0-1 floats)."""
    hex_color = hex_color.lstrip("#")
    r = int(hex_color[0:2], 16) / 255.0
    g = int(hex_color[2:4], 16) / 255.0
    b = int(hex_color[4:6], 16) / 255.0
    return {"red": r, "green": g, "blue": b}


def _read_structural_elements(elements: list) -> str:
    """Recursively extract plain text from document structural elements."""
    text = ""
    for element in elements:
        if "paragraph" in element:
            for pe in element["paragraph"].get("elements", []):
                text_run = pe.get("textRun")
                if text_run:
                    text += text_run.get("content", "")
        elif "table" in element:
            for row in element["table"].get("tableRows", []):
                cells = []
                for cell in row.get("tableCells", []):
                    cell_text = _read_structural_elements(cell.get("content", []))
                    cells.append(cell_text.strip())
                text += " | ".join(cells) + "\n"
            text += "\n"
        elif "tableOfContents" in element:
            text += _read_structural_elements(
                element["tableOfContents"].get("content", [])
            )
    return text


def _get_document_end_index(doc: dict) -> int:
    """Get the last valid content index in the document body."""
    body = doc.get("body", {})
    content = body.get("content", [])
    if content:
        return content[-1].get("endIndex", 1) - 1
    return 1


# ---------------------------------------------------------------------------
# Tool registration
# ---------------------------------------------------------------------------


def register(mcp):
    """Register all Google Docs tools on the given FastMCP instance."""

    @mcp.tool(
        name="gdocs_list_documents",
        annotations={
            "title": "List Google Documents",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gdocs_list_documents(params: ListDocumentsInput) -> str:
        """List Google Docs documents accessible to the authenticated user.

        Uses the Drive API to find files with the Google Docs MIME type.
        Optionally filter by name with a search query.
        """
        try:
            service = drive_service()

            q = "mimeType = 'application/vnd.google-apps.document' and trashed = false"
            if params.query:
                escaped = params.query.replace("\\", "\\\\").replace("'", "\\'")
                q += f" and name contains '{escaped}'"

            resp = (
                service.files()
                .list(
                    q=q,
                    pageSize=params.page_size,
                    pageToken=params.page_token,
                    orderBy="modifiedTime desc",
                    fields="nextPageToken, files(id, name, modifiedTime, owners, webViewLink)",
                )
                .execute()
            )

            files = resp.get("files", [])
            if not files:
                return "No documents found."

            lines = ["# Google Documents", ""]
            for f in files:
                owners = ", ".join(
                    o.get("displayName", o.get("emailAddress", "?"))
                    for o in f.get("owners", [])
                )
                lines.append(f"### {f.get('name', 'Untitled')}")
                lines.append(f"- **ID**: `{f.get('id')}`")
                if f.get("modifiedTime"):
                    lines.append(f"- **Modified**: {f['modifiedTime']}")
                if owners:
                    lines.append(f"- **Owner**: {owners}")
                if f.get("webViewLink"):
                    lines.append(f"- **Link**: {f['webViewLink']}")
                lines.append("")

            next_token = resp.get("nextPageToken")
            if next_token:
                lines.append(f"---\n*More results available.* Use `page_token`: `{next_token}`")

            return "\n".join(lines)

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gdocs_get_document",
        annotations={
            "title": "Get Document Metadata",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gdocs_get_document(params: GetDocumentInput) -> str:
        """Get metadata for a document including title, revision, headers, footers, and named styles.

        This returns structural information about the document, not the full text content.
        Use gdocs_read_document to read the text content.
        """
        try:
            service = docs_service()
            doc = service.documents().get(documentId=params.document_id).execute()

            props = doc
            body = doc.get("body", {})
            content = body.get("content", [])
            end_index = _get_document_end_index(doc)

            lines = [
                "# Document Details",
                "",
                f"- **Title**: {props.get('title', 'Untitled')}",
                f"- **ID**: `{params.document_id}`",
                f"- **Revision ID**: `{props.get('revisionId', '?')}`",
                f"- **Content elements**: {len(content)}",
                f"- **End index**: {end_index}",
                f"- **URL**: https://docs.google.com/document/d/{params.document_id}",
            ]

            headers = doc.get("headers", {})
            if headers:
                lines.append("")
                lines.append(f"## Headers ({len(headers)})")
                for hid in headers:
                    lines.append(f"- Header ID: `{hid}`")

            footers = doc.get("footers", {})
            if footers:
                lines.append("")
                lines.append(f"## Footers ({len(footers)})")
                for fid in footers:
                    lines.append(f"- Footer ID: `{fid}`")

            lists = doc.get("lists", {})
            if lists:
                lines.append("")
                lines.append(f"## Lists ({len(lists)})")
                for lid in lists:
                    lines.append(f"- List ID: `{lid}`")

            named_ranges = doc.get("namedRanges", {})
            if named_ranges:
                lines.append("")
                lines.append(f"## Named Ranges ({len(named_ranges)})")
                for name, nr in named_ranges.items():
                    lines.append(f"- **{name}**: {len(nr.get('namedRanges', []))} range(s)")

            return "\n".join(lines)

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gdocs_read_document",
        annotations={
            "title": "Read Document Text",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gdocs_read_document(params: ReadDocumentInput) -> str:
        """Read the full text content of a Google Docs document.

        Extracts plain text from all paragraphs and tables in the document body.
        Tables are rendered with pipe-separated columns.
        """
        try:
            service = docs_service()
            doc = service.documents().get(documentId=params.document_id).execute()

            title = doc.get("title", "Untitled")
            body = doc.get("body", {})
            content = body.get("content", [])

            text = _read_structural_elements(content)

            lines = [
                f"# {title}",
                "",
                text.rstrip(),
            ]

            return "\n".join(lines)

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gdocs_create_document",
        annotations={
            "title": "Create a Document",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": True,
        },
    )
    async def gdocs_create_document(params: CreateDocumentInput) -> str:
        """Create a new Google Docs document.

        Optionally provide initial body text to insert into the document.
        """
        try:
            service = docs_service()

            doc = service.documents().create(body={"title": params.title}).execute()
            doc_id = doc.get("documentId", "")

            if params.body_text:
                service.documents().batchUpdate(
                    documentId=doc_id,
                    body={
                        "requests": [
                            {
                                "insertText": {
                                    "location": {"index": 1},
                                    "text": params.body_text,
                                }
                            }
                        ]
                    },
                ).execute()

            url = f"https://docs.google.com/document/d/{doc_id}"

            return (
                f"Document created successfully.\n\n"
                f"- **Title**: {params.title}\n"
                f"- **ID**: `{doc_id}`\n"
                f"- **URL**: {url}"
            )

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gdocs_insert_text",
        annotations={
            "title": "Insert Text",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": True,
        },
    )
    async def gdocs_insert_text(params: InsertTextInput) -> str:
        """Insert text at a specific position in a Google Docs document.

        The index is 1-based. Use 1 to insert at the very beginning. Use
        gdocs_get_document to find the document's end index for appending.

        When making multiple insertions, insert from highest index to lowest
        to avoid index shifts.
        """
        try:
            service = docs_service()

            location: dict = {"index": params.index}
            if params.segment_id:
                location["segmentId"] = params.segment_id

            service.documents().batchUpdate(
                documentId=params.document_id,
                body={
                    "requests": [
                        {
                            "insertText": {
                                "location": location,
                                "text": params.text,
                            }
                        }
                    ]
                },
            ).execute()

            preview = params.text[:80] + ("..." if len(params.text) > 80 else "")
            return (
                f"Text inserted at index {params.index}.\n"
                f"- **Characters inserted**: {len(params.text)}\n"
                f"- **Preview**: {preview!r}"
            )

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gdocs_replace_text",
        annotations={
            "title": "Find and Replace Text",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gdocs_replace_text(params: ReplaceTextInput) -> str:
        """Find and replace all occurrences of a text string in the document.

        Searches the entire document (body, headers, footers, footnotes).
        Useful for template placeholder replacement (e.g. '{{NAME}}' -> 'Alice').
        """
        try:
            service = docs_service()

            result = service.documents().batchUpdate(
                documentId=params.document_id,
                body={
                    "requests": [
                        {
                            "replaceAllText": {
                                "containsText": {
                                    "text": params.find_text,
                                    "matchCase": params.match_case,
                                },
                                "replaceText": params.replace_text,
                            }
                        }
                    ]
                },
            ).execute()

            replies = result.get("replies", [{}])
            occurrences = replies[0].get("replaceAllText", {}).get("occurrencesChanged", 0)

            return (
                f"Replace completed.\n"
                f"- **Find**: {params.find_text!r}\n"
                f"- **Replace**: {params.replace_text!r}\n"
                f"- **Occurrences replaced**: {occurrences}"
            )

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gdocs_delete_content",
        annotations={
            "title": "Delete Content",
            "readOnlyHint": False,
            "destructiveHint": True,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gdocs_delete_content(params: DeleteContentInput) -> str:
        """Delete content within a range of indices in the document.

        Removes text, images, and other content between start_index and end_index.
        Use gdocs_read_document and gdocs_get_document to find the correct indices.
        """
        try:
            service = docs_service()

            range_spec: dict = {
                "startIndex": params.start_index,
                "endIndex": params.end_index,
            }
            if params.segment_id:
                range_spec["segmentId"] = params.segment_id

            service.documents().batchUpdate(
                documentId=params.document_id,
                body={
                    "requests": [
                        {"deleteContentRange": {"range": range_spec}}
                    ]
                },
            ).execute()

            return f"Deleted content from index {params.start_index} to {params.end_index}."

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gdocs_format_text",
        annotations={
            "title": "Format Text Style",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gdocs_format_text(params: FormatTextInput) -> str:
        """Apply character formatting to a range of text (bold, italic, underline, font, colors, links).

        Only the formatting options you specify will be changed; others remain untouched.
        """
        try:
            service = docs_service()

            text_style: dict = {}
            fields: list[str] = []

            if params.bold is not None:
                text_style["bold"] = params.bold
                fields.append("bold")
            if params.italic is not None:
                text_style["italic"] = params.italic
                fields.append("italic")
            if params.underline is not None:
                text_style["underline"] = params.underline
                fields.append("underline")
            if params.strikethrough is not None:
                text_style["strikethrough"] = params.strikethrough
                fields.append("strikethrough")
            if params.font_size is not None:
                text_style["fontSize"] = {"magnitude": params.font_size, "unit": "PT"}
                fields.append("fontSize")
            if params.font_family is not None:
                text_style["weightedFontFamily"] = {"fontFamily": params.font_family}
                fields.append("weightedFontFamily")
            if params.foreground_color is not None:
                text_style["foregroundColor"] = {"color": {"rgbColor": _hex_to_rgb(params.foreground_color)}}
                fields.append("foregroundColor")
            if params.background_color is not None:
                text_style["backgroundColor"] = {"color": {"rgbColor": _hex_to_rgb(params.background_color)}}
                fields.append("backgroundColor")
            if params.link_url is not None:
                if params.link_url:
                    text_style["link"] = {"url": params.link_url}
                else:
                    text_style["link"] = {}
                fields.append("link")

            if not fields:
                return "Error: No formatting options specified. Provide at least one of: bold, italic, underline, strikethrough, font_size, font_family, foreground_color, background_color, link_url."

            service.documents().batchUpdate(
                documentId=params.document_id,
                body={
                    "requests": [
                        {
                            "updateTextStyle": {
                                "range": {
                                    "startIndex": params.start_index,
                                    "endIndex": params.end_index,
                                },
                                "textStyle": text_style,
                                "fields": ",".join(fields),
                            }
                        }
                    ]
                },
            ).execute()

            return (
                f"Text formatting applied to indices {params.start_index}-{params.end_index}.\n"
                f"- **Fields updated**: {', '.join(fields)}"
            )

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gdocs_format_paragraph",
        annotations={
            "title": "Format Paragraph Style",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gdocs_format_paragraph(params: FormatParagraphInput) -> str:
        """Apply paragraph-level formatting (heading style, alignment, spacing).

        The range should cover the paragraph(s) you want to format. Named styles
        include 'NORMAL_TEXT', 'TITLE', 'SUBTITLE', 'HEADING_1' through 'HEADING_6'.
        """
        try:
            service = docs_service()

            paragraph_style: dict = {}
            fields: list[str] = []

            if params.named_style is not None:
                paragraph_style["namedStyleType"] = params.named_style
                fields.append("namedStyleType")
            if params.alignment is not None:
                paragraph_style["alignment"] = params.alignment.upper()
                fields.append("alignment")
            if params.line_spacing is not None:
                paragraph_style["lineSpacing"] = params.line_spacing
                fields.append("lineSpacing")
            if params.space_above_pt is not None:
                paragraph_style["spaceAbove"] = {"magnitude": params.space_above_pt, "unit": "PT"}
                fields.append("spaceAbove")
            if params.space_below_pt is not None:
                paragraph_style["spaceBelow"] = {"magnitude": params.space_below_pt, "unit": "PT"}
                fields.append("spaceBelow")

            if not fields:
                return "Error: No formatting options specified. Provide at least one of: named_style, alignment, line_spacing, space_above_pt, space_below_pt."

            service.documents().batchUpdate(
                documentId=params.document_id,
                body={
                    "requests": [
                        {
                            "updateParagraphStyle": {
                                "range": {
                                    "startIndex": params.start_index,
                                    "endIndex": params.end_index,
                                },
                                "paragraphStyle": paragraph_style,
                                "fields": ",".join(fields),
                            }
                        }
                    ]
                },
            ).execute()

            return (
                f"Paragraph formatting applied to indices {params.start_index}-{params.end_index}.\n"
                f"- **Fields updated**: {', '.join(fields)}"
            )

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gdocs_insert_table",
        annotations={
            "title": "Insert a Table",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": True,
        },
    )
    async def gdocs_insert_table(params: InsertTableInput) -> str:
        """Insert an empty table into the document.

        If index is provided, the table is inserted at that position.
        Otherwise, it is appended at the end of the document body.

        After inserting the table, use gdocs_get_document and gdocs_read_document
        to find the cell indices, then use gdocs_insert_text to write into cells.
        """
        try:
            service = docs_service()

            request: dict = {
                "rows": params.rows,
                "columns": params.columns,
            }

            if params.index is not None:
                request["location"] = {"index": params.index}
            else:
                request["endOfSegmentLocation"] = {"segmentId": ""}

            service.documents().batchUpdate(
                documentId=params.document_id,
                body={"requests": [{"insertTable": request}]},
            ).execute()

            location = f"at index {params.index}" if params.index else "at end of document"
            return (
                f"Table inserted {location}.\n"
                f"- **Size**: {params.rows} rows x {params.columns} columns"
            )

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gdocs_insert_image",
        annotations={
            "title": "Insert an Inline Image",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": True,
        },
    )
    async def gdocs_insert_image(params: InsertImageInput) -> str:
        """Insert an inline image from a public URL into the document.

        The image URL must be publicly accessible. Optionally specify
        width and height in points (72 points = 1 inch).
        """
        try:
            service = docs_service()

            request: dict = {
                "uri": params.image_url,
                "location": {"index": params.index},
            }

            if params.width_pt is not None and params.height_pt is not None:
                request["objectSize"] = {
                    "width": {"magnitude": params.width_pt, "unit": "PT"},
                    "height": {"magnitude": params.height_pt, "unit": "PT"},
                }

            service.documents().batchUpdate(
                documentId=params.document_id,
                body={"requests": [{"insertInlineImage": request}]},
            ).execute()

            size_info = ""
            if params.width_pt and params.height_pt:
                size_info = f"\n- **Size**: {params.width_pt}pt x {params.height_pt}pt"

            return (
                f"Image inserted at index {params.index}.{size_info}\n"
                f"- **URL**: {params.image_url}"
            )

        except Exception as e:
            return handle_error(e)
