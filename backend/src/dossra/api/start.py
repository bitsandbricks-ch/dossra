"""Start page (board "Start", Idee 3): GET /api/start. The rules are in modules/start.py; docs/web.md."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..core.auth import Principal
from ..core.models import SavedSearch
from ..modules import saved_searches as saved
from ..modules import start as start_mod
from . import search as search_api
from .deps import DB, principal

router = APIRouter(prefix="/api", tags=["start"])

# A saved search's "neu" count looks at its newest results only.
SAVED_NEWEST = 100


@router.get("/start")
def start(s: Session = DB, p: Principal = Depends(principal)) -> dict:
    def run(x: SavedSearch) -> list[str]:
        result = search_api.search(q=x.query, projekt=[x.project_id] if x.project_id else None,
                                   typ=saved.extensions_for(x.types) or None, quelle=None, jahr=None,
                                   tag=None, ordner=None, unterordner=True, offset=0, limit=SAVED_NEWEST, sort="neu",
                                   ausschluss="an", s=s, p=p)
        return [h["id"] for h in result["hits"]]

    return start_mod.start(s, p, datetime.now(UTC), run)
