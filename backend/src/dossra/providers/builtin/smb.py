"""``smb.share``: a NAS share read over SMB 2/3 by Dossra's own client (smbprotocol, MIT), with a read-only NAS
account. Nothing is mounted into the container; Dossra never writes to the share.

Permissions: the read-only account sees what it may see; which people may see a file comes from Dossra's folder
rules mirroring the NAS groups (``source_permissions = False``). Reading the NTFS ACLs of each folder is the next
step (backlog).
"""

from __future__ import annotations

import asyncio
import fnmatch
import json
import threading
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from urllib.parse import quote

import smbclient
from pydantic import BaseModel, ConfigDict, Field
from smbprotocol.exceptions import SMBAuthenticationError, SMBException, SMBOSError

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
from .local_folder import DEFAULT_EXCLUDES

PAGE_SIZE = 5000
_session_lock = threading.Lock()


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
        id="smb.share", name="NAS-Freigabe (SMB)", version="1.0.0", capabilities=["files.source/1"],
        description="Liest eine SMB-Freigabe (z. B. Synology) mit einem schreibgeschützten Konto.",
        secrets=[SecretField(key="password", label="Passwort des NAS-Kontos")],
    )
    Settings = Settings

    def _unc(self, rel: str = "") -> str:
        st = self.ctx.settings
        parts = [p for p in (st.base_path.strip("/\\"), rel.strip("/")) if p]
        tail = "\\".join(p.replace("/", "\\") for p in parts)
        return f"\\\\{st.server}\\{st.share}" + (f"\\{tail}" if tail else "")

    def _connect(self) -> None:
        st = self.ctx.settings
        with _session_lock:
            try:
                smbclient.register_session(st.server, username=st.username, password=self.ctx.secret("password"),
                                           port=st.port, encrypt=st.encrypt or None, connection_timeout=20)
            except SMBAuthenticationError as exc:
                raise AuthenticationError("Anmeldung am NAS fehlgeschlagen (Benutzer oder Passwort)") from exc
            except (SMBException, OSError, ValueError) as exc:
                raise TransientError(f"NAS nicht erreichbar: {type(exc).__name__}") from exc

    def _skip(self, name: str, rel: str) -> bool:
        pats = DEFAULT_EXCLUDES + tuple(self.ctx.settings.exclude)
        return any(fnmatch.fnmatch(name, p) or fnmatch.fnmatch(rel, p) for p in pats)

    def _open_url(self, rel: str) -> str | None:
        base = self.ctx.settings.open_url
        return f"{base.rstrip('/')}/{quote(rel)}" if base else None

    async def test_connection(self) -> HealthStatus:
        now = datetime.now(UTC)

        def probe() -> str | None:
            self._connect()
            try:
                next(iter(smbclient.scandir(self._unc())), None)
            except SMBOSError as exc:
                return f"Freigabe nicht lesbar: {exc.strerror}"
            return None

        try:
            problem = await asyncio.to_thread(probe)
        except (AuthenticationError, TransientError, ConfigurationError) as exc:
            return HealthStatus(ok=False, detail=str(exc), checked_at=now)
        return HealthStatus(ok=problem is None, detail=problem or "Freigabe lesbar", checked_at=now)

    def _walk(self, since: datetime | None):
        self._connect()
        stack = [""]
        while stack:
            rel_dir = stack.pop()
            try:
                entries = sorted(smbclient.scandir(self._unc(rel_dir)), key=lambda e: e.name)
            except SMBOSError:
                continue  # the NAS account cannot read it: then Dossra does not either
            for e in entries:
                rel = f"{rel_dir}/{e.name}" if rel_dir else e.name
                if e.name in (".", "..") or self._skip(e.name, rel):
                    continue
                try:
                    if e.is_symlink():
                        continue
                    if e.is_dir():
                        stack.append(rel)
                    elif e.is_file():
                        st = e.stat()
                        mtime = datetime.fromtimestamp(st.st_mtime, UTC)
                        if since is None or mtime >= since:
                            yield FileRecord(ref=rel, path=rel, size=st.st_size, modified_at=mtime,
                                             open_url=self._open_url(rel))
                except (SMBOSError, OSError):
                    continue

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
        if ".." in ref.split("/"):
            raise NotFound("invalid path")

        def read() -> bytes:
            self._connect()
            try:
                with smbclient.open_file(self._unc(ref), mode="rb", share_access="rwd") as fh:
                    data = fh.read(max_bytes + 1)
            except SMBOSError as exc:
                raise NotFound(ref) from exc
            if len(data) > max_bytes:
                raise InvalidData("Datei zu gross")
            return data

        return await asyncio.to_thread(read)
