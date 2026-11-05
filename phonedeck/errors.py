"""Errors that are safe to show on the phone."""


class ActionError(Exception):
    """Something the laptop could not do. `code` is a short machine-readable reason
    (failed, bad_request, not_found, confirm_required, forbidden, unavailable, unknown_type)."""

    def __init__(self, message, code="failed"):
        super().__init__(message)
        self.code = code
