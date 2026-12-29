"""Typed exception hierarchy for 20i and Intercom API interactions."""

from __future__ import annotations


class TwentyIError(Exception):
    """Base exception raised by the twentyi SDK."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class TwentyIAuthError(TwentyIError):
    """Raised when the 20i API rejects the Bearer token (HTTP 401/403) or token is missing."""


class TwentyINotFoundError(TwentyIError):
    """Raised when a requested reseller, stack user, or package does not exist (HTTP 404)."""


class TwentyIRateLimitError(TwentyIError):
    """Raised when the 20i API enforces rate limiting (HTTP 429)."""


class TwentyIUpstreamError(TwentyIError):
    """Raised on transient network failures or unexpected 5xx responses from 20i."""


class IntercomBridgeError(TwentyIError):
    """Raised when an Intercom REST API request fails."""
