# Adding a connector

A connector (provider) lists files in one place and reads them. It is a class with a manifest, a settings model and
three methods. Look at `providers/builtin/local_folder.py` (simplest) and `providers/builtin/smb.py` (real network
source) first.

## Steps

1. Create `backend/src/dossra/providers/builtin/<name>.py`:

```python
class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    site_url: str = Field(description="Shown as help text in the admin form")


class MyProvider(Provider, FileSource):
    manifest = ProviderManifest(
        id="microsoft.sharepoint", name="SharePoint", version="1.0.0", capabilities=["files.source/1"],
        secrets=[SecretField(key="client_secret", label="Client Secret")],
        egress=["graph.microsoft.com"],
    )
    Settings = Settings

    async def test_connection(self) -> HealthStatus: ...
    async def list_files(self, cursor: str | None = None, since: datetime | None = None) -> Page[FileRecord]: ...
    async def list_refs(self) -> AsyncIterator[list[str]]: ...
    async def read_file(self, ref: str, max_bytes: int) -> bytes: ...
    # Optional, for video metadata: first and last n bytes. Without it, videos over 32 MB stay name-only.
    async def read_ends(self, ref: str, size: int, n: int) -> tuple[bytes, bytes]: ...
    # Optional, for System › Doppelte Dateien: SHA-256 of the content, read in pieces. The default uses read_file.
    async def sha256(self, ref: str, max_bytes: int) -> str: ...
```

2. Add the class to `BUILTIN` in `providers/builtin/__init__.py`.
3. Add tests in `backend/tests/` (use a fake server or recorded responses, never a real account).

That is all: the admin screen builds its form from `Settings` and `manifest.secrets`, so a new source is added at
runtime with no container change.

## Rules

- Read only. A connector never writes, moves or deletes anything at the source.
- `ref` is stable for the life of the file (path or the service's file id). `path` is what people see.
- Raise `AuthenticationError` for wrong credentials, `TransientError` for network trouble, `NotFound` when a file is
  gone. Never put secrets in error messages or logs.
- Get secrets with `self.ctx.secret("key")`. Settings are in `self.ctx.settings`.
- Blocking client libraries run in `asyncio.to_thread`.
- If the service knows who may see a file, set `FileRecord.groups` and `source_permissions=True` in the manifest.
  Otherwise leave `groups=None` and the folder rules decide.
- If the service can read a byte range (SMB seek, HTTP `Range`), implement `read_ends` so that large videos get their
  metadata indexed. See `local_folder.py` and `smb.py`.
- If the service can read a file in pieces, implement `sha256` so large files (DWG, PLN, ZIP) are hashed without
  holding them in memory. If the service already returns a SHA-256 of the content, return that.
- Skip OS clutter with `DEFAULT_EXCLUDES` from `local_folder.py`.
