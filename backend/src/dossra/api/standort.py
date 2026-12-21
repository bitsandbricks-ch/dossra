"""Address lookup (stage 3, first canton SZ): best effort through the public geo.admin.ch search API. Only the
address typed by the person leaves the office; nothing from the NAS. Off when DOSSRA_OUTBOUND_ENABLED=false."""

from __future__ import annotations

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query

from ..core.auth import Principal
from ..core.config import get_settings
from .deps import principal

router = APIRouter(prefix="/api/standort", tags=["standort"])

GEO_SEARCH = "https://api3.geo.admin.ch/rest/services/api/SearchServer"


@router.get("/suche")
def address_search(q: str = Query(min_length=3, max_length=200), p: Principal = Depends(principal)) -> list[dict]:
    if not get_settings().outbound_enabled:
        raise HTTPException(503, "Externe Abfragen sind ausgeschaltet.")
    try:
        r = httpx.get(GEO_SEARCH, params={"searchText": q, "type": "locations", "origins": "address,parcel",
                                          "limit": 8, "sr": 2056}, timeout=10)
        r.raise_for_status()
    except httpx.HTTPError as exc:
        raise HTTPException(502, f"geo.admin.ch nicht erreichbar ({type(exc).__name__}).") from exc
    out = []
    for item in r.json().get("results", []):
        a = item.get("attrs", {})
        out.append({"label": a.get("label", "").replace("<b>", "").replace("</b>", ""), "origin": a.get("origin"),
                    "e": a.get("y"), "n": a.get("x"), "lat": a.get("lat"), "lon": a.get("lon"),
                    "source": "geo.admin.ch (swisstopo)"})
    return out
