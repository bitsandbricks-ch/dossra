"""System › Funktionen: what Dossra reads (content) and which areas the office sees, plus presets by industry.

Stored as one JSON value in ``app_setting`` under the key "features". Nothing stored yet means the preset
"architektur" (everything the pilot office uses) and ``setup_done`` false, so admins see the setup step once.

- **Content** switches change what the indexer reads (``modules/indexing.py`` asks ``reads()``). Changing one
  re-reads the matching files: switched on, they get their text; switched off, they keep only name and folder.
- **Areas** only hide things: the rail, the search filters and the norms in search results. Their data stays, so
  switching an area on again brings everything back.
- **Presets** set both and rename labels (Projekte -> Mandanten). Changing any switch by hand makes the preset
  "eigene".

To add a switch: add its key to CONTENT or AREAS, give it a value in every preset, and add its German label in
web/src/features.ts. To add a preset: add it to PRESETS here and to PRESET_TEXT in web/src/features.ts.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from ..core import jobs
from ..core.models import DOC_ERROR, DOC_INDEXED, DOC_PENDING, AppSetting, Document
from ..extract import AUDIO_EXT, IMAGE_EXT, TEXT_EXT, VIDEO_EXT

KEY = "features"

CONTENT = ("text", "ocr", "photos", "videos", "plans", "music")
AREAS = ("projects", "norms", "parcels", "questions", "duplicates", "notes", "feed")

# File endings per content switch. OCR has none of its own: it decides whether scans (PDF pages without text, images)
# are run through Tesseract.
CONTENT_EXT: dict[str, frozenset[str]] = {
    "text": frozenset({"pdf", "docx", "docm", "xlsx", "xlsm", "pptx", "eml", "zip"} | TEXT_EXT),
    "photos": frozenset(IMAGE_EXT),
    "videos": frozenset(VIDEO_EXT),
    "plans": frozenset({"ifc", "dxf"}),
    "music": frozenset(AUDIO_EXT),
}

# Labels a preset renames: projects (singular, plural and the "new" button, whose German ending depends on the word).
DEFAULT_LABELS = {"project": "Projekt", "projects": "Projekte", "new_project": "Neues Projekt"}


def _on(*keys: str, of: tuple[str, ...]) -> dict[str, bool]:
    return {k: k in keys for k in of}


PRESETS: dict[str, dict[str, Any]] = {
    "architektur": {
        "content": _on("text", "ocr", "photos", "videos", "plans", of=CONTENT),
        "areas": _on("projects", "norms", "parcels", "questions", "duplicates", "notes", "feed", of=AREAS),
        "labels": {},
    },
    "ingenieur": {
        "content": _on("text", "ocr", "photos", "plans", of=CONTENT),
        "areas": _on("projects", "norms", "parcels", "questions", "duplicates", "notes", "feed", of=AREAS),
        "labels": {},
    },
    "it": {
        "content": _on("text", "ocr", of=CONTENT),
        "areas": _on("projects", "questions", "duplicates", "notes", "feed", of=AREAS),
        "labels": {},
    },
    "treuhand": {
        "content": _on("text", "ocr", of=CONTENT),
        "areas": _on("projects", "questions", "duplicates", "notes", "feed", of=AREAS),
        "labels": {"project": "Mandant", "projects": "Mandanten", "new_project": "Neuer Mandant"},
    },
    "immobilien": {
        "content": _on("text", "ocr", "photos", "plans", of=CONTENT),
        "areas": _on("projects", "norms", "parcels", "questions", "duplicates", "notes", "feed", of=AREAS),
        "labels": {"project": "Liegenschaft", "projects": "Liegenschaften", "new_project": "Neue Liegenschaft"},
    },
    "handwerk": {
        "content": _on("text", "ocr", "photos", "plans", of=CONTENT),
        "areas": _on("projects", "norms", "duplicates", "notes", "feed", of=AREAS),
        "labels": {"project": "Auftrag", "projects": "Aufträge", "new_project": "Neuer Auftrag"},
    },
    "privat": {
        "content": _on("text", "ocr", "photos", "videos", "music", of=CONTENT),
        "areas": _on("duplicates", of=AREAS),
        "labels": {},
    },
    "nur_dateisuche": {
        "content": _on("text", "ocr", of=CONTENT),
        "areas": _on(of=AREAS),
        "labels": {},
    },
}
CUSTOM = "eigene"
DEFAULT_PRESET = "architektur"


def _from_preset(name: str) -> dict[str, Any]:
    p = PRESETS[name]
    return {"preset": name, "content": dict(p["content"]), "areas": dict(p["areas"]),
            "labels": {**DEFAULT_LABELS, **p["labels"]}}


def get(s: Session) -> dict[str, Any]:
    """The current switches: {preset, content, areas, labels, setup_done}. Unknown or missing keys get the default
    preset's value, so a new switch added in an update starts as the pilot office has it."""
    row = s.get(AppSetting, KEY)
    stored = row.value if row else {}
    base = _from_preset(stored.get("preset") if stored.get("preset") in PRESETS else DEFAULT_PRESET)
    out = {
        "preset": stored.get("preset") if stored.get("preset") in (*PRESETS, CUSTOM) else DEFAULT_PRESET,
        "content": {k: bool(stored.get("content", {}).get(k, base["content"][k])) for k in CONTENT},
        "areas": {k: bool(stored.get("areas", {}).get(k, base["areas"][k])) for k in AREAS},
        "labels": {**DEFAULT_LABELS, **{k: v for k, v in stored.get("labels", {}).items() if k in DEFAULT_LABELS}},
        "setup_done": bool(stored.get("setup_done", False)),
    }
    return out


