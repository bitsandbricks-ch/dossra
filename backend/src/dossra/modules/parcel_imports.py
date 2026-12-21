"""Exports the office got from a canton, imported for one parcel (issue #197).

The person uploads a file on the parcel's page. Dossra checks it, keeps the original in its data folder
(``DOSSRA_DATA_DIR/parcels/<parcel id>/``, never on the NAS) and shows what the file says about this parcel.

Rules
    - Only in cantons whose terms were checked: the catalogue has a part ``<canton>.importe`` and it is on.
    - The file must fit the parcel: when it names E-GRIDs, this parcel's must be among them.
    - No owner data (see modules/parcels.py): land-register extracts and files with owner fields are refused. The
      office files those in the project folder on the NAS, where the Grundbuch card lists them.

To read another format: write ``read_<format>(data, parcel) -> dict`` and add it to ``READERS``.
"""

from __future__ import annotations

import json
import re
import sqlite3
import struct
import tempfile
import uuid
from collections.abc import Iterable
from io import BytesIO
from pathlib import Path, PurePosixPath

from pypdf import PdfReader
from pypdf.errors import PyPdfError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.auth import Principal
from ..core.config import get_settings
from ..core.models import Parcel, ParcelImport
from ..geo import oereb
from ..geodata import catalog, is_enabled
from .parcels import EXTRACT_WORDS, wgs84_to_lv95

MAX_UPLOAD = 100_000_000
MAX_FEATURES = 50
NEAR_M = 30.0  # points and lines count as "at the parcel" up to this distance from its middle

EGRID_IN_TEXT = re.compile(r"\bCH(?:\s?[0-9]){12}\b")
OWNER_FIELD = re.compile(r"eigent[uü]e?m|owner|propri[eé]t|besitzer", re.I)
LAND_REGISTER = re.compile(r"grundbuch-?\s?auszug|auszug aus dem grundbuch|allein-?eigentum|mit-?eigentum|"
                           r"gesamt-?eigentum", re.I)
OWNER_REFUSED = ("Die Datei enthält Eigentümerdaten. Dossra speichert keine. Leg sie im Projektordner auf dem NAS ab, "
                 "Grundbuchauszüge findet Dossra dort.")


# --- which cantons ------------------------------------------------------------------------------------------------------

def part_key(canton: str) -> str:
    return f"{canton.lower()}.importe"


def refusal(s: Session, x: Parcel) -> str | None:
    """Why nothing can be imported for this parcel, or None."""
    key = part_key(x.canton)
    if not catalog.known(key):
        return f"Für den Kanton {x.canton} sind die Nutzungsbedingungen noch nicht geprüft."
    if not is_enabled(s, key):
        return f"Importe für den Kanton {x.canton} sind unter System › Funktionen ausgeschaltet."
    return None


# --- geometry: is this feature at the parcel? ---------------------------------------------------------------------------

Ring = list[tuple[float, float]]


