"""Shared error handling for Google API calls."""


def handle_error(e: Exception) -> str:
    """Return a user-friendly error string for Google API exceptions."""
    from googleapiclient.errors import HttpError

    if isinstance(e, HttpError):
        status = e.resp.status
        detail = e._get_reason() if hasattr(e, "_get_reason") else str(e)
        if status == 400:
            return f"Error: Bad request. Check your parameters. ({detail})"
        if status == 404:
            return f"Error: Resource not found. Check that the ID is correct. ({detail})"
        if status == 403:
            return f"Error: Permission denied. You may not have access to this resource. ({detail})"
        if status == 429:
            return "Error: Rate limit exceeded. Wait a moment and try again."
        return f"Error: Google API returned {status}. {detail}"
    if isinstance(e, (ValueError, FileNotFoundError)):
        return f"Error: {e}"
    return f"Error: {type(e).__name__}: {e}"