def save(s: Session, *, preset: str | None = None, content: dict[str, bool] | None = None,
         areas: dict[str, bool] | None = None, actor_id: uuid.UUID | None = None) -> dict[str, Any]:
    """Apply a preset and/or single switches, mark the setup as done and re-read files whose content switch changed.
    A preset comes first; switches given with it override it and make it "eigene"."""
    if preset is not None and preset not in (*PRESETS, CUSTOM):
        raise ValueError(f"Unbekannte Vorlage: {preset}")
    before = get(s)
    new = dict(before)
    if preset in PRESETS:
        new.update(_from_preset(preset))
    elif preset == CUSTOM:
        new["preset"] = CUSTOM
    changed_by_hand = False
    for name, given, keys in (("content", content, CONTENT), ("areas", areas, AREAS)):
        for k, v in (given or {}).items():
            if k not in keys:
                raise ValueError(f"Unbekannte Funktion: {k}")
            if new[name][k] != bool(v):
                new[name] = {**new[name], k: bool(v)}
                changed_by_hand = True
    if changed_by_hand and new["preset"] != CUSTOM:
        new["preset"] = CUSTOM  # keeps the labels of the preset it came from
    new["setup_done"] = True
    row = s.get(AppSetting, KEY)
    if row is None:
        row = AppSetting(key=KEY)
        s.add(row)
    row.value = new
    row.updated_by = actor_id
    s.flush()
    reread = changed_content(before["content"], new["content"])
    if reread:
        request_reread(s, reread, actor_id=str(actor_id) if actor_id else None)
    return {**new, "reread": sorted(reread)}


def changed_content(before: dict[str, bool], after: dict[str, bool]) -> set[str]:
    """File endings to read again after a content change. OCR changes re-read PDFs and images."""
    out: set[str] = set()
    for k in CONTENT:
        if before.get(k) != after.get(k):
            out |= CONTENT_EXT.get(k, frozenset()) if k != "ocr" else {"pdf"} | IMAGE_EXT
    return out


def request_reread(s: Session, exts: set[str], actor_id: str | None = None) -> int:
    """Mark the files with these endings as pending and start the job that reads them."""
    n = s.execute(update(Document).where(Document.ext.in_(sorted(exts)), Document.status.in_([DOC_INDEXED, DOC_ERROR]))
                  .values(status=DOC_PENDING)).rowcount or 0
    if n:
        jobs.enqueue(s, kind="index.process_pending", actor_id=actor_id, dedupe_key=jobs.ALL)
    return n


def reads(features: dict[str, Any], ext: str) -> tuple[bool, bool, bool]:
    """For the indexer: (read the file, run OCR, keep photo metadata). Images are read for OCR even with photo
    metadata off; the metadata page is then dropped."""
    content = features["content"]
    ext = ext.lower()
    if ext in IMAGE_EXT:
        return content["photos"] or content["ocr"], content["ocr"], content["photos"]
    for key, endings in CONTENT_EXT.items():
        if ext in endings:
            return content[key], content["ocr"], True
    return True, content["ocr"], True


def area_on(s: Session, area: str) -> bool:
    return get(s)["areas"][area]


def presets() -> dict[str, dict[str, Any]]:
    """Every preset with its full switches and labels, for the setup step and the Funktionen page."""
    return {name: {k: v for k, v in _from_preset(name).items() if k != "preset"} for name in PRESETS}


__all__ = ["AREAS", "CONTENT", "CUSTOM", "PRESETS", "area_on", "changed_content", "get", "presets", "reads",
           "request_reread", "save"]
