"""Errors shared by document and message workspaces."""


class Conflict(ValueError):
    """State changed or a request no longer matches its intended target."""
