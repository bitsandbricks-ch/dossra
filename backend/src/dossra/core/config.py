"""Settings from the environment (prefix ``DOSSRA_``), as in Vigildex's core/config.py."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DOSSRA_", env_file=".env", extra="ignore")

    # production: needs a licence key to index (docs/licensing.md). lab: a test install, everything on, with a banner.
    # development: tests and a developer's machine; development licence keys are accepted only here.
    env: Literal["production", "lab", "development"] = "production"
    database_url: str = "postgresql+psycopg://dossra:dossra@localhost:5432/dossra"
    # Where the Tantivy index, OCR text cache and other local state live (a volume in Docker).
    data_dir: Path = Path("/var/lib/dossra")
    # Shown in the UI header.
    office_name: str = "Mein Büro"
    # buero: the office app (projects, norms). privat: Dossra on a family NAS at home, with the Start page (tax
    # folder, bills, deadlines, photos, clean-up, home) and its own sections. docs/privat.md.
    mode: Literal["buero", "privat"] = "buero"
    # Privat mode: the home address for "Mein Zuhause" (geo.admin.ch) and the canton for the tax links, e.g. "SZ".
    home_address: str | None = None
    home_canton: str | None = None
    # Schedules at fixed times (weekdays + time) run in this time zone, summer time included.
    timezone: str = "Europe/Zurich"
    # Session cookies: set to true behind HTTPS.
    secure_cookies: bool = False
    session_hours: int = 12
    # First admin, created by ``dossra bootstrap`` when no user exists.
    admin_email: str = "admin@dossra.local"
    admin_password: str | None = None
    # Workers and scheduler run inside the server process by default (two containers: server + db).
    embedded_workers: int = 2
    embedded_scheduler: bool = True
    queue_poll_seconds: float = 2.0
    # OCR: languages for Tesseract (deu+fra+ita for Swiss offices), and a size limit per file.
    ocr_languages: str = "deu+fra+ita+eng"
    ocr_max_mb: int = 200
    # Files read and OCRed at the same time while indexing. Each OCR run of a PDF uses up to two CPU cores
    # (extract/ocr.py), so 2 suits a 4-core server that also answers searches; raise it on a bigger machine.
    index_workers: int = 2
    extract_max_mb: int = 200
    # Content hash (SHA-256) for System › Doppelte Dateien: files up to this size are read once to hash them,
    # also those Dossra doesn't extract (DWG, ZIP, PLN). 0 = no hashing beyond the files read for text anyway.
    hash_max_mb: int = 4096
    # Text kept per document (characters); the rest is not indexed.
    max_text_chars: int = 2_000_000
    # Outbound lookups (geo.admin.ch, norm watch pages). Off = no outbound calls at all.
    outbound_enabled: bool = True
    web_dir: Path | None = None  # built web UI; served at / when set

    @property
    def index_dir(self) -> Path:
        return self.data_dir / "index"


@lru_cache
def get_settings() -> Settings:
    return Settings()
