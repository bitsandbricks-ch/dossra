"""Normalised records providers return (after Vigildex providers/sdk/types.py)."""

from __future__ import annotations

from datetime import datetime
from typing import TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Page[T](Record):
    """One page of results plus an opaque cursor for the next call (None = done)."""

    items: list[T]
    next_cursor: str | None = None
    skipped: int = Field(0, ge=0)


class HealthStatus(Record):
    ok: bool
    detail: str | None = None
    checked_at: datetime
    latency_ms: float | None = None


class FileRecord(Record):
    """A file in a source. ``ref`` is stable and unique within the source (a relative path, a drive item id)."""

    ref: str
    path: str = Field(description="human path relative to the source root, forward slashes")
    size: int = 0
    modified_at: datetime
    # Groups the source itself grants read access to, when the provider can read them (SharePoint, Drive, SMB ACLs).
    # None = the provider cannot tell; Dossra then applies the source's folder rules. [] = nobody.
    groups: list[str] | None = None
    open_url: str | None = Field(None, description="where a person opens the file (smb://, https://)")

    @property
    def name(self) -> str:
        return self.path.rsplit("/", 1)[-1]

    @property
    def ext(self) -> str:
        n = self.name
        return n.rsplit(".", 1)[-1].lower() if "." in n else ""
