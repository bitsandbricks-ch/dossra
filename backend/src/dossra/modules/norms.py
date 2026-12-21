"""Norm register and change alerts.

The register holds number, edition, status, the office's own notes and a link to the publisher's viewer, never
norm text (SIA licence: see docs/norms.md). Alerts:

- ``norms.check_replacements`` (daily): every project that works to an edition marked "ersetzt" or "zurückgezogen"
  gets one alert per norm.
- ``norms.check_watches`` (weekly): Fedlex, EUR-Lex, the VKF feed and other public pages are checked; a new version
  or a changed page raises an alert. Free Grundlagen entries are watched automatically (modules/watch_sources.py).
  Off when DOSSRA_OUTBOUND_ENABLED=false.
"""

from __future__ import annotations

import csv
import hashlib
import io
import logging
import re
import time
import uuid
from datetime import UTC, date, datetime

import httpx
from defusedxml import ElementTree as ET
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..core import joblog, jobs
from ..core.config import get_settings
from ..core.db import session_scope
from ..core.jobs import JobContext
from ..core.models import NORM_PACKS, Alert, Norm, Project, ProjectNorm, Watch
from . import watch_sources as ws

log = logging.getLogger(__name__)

USER_AGENT = "Dossra/0.1 (norm watch)"
PAGE_PAUSE_SECONDS = 3.0  # between two feed or page requests (fair use)


def add_alert(s: Session, *, kind: str, title: str, body: str | None, dedupe_key: str, norm_id=None, project_id=None,
              watch_id=None) -> bool:
    res = s.execute(insert(Alert).values(id=uuid.uuid4(), kind=kind, title=title[:500], body=body, norm_id=norm_id,
                                         project_id=project_id, watch_id=watch_id, dedupe_key=dedupe_key[:300])
                    .on_conflict_do_nothing(index_elements=["dedupe_key"]).returning(Alert.id))
    return res.first() is not None  # rowcount is not reliable for ON CONFLICT DO NOTHING


def replacement_alerts(s: Session) -> int:
    n = 0
    rows = s.execute(select(ProjectNorm, Norm, Project).join(Norm, Norm.id == ProjectNorm.norm_id)
                     .join(Project, Project.id == ProjectNorm.project_id)
                     .where(Norm.status.in_(("ersetzt", "zurückgezogen")), Project.status == "aktiv"))
    for _pn, norm, proj in rows:
        new = s.get(Norm, norm.replaced_by_id) if norm.replaced_by_id else None
        if new is not None:
            title = f"{proj.number} {proj.name}: {norm.code}:{norm.edition} ist ersetzt durch {new.code}:{new.edition}"
            body = (f"Das Projekt arbeitet mit {norm.code}, Ausgabe {norm.edition}. Seit "
                    f"{new.valid_from.strftime('%d.%m.%Y') if new.valid_from else 'kurzem'} gilt Ausgabe {new.edition}. "
                    "Prüfe, welche Ausgabe für das Projekt massgebend ist (z. B. Stand der Baueingabe).")
        else:
            title = f"{proj.number} {proj.name}: {norm.code}:{norm.edition} ist {norm.status}"
            body = "Prüfe, welche Ausgabe für das Projekt massgebend ist."
        n += add_alert(s, kind="norm_replaced", title=title, body=body, norm_id=norm.id, project_id=proj.id,
                       dedupe_key=f"norm_replaced:{proj.id}:{norm.id}")
    return n


@jobs.handler("norms.check_replacements")
def check_replacements(ctx: JobContext) -> dict:
    with session_scope() as s:
        return {"alerts": replacement_alerts(s)}


def replace_edition(s: Session, old: Norm, *, edition: str, valid_from=None, title: str | None = None) -> Norm:
    """A new edition appears: register it, mark the old one replaced and raise alerts for projects at once."""
    new = Norm(code=old.code, edition=edition, title=title or old.title, publisher=old.publisher, status="gültig",
               valid_from=valid_from, topics=list(old.topics), keywords=list(old.keywords), sections=[],
               viewer_url=old.viewer_url, office_note=None, verified=False, pack=old.pack,
               full_text_url=old.full_text_url, file_path=old.file_path)
    s.add(new)
    s.flush()
    old.status, old.replaced_by_id = "ersetzt", new.id
    s.flush()
    replacement_alerts(s)
    jobs.enqueue(s, kind="norms.reindex", dedupe_key=jobs.ALL)
    return new


