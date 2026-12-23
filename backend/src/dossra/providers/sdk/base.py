"""Provider base class and the context the core hands to it (after Vigildex providers/sdk/base.py)."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from .capabilities import CAPABILITY_BY_CONTRACT, Capability
from .errors import ConfigurationError
from .manifest import ProviderManifest
from .types import HealthStatus


class NoSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProviderContext:
    def __init__(self, *, instance_id: str, settings: BaseModel, secrets: Mapping[str, str] | None = None,
                 logger: logging.Logger | None = None) -> None:
        self.instance_id = instance_id
        self.settings = settings
        self._secrets = dict(secrets or {})
        self.log = logger or logging.getLogger(f"dossra.provider.{instance_id}")

    def secret(self, key: str) -> str:
        v = self._secrets.get(key)
        if not v:
            raise ConfigurationError(f"secret {key!r} is not set")  # source_status.py shows it in German
        return v

    @staticmethod
    def now() -> datetime:
        return datetime.now(UTC)


class Provider:
    manifest: ClassVar[ProviderManifest]
    Settings: ClassVar[type[BaseModel]] = NoSettings

    def __init__(self, ctx: ProviderContext) -> None:
        self.ctx = ctx

    async def test_connection(self) -> HealthStatus:
        return HealthStatus(ok=True, detail="no connection test implemented", checked_at=ProviderContext.now())

    @classmethod
    def implemented_contracts(cls) -> set[str]:
        return {c.contract for c in cls.__mro__
                if isinstance(c, type) and issubclass(c, Capability) and c is not Capability and hasattr(c, "contract")}

    @classmethod
    def validate_class(cls) -> None:
        declared = set(cls.manifest.capabilities)
        unknown = declared - set(CAPABILITY_BY_CONTRACT)
        if unknown:
            raise TypeError(f"{cls.manifest.id}: unknown capabilities {sorted(unknown)}")
        if declared != cls.implemented_contracts():
            raise TypeError(f"{cls.manifest.id}: manifest declares {sorted(declared)} but class implements "
                            f"{sorted(cls.implemented_contracts())}")
        abstract = getattr(cls, "__abstractmethods__", frozenset())
        if abstract:
            raise TypeError(f"{cls.manifest.id}: missing methods {sorted(abstract)}")
