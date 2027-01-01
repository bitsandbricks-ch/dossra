"""Database tables. A change here needs an Alembic migration (see docs/migrations.md); ``dossra migrate`` applies it."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def str_array() -> Mapped[list[str]]:
    return mapped_column(ARRAY(String(200)), nullable=False, default=list, server_default=text("'{}'"))


# --- people ---------------------------------------------------------------------------------------------------------

ROLE_ADMIN = "admin"
ROLE_MEMBER = "member"


class User(Base):
    __tablename__ = "app_user"
    id: Mapped[uuid.UUID] = pk()
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(300))
    role: Mapped[str] = mapped_column(String(20), nullable=False, default=ROLE_MEMBER)
    # NAS groups this person belongs to. A file is found only if one of its groups is here (core/access.py).
    nas_groups: Mapped[list[str]] = str_array()
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = created()
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint("role IN ('admin', 'member')", name="ck_user_role"),)


class UserSession(Base):
    __tablename__ = "user_session"
    token_hash: Mapped[str] = mapped_column(String(128), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"),
                                               nullable=False, index=True)
    created_at: Mapped[datetime] = created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


# --- sources and documents ------------------------------------------------------------------------------------------

class Source(Base):
    """A provider instance that lists files: a NAS share, later WebDAV, SharePoint, Google Drive (providers/)."""

    __tablename__ = "source"
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    provider_id: Mapped[str] = mapped_column(String(100), nullable=False, default="smb.share")
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'"))
    secrets_enc: Mapped[bytes | None] = mapped_column(LargeBinary, comment="AES-GCM, core/crypto.py")
    # Groups that may see files here unless an access rule says otherwise. Empty = nobody (safe default).
    default_groups: Mapped[list[str]] = str_array()
    ocr_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)  # scanned PDFs
    # Text in photos and pictures. Off: images are indexed by their metadata (EXIF, IPTC, GPS, size) only.
    ocr_images: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = created()


class AccessRule(Base):
    """Groups that may see a folder and everything below it. The longest matching prefix wins (core/access.py)."""

    __tablename__ = "access_rule"
    id: Mapped[uuid.UUID] = pk()
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("source.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    path_prefix: Mapped[str] = mapped_column(String(1000), nullable=False)
    groups: Mapped[list[str]] = str_array()
    note: Mapped[str | None] = mapped_column(String(500))
    __table_args__ = (UniqueConstraint("source_id", "path_prefix", name="uq_access_rule_prefix"),)


DOC_PENDING = "pending"
DOC_INDEXED = "indexed"
DOC_ERROR = "error"
DOC_SKIPPED = "skipped"


NO_HASH = ""  # Document.sha256 for files that were not hashed (too large, unreadable)


class Document(Base):
    __tablename__ = "document"
    id: Mapped[uuid.UUID] = pk()
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("source.id", ondelete="CASCADE"),
                                                 nullable=False)
    ref: Mapped[str] = mapped_column(String(2000), nullable=False, comment="provider's stable id")
    rel_path: Mapped[str] = mapped_column(String(2000), nullable=False, comment="human path below the source root")
    open_url: Mapped[str | None] = mapped_column(String(2500))
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    ext: Mapped[str] = mapped_column(String(20), nullable=False, default="")
    size: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    mtime: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    title: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=DOC_PENDING)
    error: Mapped[str | None] = mapped_column(String(1000))
    ocr_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    groups: Mapped[list[str]] = str_array()
    # SHA-256 of the content (System › Doppelte Dateien). None = not read yet; NO_HASH = not hashed (too large or
    # unreadable), so the backfill job doesn't try again until the file changes.
    sha256: Mapped[str | None] = mapped_column(String(64))
    meta: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'"),
                                                comment="facts for the details panel, see extract/meta.py")
    indexed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        UniqueConstraint("source_id", "ref", name="uq_document_ref"),
        Index("ix_document_status", "status"),
        Index("ix_document_sha256", "sha256"),
    )


class DocumentPage(Base):
    """Extracted text per page (PDF page, slide, sheet). Kept so the index can be rebuilt without re-reading the NAS
    and so answers can cite a page."""

    __tablename__ = "document_page"
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("document.id", ondelete="CASCADE"),
                                                   primary_key=True)
    page_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    label: Mapped[str] = mapped_column(String(100), nullable=False, comment="S. 4, Folie 3, Blatt Kosten")
    text: Mapped[str] = mapped_column(Text, nullable=False)


class NormPage(Base):
    """Full text of a Grundlagen entry, page by page, when "Volltext im Index" is on (modules/grundlagen.py)."""

    __tablename__ = "norm_page"
    norm_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("norm.id", ondelete="CASCADE"),
                                               primary_key=True)
    page_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    # The NAS file the page was read from (a linked file or a file in a linked folder): the page carries that file's
    # NAS groups in the index and goes when the file goes. None for a public link or an uploaded copy.
    document_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True),
                                                          ForeignKey("document.id", ondelete="CASCADE"))


# --- projects -------------------------------------------------------------------------------------------------------

PROJECT_ROLES = ("leitung", "mitarbeit", "lesen")


class Project(Base):
    __tablename__ = "project"
    id: Mapped[uuid.UUID] = pk()
    number: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    # Project type (modules/project_types.py): decides which module parts (tabs) the project shows.
    type: Mapped[str] = mapped_column(String(20), nullable=False, default="allgemein", server_default="allgemein")
    phase: Mapped[str | None] = mapped_column(String(100), comment="SIA 112 phase, e.g. Ausführung")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="aktiv")
    address: Mapped[str | None] = mapped_column(String(300))
    municipality: Mapped[str | None] = mapped_column(String(100))
    canton: Mapped[str | None] = mapped_column(String(2))
    egrid: Mapped[str | None] = mapped_column(String(20))
    tags: Mapped[list[str]] = str_array()
    # 'buero': everyone sees the project; 'mitglieder': only members and admins.
    visibility: Mapped[str] = mapped_column(String(20), nullable=False, default="buero")
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        CheckConstraint("visibility IN ('buero', 'mitglieder')", name="ck_project_visibility"),
        CheckConstraint("status IN ('aktiv', 'abgeschlossen', 'archiviert')", name="ck_project_status"),
    )


class ProjectSite(Base):
    """Grundstück tab: what free sources say about the project's parcel, fetched once and kept with its date.
    ``data`` holds every section shown (modules/site.py); the columns below are copies for search (zone:W3)."""

    __tablename__ = "project_site"
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("project.id", ondelete="CASCADE"),
                                                  primary_key=True)
    # What the lookup started from (address or EGRID). When the project's address changes, the data is fetched again.
    query: Mapped[str] = mapped_column(String(400), nullable=False)
    # 'laeuft': a job is fetching; 'fertig': data is there (sections may still say "nicht gefunden"); 'fehler'.
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="laeuft")
    egrid: Mapped[str | None] = mapped_column(String(20), index=True)
    parcel: Mapped[str | None] = mapped_column(String(40))
    zone: Mapped[str | None] = mapped_column(String(20), index=True)
    es: Mapped[str | None] = mapped_column(String(5))
    ground_class: Mapped[str | None] = mapped_column(String(10), comment="seismic ground class A-F (SIA 261)")
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'"))
    error: Mapped[str | None] = mapped_column(Text)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Official ÖREB extract (PDF), kept in DOSSRA_DATA_DIR/site/<project id>/ (Mike 2026-12-21: never on the NAS).
    oereb_pdf_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    oereb_pdf_name: Mapped[str | None] = mapped_column(String(200))
    __table_args__ = (CheckConstraint("status IN ('laeuft', 'fertig', 'fehler')", name="ck_project_site_status"),)


class ProjectFolder(Base):
    """A folder on the NAS that belongs to a project. Files under it get the project's label in the index."""

    __tablename__ = "project_folder"
    id: Mapped[uuid.UUID] = pk()
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("project.id", ondelete="CASCADE"),
                                                  nullable=False, index=True)
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("source.id", ondelete="CASCADE"),
                                                 nullable=False)
    path_prefix: Mapped[str] = mapped_column(String(1000), nullable=False)
    __table_args__ = (UniqueConstraint("project_id", "source_id", "path_prefix", name="uq_project_folder"),)


