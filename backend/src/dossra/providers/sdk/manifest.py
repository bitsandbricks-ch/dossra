"""Provider manifest (after Vigildex providers/sdk/manifest.py): what a provider is, what it can do, what it needs."""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict, Field, field_validator

ID_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$")
CONTRACT_RE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*/\d+$")


class SecretField(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str
    label: str
    required: bool = True
    help: str | None = None


class ProviderManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Unique id, e.g. 'nas.mount', 'webdav', 'microsoft.sharepoint'")
    name: str
    version: str
    description: str = ""
    license: str = "proprietary"
    capabilities: list[str]
    secrets: list[SecretField] = Field(default_factory=list)
    egress: list[str] = Field(default_factory=list, description="Hostnames the provider may call")
    # Whether the provider reads permissions from the source itself (FileRecord.groups) or relies on folder rules.
    source_permissions: bool = False
    mock: bool = False

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not ID_RE.match(v):
            raise ValueError("id must be lowercase dotted identifiers, e.g. 'nas.mount'")
        return v

    @field_validator("capabilities")
    @classmethod
    def _caps(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("a provider needs at least one capability")
        for c in v:
            if not CONTRACT_RE.match(c):
                raise ValueError(f"capability {c!r} must look like 'family.name/1'")
        return v
