"""DXF drawings: text on the drawing (TEXT, MTEXT, block attributes such as the title block, dimension overrides)
and the layer names, so "Grundriss EG", a room name or "M 1:100" finds the plan. One page per layout: "Modell"
and each paper space layout ("Layout Plan A1"). Read with ezdxf (MIT), which repairs common flaws.
DWG is a different, closed format and is not read (name and path only).
"""

from __future__ import annotations

import io

from .base import Extracted, ExtractError, Page, clean
from .meta import plan_info

_TEXT_TYPES = ("TEXT", "MTEXT", "ATTRIB", "ATTDEF", "DIMENSION", "INSERT")


def _texts(layout) -> list[str]:
    out: list[str] = []
    for e in layout.query(" ".join(_TEXT_TYPES)):
        kind = e.dxftype()
        if kind == "MTEXT":
            out.append(e.plain_text())
        elif kind in ("TEXT", "ATTDEF"):
            out.append(e.dxf.get("text", ""))
        elif kind == "DIMENSION":
            t = e.dxf.get("text", "")
            if t and t not in ("<>", " "):
                out.append(t.replace("<>", ""))
        elif kind == "INSERT":
            out.extend(a.dxf.get("text", "") for a in e.attribs)  # title block fields
    return [t for t in out if t and t.strip()]


def extract_dxf(data: bytes) -> Extracted:
    from ezdxf import recover
    from ezdxf.lldxf.const import DXFStructureError

    try:
        doc, _auditor = recover.read(io.BytesIO(data))
    except DXFStructureError as exc:
        raise ExtractError("DXF-Datei ist beschädigt und nicht lesbar") from exc
    pages: list[Page] = []
    model = _texts(doc.modelspace())
    layers = sorted({layer.dxf.name for layer in doc.layers if layer.dxf.name not in ("0", "Defpoints")})
    text = "\n".join(model + ([f"Layer: {', '.join(layers)}"] if layers else []))
    pages.append(Page("Modell", clean(text)))
    for lay in doc.layouts:
        if lay.is_modelspace:
            continue
        t = _texts(lay)
        if t:
            pages.append(Page(f"Layout {lay.name}", clean("\n".join(t))))
    pages = [p for p in pages if p.text]
    return Extracted(pages=pages, meta=dxf_facts(doc, layers, pages))


# DXF unit codes ($INSUNITS) shown in the details panel; other codes are left out.
_UNITS = {1: "Zoll", 2: "Fuss", 4: "Millimeter", 5: "Zentimeter", 6: "Meter", 7: "Kilometer"}


def dxf_facts(doc, layers: list[str], pages: list[Page]) -> dict:  # noqa: ANN001 - ezdxf Drawing
    """Version, units, layers, named blocks, and the title block facts (plan number, scale, index)."""
    out: dict = {"version": doc.acad_release}
    if _UNITS.get(doc.units):
        out["units"] = _UNITS[doc.units]
    if layers:
        out["layers"] = len(layers)
        out["layer_names"] = layers[:30]
    blocks = sorted(b.name for b in doc.blocks if not b.name.startswith("*") and not b.is_any_layout)
    if blocks:
        out["blocks"] = blocks[:20]
    # The title block is usually on a paper space layout; the model space is the fallback.
    for page in sorted(pages, key=lambda p: p.label == "Modell"):
        facts = plan_info(page.text)
        if facts:
            out.update(facts)
            break
    return out