class ProjectMember(Base):
    __tablename__ = "project_member"
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("project.id", ondelete="CASCADE"),
                                                  primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"),
                                               primary_key=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="mitarbeit")
    __table_args__ = (CheckConstraint("role IN ('leitung', 'mitarbeit', 'lesen')", name="ck_member_role"),)


class FileVisit(Base):
    """When someone last opened a file's page: the Start page card "Zuletzt geöffnet". Only the person sees their own."""

    __tablename__ = "file_visit"
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"),
                                               primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("document.id", ondelete="CASCADE"),
                                                   primary_key=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SavedSearchSeen(Base):
    """When someone last opened a saved search: files new or changed since then count as "neu" on the Start page."""

    __tablename__ = "saved_search_seen"
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"),
                                               primary_key=True)
    saved_search_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True),
                                                       ForeignKey("saved_search.id", ondelete="CASCADE"), primary_key=True)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Tag(Base):
    """A tag people put on files by hand. Tags form a tree (Projekt › Phase › Plan) that the whole office shares
    (modules/tags.py has the rules)."""

    __tablename__ = "tag"
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("tag.id", ondelete="RESTRICT"),
                                                        comment="None: at the top of the tree")
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        # One name per level; NULLS NOT DISTINCT makes that hold at the top of the tree too.
        Index("uq_tag_parent_name", "parent_id", text("lower(name)"), unique=True, postgresql_nulls_not_distinct=True),
    )


