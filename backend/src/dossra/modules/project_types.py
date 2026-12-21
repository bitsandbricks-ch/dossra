"""Project types (board "Idee 22"): each project has a type, and the type decides which module parts it shows.

Projekte belongs to Dossra Basis (ADR-0001). A type only adds a module's parts to a project, such as the Grundstück
tab. "allgemein" needs no module and is always there. Every other type belongs to one module and can be picked for a
new project only while that module may start new work (active, trial, grace). When a module ends, its projects keep
their type and their tabs, read-only, because data is never locked away.

To add a type: add it to TYPES (and to TYPE_TEXT in web/src/pages/projects/api.ts). To add a part: add its key to
PARTS, list it on the types that use it, and show the tab in web/src/pages/projects/ProjectTabs.tsx.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from . import features
from . import licence as licences

# Parts a type can add to a project. Only "grundstueck" is built; the others are planned and stay off until then.
PARTS = ("grundstueck",)


@dataclass(frozen=True)
class ProjectType:
    id: str
    label: str
    hint: str  # one line under the label in the picker
    module: str | None  # module id in core/module_registry.py; None = Basis
    parts: tuple[str, ...] = ()


TYPES: tuple[ProjectType, ...] = (
    ProjectType("allgemein", "Allgemein", "Ohne Modul, nur Dateien und Suche", None),
    ProjectType("architektur", "Architektur", "Bauprojekt mit Adresse und Parzelle", "architektur", ("grundstueck",)),
    ProjectType("ingenieur", "Ingenieur", "Statik, HLKSE, Bauphysik", "ingenieur", ("grundstueck",)),
    ProjectType("immobilien", "Immobilien", "Liegenschaft mit Adresse und Parzelle", "immobilien", ("grundstueck",)),
    ProjectType("tech", "Tech", "IT-Projekt, Software, Infrastruktur", "tech"),
    ProjectType("treuhand", "Treuhand", "Mandat, Steuern, Fristen", "treuhand"),
    ProjectType("privat", "Privat", "Familie, Haushalt, eigene Ablage", "privat"),
)
BY_ID = {t.id: t for t in TYPES}
BASE = "allgemein"

# The type a new project starts with, by the office's preset (System › Funktionen). Also used once by migration 0008
# for projects that existed before types.
PRESET_TYPE = {"architektur": "architektur", "ingenieur": "ingenieur", "it": "tech", "treuhand": "treuhand",
               "immobilien": "immobilien", "privat": "privat"}


def type_for_preset(preset: str | None) -> str:
    return PRESET_TYPE.get(preset or "", BASE)


def has_part(type_id: str, part: str) -> bool:
    t = BY_ID.get(type_id)
    return t is not None and part in t.parts


def _states(s: Session) -> dict[str, Any]:
    return {m.manifest.id: m for m in licences.modules(s)}


def options(s: Session) -> dict[str, Any]:
    """Every type with what the licence says about it now, for the picker and the project pages.

    ``selectable``: may be picked for a new project (Basis, or the module may start new work).
    ``licensed``: the module is or was in the licence (active, trial, grace, expired). Types that never were are left
    out of the picker but still named on a project that has one, e.g. after a key was replaced."""
    states = _states(s)
    out = []
    for t in TYPES:
        m = states.get(t.module) if t.module else None
        out.append({
            "id": t.id, "label": t.label, "hint": t.hint, "module": t.module, "parts": list(t.parts),
            "state": m.state if m else "active", "state_label": m.label if m else None,
            "selectable": m is None or m.writable,
            "licensed": m is None or m.state != "not_licensed",
        })
    preset = features.get(s)["preset"]
    default = type_for_preset(preset)
    if not next(o["selectable"] for o in out if o["id"] == default):
        default = BASE
    return {"types": out, "default": default}


def selectable(s: Session, type_id: str) -> bool:
    t = BY_ID.get(type_id)
    if t is None:
        return False
    return t.module is None or licences.module_allowed(s, t.module)


def label(type_id: str) -> str:
    t = BY_ID.get(type_id)
    return t.label if t else type_id


def info(s: Session, type_id: str) -> dict[str, Any]:
    """What a project of this type shows: its label, its parts and whether new work may start in them."""
    t = BY_ID.get(type_id) or BY_ID[BASE]
    return {"id": t.id, "label": t.label, "parts": list(t.parts), "writable": selectable(s, t.id)}


def part_writable(s: Session, type_id: str, part: str) -> bool:
    """May new work start in this part of a project of this type (e.g. fetch Grundstück data)?"""
    return has_part(type_id, part) and selectable(s, type_id)


__all__ = ["BASE", "BY_ID", "PARTS", "PRESET_TYPE", "TYPES", "has_part", "info", "label", "options", "part_writable",
           "selectable", "type_for_preset"]
