"""Google Sheets tools for the GSuite MCP server."""

from typing import Optional

from pydantic import BaseModel, Field, ConfigDict

from ..auth import sheets_service, drive_service
from ..errors import handle_error


# ---------------------------------------------------------------------------
# Input models
# ---------------------------------------------------------------------------


class ListSpreadsheetsInput(BaseModel):
    """Input for listing spreadsheets."""
    model_config = ConfigDict(str_strip_whitespace=True)

    page_size: Optional[int] = Field(default=20, description="Number of spreadsheets to return (1-100)", ge=1, le=100)
    page_token: Optional[str] = Field(default=None, description="Token for the next page of results")
    query: Optional[str] = Field(default=None, description="Optional search query to filter spreadsheets by name (e.g. 'Budget 2024')")


class GetSpreadsheetInput(BaseModel):
    """Input for getting spreadsheet metadata."""
    model_config = ConfigDict(str_strip_whitespace=True)

    spreadsheet_id: str = Field(..., description="The Google Sheets spreadsheet ID (from the URL)", min_length=1)


class ReadRangeInput(BaseModel):
    """Input for reading a range of cells."""
    model_config = ConfigDict(str_strip_whitespace=True)

    spreadsheet_id: str = Field(..., description="The Google Sheets spreadsheet ID", min_length=1)
    range: str = Field(..., description="A1 notation range to read (e.g. 'Sheet1!A1:D10', 'Sheet1', 'A1:B5')", min_length=1)
    value_render_option: Optional[str] = Field(
        default="FORMATTED_VALUE",
        description="How values should be rendered: 'FORMATTED_VALUE' (display values), 'UNFORMATTED_VALUE' (raw numbers), or 'FORMULA' (show formulas)",
    )


class BatchReadRangesInput(BaseModel):
    """Input for reading multiple ranges at once."""
    model_config = ConfigDict(str_strip_whitespace=True)

    spreadsheet_id: str = Field(..., description="The Google Sheets spreadsheet ID", min_length=1)
    ranges: list[str] = Field(..., description="List of A1 notation ranges to read (e.g. ['Sheet1!A1:D10', 'Sheet2!A:A'])", min_length=1)
    value_render_option: Optional[str] = Field(default="FORMATTED_VALUE", description="How values should be rendered")


class WriteRangeInput(BaseModel):
    """Input for writing values to a range."""
    model_config = ConfigDict(str_strip_whitespace=True)

    spreadsheet_id: str = Field(..., description="The Google Sheets spreadsheet ID", min_length=1)
    range: str = Field(..., description="A1 notation range to write to (e.g. 'Sheet1!A1:D3')", min_length=1)
    values: list[list] = Field(..., description="2D array of values to write. Each inner list is a row. Example: [['Name', 'Age'], ['Alice', 30], ['Bob', 25]]")
    value_input_option: Optional[str] = Field(
        default="USER_ENTERED",
        description="How input values are interpreted: 'USER_ENTERED' (parsed as if typed, formulas executed) or 'RAW' (stored as-is)",
    )


class AppendRowsInput(BaseModel):
    """Input for appending rows to a sheet."""
    model_config = ConfigDict(str_strip_whitespace=True)

    spreadsheet_id: str = Field(..., description="The Google Sheets spreadsheet ID", min_length=1)
    range: str = Field(..., description="A1 notation of the table to append to (e.g. 'Sheet1!A:E')", min_length=1)
    values: list[list] = Field(..., description="2D array of rows to append. Each inner list is a row.")
    value_input_option: Optional[str] = Field(default="USER_ENTERED", description="How input values are interpreted: 'USER_ENTERED' or 'RAW'")


class CreateSpreadsheetInput(BaseModel):
    """Input for creating a new spreadsheet."""
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(..., description="Title for the new spreadsheet", min_length=1, max_length=500)
    sheet_names: Optional[list[str]] = Field(default=None, description="Names for the sheets/tabs to create. If omitted, a single default 'Sheet1' is created.")


class AddSheetInput(BaseModel):
    """Input for adding a sheet/tab to a spreadsheet."""
    model_config = ConfigDict(str_strip_whitespace=True)

    spreadsheet_id: str = Field(..., description="The Google Sheets spreadsheet ID", min_length=1)
    title: str = Field(..., description="Name for the new sheet/tab", min_length=1, max_length=200)


