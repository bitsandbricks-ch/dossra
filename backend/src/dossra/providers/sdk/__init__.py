"""Dossra Provider SDK, a reduced port of the Vigildex Provider SDK. Providers import only from here."""

from .base import NoSettings, Provider, ProviderContext
from .capabilities import FileSource
from .errors import (
    AuthenticationError,
    ConfigurationError,
    InvalidData,
    NotFound,
    PermissionDenied,
    ProviderError,
    RateLimited,
    TransientError,
)
from .manifest import ProviderManifest, SecretField
from .registry import ProviderRegistry
from .types import FileRecord, HealthStatus, Page

__all__ = [
    "AuthenticationError", "ConfigurationError", "FileRecord", "FileSource", "HealthStatus", "InvalidData",
    "NoSettings", "NotFound", "Page", "PermissionDenied", "Provider", "ProviderContext", "ProviderError",
    "ProviderManifest", "ProviderRegistry", "RateLimited", "SecretField", "TransientError",
]
