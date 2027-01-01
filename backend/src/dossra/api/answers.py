"""Saved AI answers of the whole office, without names. Rules: modules/answers.py."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.auth import Principal
from ..core.models import Project
from ..modules import answers, site, tags
from ..modules import projects as proj
from ..search.index import get_index
from ..search.service import Searcher
from .deps import DB, principal

router = APIRouter(prefix="/api/answers", tags=["answers"])


class Correction(BaseModel):
    """What is right, and the place that says so: a page (as in `sources` of an answer) and its words."""

    text: str = Field(min_length=3, max_length=600)
    kind: str = Field(pattern="^(file|norm)$")
    id: uuid.UUID
    ref: int
    quote: str = Field(min_length=3, max_length=600)


class Doubt(BaseModel):
    doubted: bool


def _saved(s: Session, p: Principal, answer_id: uuid.UUID) -> answers.Saved:
    saved = answers.to_correct(s, p, get_index(), answer_id)
    if saved is None:
        raise HTTPException(404, "Antwort nicht gefunden.")
    return saved


@router.get("")
def list_answers(q: str = Query("", max_length=500), projekt: list[uuid.UUID] | None = Query(None),
                 datei: uuid.UUID | None = None, norm: uuid.UUID | None = None, s: Session = DB,
                 p: Principal = Depends(principal)) -> list[dict]:
    """Saved answers that fit a search, or with only `projekt` all of those projects, or those that cite a file (`datei`)
    or an entry of the Grundlagen (`norm`). `chat_id` is set on the person's own answers only."""
    if any(proj.get_visible(s, p, x) is None for x in projekt or []):
        raise HTTPException(404, "Projekt nicht gefunden.")
    if datei or norm:
        found = answers.citing(s, p, get_index(), "file" if datei else "norm", datei or norm)
    else:
        found = answers.find(s, p, get_index(), q, projekt)
    names = {x.id: x for x in s.scalars(select(Project).where(Project.id.in_({f.chat.project_id for f in found})))}
    return [{"id": str(f.row.id), "question": f.row.question, "created": f.row.created_at.isoformat(), "answer": f.answer,
             "doubted": f.row.doubted_at is not None,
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


@router.get("/seiten")
def find_pages(q: str = Query(max_length=500), s: Session = DB, p: Principal = Depends(principal)) -> list[dict]:
    """Pages to choose as the source of a correction."""
    searcher = Searcher(get_index(), lambda t: proj.resolve_numbers(s, p, t), lambda f, v: site.resolve_field(s, p, f, v),
                        lambda t: tags.resolve(s, t))
    return answers.pages(s, p, searcher, q)


@router.post("/{answer_id}/korrektur", status_code=204)
def correct(answer_id: uuid.UUID, body: Correction, s: Session = DB, p: Principal = Depends(principal)) -> None:
    """"Korrigieren": the corrected answer counts at once, for everybody."""
    try:
        answers.correct(s, p, get_index(), _saved(s, p, answer_id), body.text.strip(), body.kind, str(body.id), body.ref,
                        body.quote.strip())
    except answers.CorrectionError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/{answer_id}/fraglich", status_code=204)
def doubt(answer_id: uuid.UUID, body: Doubt, s: Session = DB, p: Principal = Depends(principal)) -> None:
    answers.doubt(s, p, _saved(s, p, answer_id), body.doubted)


@router.get("/{answer_id}/verlauf")
def history(answer_id: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> list[dict]:
    """The version that counts (`id` null), then the earlier ones. Nobody is told who corrected."""
    saved = _saved(s, p, answer_id)
    rows = [(None, saved.row.created_at, saved.answer),
            *((str(v.id), v.created_at, a) for v, a in answers.history(s, p, get_index(), saved))]
    return [{"id": i, "created": at.isoformat(), "corrected": a["corrected"], "text": " ".join(x["text"] for x in a["summary"]),
             "sources": [x["label"] for x in a["sources"]]} for i, at, a in rows]


@router.post("/{answer_id}/verlauf/{version_id}", status_code=204)
def restore(answer_id: uuid.UUID, version_id: uuid.UUID, s: Session = DB, p: Principal = Depends(principal)) -> None:
    if not answers.restore(s, p, get_index(), _saved(s, p, answer_id), version_id):
        raise HTTPException(404, "Version nicht gefunden.")
