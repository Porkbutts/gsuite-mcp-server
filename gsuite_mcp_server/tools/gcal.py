"""Google Calendar tools for the GSuite MCP server.

Ported from the TypeScript gcal-mcp-server to Python/FastMCP.
Switched from service account auth to OAuth2 (shared credentials).
Dropped gcal_add_calendar (not needed with OAuth2 — user's own calendars are accessible directly).
"""

import re
from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field, ConfigDict

from ..auth import calendar_service
from ..errors import handle_error


# ---------------------------------------------------------------------------
# Input models
# ---------------------------------------------------------------------------


class CreateEventInput(BaseModel):
    """Input for creating a calendar event."""
    model_config = ConfigDict(str_strip_whitespace=True)

    calendar_id: str = Field(..., description="Calendar ID (use gcal_list_calendars to find IDs)", min_length=1)
    summary: str = Field(..., description="Event title/summary (1-1024 characters)", min_length=1, max_length=1024)
    description: Optional[str] = Field(default=None, description="Event description (max 8192 characters)", max_length=8192)
    location: Optional[str] = Field(default=None, description="Event location (e.g., 'Little Tokyo, Los Angeles')", max_length=1024)
    start_time: str = Field(..., description="Start time as ISO8601 timestamp (e.g., '2025-02-15T18:00:00-08:00') or date for all-day events (e.g., '2025-02-15')", min_length=1)
    end_time: str = Field(..., description="End time as ISO8601 timestamp or date. Required for all events.", min_length=1)
    timezone: Optional[str] = Field(default=None, description="Timezone for the event (e.g., 'America/Los_Angeles'). Only needed if start/end times don't include timezone offset.")


class ListEventsInput(BaseModel):
    """Input for listing calendar events."""
    model_config = ConfigDict(str_strip_whitespace=True)

    calendar_id: str = Field(..., description="Calendar ID (use gcal_list_calendars to find IDs)", min_length=1)
    max_results: Optional[int] = Field(default=10, description="Maximum number of events to return (1-250, default: 10)", ge=1, le=250)
    time_min: Optional[str] = Field(default=None, description="Lower bound for event start time as RFC3339 timestamp with timezone (e.g., '2025-02-15T00:00:00Z'). Defaults to now.")
    time_max: Optional[str] = Field(default=None, description="Upper bound for event start time as RFC3339 timestamp with timezone (e.g., '2025-02-16T00:00:00Z').")
    query: Optional[str] = Field(default=None, description="Free text search terms to filter events")


class GetEventInput(BaseModel):
    """Input for getting a single event."""
    model_config = ConfigDict(str_strip_whitespace=True)

    calendar_id: str = Field(..., description="Calendar ID (use gcal_list_calendars to find IDs)", min_length=1)
    event_id: str = Field(..., description="ID of the event to retrieve", min_length=1)


class UpdateEventInput(BaseModel):
    """Input for updating an event."""
    model_config = ConfigDict(str_strip_whitespace=True)

    calendar_id: str = Field(..., description="Calendar ID (use gcal_list_calendars to find IDs)", min_length=1)
    event_id: str = Field(..., description="ID of the event to update", min_length=1)
    summary: Optional[str] = Field(default=None, description="New event title/summary", min_length=1, max_length=1024)
    description: Optional[str] = Field(default=None, description="New event description", max_length=8192)
    location: Optional[str] = Field(default=None, description="New event location", max_length=1024)
    start_time: Optional[str] = Field(default=None, description="New start time (ISO8601 timestamp or date)")
    end_time: Optional[str] = Field(default=None, description="New end time (ISO8601 timestamp or date)")
    timezone: Optional[str] = Field(default=None, description="Timezone for the event")
    status: Optional[str] = Field(default=None, description="New event status: 'confirmed', 'tentative', or 'cancelled'")