class DeleteSheetInput(BaseModel):
    """Input for deleting a sheet/tab from a spreadsheet."""
    model_config = ConfigDict(str_strip_whitespace=True)

    spreadsheet_id: str = Field(..., description="The Google Sheets spreadsheet ID", min_length=1)
    sheet_id: int = Field(..., description="The numeric sheet ID (not the name). Use gsheets_get_spreadsheet to find sheet IDs.")


class ClearRangeInput(BaseModel):
    """Input for clearing a range of cells."""
    model_config = ConfigDict(str_strip_whitespace=True)

    spreadsheet_id: str = Field(..., description="The Google Sheets spreadsheet ID", min_length=1)
    range: str = Field(..., description="A1 notation range to clear (e.g. 'Sheet1!A1:D10')", min_length=1)


class FormatCellsInput(BaseModel):
    """Input for formatting cells."""
    model_config = ConfigDict(str_strip_whitespace=True)

    spreadsheet_id: str = Field(..., description="The Google Sheets spreadsheet ID", min_length=1)
    sheet_id: int = Field(..., description="The numeric sheet ID (use gsheets_get_spreadsheet to find it)")
    start_row: int = Field(..., description="Start row index (0-based)", ge=0)
    end_row: int = Field(..., description="End row index (exclusive, 0-based)", ge=1)
    start_column: int = Field(..., description="Start column index (0-based, A=0, B=1, ...)", ge=0)
    end_column: int = Field(..., description="End column index (exclusive, 0-based)", ge=1)
    bold: Optional[bool] = Field(default=None, description="Set bold text")
    italic: Optional[bool] = Field(default=None, description="Set italic text")
    font_size: Optional[int] = Field(default=None, description="Font size in points", ge=1, le=400)
    background_color: Optional[str] = Field(default=None, description="Background color as hex string (e.g. '#FF0000' for red)")
    text_color: Optional[str] = Field(default=None, description="Text color as hex string (e.g. '#000000' for black)")
    number_format: Optional[str] = Field(default=None, description="Number format pattern (e.g. '#,##0.00', '0%', 'yyyy-mm-dd')")
    horizontal_alignment: Optional[str] = Field(default=None, description="Horizontal alignment: 'LEFT', 'CENTER', or 'RIGHT'")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _format_sheet_info(sheet: dict) -> str:
    """Format a single sheet/tab properties dict into a readable line."""
    props = sheet.get("properties", {})
    title = props.get("title", "Untitled")
    sheet_id = props.get("sheetId", "?")
    grid = props.get("gridProperties", {})
    rows = grid.get("rowCount", "?")
    cols = grid.get("columnCount", "?")
    return f"- **{title}** (ID: `{sheet_id}`, {rows} rows x {cols} cols)"


def _format_values_as_markdown(values: list[list], range_name: str) -> str:
    """Format a 2D values array as a Markdown table."""
    if not values:
        return f"*Range `{range_name}` is empty.*"

    max_cols = max(len(row) for row in values)
    padded = [row + [""] * (max_cols - len(row)) for row in values]

    lines = [f"**{range_name}**", ""]
    header = padded[0]
    lines.append("| " + " | ".join(str(c) for c in header) + " |")
    lines.append("| " + " | ".join("---" for _ in header) + " |")

    for row in padded[1:]:
        lines.append("| " + " | ".join(str(c) for c in row) + " |")

    return "\n".join(lines)


def _hex_to_rgb(hex_color: str) -> dict:
    """Convert a hex color string like '#FF0000' to Google Sheets RGB dict (0-1 floats)."""
    hex_color = hex_color.lstrip("#")
    r = int(hex_color[0:2], 16) / 255.0
    g = int(hex_color[2:4], 16) / 255.0
    b = int(hex_color[4:6], 16) / 255.0
    return {"red": r, "green": g, "blue": b}


# ---------------------------------------------------------------------------
# Tool registration
# ---------------------------------------------------------------------------


