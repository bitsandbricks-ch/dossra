"""Sign in and out. Session cookie: HttpOnly, SameSite=Lax, Secure when DOSSRA_SECURE_COOKIES is on."""

from __future__ import annotations

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..core import audit, auth
from ..core.config import get_settings
from ..modules import ai_settings, features
from .deps import DB, principal

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Login(BaseModel):
    email: str
    password: str


def _me(s: Session, p: auth.Principal) -> dict:
    # Which areas are on and what they are called (System › Funktionen), so the web app can draw the rail.
    f = features.get(s)
    return {"id": str(p.id), "email": p.email, "name": p.name, "role": p.role, "nas_groups": list(p.nas_groups),
            "office": get_settings().office_name, "mode": get_settings().mode,
            "ai": ai_settings.available(s),
            "features": {"preset": f["preset"], "content": f["content"], "areas": f["areas"], "labels": f["labels"],
                         "setup_done": f["setup_done"]}}


@router.post("/login")
def login(body: Login, response: Response, s: Session = DB) -> dict:
    u = auth.authenticate(s, body.email, body.password)
    if u is None:
        raise HTTPException(401, "E-Mail oder Passwort stimmt nicht.")
    token = auth.create_session(s, u)
    st = get_settings()
    response.set_cookie(auth.COOKIE, token, httponly=True, samesite="lax", secure=st.secure_cookies,
                        max_age=st.session_hours * 3600, path="/")
    audit.record(s, u.id, "auth.login")
    return _me(s, auth.principal_of(u))


@router.post("/logout")
def logout(response: Response, s: Session = DB, dossra_session: str | None = Cookie(default=None)) -> dict:
    if dossra_session:
        auth.end_session(s, dossra_session)
    response.delete_cookie(auth.COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(s: Session = DB, p: auth.Principal = Depends(principal)) -> dict:
    return _me(s, p)