class DeleteEventInput(BaseModel):
    """Input for deleting an event."""
    model_config = ConfigDict(str_strip_whitespace=True)

    calendar_id: str = Field(..., description="Calendar ID (use gcal_list_calendars to find IDs)", min_length=1)
    event_id: str = Field(..., description="ID of the event to delete", min_length=1)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _is_date_only(date_str: str) -> bool:
    """Check if a datetime string is a date-only format (YYYY-MM-DD)."""
    return bool(re.match(r"^\d{4}-\d{2}-\d{2}$", date_str))


def _format_event(event: dict) -> str:
    """Format a calendar event dict into a readable Markdown block."""
    lines = []
    lines.append(f"## {event.get('summary', '(No title)')}")
    lines.append(f"- **ID**: {event.get('id')}")

    if event.get("status"):
        lines.append(f"- **Status**: {event['status']}")

    start = event.get("start", {})
    end = event.get("end", {})

    if start.get("date"):
        lines.append(f"- **Date**: {start['date']}")
        if end.get("date"):
            lines.append(f"- **End Date**: {end['date']}")
    elif start.get("dateTime"):
        lines.append(f"- **Start**: {start['dateTime']}")
        if end.get("dateTime"):
            lines.append(f"- **End**: {end['dateTime']}")

    if event.get("location"):
        lines.append(f"- **Location**: {event['location']}")

    if event.get("description"):
        desc = event["description"]
        if len(desc) > 200:
            desc = desc[:200] + "..."
        lines.append(f"- **Description**: {desc}")

    if event.get("htmlLink"):
        lines.append(f"- **Link**: {event['htmlLink']}")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Tool registration
# ---------------------------------------------------------------------------


