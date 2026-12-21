"""``smb.share``: a NAS share read over SMB 2/3 by Dossra's own client (smbprotocol, MIT), with a read-only NAS
account. Nothing is mounted into the container; Dossra never writes to the share.

Permissions: the read-only account sees what it may see; which people may see a file comes from Dossra's folder
rules mirroring the NAS groups (``source_permissions = False``). Reading the NTFS ACLs of each folder is the next
step (backlog).
"""

from __future__ import annotations

import asyncio
import fnmatch
import hashlib
import json
import unicodedata
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from urllib.parse import quote

import smbclient
from pydantic import BaseModel, ConfigDict, Field
from smbprotocol.exceptions import LogonFailure, SMBAuthenticationError, SMBException, SMBOSError
from smbprotocol.header import NtStatus

from ..sdk import (
    AuthenticationError,
    ConfigurationError,
    FileRecord,
    FileSource,
    HealthStatus,
    InvalidData,
    NotFound,
    Page,
    Provider,
    ProviderManifest,
    SecretField,
    TransientError,
)
from .local_folder import CHUNK, DEFAULT_EXCLUDES

PAGE_SIZE = 5000
CONNECT_TIMEOUT = 20
# Folders the NAS account may not read, or that vanish while we walk, are skipped. Any other error stops the walk,
# because a half listing would make the sync delete documents that still exist.
DENIED = (NtStatus.STATUS_ACCESS_DENIED, NtStatus.STATUS_PRIVILEGE_NOT_HELD)
MISSING = (NtStatus.STATUS_OBJECT_NAME_NOT_FOUND, NtStatus.STATUS_OBJECT_PATH_NOT_FOUND, NtStatus.STATUS_NOT_FOUND,
           NtStatus.STATUS_DELETE_PENDING)
SKIP_STATUSES = DENIED + MISSING
# Samba follows symlinks, so a link to a parent folder looks like an endless tree. Real project folders are far
# less deep than this.
MAX_DEPTH = 32


def _why(exc: SMBOSError) -> str:
    """A short German reason for the admin screen."""
    if exc.ntstatus in DENIED:
        return "kein Zugriff für das NAS-Konto"
    if exc.ntstatus in MISSING:
        return "nicht gefunden"
    return exc.strerror or "unbekannter Fehler"


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    server: str = Field(description="NAS-Name oder IP, z. B. nas.buero.local")
    share: str = Field(description="Freigabe, z. B. Projekte")
    base_path: str = Field("", description="Unterordner in der Freigabe (leer = ganze Freigabe)")
    username: str = Field(description="Schreibgeschütztes NAS-Konto, z. B. dossra")
    port: int = 445
    encrypt: bool = Field(False, description="SMB 3 Verschlüsselung erzwingen")
    open_url: str | None = Field(None, description="Adresse für den Mac, z. B. smb://nas/Projekte")
    exclude: list[str] = Field(default_factory=list)


