"""Capability contracts (after Vigildex providers/sdk/capabilities.py). A provider implements one or more.

``files.source/1`` follows the sync semantics of Onyx's connectors (MIT, see NOTICE): a full listing page by page,
an incremental listing since a time, and a cheap listing of refs to detect deletions.
"""

from __future__ import annotations

import hashlib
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

    async def read_ends(self, ref: str, size: int, n: int) -> tuple[bytes, bytes]:
        """The first and the last ``n`` bytes of a file of ``size`` bytes, for video metadata without reading the
        whole video. A file of up to ``2 * n`` bytes comes back whole as ``(content, b"")``.

        Providers that can seek should override this. The default reads the whole file, so it refuses files larger
        than ``2 * n`` with InvalidData (they stay findable by name)."""
        data = await self.read_file(ref, 2 * n)
        return data, b""

    async def sha256(self, ref: str, max_bytes: int) -> str:
        """The SHA-256 hex digest of the file's content, for finding duplicates (System › Doppelte Dateien).

        Providers that can read in pieces should override this so a large file is never held in memory whole. The
        default reads the file with ``read_file`` (InvalidData if it is larger than ``max_bytes``)."""
        return hashlib.sha256(await self.read_file(ref, max_bytes)).hexdigest()


CAPABILITY_BY_CONTRACT: dict[str, type[Capability]] = {c.contract: c for c in (FileSource,)}
