"""One module's settings page (System › Module und Lizenz › Einstellungen, /admin/lizenz/<id>).

This only reads. Every switch on the page is one that exists elsewhere, and is changed there:

- content and areas: ``PUT /api/admin/features`` (modules/features.py),
- cantons and federal data parts: ``PUT /api/admin/daten/{key}`` (geodata/service.py), which refuses to switch on a
  canton the licence does not cover.

Which switches a module shows is declared in core/module_registry.py (``switches`` and ``parcels``).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..core.auth import Principal
from ..geodata import catalog, service
from ..modules import features, licence
from .daten import part_info
from .deps import DB, admin

router = APIRouter(tags=["licence"])


@router.get("/api/admin/modules/{module_id}")
def get_module(module_id: str, s: Session = DB, p: Principal = Depends(admin)) -> dict:
    status = next((m for m in licence.modules(s) if m.manifest.id == module_id), None)
    if status is None:
        raise HTTPException(404, "Dieses Modul gibt es nicht.")
    manifest = status.manifest
    current = features.get(s)
    out = {
        "module": status.as_dict(),
        "switches": [{"store": x.store, "key": x.key, "label": x.label, "help": x.help,
                      "on": current[x.store][x.key]} for x in manifest.switches],
        "cantons": None,
        "data": None,
    }
    if manifest.parcels:
        rows = service.settings(s)
        on = service.checker(s, rows)
        licensed = licence.licensed_cantons(s)
        # `on` is the office's own switch, also for a canton that is not licensed: the page shows that one locked.
        out["cantons"] = [{
            "code": code, "name": name, "key": code.lower(), "licensed": licensed is None or code in licensed,
            "on": rows[code.lower()].enabled if code.lower() in rows else catalog.default_on(code.lower()),
        } for code, name in sorted(catalog.CANTONS, key=lambda c: c[1])]
        counts = service.item_counts(s)
        out["data"] = {"key": catalog.SCHWEIZ.key, "enabled": on(catalog.SCHWEIZ.key),
                       "parts": [part_info(x, rows, counts, on) for x in catalog.SCHWEIZ.parts]}
    return out