def _page_fingerprint(html: str) -> str:
    text_ = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    text_ = re.sub(r"<[^>]+>", " ", text_)
    text_ = re.sub(r"\s+", " ", text_).strip()
    return hashlib.sha384(text_.encode()).hexdigest()


@jobs.handler("norms.check_watches")
def check_watches(ctx: JobContext) -> dict:
    """Weekly: add automatic watches for Grundlagen entries, then ask every source whether something changed.
    Fedlex and EUR-Lex get one query each for all their acts; feeds and pages one request each, a few seconds
    apart (fair use). The first check of a watch only records the current version."""
    if not get_settings().outbound_enabled:
        return {"skipped": "outbound calls are off"}
    with session_scope() as s:
        added = ws.ensure_auto_watches(s)
        watches = [(w.id, w.source, w.url) for w in s.scalars(select(Watch).where(Watch.enabled).order_by(Watch.name))]
    if added:
        log.info("%d Grundlagen neu verfolgt", added, extra=joblog.OK)
    result = {"added": added, "checked": 0, "changed": 0, "failed": 0}
    with httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
        for source, ask, key_of in (("fedlex", ws.fedlex_latest, ws.fedlex_eli), ("eurlex", ws.eurlex_latest, ws.celex)):
            batch = [(wid, key_of(url)) for wid, src, url in watches if src == source]
            batch = [(wid, key) for wid, key in batch if key]
            if not batch:
                continue
            joblog.step(ws.SOURCE_LABELS[source])
            try:
                latest, error = ask(client, sorted({key for _, key in batch})), None
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                latest, error = {}, f"Fehler: {type(exc).__name__}"
                log.warning("%s nicht erreichbar: %s", ws.SOURCE_LABELS[source], type(exc).__name__)
            for wid, key in batch:
                version = latest.get(key)
                _record(wid, version=version, error=error or (None if version else "Fehler: bei der Quelle nicht gefunden"),
                        result=result)
        pages = [(wid, src, url) for wid, src, url in watches if src in ("rss", "seite")]
        if pages:
            joblog.step("Newsfeeds und Seiten")
        for i, (wid, src, url) in enumerate(pages):
            if i:
                time.sleep(PAGE_PAUSE_SECONDS)
            try:
                r = client.get(url)
                r.raise_for_status()
                if src == "rss":
                    items = ws.feed_items(r.text)
                    _record(wid, version=items[0]["date"] if items else None, items=items, result=result,
                            error=None if items else "Fehler: Newsfeed ohne Einträge")
                else:
                    _record(wid, fingerprint=_page_fingerprint(r.text), status=f"ok ({r.status_code})", result=result)
            except (httpx.HTTPError, ET.ParseError, ValueError) as exc:
                log.warning("%s: %s", url, type(exc).__name__)
                _record(wid, error=f"Fehler: {type(exc).__name__}", result=result)
    return result


def _record(wid, *, result: dict, version: str | None = None, items: list[dict] | None = None,
            fingerprint: str | None = None, status: str | None = None, error: str | None = None) -> None:
    """Store one check and raise the alert when the watch changed since the last check."""
    with session_scope() as s:
        w = s.get(Watch, wid)
        if w is None:
            return
        w.last_checked_at = datetime.now(UTC)
        result["checked"] += 1
        if error:
            w.last_status = error
            result["failed"] += 1
            return
        if fingerprint is not None:  # a page: compare the text
            w.last_status = status
            if w.last_hash and fingerprint != w.last_hash:
                w.last_changed_at = datetime.now(UTC)
                add_alert(s, kind="watch_changed", title=f"Geändert: {w.name}",
                          body=f"Die Seite {w.url} hat sich seit der letzten Prüfung geändert.",
                          watch_id=w.id, norm_id=w.norm_id, dedupe_key=f"watch:{w.id}:{fingerprint[:32]}")
                result["changed"] += 1
            w.last_hash = fingerprint
            return
        w.last_status = f"ok, {ws.version_text(w.source, version)}" if w.source != "rss" else "ok"
        if w.last_version and version and version > w.last_version:
            w.last_changed_at = datetime.now(UTC)
            if w.source == "rss":
                new = [it for it in items or [] if it["date"] > w.last_version]
                title = f"Neu bei {w.name}: {new[0]['title']}" if new else f"Neu bei {w.name}"
                body = "\n".join(f"{it['date'][8:10]}.{it['date'][5:7]}.{it['date'][:4]}: {it['title']} {it['link']}"
                                  for it in new[:10])
            else:
                title = f"Neue Fassung: {w.name} ({ws.version_text(w.source, version)})"
                body = (f"{ws.SOURCE_LABELS[w.source]} führt eine neue Fassung: {ws.version_text(w.source, version)} "
                        f"(bisher {ws.version_text(w.source, w.last_version)}). Prüfe, ob sie die Projekte betrifft: "
                        f"{ws.version_link(w.source, w.url, version)}")
            log.info("Geändert: %s", w.name, extra=joblog.OK)
            add_alert(s, kind="watch_changed", title=title, body=body, watch_id=w.id, norm_id=w.norm_id,
                      dedupe_key=f"watch:{w.id}:v:{version}")
            result["changed"] += 1
        if version and (not w.last_version or version > w.last_version):
            w.last_version = version