class DocumentTag(Base):
    """A tag on a file. Only here, never in the file on the NAS."""

    __tablename__ = "document_tag"
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("document.id", ondelete="CASCADE"),
                                                   primary_key=True)
    tag_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tag.id", ondelete="CASCADE"),
                                              primary_key=True, index=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created()


# --- norms ----------------------------------------------------------------------------------------------------------

NORM_STATUSES = ("gültig", "wird ersetzt", "ersetzt", "zurückgezogen", "Entwurf")

# The Grundlagen packs (docs/grundlagen.md). Keys are stored; the web UI shows the German names.
NORM_PACKS = ("bau_ch", "recht_ch", "technik", "eu_recht", "audit", "it", "eigene", "vertraege")


class Norm(Base):
    """One entry of the office's norm register: number, edition, sections and the office's own notes, a link to the
    publisher's viewer, and, only when switched on for the entry, its full text (norm_page, docs/grundlagen.md)."""

    __tablename__ = "norm"
    id: Mapped[uuid.UUID] = pk()
    code: Mapped[str] = mapped_column(String(60), nullable=False, comment="SIA 358, VKF-BSR 16-15")
    edition: Mapped[str] = mapped_column(String(40), nullable=False, comment="2010, 2015 (Korrigenda C1)")
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    publisher: Mapped[str] = mapped_column(String(60), nullable=False, default="SIA")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="gültig")
    valid_from: Mapped[date | None] = mapped_column(Date)
    replaced_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("norm.id", ondelete="SET NULL"))
    topics: Mapped[list[str]] = str_array()
    keywords: Mapped[list[str]] = str_array()
    # [{"ziffer": "3.1", "titel": "Höhe", "notiz": "..."}]: section numbers and the office's own words, never SIA text.
    sections: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list,
                                                         server_default=text("'[]'"))
    viewer_url: Mapped[str | None] = mapped_column(String(1000))
    office_note: Mapped[str | None] = mapped_column(Text)
    # Grundlagen: which pack the entry belongs to, where its full text is (a public link such as Fedlex, or a file
    # in the office's archive), and a deadline for contracts. Paid standards (SIA, SN, EN, ISO, DIN) never get a
    # full text: modules/grundlagen.py refuses it.
    pack: Mapped[str] = mapped_column(String(20), nullable=False, default="bau_ch", server_default="bau_ch")
    full_text_url: Mapped[str | None] = mapped_column(String(1000))
    file_path: Mapped[str | None] = mapped_column(String(1000),
                                                  comment="Path of a file or folder on the NAS, e.g. a contract")
    deadline: Mapped[date | None] = mapped_column(Date, comment="Contracts: last day to give notice or act")
    # Volltext im Index: the text is loaded from full_text_url or file_path into norm_page and indexed with page
    # numbers. Switching it off deletes the stored text but keeps the link, so an entry can go back to link-only
    # when a publisher changes its terms or objects. licence_note says where the text comes from and on what terms.
    text_indexed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    licence_note: Mapped[str | None] = mapped_column(Text)
    text_status: Mapped[str | None] = mapped_column(String(20), comment="wartet | geladen | fehler")
    text_error: Mapped[str | None] = mapped_column(String(500))
    text_pages: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    text_loaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The office's own copy, uploaded in Dossra: stored as DATA_DIR/grundlagen/<id>.pdf, never sent anywhere.
    upload_name: Mapped[str | None] = mapped_column(String(300), comment="Original file name of the uploaded PDF")
    # False until someone in the office has checked number, edition and status against the publisher's catalogue.
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now(), nullable=False)
    __table_args__ = (
        UniqueConstraint("code", "edition", name="uq_norm_edition"),
        CheckConstraint("status IN ('gültig', 'wird ersetzt', 'ersetzt', 'zurückgezogen', 'Entwurf')",
                        name="ck_norm_status"),
        CheckConstraint("pack IN ('bau_ch', 'recht_ch', 'technik', 'eu_recht', 'audit', 'it', 'eigene', 'vertraege')",
                        name="ck_norm_pack"),
    )