def register(mcp):
    """Register all Google Calendar tools on the given FastMCP instance."""

    @mcp.tool(
        name="gcal_list_calendars",
        annotations={
            "title": "List Google Calendars",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gcal_list_calendars() -> str:
        """List all calendars accessible by the authenticated user.

        Returns each calendar's ID, name, description, access role, and timezone.
        Use the calendar ID from the results to target a specific calendar in other tools.
        """
        try:
            service = calendar_service()

            resp = service.calendarList().list().execute()
            calendars = resp.get("items", [])

            if not calendars:
                return "No calendars found."

            sections = []
            for cal in calendars:
                lines = []
                lines.append(f"## {cal.get('summary', '(No name)')}")
                lines.append(f"- **ID**: {cal.get('id')}")
                if cal.get("description"):
                    lines.append(f"- **Description**: {cal['description']}")
                lines.append(f"- **Access Role**: {cal.get('accessRole')}")
                if cal.get("timeZone"):
                    lines.append(f"- **Timezone**: {cal['timeZone']}")
                if cal.get("primary"):
                    lines.append("- **Primary**: Yes")
                sections.append("\n".join(lines))

            formatted = "\n\n---\n\n".join(sections)
            return f"# Accessible Calendars ({len(calendars)})\n\n{formatted}"

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gcal_create_event",
        annotations={
            "title": "Create Google Calendar Event",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": True,
        },
    )
    async def gcal_create_event(params: CreateEventInput) -> str:
        """Create a new event on a Google Calendar.

        For timed events:
        - Provide start_time and end_time as ISO8601 timestamps (e.g., '2025-02-15T18:00:00-08:00')
        - Include timezone offset in the timestamp OR provide the timezone parameter

        For all-day events:
        - Provide start_time and end_time as dates (e.g., '2025-02-15')
        - End date should be the day AFTER the last day of the event (exclusive)

        Returns the created event details including its ID and link.
        """
        try:
            service = calendar_service()

            event_body: dict = {"summary": params.summary}

            if params.description:
                event_body["description"] = params.description
            if params.location:
                event_body["location"] = params.location

            if _is_date_only(params.start_time):
                event_body["start"] = {"date": params.start_time}
                event_body["end"] = {"date": params.end_time}
            else:
                event_body["start"] = {
                    "dateTime": params.start_time,
                    "timeZone": params.timezone,
                }
                event_body["end"] = {
                    "dateTime": params.end_time,
                    "timeZone": params.timezone,
                }

            resp = (
                service.events()
                .insert(calendarId=params.calendar_id, body=event_body)
                .execute()
            )

            return f"# Event Created Successfully\n\n{_format_event(resp)}"

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gcal_list_events",
        annotations={
            "title": "List Google Calendar Events",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gcal_list_events(params: ListEventsInput) -> str:
        """List upcoming events from a Google Calendar.

        Returns events sorted by start time, with details including event ID,
        title, description, start and end times, location, and link.

        By default, returns upcoming events starting from now.
        """
        try:
            service = calendar_service()

            time_min = params.time_min or datetime.now(timezone.utc).isoformat()

            resp = (
                service.events()
                .list(
                    calendarId=params.calendar_id,
                    maxResults=params.max_results,
                    timeMin=time_min,
                    timeMax=params.time_max,
                    q=params.query,
                    singleEvents=True,
                    orderBy="startTime",
                )
                .execute()
            )

            events = resp.get("items", [])

            if not events:
                return "No upcoming events found."

            formatted = "\n\n---\n\n".join(_format_event(e) for e in events)
            return f"# Calendar Events ({len(events)})\n\n{formatted}"

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gcal_get_event",
        annotations={
            "title": "Get Google Calendar Event",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gcal_get_event(params: GetEventInput) -> str:
        """Get details of a specific calendar event by its ID.

        Returns complete event information including title, description,
        times, location, and link.
        """
        try:
            service = calendar_service()

            resp = (
                service.events()
                .get(calendarId=params.calendar_id, eventId=params.event_id)
                .execute()
            )

            return f"# Event Details\n\n{_format_event(resp)}"

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gcal_update_event",
        annotations={
            "title": "Update Google Calendar Event",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gcal_update_event(params: UpdateEventInput) -> str:
        """Update an existing calendar event.

        Can modify: title, description, location, start/end times, status.
        To cancel an event: set status to "cancelled".
        Only provide the fields you want to change. Existing values for
        unprovided fields will be preserved.
        """
        try:
            service = calendar_service()

            existing = (
                service.events()
                .get(calendarId=params.calendar_id, eventId=params.event_id)
                .execute()
            )

            event_body = dict(existing)

            if params.summary is not None:
                event_body["summary"] = params.summary
            if params.description is not None:
                event_body["description"] = params.description
            if params.location is not None:
                event_body["location"] = params.location
            if params.status is not None:
                event_body["status"] = params.status

            if params.start_time:
                if _is_date_only(params.start_time):
                    event_body["start"] = {"date": params.start_time}
                else:
                    event_body["start"] = {
                        "dateTime": params.start_time,
                        "timeZone": params.timezone or existing.get("start", {}).get("timeZone"),
                    }

            if params.end_time:
                if _is_date_only(params.end_time):
                    event_body["end"] = {"date": params.end_time}
                else:
                    event_body["end"] = {
                        "dateTime": params.end_time,
                        "timeZone": params.timezone or existing.get("end", {}).get("timeZone"),
                    }

            resp = (
                service.events()
                .update(
                    calendarId=params.calendar_id,
                    eventId=params.event_id,
                    body=event_body,
                )
                .execute()
            )

            return f"# Event Updated Successfully\n\n{_format_event(resp)}"

        except Exception as e:
            return handle_error(e)

    @mcp.tool(
        name="gcal_delete_event",
        annotations={
            "title": "Delete Google Calendar Event",
            "readOnlyHint": False,
            "destructiveHint": True,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    )
    async def gcal_delete_event(params: DeleteEventInput) -> str:
        """Delete an event from the calendar.

        This action is irreversible. The event will be permanently removed.
        """
        try:
            service = calendar_service()

            service.events().delete(
                calendarId=params.calendar_id, eventId=params.event_id
            ).execute()

            return f"Event {params.event_id} has been deleted successfully."

        except Exception as e:
            return handle_error(e)
