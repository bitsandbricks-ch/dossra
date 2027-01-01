"""Tags on files: the tree, and putting tags on a file. Rules: modules/tags.py."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..core import audit
from ..core.access import may_see
from ..core.auth import Principal
from ..core.models import Document, DocumentTag, Tag
from ..modules import tags
from .deps import DB, principal

router = APIRouter(prefix="/api/tags", tags=["tags"])


class TagIn(BaseModel):
    path: str = Field(min_length=1, max_length=600, description='"Plan" or "Projekt > Phase > Plan"')
    parent_id: uuid.UUID | None = Field(None, description="The path starts below this tag; null: at the top")


class TagPatch(BaseModel):
    name: str | None = Field(None, max_length=200)
    parent_id: uuid.UUID | None = None


def _tag(s: Session, tag_id: uuid.UUID) -> Tag:
    t = s.get(Tag, tag_id)
    if t is None:
        raise HTTPException(404, "Diesen Tag gibt es nicht mehr.")
    return t


def _own_tag(s: Session, p: Principal, tag_id: uuid.UUID) -> Tag:
    t = _tag(s, tag_id)
    if not tags.may_change(p, t):
        raise HTTPException(403, "Diesen Tag ändern können nur Admins und wer ihn erstellt hat.")
    return t


def _out(s: Session, t: Tag) -> dict:
    return {"id": str(t.id), "name": t.name, "path": tags.tree(s).path(t)}


@router.get("")
def list_tags(s: Session = DB, p: Principal = Depends(principal)) -> list[dict]:
    return tags.listing(s, p)


@router.post("", status_code=201)
def create_tag(body: TagIn, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    """The tag with this path. Missing levels are created; a tag that exists already is returned as it is."""
    try:
        return _out(s, tags.create(s, p, body.path, body.parent_id))
    except tags.TagError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.patch("/{tag_id}")
def change_tag(tag_id: uuid.UUID, body: TagPatch, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    """Rename (`name`) or move (`parent_id`, null for the top). What is left out stays."""
    t = _own_tag(s, p, tag_id)
    sent = body.model_fields_set
    try:
        tags.change(s, t, t.name if body.name is None else body.name, body.parent_id if "parent_id" in sent else t.parent_id)
    except tags.TagError as exc:
        raise HTTPException(422, str(exc)) from exc
    s.flush()
    out = _out(s, t)
    audit.record(s, p.id, "tag.update", str(t.id), path=out["path"])
    return out


@router.delete("/{tag_id}", status_code=204)
def delete_tag(tag_id: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> None:
    t = _own_tag(s, p, tag_id)
    path = tags.tree(s).path(t)
    try:
        tags.remove(s, t)
    except tags.TagError as exc:
        raise HTTPException(409, str(exc)) from exc
    audit.record(s, p.id, "tag.delete", str(tag_id), path=path)


def _visible_doc(s: Session, p: Principal, doc_id: uuid.UUID) -> None:
    d = s.get(Document, doc_id)
    if d is None or not may_see(p.nas_groups, d.groups):  # not visible -> 404, never 403
        raise HTTPException(404, "Nicht gefunden.")


@router.put("/{tag_id}/files/{doc_id}")
def tag_file(tag_id: uuid.UUID, doc_id: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> list[dict]:
    """Put the tag on a file. Answers with all tags of the file."""
    _visible_doc(s, p, doc_id)
    t = _tag(s, tag_id)
    s.execute(insert(DocumentTag).values(document_id=doc_id, tag_id=t.id, created_by=p.id).on_conflict_do_nothing())
    return tags.of_document(s, doc_id)


@router.delete("/{tag_id}/files/{doc_id}")
def untag_file(tag_id: uuid.UUID, doc_id: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> list[dict]:
    """Take the tag off a file. Answers with the tags that are left."""
    _visible_doc(s, p, doc_id)
    s.execute(delete(DocumentTag).where(DocumentTag.tag_id == tag_id, DocumentTag.document_id == doc_id))
    return tags.of_document(s, doc_id)
