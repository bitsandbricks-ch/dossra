"""Provider registry (after Vigildex providers/sdk/registry.py): built-in providers plus installed packages that
expose the entry point group ``dossra.providers`` and are named in DOSSRA_PROVIDER_PACKAGES."""

from __future__ import annotations

import logging
from collections.abc import Collection, Iterable
from importlib.metadata import entry_points

from .base import Provider

log = logging.getLogger(__name__)


class ProviderRegistry:
    def __init__(self) -> None:
        self._by_id: dict[str, type[Provider]] = {}

    def register(self, cls: type[Provider]) -> None:
        cls.validate_class()
        if cls.manifest.id in self._by_id and self._by_id[cls.manifest.id] is not cls:
            raise ValueError(f"provider id {cls.manifest.id!r} registered twice")
        self._by_id[cls.manifest.id] = cls

    def register_all(self, classes: Iterable[type[Provider]]) -> None:
        for c in classes:
            self.register(c)

    def load_entry_points(self, allowed: Collection[str]) -> list[str]:
        failed = []
        for ep in entry_points(group="dossra.providers"):
            if "*" not in allowed and ep.name not in allowed:
                log.warning("provider entry point %s not imported: not in DOSSRA_PROVIDER_PACKAGES", ep.name)
                failed.append(ep.name)
                continue
            try:
                self.register(ep.load())
            except Exception as exc:  # noqa: BLE001 - a broken plugin must not stop Dossra
                log.error("provider entry point %s refused: %s", ep.name, exc)
                failed.append(ep.name)
        return failed

    def get(self, provider_id: str) -> type[Provider]:
        try:
            return self._by_id[provider_id]
        except KeyError:
            raise LookupError(f"no provider {provider_id!r}") from None

    def with_capability(self, contract: str) -> list[type[Provider]]:
        return [c for c in self._by_id.values() if contract in c.manifest.capabilities]

    def all(self) -> list[type[Provider]]:
        return sorted(self._by_id.values(), key=lambda c: c.manifest.id)
