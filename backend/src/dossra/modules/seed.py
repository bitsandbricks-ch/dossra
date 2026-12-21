"""Loads demo or pilot data: ``dossra seed seed.json``. Format (agreed with the demo-data thread):

{"projects": [{"number", "name", "phase", "status", "address", "municipality", "canton", "tags", "visibility",
               "folders": ["path below the source"], "norms": ["SIA 358:2010"]}],
 "users": [{"email", "name", "role", "nas_groups", "password"?, "projects": {"2104": "leitung"}}],
 "access_rules": [{"path", "groups", "note"?}],
 # privat mode (docs/privat.md):
 "tax_items": [{"label", "set": {"label"?, "detail"?, "query"?, "expected"?}}],
 "deadlines": [{"kind", "title", "due", "note"?, "file"?: "path below the source"}],
 "paid_bills": [{"file", "paid_on"}]}

Folders and rules attach to the source named by ``--source``. Idempotent: running it twice changes nothing.
"""

from __future__ import annotations

import secrets
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import auth
from ..core.access import norm_prefix
from ..core.models import (
    AccessRule,
    BillPayment,
    Deadline,
    Document,
    Norm,
    Project,
    ProjectFolder,
    ProjectMember,
    ProjectNorm,
    Source,
    TaxItem,
    User,
)
from . import features, parcels, project_types
from .home import ensure_tax_items
from .indexing import request_refresh
from .norms import replacement_alerts


def _norm(s: Session, ref: str) -> Norm | None:
    code, _, edition = ref.rpartition(":")
    if not code:
        code, edition = ref, ""
    q = select(Norm).where(Norm.code == code.strip())
    if edition:
        q = q.where(Norm.edition == edition.strip())
    return s.scalars(q.order_by(Norm.edition.desc())).first()


def load(s: Session, data: dict[str, Any], source: Source | None) -> dict[str, int]:
    out = {"projects": 0, "users": 0, "rules": 0, "folders": 0, "norm_links": 0, "missing_norms": 0, "parcels": 0}
    by_number: dict[str, Project] = {}
    for p in data.get("projects", []):
        x = s.scalar(select(Project).where(Project.number == str(p["number"])))
        if x is None:
            # The seed file may name a type; otherwise the office's preset decides (Architekturbüro -> architektur).
            x = Project(number=str(p["number"]), name=p["name"],
                        type=p.get("type") or project_types.type_for_preset(features.get(s)["preset"]))
            s.add(x)
            out["projects"] += 1
        for k in ("name", "phase", "status", "address", "municipality", "canton", "egrid", "description", "visibility"):
            if p.get(k):
                setattr(x, k, p[k])
        x.tags = list(p.get("tags") or x.tags or [])
        s.flush()
        by_number[x.number] = x
        if source is not None:
            for f in p.get("folders", []):
                prefix = norm_prefix(f)
                if not s.scalar(select(ProjectFolder).where(ProjectFolder.project_id == x.id,
                                                            ProjectFolder.source_id == source.id,
                                                            ProjectFolder.path_prefix == prefix)):
                    s.add(ProjectFolder(project_id=x.id, source_id=source.id, path_prefix=prefix))
                    out["folders"] += 1
        for ref in p.get("norms", []):
            n = _norm(s, ref)
            if n is None:
                out["missing_norms"] += 1
            elif s.get(ProjectNorm, (x.id, n.id)) is None:
                s.add(ProjectNorm(project_id=x.id, norm_id=n.id))
                out["norm_links"] += 1
    # Grundstücke register (demo parcels, public data only).
    out["parcels"] = parcels.load_demo(s, data.get("parcels", []))
    for u in data.get("users", []):
        email = u["email"].strip().lower()
        x = s.scalar(select(User).where(User.email == email))
        if x is None:
            x = User(email=email, name=u.get("name") or email,
                     password_hash=auth.hash_password(u.get("password") or secrets.token_urlsafe(18)))
            s.add(x)
            out["users"] += 1
        x.role = u.get("role", x.role or "member")
        x.nas_groups = sorted(set(u.get("nas_groups") or []))
        s.flush()
        for number, role in (u.get("projects") or {}).items():
            pr = by_number.get(str(number)) or s.scalar(select(Project).where(Project.number == str(number)))
            if pr is None:
                continue
            m = s.get(ProjectMember, (pr.id, x.id))
            if m is None:
                s.add(ProjectMember(project_id=pr.id, user_id=x.id, role=role))
            else:
                m.role = role
    if source is not None:
        for r in data.get("access_rules", []):
            prefix = norm_prefix(r["path"])
            rule = s.scalar(select(AccessRule).where(AccessRule.source_id == source.id, AccessRule.path_prefix == prefix))
            if rule is None:
                rule = AccessRule(source_id=source.id, path_prefix=prefix)
                s.add(rule)
                out["rules"] += 1
            rule.groups, rule.note = sorted(set(r.get("groups") or [])), r.get("note")
        s.flush()
        request_refresh(s, source.id)
    _load_privat(s, data, source, out)
    s.flush()
    replacement_alerts(s)
    return out


def _doc(s: Session, source: Source | None, path: str | None) -> Document | None:
    if source is None or not path:
        return None
    return s.scalar(select(Document).where(Document.source_id == source.id, Document.rel_path == path))


def _load_privat(s: Session, data: dict[str, Any], source: Source | None, out: dict[str, int]) -> None:
    """Steuerordner lines, deadlines and paid bills (privat mode). Files are found by path once they are indexed;
    a file not indexed yet is left out (run the seed again after the first sync)."""
    if data.get("tax_items"):
        items = {x.label: x for x in ensure_tax_items(s)}
        for t in data["tax_items"]:
            x: TaxItem | None = items.get(t["label"]) or items.get(t.get("set", {}).get("label", ""))
            if x is not None:
                for k, v in t.get("set", {}).items():
                    setattr(x, k, v)
    for d in data.get("deadlines", []):
        due = date.fromisoformat(d["due"])
        x = s.scalar(select(Deadline).where(Deadline.title == d["title"], Deadline.kind == d["kind"]))
        if x is None:
            x = Deadline(kind=d["kind"], title=d["title"], due=due)
            s.add(x)
            out["deadlines"] = out.get("deadlines", 0) + 1
        x.due, x.note = due, d.get("note")
        doc = _doc(s, source, d.get("file"))
        x.document_id = doc.id if doc else None
    for b in data.get("paid_bills", []):
        doc = _doc(s, source, b["file"])
        if doc is not None and s.get(BillPayment, doc.id) is None:
            s.add(BillPayment(document_id=doc.id, paid_on=date.fromisoformat(b["paid_on"])))