class ProjectNorm(Base):
    """A project works to this norm edition. When the edition is replaced, the project gets an alert."""

    __tablename__ = "project_norm"
    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("project.id", ondelete="CASCADE"),
                                                  primary_key=True)
    norm_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("norm.id", ondelete="CASCADE"),
                                               primary_key=True)
    note: Mapped[str | None] = mapped_column(String(500))


class Watch(Base):
    """A public page or law to watch for changes (Fedlex, EUR-Lex, the VKF feed, cantonal building law)."""

    __tablename__ = "watch"
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    url: Mapped[str] = mapped_column(String(1000), nullable=False)
    norm_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("norm.id", ondelete="SET NULL"))
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_hash: Mapped[str | None] = mapped_column(String(128))
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(300))
    # How the change is found (modules/watch_sources.py): fedlex | eurlex | rss | seite. auto = added by Dossra for a
    # Grundlagen entry; last_version = newest version seen (a date, a CELEX number or a feed item date).
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="seite", server_default="seite")
    auto: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    last_version: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = created()


class Alert(Base):
    __tablename__ = "alert"
    id: Mapped[uuid.UUID] = pk()
    kind: Mapped[str] = mapped_column(String(40), nullable=False, comment="norm_replaced | watch_changed")
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    body: Mapped[str | None] = mapped_column(Text)
    norm_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("norm.id", ondelete="CASCADE"))
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("project.id", ondelete="CASCADE"))
    watch_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("watch.id", ondelete="CASCADE"))
    dedupe_key: Mapped[str] = mapped_column(String(300), nullable=False, unique=True)
    created_at: Mapped[datetime] = created()
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


# --- jobs and schedules (ported from Vigildex, without tenants) -----------------------------------------------------

class Job(Base):
    __tablename__ = "job"
    id: Mapped[uuid.UUID] = pk()
    kind: Mapped[str] = mapped_column(String(100), nullable=False)
    queue: Mapped[str] = mapped_column(String(40), nullable=False, default="default")
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued",
                                        comment="queued | running | succeeded | dead | cancelled | merged")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    worker_id: Mapped[str | None] = mapped_column(String(200))
    idempotency_key: Mapped[str | None] = mapped_column(String(300), unique=True)
    dedupe_key: Mapped[str | None] = mapped_column(
        String(300), comment="what the job works on; one queued and one running job per kind and key (docs/jobs.md)")
    actor_id: Mapped[str | None] = mapped_column(String(100))
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    last_error: Mapped[str | None] = mapped_column(Text)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    merged: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0",
                                        comment="later requests for the same work merged into this waiting job")
    warnings: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0",
                                          comment="warnings the handler logged in its last attempt (Hinweise)")
    progress: Mapped[dict[str, Any] | None] = mapped_column(JSONB, comment="steps and counts, see core/joblog.py")
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now(), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), comment="start of the last attempt")
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        Index("ix_job_claim", "queue", "run_after", postgresql_where=text("status IN ('queued', 'running')")),
        Index("ix_job_created", "created_at"),
        # At most one waiting job per kind and dedupe key: enqueue's ON CONFLICT DO NOTHING relies on it.
        Index("uq_job_dedupe_queued", "kind", "dedupe_key", unique=True,
              postgresql_where=text("status = 'queued' AND dedupe_key IS NOT NULL")),
        Index("ix_job_dedupe_running", "kind", "dedupe_key",
              postgresql_where=text("status = 'running' AND dedupe_key IS NOT NULL")),
    )


