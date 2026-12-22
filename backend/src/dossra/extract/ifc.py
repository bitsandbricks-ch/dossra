"""IFC models (STEP text, ISO 10303-21): names of the project, site, building, storeys, spaces and zones, addresses,
materials, classifications and property values, so that "IfcSpace Gruppenraum" or "EI 30" finds the model.
Geometry is ignored. IFC-ZIP (.ifczip) and binary formats are not read.
"""

from __future__ import annotations

import re
from collections import Counter

from .base import Extracted, ExtractError, Page, clean

# Entity -> label used in the text. Only entities whose strings help a search.
ENTITIES = {
    "IFCPROJECT": "IfcProject", "IFCSITE": "IfcSite", "IFCBUILDING": "IfcBuilding",
    "IFCBUILDINGSTOREY": "IfcBuildingStorey", "IFCSPACE": "IfcSpace", "IFCZONE": "IfcZone",
    "IFCPOSTALADDRESS": "IfcPostalAddress", "IFCMATERIAL": "IfcMaterial",
    "IFCPROPERTYSINGLEVALUE": "IfcPropertySingleValue", "IFCCLASSIFICATIONREFERENCE": "IfcClassificationReference",
    "IFCCLASSIFICATION": "IfcClassification", "IFCORGANIZATION": "IfcOrganization",
    "IFCPROPERTYSET": "IfcPropertySet", "IFCELEMENTQUANTITY": "IfcElementQuantity",
}
_RECORD = re.compile(r"#\d+\s*=\s*([A-Z0-9_]+)\s*\((.*?)\)\s*;\s*$", re.DOTALL | re.MULTILINE)
_STRING = re.compile(r"'((?:[^']|'')*)'")
_GUID = re.compile(r"[0-9A-Za-z_$]{22}")
_ENTITY = re.compile(r"^#\d+\s*=\s*([A-Z0-9_]+)\s*\(", re.MULTILINE)
_SCHEMA = re.compile(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", re.IGNORECASE)
_FILE_NAME = re.compile(r"FILE_NAME\s*\((.*?)\)\s*;", re.DOTALL | re.IGNORECASE)

# Building elements counted for the details panel, with the German name shown there ("Wände 214").
ELEMENTS = {
    "IFCWALL": "Wände", "IFCWALLSTANDARDCASE": "Wände", "IFCSLAB": "Decken", "IFCROOF": "Dächer",
    "IFCCOLUMN": "Stützen", "IFCBEAM": "Träger", "IFCDOOR": "Türen", "IFCWINDOW": "Fenster",
    "IFCSTAIR": "Treppen", "IFCSTAIRFLIGHT": "Treppen", "IFCRAMP": "Rampen", "IFCRAILING": "Geländer",
    "IFCCURTAINWALL": "Vorhangfassaden", "IFCCOVERING": "Beläge", "IFCPLATE": "Platten", "IFCMEMBER": "Profile",
    "IFCFOOTING": "Fundamente", "IFCPILE": "Pfähle", "IFCBUILDINGELEMENTPROXY": "Sonstige Bauteile",
    "IFCFURNISHINGELEMENT": "Möblierung", "IFCFURNITURE": "Möblierung",
}


def decode_ifc_string(s: str) -> str:
    """Undo the STEP string encoding: \\X2\\00FC\\X0\\ -> ü, \\X\\FC -> ü, \\S\\| -> ü, '' -> '."""
    def x2(m: re.Match[str]) -> str:
        h = m.group(1)
        return "".join(chr(int(h[i:i + 4], 16)) for i in range(0, len(h) - 3, 4))

    def x4(m: re.Match[str]) -> str:
        h = m.group(1)
        return "".join(chr(int(h[i:i + 8], 16)) for i in range(0, len(h) - 7, 8))

    s = s.replace("''", "'")
    s = re.sub(r"\\X2\\([0-9A-Fa-f]+)\\X0\\", x2, s)
    s = re.sub(r"\\X4\\([0-9A-Fa-f]+)\\X0\\", x4, s)
    s = re.sub(r"\\X\\([0-9A-Fa-f]{2})", lambda m: bytes([int(m.group(1), 16)]).decode("latin-1"), s)
    s = re.sub(r"\\S\\(.)", lambda m: chr(ord(m.group(1)) + 128), s)
    return s.replace("\\\\", "\\")


def extract_ifc(data: bytes, max_chars: int) -> Extracted:
    head = data[:2000].lstrip()
    if not head.startswith(b"ISO-10303-21"):
        raise ExtractError("IFC-Datei nicht lesbar: keine IFC-Textdatei (STEP)")
    text = data.decode("utf-8", errors="replace")
    lines: list[str] = []
    seen: set[str] = set()
    total = 0
    project = None
    for m in _RECORD.finditer(text):
        label = ENTITIES.get(m.group(1).upper())
        if label is None:
            continue
        values = []
        for raw in _STRING.findall(m.group(2)):
            s = clean(decode_ifc_string(raw))
            if s and not _GUID.fullmatch(s) and s not in values:
                values.append(s)
        if not values:
            continue
        line = f"{label}: {' · '.join(values)}"
        if label == "IfcProject" and project is None:
            project = values[0]
        if line in seen:
            continue
        seen.add(line)
        lines.append(line)
        total += len(line)
        if total > max_chars:
            break
    return Extracted(pages=[Page("Modell", "\n".join(lines))], title=project, meta=ifc_facts(text, lines))


def ifc_facts(text: str, lines: list[str]) -> dict:
    """Schema, program, project, building and counts of storeys, spaces and building elements."""
    out: dict = {}
    m = _SCHEMA.search(text[:20_000])
    if m:
        out["schema"] = m.group(1).upper()
    m = _FILE_NAME.search(text[:20_000])
    if m:
        # FILE_NAME(name, time, (author), (organisation), preprocessor, originating system, authorisation)
        values = [clean(decode_ifc_string(v)) for v in _STRING.findall(m.group(1))]
        system = next((v for v in values[4:6][::-1] if v), "") if len(values) >= 5 else ""
        if system:
            out["program"] = system
    first = {}
    for line in lines:
        label, _, rest = line.partition(": ")
        first.setdefault(label, rest.split(" · ")[0])
    for label, key in (("IfcProject", "project"), ("IfcBuilding", "building")):
        if first.get(label):
            out[key] = first[label]
    counts = Counter(_ENTITY.findall(text))
    if counts["IFCBUILDINGSTOREY"]:
        out["storeys"] = counts["IFCBUILDINGSTOREY"]
    if counts["IFCSPACE"]:
        out["spaces"] = counts["IFCSPACE"]
    by_name: Counter[str] = Counter()
    for entity, name in ELEMENTS.items():
        by_name[name] += counts[entity]
    total = sum(by_name.values())
    if total:
        out["elements"] = total
        out["element_types"] = [f"{name} {n}" for name, n in by_name.most_common() if n]
    return out
