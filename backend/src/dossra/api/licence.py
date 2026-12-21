"""Licence: status for everyone (banner), details and installing a key for admins. See docs/licensing.md."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.auth import Principal
from ..core.licence import MAX_TEXT, LicenceError
from ..modules import licence
from .deps import DB, admin, principal

router = APIRouter(tags=["licence"])


class LicenceIn(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT, description="The key as issued, with the BEGIN and END lines")


@router.get("/api/licence")
def get_licence(s: Session = DB, p: Principal = Depends(principal)) -> dict:
    """Everyone: state, whether indexing runs, warnings. Admins also: licensee, dates, limits and usage."""
    st = licence.status(s)
    if p.is_admin:
        return st.as_dict(full=True, usage=licence.usage(s))
    return st.as_dict(full=False)


@router.put("/api/admin/licence")
def put_licence(body: LicenceIn, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    """Install a licence key. It is checked offline against the public keys built into this version."""
    try:
        licence.install(s, body.text, actor_id=p.id)
    except LicenceError as exc:
        raise HTTPException(422, str(exc)) from None
    return licence.status(s).as_dict(full=True, usage=licence.usage(s))


def require_indexing(s: Session) -> None:
    """402 for a manual sync when no valid licence is installed."""
    if not licence.indexing_allowed(s):
        raise HTTPException(402, "Ohne gültige Lizenz ist die Indexierung pausiert. Die Suche läuft weiter. "
                                 "Lizenzschlüssel unter System › Lizenz eintragen.")