class JobLog(Base):
    """One line of a job's log, as on the admin jobs page: the runner's own events (``event``: started, succeeded,
    retry, deferred, dead, cancelled, merged, lease_lost) and what the handler logged while it ran. Append-only;
    deleted with its job."""

    __tablename__ = "job_log"
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("job.id", ondelete="CASCADE"),
                                              nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    level: Mapped[int] = mapped_column(SmallInteger, nullable=False, comment="Python logging level number")
    event: Mapped[str | None] = mapped_column(String(20), comment="runner events only")
    message: Mapped[str] = mapped_column(Text, nullable=False)
    __table_args__ = (Index("ix_job_log_job", "job_id", "id"),)


class Schedule(Base):
    __tablename__ = "schedule"
    id: Mapped[uuid.UUID] = pk()
    operation: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, comment="job kind")
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    interval_seconds: Mapped[int | None] = mapped_column(Integer)
    cron: Mapped[str | None] = mapped_column(String(100), comment="5-field cron, UTC")
    jitter_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(300))
    last_job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    __table_args__ = (
        CheckConstraint("(interval_seconds IS NULL) <> (cron IS NULL)", name="ck_schedule_timing"),
        CheckConstraint("interval_seconds IS NULL OR interval_seconds >= 60", name="ck_schedule_interval"),
        Index("ix_schedule_due", "next_run_at", postgresql_where=text("enabled")),
    )


# --- licence --------------------------------------------------------------------------------------------------------

class Licence(Base):
    """Every installed licence key is kept (history). The one that applies is chosen when read (modules/licence.py).
    The signed text is stored as installed and checked again on use, so editing a row does not extend a licence."""

    __tablename__ = "licence"
    id: Mapped[uuid.UUID] = pk()
    licence_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    key_id: Mapped[str] = mapped_column(String(64), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    installed_at: Mapped[datetime] = created()
    installed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class AuditEvent(Base):
    __tablename__ = "audit_event"
    id: Mapped[uuid.UUID] = pk()
    at: Mapped[datetime] = created()
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    target: Mapped[str | None] = mapped_column(String(300))
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)


# --- settings -------------------------------------------------------------------------------------------------------

class AppSetting(Base):
    """Office-wide settings that admins change in the web UI, one JSON value per key (modules/features.py uses
    "features"). Settings from the environment (core/config.py) stay there; this is only for what changes at runtime."""

    __tablename__ = "app_setting"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(),
                                                 nullable=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


# --- saved searches -------------------------------------------------------------------------------------------------

SAVED_SCOPES = ("privat", "gruppe", "projekt", "buero")


class SavedSearch(Base):
    """A search someone saved, with its filters. Only the query is shared, never results: whoever opens it runs the
    search with their own NAS groups (modules/saved_searches.py has the rules)."""

    __tablename__ = "saved_search"
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    query: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    # Filters, the same as /api/search: file types and a project. With scope 'projekt' the project is also the scope.
    types: Mapped[list[str]] = str_array()
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("project.id", ondelete="CASCADE"),
                                                         index=True)
    # privat: only the owner. gruppe: everyone in the NAS group `group_name` (a team). projekt: everyone who may see
    # the project. buero: everyone in the office.
    scope: Mapped[str] = mapped_column(String(20), nullable=False, default="privat")
    group_name: Mapped[str | None] = mapped_column(String(200))
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="SET NULL"),
                                                       index=True)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now(), nullable=False)
    __table_args__ = (
        CheckConstraint("scope IN ('privat', 'gruppe', 'projekt', 'buero')", name="ck_saved_search_scope"),
        CheckConstraint("(scope = 'gruppe') = (group_name IS NOT NULL)", name="ck_saved_search_group"),
        CheckConstraint("scope <> 'projekt' OR project_id IS NOT NULL", name="ck_saved_search_project"),
    )


