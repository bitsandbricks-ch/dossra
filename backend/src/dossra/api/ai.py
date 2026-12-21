"""KI-Antworten in search: ask a question or a follow-up question (modules/ai_answers.py)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.auth import Principal
from ..modules import ai_answers, ai_settings, site
from ..modules import projects as proj
from ..search.index import get_index
from ..search.service import Searcher
from .deps import DB, principal

router = APIRouter(prefix="/api/ai", tags=["ai"])


class TurnIn(BaseModel):
    frage: str = Field(max_length=500)
    antwort: str = Field(max_length=2000)


class CitedPage(BaseModel):
    """A source of an earlier answer: its ``id`` and ``ref``."""

    id: uuid.UUID
    ref: int


class Question(BaseModel):
    """The question and the search page's filters (same meaning as in GET /api/search). A follow-up question also has
    the talk so far (`verlauf`, oldest first) and the pages its answers cited (`belege`)."""

    q: str = Field(min_length=2, max_length=500)
    projekt: list[uuid.UUID] = []
    typ: list[str] = []
    quelle: list[uuid.UUID] = []
    jahr: str | None = Field(None, max_length=9)
    ordner: str | None = Field(None, max_length=2000)
    unterordner: bool = True
    normen: str | None = Field(None, pattern="^(aus|nur)$")
    verlauf: list[TurnIn] = Field([], max_length=5)
    belege: list[CitedPage] = Field([], max_length=40)


@router.post("/answer")
def ask(body: Question, s: Session = DB, p: Principal = Depends(principal)) -> dict:
    if not ai_settings.available(s):
        raise HTTPException(409, "KI-Antworten sind ausgeschaltet.")
    numbers = None
    if body.projekt:
        projects = [proj.get_visible(s, p, x) for x in body.projekt]
        if None in projects:
            raise HTTPException(404, "Projekt nicht gefunden.")
        numbers = [x.number.lower() for x in projects]
    if not ai_answers.count_question(p.id):
        raise HTTPException(429, f"Höchstens {ai_answers.MAX_PER_HOUR} Fragen pro Stunde. Versuch es später nochmals.")
    searcher = Searcher(get_index(), lambda t: proj.resolve_numbers(s, p, t), lambda f, v: site.resolve_field(s, p, f, v))
    in_folder = bool(body.ordner and body.ordner.strip("/"))
    try:
        return ai_answers.answer(
            s, p, searcher, body.q, talk=[ai_answers.Turn(t.frage, t.antwort) for t in body.verlauf],
            cited={(str(x.id), x.ref) for x in body.belege}, with_files=body.normen != "nur",
            with_norms=body.normen != "aus" and not in_folder,
            project_numbers=numbers, ext=body.typ or None, sources=[str(x) for x in body.quelle], year=body.jahr,
            folder=body.ordner, subfolders=body.unterordner)
    except ai_answers.AiError as exc:
        raise HTTPException(502, str(exc)) from exc
