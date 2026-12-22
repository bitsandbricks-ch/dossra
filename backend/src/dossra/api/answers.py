"""Saved AI answers of the whole office, without names. Rules: modules/answers.py."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.auth import Principal
from ..core.models import Project
from ..modules import answers
from ..modules import projects as proj
from ..search.index import get_index
from .deps import DB, principal

router = APIRouter(prefix="/api/answers", tags=["answers"])


@router.get("")
def list_answers(q: str = Query("", max_length=500), projekt: list[uuid.UUID] | None = Query(None), s: Session = DB,
                 p: Principal = Depends(principal)) -> list[dict]:
    """Saved answers that fit a search, or with only `projekt` all of those projects. `chat_id` is set on the
    person's own answers only."""
    if any(proj.get_visible(s, p, x) is None for x in projekt or []):
        raise HTTPException(404, "Projekt nicht gefunden.")
    found = answers.find(s, p, get_index(), q, projekt)
    names = {x.id: x for x in s.scalars(select(Project).where(Project.id.in_({f.chat.project_id for f in found})))}
    return [{"id": str(f.row.id), "question": f.row.question, "created": f.row.created_at.isoformat(), "answer": f.answer,
             "project": {"id": str(pr.id), "number": pr.number, "name": pr.name}
             if f.chat.project_id and (pr := names.get(f.chat.project_id)) else None,
             "chat_id": str(f.chat.id) if f.chat.user_id == p.id else None} for f in found]


@router.post("/{answer_id}/chat")
def go_on(answer_id: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    """"Im Chat weiterfragen": the person's own chat with this answer, or a new one that starts with it."""
    saved = answers.get(s, p, get_index(), answer_id)
    if saved is None:
        raise HTTPException(404, "Antwort nicht gefunden.")
    return {"chat_id": str(answers.go_on(s, p, saved).id)}
