"""Capability contracts (after Vigildex providers/sdk/capabilities.py). A provider implements one or more.

``files.source/1`` follows the sync semantics of Onyx's connectors (MIT, see NOTICE): a full listing page by page,
an incremental listing since a time, and a cheap listing of refs to detect deletions.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from datetime import datetime
from typing import ClassVar

from .types import FileRecord, Page


class Capability(ABC):
    contract: ClassVar[str]


class FileSource(Capability):
    """Files from a share, drive or cloud storage. Read-only: a provider never writes to the source."""

    contract = "files.source/1"

    @abstractmethod
    async def list_files(self, cursor: str | None = None, since: datetime | None = None) -> Page[FileRecord]:
        """All files (``since`` None) or those changed since ``since``, page by page."""

    @abstractmethod
    async def list_refs(self) -> AsyncIterator[list[str]]:
        """Every ref that exists now, in batches, to detect deletions."""

    @abstractmethod
    async def read_file(self, ref: str, max_bytes: int) -> bytes:
        """The file's content. Raise NotFound if it is gone, InvalidData if it is larger than ``max_bytes``."""


CAPABILITY_BY_CONTRACT: dict[str, type[Capability]] = {c.contract: c for c in (FileSource,)}