def _inside(ring: Ring, e: float, n: float) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True):
        if (y1 > n) != (y2 > n) and e < (x2 - x1) * (n - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def _distance(a: tuple[float, float], b: tuple[float, float], e: float, n: float) -> float:
    """From the point (e, n) to the line a-b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dy * dy
    t = max(0.0, min(1.0, ((e - a[0]) * dx + (n - a[1]) * dy) / length)) if length else 0.0
    return ((a[0] + t * dx - e) ** 2 + (a[1] + t * dy - n) ** 2) ** 0.5


def at_parcel(shapes: list[tuple[str, list[Ring]]], x: Parcel) -> bool:
    """An area counts when the parcel's middle lies in it (holes excluded), a point or line when it is near."""
    if x.e is None or x.n is None:
        return False
    for kind, rings in shapes:
        if kind == "area":
            if sum(_inside(r, x.e, x.n) for r in rings) % 2:
                return True
        elif any(_distance(a, b, x.e, x.n) <= NEAR_M for r in rings for a, b in zip(r, r[1:] or r, strict=False)):
            return True
    return False


def _lv95(point: Iterable[float]) -> tuple[float, float]:
    a, b = list(point)[:2]
    if 2_400_000 < a < 2_900_000 and 1_000_000 < b < 1_400_000:
        return float(a), float(b)
    if 5 < a < 11.5 and 45 < b < 48.5:  # GeoJSON's own order: longitude, latitude
        return wgs84_to_lv95(b, a)
    raise ValueError("Koordinaten nicht lesbar. Erwartet wird LV95 (EPSG:2056) oder WGS84.")


def geojson_shapes(g: dict | None) -> list[tuple[str, list[Ring]]]:
    kind, c = (g or {}).get("type"), (g or {}).get("coordinates")
    if kind == "GeometryCollection":
        return [x for part in g.get("geometries") or [] for x in geojson_shapes(part)]
    if not c:
        return []
    if kind in ("Polygon", "MultiPolygon"):
        return [("area", [[_lv95(p) for p in ring] for ring in poly]) for poly in ([c] if kind == "Polygon" else c)]
    if kind in ("LineString", "MultiLineString"):
        return [("line", [[_lv95(p) for p in line] for line in ([c] if kind == "LineString" else c)])]
    return [("line", [[_lv95(p)] for p in ([c] if kind == "Point" else c)])]


def wkb_shapes(b: bytes) -> list[tuple[str, list[Ring]]]:
    """Well-known binary (inside GeoPackage). Curves are not supported and raise ValueError."""
    pos = 0

    def take(fmt: str) -> tuple:
        nonlocal pos
        out = struct.unpack_from(fmt, b, pos)
        pos += struct.calcsize(fmt)
        return out

    def geometry() -> list[tuple[str, list[Ring]]]:
        order = "<" if take("B")[0] else ">"
        code = take(order + "I")[0]
        dims = 2 + {0: 0, 1: 1, 2: 1, 3: 2}.get(code // 1000, 0)
        kind = code % 1000

        def points(count: int) -> Ring:
            return [_lv95(take(f"{order}{dims}d")) for _ in range(count)]

        def count() -> int:
            return take(order + "I")[0]

        if kind == 1:
            return [("line", [points(1)])]
        if kind == 2:
            return [("line", [points(count())])]
        if kind == 3:
            return [("area", [points(count()) for _ in range(count())])]
        if kind in (4, 5, 6, 7):
            return [x for _ in range(count()) for x in geometry()]
        raise ValueError("Die Geometrie im GeoPackage ist nicht lesbar (Kreisbögen werden nicht unterstützt).")

    try:
        return geometry()
    except struct.error as exc:
        raise ValueError("Die Geometrie im GeoPackage ist beschädigt.") from exc


# --- readers: file -> {"egrids": [...], "facts": [{"label", "value"}], "features": [{"layer", "values"}]} -----------------

def _egrids(text: str) -> list[str]:
    return sorted({re.sub(r"\s", "", m) for m in EGRID_IN_TEXT.findall(text)})


def _features(rows: Iterable[tuple[str, dict, list]], x: Parcel) -> dict:
    """Keep the features at the parcel. Refuses the whole file when any row, near or far, names an owner."""
    egrids: set[str] = set()
    found: list[dict] = []
    total = 0
    for layer, values, shapes in rows:
        total += 1
        if any(OWNER_FIELD.search(str(k)) and v not in (None, "") for k, v in values.items()):
            raise ValueError(OWNER_REFUSED)
        values = {str(k): v for k, v in values.items() if isinstance(v, str | int | float) and v != ""}
        ids = _egrids(" ".join(v for v in values.values() if isinstance(v, str)))
        egrids.update(ids)
        if (x.egrid in ids or at_parcel(shapes, x)) and len(found) < MAX_FEATURES:
            found.append({"layer": layer[:200], "values": {k[:100]: str(v)[:500] for k, v in values.items()}})
    if not found:
        raise ValueError(f"In der Datei liegt nichts auf dieser Parzelle ({total} Objekte geprüft).")
    # Many parcels in one export are normal: it fits as soon as something in it lies on this one.
    return {"egrids": sorted(egrids), "facts": [{"label": "Objekte in der Datei", "value": str(total)}],
            "features": found, "fits": True}


def read_pdf(data: bytes, x: Parcel) -> dict:
    try:
        reader = PdfReader(BytesIO(data))
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except (PyPdfError, ValueError, KeyError) as exc:
        raise ValueError("Das PDF ist nicht lesbar.") from exc
    if len(text.strip()) < 20:
        raise ValueError("Das PDF hat keinen lesbaren Text (Scan). Leg es im Projektordner auf dem NAS ab, dort liest "
                         "Dossra es mit Texterkennung.")
    if LAND_REGISTER.search(text):
        raise ValueError(OWNER_REFUSED)
    return {"egrids": _egrids(text), "facts": [{"label": "Seiten", "value": str(len(reader.pages))}], "features": []}


def read_json(data: bytes, x: Parcel) -> dict:
    """GeoJSON, or an ÖREB extract as JSON."""
    try:
        doc = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("Die JSON-Datei ist nicht lesbar.") from exc
    if not isinstance(doc, dict):
        raise ValueError("Weder GeoJSON noch ein ÖREB-Auszug.")
    if doc.get("type") == "FeatureCollection":
        return _features(((str(doc.get("name") or "GeoJSON"), f.get("properties") or {},
                           geojson_shapes(f.get("geometry"))) for f in doc.get("features") or []), x)
    if "GetExtractByIdResponse" in doc or "extract" in doc:
        return read_oereb(doc)
    raise ValueError("Weder GeoJSON noch ein ÖREB-Auszug.")


def read_oereb(doc: dict) -> dict:
    info = oereb.summarize(doc)
    if not info["egrid"]:
        raise ValueError("Der ÖREB-Auszug nennt keine Parzelle (E-GRID).")
    affected = [t["name"] for t in info["themes"] if t["affected"]]
    facts = [("Stand", str(info["created"] or "")[:10]), ("Zone", info["zone_label"]),
             ("Lärmempfindlichkeit", info["es"] and f"ES {info['es']}"),
             ("Fläche", info["area"] and f"{info['area']} m²"), ("Betroffene Themen", ", ".join(affected))]
    return {"egrids": [info["egrid"].upper()], "features": [],
            "facts": [{"label": label, "value": value} for label, value in facts if value]}


def read_gpkg(data: bytes, x: Parcel) -> dict:
    with tempfile.NamedTemporaryFile(suffix=".gpkg") as tmp:
        tmp.write(data)
        tmp.flush()
        db = sqlite3.connect(f"file:{tmp.name}?mode=ro", uri=True)
        try:
            db.row_factory = sqlite3.Row
            return _features(_gpkg_rows(db), x)
        except sqlite3.Error as exc:
            raise ValueError("Das GeoPackage ist nicht lesbar.") from exc
        finally:
            db.close()


def _gpkg_rows(db: sqlite3.Connection) -> Iterable[tuple[str, dict, list]]:
    for table, column in db.execute("SELECT table_name, column_name FROM gpkg_geometry_columns").fetchall():
        name = table.replace('"', '""')
        for row in db.execute(f'SELECT * FROM "{name}"'):  # noqa: S608 - quoted, read-only, the office's own file
            yield table, {k: row[k] for k in row.keys() if k != column}, _gpkg_shapes(row[column])


def _gpkg_shapes(blob: bytes | None) -> list[tuple[str, list[Ring]]]:
    if not blob:
        return []
    if blob[:2] != b"GP":
        raise ValueError("Die Geometrie im GeoPackage ist beschädigt.")
    flags = blob[3]
    if flags & 0x10:  # empty geometry
        return []
    envelope = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}.get((flags >> 1) & 7, 0)
    return wkb_shapes(blob[8 + envelope:])


READERS = {"pdf": read_pdf, "geojson": read_json, "json": read_json, "gpkg": read_gpkg}
MEDIA = {"pdf": "application/pdf", "geojson": "application/geo+json", "json": "application/json",
         "gpkg": "application/geopackage+sqlite3"}
FORMATS = "PDF, ÖREB-Auszug (JSON), GeoJSON oder GeoPackage"


def read(name: str, data: bytes, x: Parcel) -> dict:
    """Check and read one file for this parcel. Raises ValueError with a German message."""
    ext = PurePosixPath(name).suffix.lower().lstrip(".")
    if ext not in READERS:
        raise ValueError(f"Dieses Format liest Dossra noch nicht. Möglich: {FORMATS}.")
    if len(data) > MAX_UPLOAD:
        raise ValueError("Die Datei ist zu gross (höchstens 100 MB).")
    if any(w in name.lower() for w in EXTRACT_WORDS):
        raise ValueError(OWNER_REFUSED)
    out = READERS[ext](data, x)
    if not out.pop("fits", False) and out["egrids"] and x.egrid not in out["egrids"]:
        raise ValueError(f"Die Datei gehört zu {', '.join(out['egrids'][:3])}, nicht zu dieser Parzelle ({x.egrid}).")
    out["egrid_found"] = x.egrid in out["egrids"]
    return out


# --- storing --------------------------------------------------------------------------------------------------------------

def file_path(i: ParcelImport) -> Path:
    return get_settings().data_dir / "parcels" / str(i.parcel_id) / f"{i.id}.{i.ext}"


def save(s: Session, p: Principal, x: Parcel, name: str, data: bytes, source: str) -> ParcelImport:
    name = PurePosixPath(name.replace("\\", "/")).name
    if why := refusal(s, x):
        raise ValueError(why)
    result = read(name, data, x)
    i = ParcelImport(id=uuid.uuid4(), parcel_id=x.id, name=name[:300], ext=PurePosixPath(name).suffix.lower()[1:],
                     size=len(data), source=source.strip()[:200] or f"Kanton {x.canton}", data=result,
                     uploaded_by=p.id, uploaded_by_name=p.name)
    path = file_path(i)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(path)
    s.add(i)
    s.flush()
    return i


def remove(s: Session, i: ParcelImport) -> None:
    file_path(i).unlink(missing_ok=True)
    s.delete(i)


def may_remove(p: Principal, i: ParcelImport) -> bool:
    return p.is_admin or i.uploaded_by == p.id


def overview(s: Session, p: Principal, x: Parcel) -> dict:
    rows = s.scalars(select(ParcelImport).where(ParcelImport.parcel_id == x.id)
                     .order_by(ParcelImport.created_at.desc()))
    part = catalog.PARTS.get(part_key(x.canton))
    return {"refusal": refusal(s, x), "formats": FORMATS, "terms": part.terms if part else None,
            "terms_url": part.terms_url if part else None,
            "items": [{"id": str(i.id), "name": i.name, "size": i.size, "source": i.source,
                       "uploaded_by": i.uploaded_by_name, "created_at": i.created_at.isoformat(),
                       "can_delete": may_remove(p, i), "egrid_found": i.data.get("egrid_found", False),
                       "facts": i.data.get("facts") or [], "features": i.data.get("features") or []} for i in rows]}