def register(mcp):
    """Register all Google Sheets tools on the given FastMCP instance."""

    @mcp.tool(
        name="gsheets_list_spreadsheets",
        annotations={
            "title": "List Google Spreadsheets",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gsheets_list_spreadsheets(params: ListSpreadsheetsInput) -> str:
        """List Google Sheets spreadsheets accessible to the authenticated user.

        Uses the Drive API to find files with the Google Sheets MIME type.
        Optionally filter by name with a search query.
        """
        try:
            service = drive_service()

            q = "mimeType = 'application/vnd.google-apps.spreadsheet' and trashed = false"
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
                return "No spreadsheets found."

            lines = ["# Google Spreadsheets", ""]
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
        name="gsheets_get_spreadsheet",
        annotations={
            "title": "Get Spreadsheet Metadata",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gsheets_get_spreadsheet(params: GetSpreadsheetInput) -> str:
        """Get metadata for a spreadsheet including its sheets/tabs, title, and locale.

        Use this to discover sheet names and IDs before reading or writing data.
        """
        try:
            service = sheets_service()
            spreadsheet = (
                service.spreadsheets()
                .get(spreadsheetId=params.spreadsheet_id)
                .execute()
            )

            props = spreadsheet.get("properties", {})
            sheets = spreadsheet.get("sheets", [])

            lines = [
                "# Spreadsheet Details",
                "",
                f"- **Title**: {props.get('title', 'Untitled')}",
                f"- **ID**: `{params.spreadsheet_id}`",
                f"- **Locale**: {props.get('locale', 'unknown')}",
                f"- **Time Zone**: {props.get('timeZone', 'unknown')}",
                f"- **URL**: https://docs.google.com/spreadsheets/d/{params.spreadsheet_id}",
                "",
                f"## Sheets ({len(sheets)} tab{'s' if len(sheets) != 1 else ''})",
                "",
            ]
            for sheet in sheets:
                lines.append(_format_sheet_info(sheet))

            return "\n".join(lines)

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gsheets_read_range",
        annotations={
            "title": "Read Cell Values",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gsheets_read_range(params: ReadRangeInput) -> str:
        """Read values from a range of cells in a Google Sheet.

        Uses A1 notation for the range (e.g. 'Sheet1!A1:D10', 'A1:B5', 'Sheet1').
        """
        try:
            service = sheets_service()
            result = (
                service.spreadsheets()
                .values()
                .get(
                    spreadsheetId=params.spreadsheet_id,
                    range=params.range,
                    valueRenderOption=params.value_render_option,
                )
                .execute()
            )

            values = result.get("values", [])
            actual_range = result.get("range", params.range)

            if not values:
                return f"Range `{actual_range}` is empty."

            return _format_values_as_markdown(values, actual_range)

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gsheets_batch_read_ranges",
        annotations={
            "title": "Read Multiple Ranges",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gsheets_batch_read_ranges(params: BatchReadRangesInput) -> str:
        """Read values from multiple ranges in a single request.

        More efficient than multiple individual reads when you need data from
        several different ranges or sheets.
        """
        try:
            service = sheets_service()
            result = (
                service.spreadsheets()
                .values()
                .batchGet(
                    spreadsheetId=params.spreadsheet_id,
                    ranges=params.ranges,
                    valueRenderOption=params.value_render_option,
                )
                .execute()
            )

            value_ranges = result.get("valueRanges", [])
            if not value_ranges:
                return "No data found in any of the requested ranges."

            sections = []
            for vr in value_ranges:
                range_name = vr.get("range", "Unknown")
                values = vr.get("values", [])
                sections.append(_format_values_as_markdown(values, range_name))

            return "\n\n---\n\n".join(sections)

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gsheets_write_range",
        annotations={
            "title": "Write Cell Values",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gsheets_write_range(params: WriteRangeInput) -> str:
        """Write values to a range of cells in a Google Sheet.

        Overwrites existing cell values in the specified range. Uses A1 notation.
        """
        try:
            service = sheets_service()
            body = {"values": params.values}

            result = (
                service.spreadsheets()
                .values()
                .update(
                    spreadsheetId=params.spreadsheet_id,
                    range=params.range,
                    valueInputOption=params.value_input_option,
                    body=body,
                )
                .execute()
            )

            updated_range = result.get("updatedRange", params.range)
            updated_rows = result.get("updatedRows", 0)
            updated_cols = result.get("updatedColumns", 0)
            updated_cells = result.get("updatedCells", 0)

            return (
                f"Successfully updated `{updated_range}`.\n"
                f"- **Rows**: {updated_rows}\n"
                f"- **Columns**: {updated_cols}\n"
                f"- **Cells**: {updated_cells}"
            )

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gsheets_append_rows",
        annotations={
            "title": "Append Rows",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": True,
        },
    )
    async def gsheets_append_rows(params: AppendRowsInput) -> str:
        """Append rows of data to the end of a table in a Google Sheet.

        Finds the last row of data in the specified range and appends new rows
        below it. Ideal for adding entries to a log or data table.
        """
        try:
            service = sheets_service()
            body = {"values": params.values}

            result = (
                service.spreadsheets()
                .values()
                .append(
                    spreadsheetId=params.spreadsheet_id,
                    range=params.range,
                    valueInputOption=params.value_input_option,
                    insertDataOption="INSERT_ROWS",
                    body=body,
                )
                .execute()
            )

            updates = result.get("updates", {})
            updated_range = updates.get("updatedRange", params.range)
            updated_rows = updates.get("updatedRows", 0)
            updated_cells = updates.get("updatedCells", 0)

            return (
                f"Successfully appended data to `{updated_range}`.\n"
                f"- **Rows appended**: {updated_rows}\n"
                f"- **Cells written**: {updated_cells}"
            )

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gsheets_create_spreadsheet",
        annotations={
            "title": "Create a Spreadsheet",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": True,
        },
    )
    async def gsheets_create_spreadsheet(params: CreateSpreadsheetInput) -> str:
        """Create a new Google Sheets spreadsheet.

        Optionally specify the names of sheets/tabs to include. If omitted,
        a single 'Sheet1' tab is created by default.
        """
        try:
            service = sheets_service()

            body: dict = {"properties": {"title": params.title}}

            if params.sheet_names:
                body["sheets"] = [
                    {"properties": {"title": name}} for name in params.sheet_names
                ]

            spreadsheet = service.spreadsheets().create(body=body).execute()

            sid = spreadsheet.get("spreadsheetId", "")
            url = spreadsheet.get("spreadsheetUrl", f"https://docs.google.com/spreadsheets/d/{sid}")
            sheets = spreadsheet.get("sheets", [])

            lines = [
                "Spreadsheet created successfully.",
                "",
                f"- **Title**: {params.title}",
                f"- **ID**: `{sid}`",
                f"- **URL**: {url}",
                "",
                "## Sheets",
                "",
            ]
            for sheet in sheets:
                lines.append(_format_sheet_info(sheet))

            return "\n".join(lines)

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gsheets_add_sheet",
        annotations={
            "title": "Add a Sheet/Tab",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": True,
        },
    )
    async def gsheets_add_sheet(params: AddSheetInput) -> str:
        """Add a new sheet (tab) to an existing spreadsheet."""
        try:
            service = sheets_service()

            body = {
                "requests": [
                    {"addSheet": {"properties": {"title": params.title}}}
                ]
            }

            result = (
                service.spreadsheets()
                .batchUpdate(spreadsheetId=params.spreadsheet_id, body=body)
                .execute()
            )

            replies = result.get("replies", [{}])
            new_sheet = replies[0].get("addSheet", {}).get("properties", {})

            return (
                f"Sheet added successfully.\n"
                f"- **Title**: {new_sheet.get('title', params.title)}\n"
                f"- **Sheet ID**: `{new_sheet.get('sheetId', '?')}`"
            )

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gsheets_delete_sheet",
        annotations={
            "title": "Delete a Sheet/Tab",
            "readOnlyHint": False,
            "destructiveHint": True,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gsheets_delete_sheet(params: DeleteSheetInput) -> str:
        """Delete a sheet (tab) from a spreadsheet by its numeric sheet ID.

        Use gsheets_get_spreadsheet to find the sheet ID for a given tab name.
        This action cannot be undone.
        """
        try:
            service = sheets_service()

            body = {
                "requests": [
                    {"deleteSheet": {"sheetId": params.sheet_id}}
                ]
            }

            service.spreadsheets().batchUpdate(
                spreadsheetId=params.spreadsheet_id, body=body
            ).execute()

            return f"Sheet with ID `{params.sheet_id}` deleted successfully."

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gsheets_clear_range",
        annotations={
            "title": "Clear Cell Values",
            "readOnlyHint": False,
            "destructiveHint": True,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gsheets_clear_range(params: ClearRangeInput) -> str:
        """Clear all values from a range of cells (formatting is preserved)."""
        try:
            service = sheets_service()

            result = (
                service.spreadsheets()
                .values()
                .clear(
                    spreadsheetId=params.spreadsheet_id,
                    range=params.range,
                    body={},
                )
                .execute()
            )

            cleared = result.get("clearedRange", params.range)
            return f"Cleared values from `{cleared}`."

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gsheets_format_cells",
        annotations={
            "title": "Format Cells",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gsheets_format_cells(params: FormatCellsInput) -> str:
        """Apply formatting to a range of cells (bold, italic, font size, colors, alignment, number format).

        Uses 0-based row and column indices. Use gsheets_get_spreadsheet to find the sheet ID.
        """
        try:
            service = sheets_service()

            cell_format: dict = {}
            fields: list[str] = []

            text_format: dict = {}
            if params.bold is not None:
                text_format["bold"] = params.bold
                fields.append("userEnteredFormat.textFormat.bold")
            if params.italic is not None:
                text_format["italic"] = params.italic
                fields.append("userEnteredFormat.textFormat.italic")
            if params.font_size is not None:
                text_format["fontSize"] = params.font_size
                fields.append("userEnteredFormat.textFormat.fontSize")
            if params.text_color is not None:
                text_format["foregroundColorStyle"] = {"rgbColor": _hex_to_rgb(params.text_color)}
                fields.append("userEnteredFormat.textFormat.foregroundColorStyle")

            if text_format:
                cell_format["textFormat"] = text_format

            if params.background_color is not None:
                cell_format["backgroundColorStyle"] = {"rgbColor": _hex_to_rgb(params.background_color)}
                fields.append("userEnteredFormat.backgroundColorStyle")

            if params.number_format is not None:
                cell_format["numberFormat"] = {"type": "NUMBER", "pattern": params.number_format}
                fields.append("userEnteredFormat.numberFormat")

            if params.horizontal_alignment is not None:
                cell_format["horizontalAlignment"] = params.horizontal_alignment.upper()
                fields.append("userEnteredFormat.horizontalAlignment")

            if not cell_format:
                return "Error: No formatting options specified. Provide at least one of: bold, italic, font_size, background_color, text_color, number_format, horizontal_alignment."

            body = {
                "requests": [
                    {
                        "repeatCell": {
                            "range": {
                                "sheetId": params.sheet_id,
                                "startRowIndex": params.start_row,
                                "endRowIndex": params.end_row,
                                "startColumnIndex": params.start_column,
                                "endColumnIndex": params.end_column,
                            },
                            "cell": {"userEnteredFormat": cell_format},
                            "fields": ", ".join(fields),
                        }
                    }
                ]
            }

            service.spreadsheets().batchUpdate(
                spreadsheetId=params.spreadsheet_id, body=body
            ).execute()

            applied = []
            if params.bold is not None:
                applied.append(f"bold={params.bold}")
            if params.italic is not None:
                applied.append(f"italic={params.italic}")
            if params.font_size is not None:
                applied.append(f"fontSize={params.font_size}")
            if params.background_color is not None:
                applied.append(f"bgColor={params.background_color}")
            if params.text_color is not None:
                applied.append(f"textColor={params.text_color}")
            if params.number_format is not None:
                applied.append(f"numberFormat={params.number_format}")
            if params.horizontal_alignment is not None:
                applied.append(f"align={params.horizontal_alignment}")

            return (
                f"Formatting applied successfully.\n"
                f"- **Range**: rows {params.start_row}-{params.end_row - 1}, columns {params.start_column}-{params.end_column - 1}\n"
                f"- **Formatting**: {', '.join(applied)}"
            )

        except Exception as e:
            return handle_error(e)
