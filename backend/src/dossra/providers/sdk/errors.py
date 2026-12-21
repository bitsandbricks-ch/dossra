"""Ported unchanged from the Vigildex Provider SDK (providers/sdk/errors.py).

Normalised provider errors.

Providers raise these instead of vendor exceptions, so the core can decide on retry, backoff, quarantine or a
manual exception queue without knowing the vendor. Never put secrets or full response bodies in the message.
"""

from __future__ import annotations


class ProviderError(Exception):
    """Base class. ``retryable`` tells the job runner whether a retry can help."""

    retryable: bool = False
    code: str = "provider_error"

    def __init__(self, message: str, *, detail: dict | None = None) -> None:
        super().__init__(message)
        self.detail = detail or {}


class ConfigurationError(ProviderError):
    """Settings or credentials are missing or invalid. A human must fix them."""

    code = "configuration"


class AuthenticationError(ProviderError):
    """The remote system rejected our credentials."""

    code = "authentication"


class PermissionDenied(ProviderError):
    """Authenticated, but not allowed to do this."""

    code = "permission_denied"


class NotFound(ProviderError):
    code = "not_found"


class TransientError(ProviderError):
    """Network error, 5xx, timeout before the request was sent. Safe to retry."""

    retryable = True
    code = "transient"


class RateLimited(TransientError):
    """The remote asked us to slow down. ``retry_after`` in seconds if known."""

    code = "rate_limited"

    def __init__(self, message: str = "rate limited", *, retry_after: float | None = None, detail: dict | None = None) -> None:
        super().__init__(message, detail=detail)
        self.retry_after = retry_after


class AmbiguousOutcome(ProviderError):
    """The request may or may not have taken effect (e.g. timeout after sending a create).

    The core never blindly retries these: it runs the capability's reconcile step first.
    """

    code = "ambiguous"


class InvalidData(ProviderError):
    """The remote returned data that does not fit the contract. Quarantined for review."""

    code = "invalid_data"


class RequestTooLarge(ProviderError):
    """A URL or header we were about to send is over the outbound size limit (``sdk.http.MAX_OUTBOUND_*``). Not
    retried: the same input builds the same request."""

    code = "request_too_large"


class CapabilityNotSupported(ProviderError):
    code = "not_supported"