class Chat(Base):
    """A talk with the AI, private to the person who asked (modules/chats.py has the rules)."""

    __tablename__ = "chat"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"),
                                               nullable=False, index=True)
    # The files it searches; without a project all of them.
    project_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("project.id", ondelete="SET NULL"),
                                                         index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    # "Antworten im Büro auffindbar": others may find its answers in search, without a name (modules/answers.py).
    shared: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = created()  # the last question


class ChatAnswer(Base):
    """One question of a chat with its answer. The sources are stored as places (document, page, quotes), never with
    their text: opening the chat reads them again with today's rights."""

    __tablename__ = "chat_answer"
    id: Mapped[uuid.UUID] = pk()
    chat_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("chat.id", ondelete="CASCADE"), nullable=False,
                                               index=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    question: Mapped[str] = mapped_column(String(500), nullable=False)
    answer: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    # Question, answer and source titles, folded and lowercase, for search. Empty when nothing was found.
    search_text: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    # "Im Chat weiterfragen" on somebody's answer starts a chat with a copy of it. Only the original is found in search.
    origin_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("chat_answer.id", ondelete="CASCADE"),
                                                        index=True)
    # "Als fraglich gemeldet": still found, but no hint for the AI until it is corrected or asked again.
    doubted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created()  # of the answer that counts now; a correction renews it


class AnswerVersion(Base):
    """An earlier version of a saved answer, replaced by a correction (modules/answers.py). Who replaced it is only in
    the audit log."""

    __tablename__ = "answer_version"
    id: Mapped[uuid.UUID] = pk()
    answer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("chat_answer.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    answer: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = created()  # when this version was given, not when it was replaced

# --- public data from federal and canton sources (Idee 17, geodata/) -------------------------------------------------


class DataSetting(Base):
    """On/off for one module or part of geodata/catalog.py, and the state of its last query. No row = the catalogue's
    default."""

    __tablename__ = "data_setting"
    key: Mapped[str] = mapped_column(String(80), primary_key=True, comment="module key (ch, sz) or part key (ch.gwr)")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(300))
    last_ok: Mapped[bool | None] = mapped_column(Boolean)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now(), nullable=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class DataItem(Base):
    """One entry fetched from a public source (a tender on simap.ch, ...), for the part's own result group in search.
    Deleted when the part is switched off."""

    __tablename__ = "data_item"
    id: Mapped[uuid.UUID] = pk()
    part_key: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    external_id: Mapped[str] = mapped_column(String(200), nullable=False)
    title: Mapped[str] = mapped_column(String(1000), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str | None] = mapped_column(String(100), comment="e.g. Ausschreibung, Zuschlag")
    published: Mapped[date | None] = mapped_column(Date)
    place: Mapped[str | None] = mapped_column(String(200))
    canton: Mapped[str | None] = mapped_column(String(2))
    url: Mapped[str | None] = mapped_column(String(1000))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    fetched_at: Mapped[datetime] = created()
    __table_args__ = (UniqueConstraint("part_key", "external_id", name="uq_data_item_part_external"),)
# --- privat mode (docs/privat.md) -----------------------------------------------------------------------------------

class TaxItem(Base):
    """One line of the Steuerordner: a kind of document the tax return needs and the search that finds it. The
    household can change the search and how many documents it expects (two bank accounts: two statements)."""

    __tablename__ = "tax_item"
    id: Mapped[uuid.UUID] = pk()
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    detail: Mapped[str | None] = mapped_column(String(200), comment="shown under the label, e.g. Arbeitgeber")
    query: Mapped[str] = mapped_column(String(500), nullable=False, comment="Dossra search syntax; the tax year is added")
    expected: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # Add up the CHF amounts of the documents found (Säule 3a, donations): shown next to the label.
    sum_amounts: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    __table_args__ = (CheckConstraint("expected >= 1", name="ck_tax_item_expected"),)


class BillPayment(Base):
    """A QR bill someone marked as paid. Dossra never sees payments, so "bezahlt" is always set by hand."""

    __tablename__ = "bill_payment"
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("document.id", ondelete="CASCADE"),
                                                   primary_key=True)
    paid_on: Mapped[date] = mapped_column(Date, nullable=False)
    marked_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


DEADLINE_KINDS = ("ausweis", "vertrag", "versicherung", "garantie")