# --- import ---------------------------------------------------------------------------------------------------------

def upsert_norm(s: Session, row: dict) -> Norm:
    from . import grundlagen as gl  # grundlagen imports this module

    n = s.scalar(select(Norm).where(Norm.code == row["code"], Norm.edition == row["edition"]))
    if n is None:
        n = Norm(code=row["code"], edition=row["edition"], title=row.get("title") or row["code"],
                 pack=gl.default_pack(row["code"], row.get("publisher")))
        s.add(n)
    if row.get("status") == "ungeprüft":  # demo/import shorthand: valid as far as we know, not yet checked
        row = {**row, "status": "gültig", "verified": False}
    for k in ("title", "publisher", "status", "viewer_url", "office_note"):
        if row.get(k):
            setattr(n, k, row[k])
    if row.get("pack") in NORM_PACKS:
        n.pack = row["pack"]
    # Paid standards (SIA, SN, ISO ...) get a link or file only while the office allows their full text.
    if not gl.is_paid(n.code, n.publisher) or gl.get_settings(s)["paid_full_text"]:
        for k in ("full_text_url", "file_path"):
            if row.get(k):
                setattr(n, k, row[k])
    if row.get("licence_note"):
        n.licence_note = row["licence_note"]
    if str(row.get("text_indexed", "")).lower() in ("1", "true", "ja", "yes") and not n.text_indexed:
        if not gl.check_full_text(n.code, n.publisher, n.full_text_url, n.file_path, True,
                                  gl.get_settings(s)["paid_full_text"]):
            s.flush()
            n.text_indexed = True
            gl.request_text(s, n)
    if row.get("deadline"):
        n.deadline = date.fromisoformat(str(row["deadline"]))
    for k in ("topics", "keywords"):
        v = row.get(k)
        if isinstance(v, str):
            v = [x.strip() for x in v.split(";") if x.strip()]
        if v:
            setattr(n, k, v)
    if "sections" in row and isinstance(row["sections"], list):
        n.sections = row["sections"]
    if "verified" in row:
        n.verified = str(row["verified"]).lower() in ("1", "true", "ja", "yes")
    s.flush()
    return n


def import_csv(s: Session, data: str) -> int:
    """Columns: code, edition, title, publisher, status, viewer_url, topics, keywords (lists separated by ;), and
    optionally pack, full_text_url, file_path, deadline (YYYY-MM-DD), text_indexed (ja/nein) and licence_note."""
    n = 0
    for row in csv.DictReader(io.StringIO(data)):
        row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        if row.get("code") and row.get("edition"):
            upsert_norm(s, row)
            n += 1
    link_replacements(s)
    replacement_alerts(s)
    jobs.enqueue(s, kind="norms.reindex", dedupe_key=jobs.ALL)
    return n


def link_replacements(s: Session) -> int:
    """A replaced edition without a successor gets the newest valid edition of the same norm (after a CSV import)."""
    n = 0
    for old in s.scalars(select(Norm).where(Norm.status == "ersetzt", Norm.replaced_by_id.is_(None))):
        newer = s.scalars(select(Norm).where(Norm.code == old.code, Norm.status == "gültig", Norm.id != old.id)
                          .order_by(Norm.edition.desc())).first()
        if newer is not None:
            old.replaced_by_id = newer.id
            n += 1
    s.flush()
    return n