class SmbShareProvider(Provider, FileSource):
    manifest = ProviderManifest(
        id="smb.share", name="NAS-Freigabe (SMB)", version="1.1.0", capabilities=["files.source/1"],
        description="Liest eine SMB-Freigabe (z. B. Synology) mit einem schreibgeschützten Konto.",
        secrets=[SecretField(key="password", label="Passwort des NAS-Kontos")],
    )
    Settings = Settings

    def _unc(self, rel: str = "") -> str:
        st = self.ctx.settings
        parts = [p for p in (st.base_path.strip("/\\"), rel.strip("/")) if p]
        tail = "\\".join(p.replace("/", "\\") for p in parts)
        return f"\\\\{st.server}\\{st.share}" + (f"\\{tail}" if tail else "")

    @contextmanager
    def _connection(self) -> Iterator[dict]:
        """Opens a private SMB connection for one call and closes it afterwards.

        smbclient keeps a global pool keyed by server and user name and would reuse a session even when the password
        is now wrong, or hand one source's session to another source on the same NAS. A pool per call avoids both.
        Yields the keyword arguments every smbclient call needs."""
        st = self.ctx.settings
        cache: dict = {}
        kw = {"username": st.username, "password": self.ctx.secret("password"), "port": st.port,
              "encrypt": st.encrypt or None, "connection_timeout": CONNECT_TIMEOUT, "connection_cache": cache}
        try:
            smbclient.register_session(st.server, **kw)
            yield kw
        except (SMBAuthenticationError, LogonFailure) as exc:
            raise AuthenticationError("Anmeldung am NAS fehlgeschlagen (Benutzer oder Passwort)") from exc
        except SMBOSError as exc:
            raise TransientError(f"NAS-Fehler: {_why(exc)}") from exc
        except (SMBException, OSError, ValueError) as exc:
            raise TransientError(f"NAS nicht erreichbar: {type(exc).__name__}") from exc
        finally:
            smbclient.reset_connection_cache(fail_on_error=False, connection_cache=cache)

    def _skip(self, name: str, rel: str) -> bool:
        pats = DEFAULT_EXCLUDES + tuple(self.ctx.settings.exclude)
        return any(fnmatch.fnmatch(name, p) or fnmatch.fnmatch(rel, p) for p in pats)

    def _open_url(self, rel: str) -> str | None:
        base = self.ctx.settings.open_url
        return f"{base.rstrip('/')}/{quote(rel)}" if base else None

    def _scandir(self, rel_dir: str, kw: dict) -> list:
        return sorted(smbclient.scandir(self._unc(rel_dir), **kw), key=lambda e: e.name)

    async def test_connection(self) -> HealthStatus:
        now = datetime.now(UTC)

        def probe() -> str | None:
            with self._connection() as kw:
                try:
                    self._scandir("", kw)
                except SMBOSError as exc:
                    return f"Freigabe nicht lesbar: {_why(exc)}"
            return None

        try:
            problem = await asyncio.to_thread(probe)
        except (AuthenticationError, TransientError, ConfigurationError) as exc:
            return HealthStatus(ok=False, detail=str(exc), checked_at=now)
        return HealthStatus(ok=problem is None, detail=problem or "Freigabe lesbar", checked_at=now)

    def _walk(self, since: datetime | None) -> Iterator[FileRecord]:
        """All files below base_path, depth first, in a stable order. ``ref`` is the path exactly as the NAS has it;
        ``path`` is the same in Unicode NFC, because Macs write umlauts decomposed and search expects them composed."""
        with self._connection() as kw:
            stack = [""]
            while stack:
                rel_dir = stack.pop()
                try:
                    entries = self._scandir(rel_dir, kw)
                except SMBOSError as exc:
                    if rel_dir == "":
                        raise ConfigurationError(f"Ordner auf der Freigabe nicht lesbar: {_why(exc)}") from exc
                    if exc.ntstatus not in SKIP_STATUSES:
                        raise
                    continue  # the NAS account cannot read it (or it was just deleted): then Dossra does not either
                subdirs = []
                for e in entries:
                    rel = f"{rel_dir}/{e.name}" if rel_dir else e.name
                    if e.name in (".", "..") or self._skip(e.name, rel) or e.is_symlink():
                        continue
                    if e.is_dir():
                        if rel.count("/") < MAX_DEPTH:
                            subdirs.append(rel)
                    elif e.is_file():
                        # Size and date come with the folder listing; e.stat() would cost one more request per file.
                        info = e.smb_info
                        mtime = info.last_write_time
                        mtime = mtime.replace(tzinfo=UTC) if mtime.tzinfo is None else mtime.astimezone(UTC)
                        if since is None or mtime >= since:
                            yield FileRecord(ref=rel, path=unicodedata.normalize("NFC", rel), size=info.end_of_file,
                                             modified_at=mtime, open_url=self._open_url(rel))
                stack.extend(reversed(subdirs))  # so folders are walked in name order

    async def list_files(self, cursor: str | None = None, since: datetime | None = None) -> Page[FileRecord]:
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

    async def read_file(self, ref: str, max_bytes: int) -> bytes:
        if not ref or ".." in ref.split("/") or "\\" in ref:
            raise NotFound("invalid path")

        def read() -> bytes:
            with self._connection() as kw:
                try:
                    with smbclient.open_file(self._unc(ref), mode="rb", share_access="rwd", **kw) as fh:
                        data = fh.read(max_bytes + 1)
                except SMBOSError as exc:
                    if exc.ntstatus not in SKIP_STATUSES:
                        raise
                    raise NotFound(ref) from exc
            if len(data) > max_bytes:
                raise InvalidData("Datei zu gross")
            return data

        return await asyncio.to_thread(read)

    async def sha256(self, ref: str, max_bytes: int) -> str:
        if not ref or ".." in ref.split("/") or "\\" in ref:
            raise NotFound("invalid path")

        def digest() -> str:
            h, total = hashlib.sha256(), 0
            with self._connection() as kw:
                try:
                    with smbclient.open_file(self._unc(ref), mode="rb", share_access="rwd", **kw) as fh:
                        while chunk := fh.read(CHUNK):
                            total += len(chunk)
                            if total > max_bytes:
                                raise InvalidData("Datei zu gross")
                            h.update(chunk)
                except SMBOSError as exc:
                    if exc.ntstatus not in SKIP_STATUSES:
                        raise
                    raise NotFound(ref) from exc
            return h.hexdigest()

        return await asyncio.to_thread(digest)

    async def read_ends(self, ref: str, size: int, n: int) -> tuple[bytes, bytes]:
        if not ref or ".." in ref.split("/") or "\\" in ref:
            raise NotFound("invalid path")

        def read() -> tuple[bytes, bytes]:
            with self._connection() as kw:
                try:
                    with smbclient.open_file(self._unc(ref), mode="rb", share_access="rwd", **kw) as fh:
                        if size <= 2 * n:
                            return fh.read(2 * n), b""
                        head = fh.read(n)
                        fh.seek(-n, 2)  # from the end
                        return head, fh.read(n)
                except SMBOSError as exc:
                    if exc.ntstatus not in SKIP_STATUSES:
                        raise
                    raise NotFound(ref) from exc

        return await asyncio.to_thread(read)
