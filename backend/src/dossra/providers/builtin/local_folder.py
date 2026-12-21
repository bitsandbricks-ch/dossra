"""``local.folder``: a folder on the server's own disk. For development, tests and demos; offices use ``smb.share``,
which connects to the NAS with Dossra's own SMB client. Symlinks are not followed; nothing outside the root is read.

Permissions: access comes from Dossra's folder rules (``source_permissions = False``), as for ``smb.share``.
"""

from __future__ import annotations

import asyncio
import fnmatch
import hashlib
import json
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

from pydantic import BaseModel, ConfigDict, Field

from ..sdk import (
    ConfigurationError,
    FileRecord,
    FileSource,
    HealthStatus,
    InvalidData,
    NotFound,
    Page,
    Provider,
    ProviderManifest,
)

# OS and app clutter on Mac and Synology shares.
DEFAULT_EXCLUDES = ("._*", ".DS_Store", "Thumbs.db", "@eaDir", "#recycle", "#snapshot", ".Trashes", ".Spotlight-V100",
                    ".fseventsd", "~$*", ".~lock.*", "*.tmp", ".git")
PAGE_SIZE = 5000
CHUNK = 1024 * 1024  # bytes read at a time when hashing a file


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    root_path: str = Field(description="Ordner im Container, z. B. /nas/Projekte")
    open_url: str | None = Field(None, description="Adresse für den Mac, z. B. smb://nas/Projekte")
    exclude: list[str] = Field(default_factory=list)


class LocalFolderProvider(Provider, FileSource):
    manifest = ProviderManifest(
        id="local.folder", name="Lokaler Ordner (Test)", version="1.0.0", capabilities=["files.source/1"],
        description="Ein Ordner auf dem Server selbst, für Tests und Demos.",
    )
    Settings = Settings

    @property
    def root(self) -> Path:
        return Path(self.ctx.settings.root_path)

    def _skip(self, name: str, rel: str) -> bool:
        pats = DEFAULT_EXCLUDES + tuple(self.ctx.settings.exclude)
        return any(fnmatch.fnmatch(name, p) or fnmatch.fnmatch(rel, p) for p in pats)

    def _open_url(self, rel: str) -> str | None:
        base = self.ctx.settings.open_url
        return f"{base.rstrip('/')}/{quote(rel)}" if base else None

    async def test_connection(self) -> HealthStatus:
        now = datetime.now(UTC)
        if not self.root.is_dir():
            return HealthStatus(ok=False, detail=f"Ordner {self.root} ist nicht erreichbar (NAS nicht verbunden?)",
                                checked_at=now)
        try:
            await asyncio.to_thread(lambda: next(os.scandir(self.root), None))
        except PermissionError:
            return HealthStatus(ok=False, detail=f"Keine Leserechte auf {self.root}", checked_at=now)
        return HealthStatus(ok=True, detail="Freigabe lesbar", checked_at=now)

    def _walk(self, since: datetime | None):
        stack = [self.root]
        while stack:
            d = stack.pop()
            try:
                entries = sorted(os.scandir(d), key=lambda e: e.name)
            except (PermissionError, FileNotFoundError):
                continue  # the NAS account cannot read it: then Dossra does not either
            for e in entries:
                rel = os.path.relpath(e.path, self.root).replace(os.sep, "/")
                if self._skip(e.name, rel):
                    continue
                try:
                    if e.is_symlink():
                        continue
                    if e.is_dir(follow_symlinks=False):
                        stack.append(Path(e.path))
                    elif e.is_file(follow_symlinks=False):
                        st = e.stat(follow_symlinks=False)
                        mtime = datetime.fromtimestamp(st.st_mtime, UTC)
                        if since is None or mtime >= since:
                            yield FileRecord(ref=rel, path=rel, size=st.st_size, modified_at=mtime,
                                             open_url=self._open_url(rel))
                except OSError:
                    continue

    async def list_files(self, cursor: str | None = None, since: datetime | None = None) -> Page[FileRecord]:
        """The cursor is the number of files already returned: the walk is sorted, so it resumes stably."""
        if not self.root.is_dir():
            raise ConfigurationError(f"Ordner {self.root} ist nicht erreichbar")
        skip = int(json.loads(cursor)["n"]) if cursor else 0

        def page() -> tuple[list[FileRecord], bool]:
            items: list[FileRecord] = []
            for i, f in enumerate(self._walk(since)):
                if i < skip:
                    continue
                if len(items) >= PAGE_SIZE:
                    return items, True
                items.append(f)
            return items, False

        items, more = await asyncio.to_thread(page)
        return Page(items=items, next_cursor=json.dumps({"n": skip + len(items)}) if more else None)

    async def list_refs(self) -> AsyncIterator[list[str]]:
        refs = await asyncio.to_thread(lambda: [f.ref for f in self._walk(None)])
        for i in range(0, len(refs), 1000):
            yield refs[i:i + 1000]

    def _safe(self, ref: str) -> Path:
        p = (self.root / ref).resolve()
        if self.root.resolve() not in p.parents:
            raise NotFound("path outside the source")
        return p

    async def read_file(self, ref: str, max_bytes: int) -> bytes:
        p = self._safe(ref)

        def read() -> bytes:
            try:
                if p.stat().st_size > max_bytes:
                    raise InvalidData("Datei zu gross")
                return p.read_bytes()
            except FileNotFoundError:
                raise NotFound(ref) from None

        return await asyncio.to_thread(read)

    async def sha256(self, ref: str, max_bytes: int) -> str:
        p = self._safe(ref)

        def digest() -> str:
            try:
                if p.stat().st_size > max_bytes:
                    raise InvalidData("Datei zu gross")
                h = hashlib.sha256()
                with p.open("rb") as fh:
                    while chunk := fh.read(CHUNK):
                        h.update(chunk)
                return h.hexdigest()
            except FileNotFoundError:
                raise NotFound(ref) from None

        return await asyncio.to_thread(digest)

    async def read_ends(self, ref: str, size: int, n: int) -> tuple[bytes, bytes]:
        p = self._safe(ref)

        def read() -> tuple[bytes, bytes]:
            try:
                with p.open("rb") as fh:
                    if size <= 2 * n:
                        return fh.read(2 * n), b""
                    head = fh.read(n)
                    fh.seek(-n, 2)  # from the end
                    return head, fh.read(n)
            except FileNotFoundError:
                raise NotFound(ref) from None

        return await asyncio.to_thread(read)
