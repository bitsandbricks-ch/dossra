"""Builds provider instances from ``source`` rows (after Vigildex modules/providers/runtime.py). Everything a
provider needs (server, share, account, password) comes from the row, so sources are added at runtime without
touching the container."""

from __future__ import annotations

import os
from functools import lru_cache

from ..core.crypto import open_sealed
from .builtin import BUILTIN
from .sdk import Provider, ProviderContext, ProviderRegistry


@lru_cache
def registry() -> ProviderRegistry:
    reg = ProviderRegistry()
    reg.register_all(BUILTIN)
    allowed = [p.strip() for p in os.environ.get("DOSSRA_PROVIDER_PACKAGES", "").split(",") if p.strip()]
    if allowed:
        reg.load_entry_points(allowed)
    return reg


def instance(source) -> Provider:
    cls = registry().get(source.provider_id)
    settings = cls.Settings.model_validate(source.settings or {})
    secrets = open_sealed(source.secrets_enc, f"source:{source.id}")
    return cls(ProviderContext(instance_id=str(source.id), settings=settings, secrets=secrets))