class Deadline(Base):
    """A date the household must not miss: passport expiry, contract notice, insurance notice, warranty end."""

    __tablename__ = "deadline"
    id: Mapped[uuid.UUID] = pk()
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    due: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[str | None] = mapped_column(String(300), comment="e.g. Quittung + Anleitung")
    document_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True),
                                                          ForeignKey("document.id", ondelete="SET NULL"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = created()
    __table_args__ = (
        CheckConstraint("kind IN ('ausweis', 'vertrag', 'versicherung', 'garantie')", name="ck_deadline_kind"),
        Index("ix_deadline_due", "due"),
    )


# --- Grundstücke (parcel and building search, Idee 16) --------------------------------------------------------------

class Parcel(Base):
    """A parcel the office looked up or worked on: public data only (cadastral survey, GWR, zoning, ÖREB). Never owner
    names: those are personal data and stay with the canton's land register (modules/parcels.py)."""

    __tablename__ = "parcel"
    id: Mapped[uuid.UUID] = pk()
    egrid: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    canton: Mapped[str] = mapped_column(String(2), nullable=False)
    municipality: Mapped[str] = mapped_column(String(100), nullable=False)
    bfs_nr: Mapped[int | None] = mapped_column(Integer, comment="BFS municipality number")
    number: Mapped[str] = mapped_column(String(40), nullable=False, comment="parcel number in the municipality")
    address: Mapped[str | None] = mapped_column(String(300), comment="main address, e.g. 'Lindenstrasse 12'")
    area_m2: Mapped[int | None] = mapped_column(Integer)
    zone: Mapped[str | None] = mapped_column(String(40), comment="zone code, e.g. W3")
    zone_text: Mapped[str | None] = mapped_column(String(300), comment="zone name and figures, e.g. 'W3 · AZ 0.60'")
    noise_level: Mapped[str | None] = mapped_column(String(20), comment="Lärmempfindlichkeitsstufe, e.g. 'ES II'")
    oereb_note: Mapped[str | None] = mapped_column(String(500), comment="other public-law restrictions, short")
    e: Mapped[float | None] = mapped_column(Float, comment="LV95 east")
    n: Mapped[float | None] = mapped_column(Float, comment="LV95 north")
    source: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created()
    __table_args__ = (Index("ix_parcel_place", "canton", "municipality"),)


class ParcelBuilding(Base):
    """A building on a parcel, from the public part of the federal building register (GWR, level A)."""

    __tablename__ = "parcel_building"
    id: Mapped[uuid.UUID] = pk()
    parcel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("parcel.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    egid: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    address: Mapped[str | None] = mapped_column(String(300))
    year: Mapped[int | None] = mapped_column(SmallInteger, comment="construction year")
    dwellings: Mapped[int | None] = mapped_column(SmallInteger)
    category: Mapped[str | None] = mapped_column(String(100))
    heating: Mapped[str | None] = mapped_column(String(100))
    __table_args__ = (UniqueConstraint("parcel_id", "egid", name="uq_parcel_building"),)


class ParcelCheck(Base):
    """What one public source (a data part such as ch.inventare) says about a parcel (modules/parcel_data.py)."""

    __tablename__ = "parcel_check"
    parcel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("parcel.id", ondelete="CASCADE"),
                                                 primary_key=True)
    part_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list,
                                                        comment="hits: title, summary, kind, url")
    error: Mapped[str | None] = mapped_column(String(300), comment="the last query failed; items are the ones before")
    fetched_at: Mapped[datetime] = created()


class ParcelImport(Base):
    """An export from a canton that someone uploaded for a parcel (modules/parcel_imports.py). The file itself is in
    the data folder; ``data`` holds what was read from it: facts and the features at the parcel. No owner data."""

    __tablename__ = "parcel_import"
    id: Mapped[uuid.UUID] = pk()
    parcel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("parcel.id", ondelete="CASCADE"),
                                                 nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False, comment="file name as uploaded")
    ext: Mapped[str] = mapped_column(String(20), nullable=False)
    size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source: Mapped[str] = mapped_column(String(200), nullable=False, comment="who supplied it, shown as the source")
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True),
                                                          ForeignKey("app_user.id", ondelete="SET NULL"))
    uploaded_by_name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = created()
