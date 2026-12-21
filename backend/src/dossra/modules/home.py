"""Privat mode (Idee 18): the Start page of Dossra on a family NAS. docs/privat.md explains each card.

Everything here reads what Dossra already indexed and only shows it: nothing is sent anywhere, nothing is paid,
nothing is deleted. The tax card is a reference ("Nachschlagen, keine Steuerberatung"), never advice.

Every list respects the viewer's NAS groups, the same as search: a file someone may not see is never counted,
shown or put in the ZIP.
"""

from __future__ import annotations

import io
import re
import uuid
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core.access import EVERYONE
from ..core.auth import Principal
from ..core.config import get_settings
from ..core.models import DEADLINE_KINDS, BillPayment, Deadline, Document, DocumentPage, TaxItem
from ..search.index import get_index
from ..search.service import Searcher

# --- Steuerordner ---------------------------------------------------------------------------------------------------

# The lines a new install starts with. The household can change the search and the expected count later.
DEFAULT_TAX_ITEMS: list[dict[str, Any]] = [
    {"label": "Lohnausweis", "detail": "Arbeitgeber", "query": 'Lohnausweis OR "certificat de salaire"'},
    {"label": "Säule 3a Bescheinigung", "detail": "Bank", "sum_amounts": True,
     "query": '"Säule 3a" OR "gebundene Vorsorge" OR Vorsorgekonto'},
    {"label": "Krankenkasse Prämien", "detail": "Prämienübersicht",
     "query": "Prämienübersicht OR Prämienbestätigung OR Prämienausweis"},
    {"label": "Kontoauszüge 31.12.", "detail": "Bank", "query": "Kontoauszug OR Saldobestätigung OR Vermögensausweis"},
    {"label": "Spenden", "detail": "Bestätigungen", "sum_amounts": True,
     "query": "Spendenbestätigung OR Zuwendungsbestätigung OR Spendenquittung"},
    {"label": "Weiterbildung", "detail": "Kursbestätigung", "query": "Weiterbildung AND (Rechnung OR Bestätigung)"},
]

# Säule 3a maximum for employees with a pension fund ("kleiner Abzug"), CHF, as published by the BSV/ESTV.
# Add the next year here when the Federal Council sets it (every two years). Source: bsv.admin.ch, "Die 3. Säule".
PILLAR_3A_MAX = {2025: 7258, 2026: 7258}

DBG_ART_33 = "https://www.fedlex.admin.ch/eli/cc/1991/1184_1184_1184/de#art_33"

# Per canton: the page with the official Wegleitung and the usual filing date. Add a canton by adding a line.
CANTONS: dict[str, dict[str, str]] = {
    "SZ": {"wegleitung": "https://www.sz.ch/privatpersonen/steuern/steuern-natuerliche-personen/"
                         "wegleitungen-lohnausweise-formulare-und-berechnungshilfen/"
                         "wegleitungen-lohnausweise-formulare-und-berechnungshilfen.html/72-512-445-3489-3376-8336",
           "deadline": "31.03."},
}

_AMOUNT = re.compile(r"(?:CHF|Fr\.)\s*([0-9][0-9'’ ]*[.,][0-9]{2})|([0-9][0-9'’ ]*[.,][0-9]{2})\s*(?:CHF|Fr\.)")
_TOTAL_WORDS = re.compile(r"total|betrag|einzahlung|spende|summe|beitrag", re.I)


def tax_year(today: date) -> int:
    """The year the household is collecting for: the running year from October, the past year until September
    (the return for 2026 is filed in spring 2027)."""
    return today.year if today.month >= 10 else today.year - 1


def parse_amount(raw: str) -> float:
    return float(raw.replace("'", "").replace("’", "").replace(" ", "").replace(",", "."))


def amount_in(text: str) -> float | None:
    """The amount a document is about: the one on a line with Total, Betrag, Einzahlung ... if there is one, else the
    largest CHF amount. None when the text has no CHF amount."""
    best_total, best_any = None, None
    for line in text.splitlines():
        for m in _AMOUNT.finditer(line):
            v = parse_amount(m.group(1) or m.group(2))
            best_any = v if best_any is None else max(best_any, v)
            if _TOTAL_WORDS.search(line):
                best_total = v if best_total is None else max(best_total, v)
    return best_total if best_total is not None else best_any


def chf(v: float) -> str:
    """7258 -> "7'258", 184.5 -> "184.50" (Swiss style)."""
    whole = int(round(v * 100)) // 100
    cents = int(round(v * 100)) % 100
    s = f"{whole:,}".replace(",", "'")
    return s if cents == 0 else f"{s}.{cents:02d}"


def ensure_tax_items(s: Session) -> list[TaxItem]:
    items = list(s.scalars(select(TaxItem).order_by(TaxItem.position, TaxItem.label)))
    if not items:
        for i, d in enumerate(DEFAULT_TAX_ITEMS):
            s.add(TaxItem(position=i, expected=1, sum_amounts=d.get("sum_amounts", False), label=d["label"],
                          detail=d["detail"], query=d["query"]))
        s.flush()
        items = list(s.scalars(select(TaxItem).order_by(TaxItem.position, TaxItem.label)))
    return items


def _visible(p: Principal):
    return Document.groups.overlap(list(p.nas_groups) + [EVERYONE])


def _text(s: Session, doc_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    out: dict[uuid.UUID, list[str]] = {}
    for did, t in s.execute(select(DocumentPage.document_id, DocumentPage.text)
                            .where(DocumentPage.document_id.in_(doc_ids)).order_by(DocumentPage.page_no)):
        out.setdefault(did, []).append(t)
    return {k: "\n".join(v) for k, v in out.items()}


def find_docs(s: Session, p: Principal, query: str, limit: int = 50) -> list[Document]:
    """Files the viewer may see that match a Dossra search, best first."""
    r = Searcher(get_index()).search(query, groups=list(p.nas_groups), limit=limit, with_norms=False)
    ids = [uuid.UUID(h.doc_id) for h in r.hits]
    if not ids:
        return []
    docs = {d.id: d for d in s.scalars(select(Document).where(Document.id.in_(ids), _visible(p)))}
    return [docs[i] for i in ids if i in docs]


@dataclass
class TaxLine:
    item: TaxItem
    docs: list[Document] = field(default_factory=list)
    total: float | None = None

    @property
    def status(self) -> str:
        if not self.docs:
            return "fehlt"
        return "gefunden" if len(self.docs) >= self.item.expected else "teilweise"

    @property
    def detail(self) -> str:
        base = self.item.detail or ""
        if self.item.sum_amounts and self.total is not None:
            if len(self.docs) > 1:
                return f"{len(self.docs)} Belege · {chf(self.total)} CHF"
            return f"{base} · {chf(self.total)} CHF" if base else f"{chf(self.total)} CHF"
        return base


def tax_folder(s: Session, p: Principal, today: date) -> dict:
    year = tax_year(today)
    lines: list[TaxLine] = []
    for item in ensure_tax_items(s):
        line = TaxLine(item, find_docs(s, p, f"({item.query}) AND {year}", limit=max(item.expected, 1) * 5))
        if item.sum_amounts and line.docs:
            texts = _text(s, [d.id for d in line.docs])
            amounts = [a for a in (amount_in(texts.get(d.id, "")) for d in line.docs) if a is not None]
            line.total = sum(amounts) if amounts else None
        lines.append(line)
    canton = (get_settings().home_canton or "").upper() or None
    info = CANTONS.get(canton or "", {})
    pillar = next((ln for ln in lines if "3a" in ln.item.label), None)
    note = None
    if pillar is not None and year in PILLAR_3A_MAX:
        limit = PILLAR_3A_MAX[year]
        if pillar.total is not None and pillar.total >= limit:
            note = f"Säule 3a: Höchstbetrag {year} laut ESTV erreicht."
        else:
            note = f"Säule 3a: Höchstbetrag {year} laut ESTV {chf(limit)} CHF."
    ready = sum(1 for ln in lines if ln.status == "gefunden")
    return {
        "year": year, "canton": canton,
        "deadline": f"{info['deadline']}{year + 1}" if info.get("deadline") else None,
        "ready": ready, "total": len(lines), "note": note,
        "links": [{"label": "DBG Art. 33", "href": DBG_ART_33}]
        + ([{"label": f"Wegleitung {canton} {year}", "href": info["wegleitung"]}] if info.get("wegleitung") else []),
        "items": [{"id": str(ln.item.id), "label": ln.item.label, "detail": ln.detail, "base_detail": ln.item.detail,
                   "status": ln.status,
                   "found": len(ln.docs), "expected": ln.item.expected, "query": ln.item.query,
                   "files": [{"id": str(d.id), "name": d.name, "path": d.rel_path} for d in ln.docs]}
                  for ln in lines],
    }


def tax_zip(s: Session, p: Principal, today: date, read) -> tuple[str, bytes]:  # noqa: ANN001 - read(doc) -> bytes
    """Every file the Steuerordner found, one folder per line, as a ZIP. ``read`` reads a file through its source."""
    folder = tax_folder(s, p, today)
    buf = io.BytesIO()
    seen: set[str] = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for i, item in enumerate(folder["items"], start=1):
            for f in item["files"]:
                d = s.get(Document, uuid.UUID(f["id"]))
                name = f"{i:02d} {item['label']}/{d.name}"
                while name in seen:  # two files with the same name in one line
                    stem, dot, ext = name.rpartition(".")
                    name = f"{stem} (2){dot}{ext}" if dot else name + " (2)"
                seen.add(name)
                z.writestr(name, read(d))
        z.writestr("LIESMICH.txt", (
            f"Steuerordner {folder['year']}, zusammengestellt von Dossra am {today.strftime('%d.%m.%Y')}.\n"
            "Nachschlagen, keine Steuerberatung: prüfe die Belege selbst.\n\n"
            + "\n".join(f"{it['label']}: {it['found']} von {it['expected']}" for it in folder["items"]) + "\n"))
    return f"Steuerordner-{folder['year']}.zip", buf.getvalue()


# --- QR bills -------------------------------------------------------------------------------------------------------

# A Swiss QR bill always has a payment part with these headings (in one of four languages).
QR_BILL_QUERY = '(Zahlteil OR "Section paiement" OR "Sezione pagamento" OR "Payment part") AND (Empfangsschein OR ' \
                'Récépissé OR Ricevuta OR Receipt)'
_DUE = re.compile(r"(?:zahlbar bis|fällig(?: am| bis)?|fälligkeit|zahlungsfrist|payable jusqu'au)\s*:?\s*"
                  r"(\d{1,2})\.(\d{1,2})\.(\d{4})", re.I)
_IBAN = re.compile(r"^(CH|LI)\d{2}[0-9A-Z ]{10,}$")


@dataclass
class Bill:
    creditor: str | None
    amount: float | None
    currency: str
    due: date | None


def parse_qr_bill(text: str) -> Bill:
    """Creditor, amount and due date from the text of a QR bill. The payment part says "Konto / Zahlbar an", then
    the IBAN, then the creditor's name; "Währung Betrag" is followed by e.g. "CHF 184.50". The due date is not part
    of the QR code, so it comes from the invoice text ("zahlbar bis 31.12.2026")."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    creditor = None
    for i, ln in enumerate(lines):
        if re.match(r"^(konto\s*/\s*)?zahlbar an$", ln, re.I):
            for nxt in lines[i + 1:i + 4]:
                if not _IBAN.match(nxt.replace(" ", "") if nxt[:2] in ("CH", "LI") else nxt):
                    creditor = nxt
                    break
            break
    amount, currency = None, "CHF"
    for i, ln in enumerate(lines):
        if re.match(r"^währung\s+betrag$", ln, re.I) and i + 1 < len(lines):
            m = re.match(r"^(CHF|EUR)\s+([0-9][0-9' ]*[.,][0-9]{2})$", lines[i + 1])
            if m:
                currency, amount = m.group(1), parse_amount(m.group(2))
            break
    if amount is None:
        amount = amount_in(text)
    due = None
    m = _DUE.search(text)
    if m:
        try:
            due = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            due = None
    return Bill(creditor, amount, currency, due)


def bills(s: Session, p: Principal, limit: int = 50) -> list[dict]:
    """QR bills, open ones first by due date, then paid ones, most recently paid first."""
    docs = find_docs(s, p, QR_BILL_QUERY, limit=200)
    if not docs:
        return []
    texts = _text(s, [d.id for d in docs])
    paid = {b.document_id: b for b in s.scalars(select(BillPayment).where(
        BillPayment.document_id.in_([d.id for d in docs])))}
    out = []
    for d in docs:
        b = parse_qr_bill(texts.get(d.id, ""))
        pay = paid.get(d.id)
        out.append({"id": str(d.id), "name": d.name, "creditor": b.creditor or (d.title or d.name.rsplit(".", 1)[0]),
                    "amount": b.amount, "currency": b.currency, "due": b.due.isoformat() if b.due else None,
                    "paid": pay.paid_on.isoformat() if pay else None})
    open_ = sorted((x for x in out if not x["paid"]), key=lambda x: x["due"] or "9999-12-31")
    done = sorted((x for x in out if x["paid"]), key=lambda x: x["paid"], reverse=True)
    return (open_ + done)[:limit]


def mark_paid(s: Session, p: Principal, doc_id: uuid.UUID, paid: bool, today: date) -> bool:
    """False when the viewer may not see the file (the API answers 404)."""
    d = s.scalar(select(Document).where(Document.id == doc_id, _visible(p)))
    if d is None:
        return False
    row = s.get(BillPayment, doc_id)
    if paid and row is None:
        s.add(BillPayment(document_id=doc_id, paid_on=today, marked_by=p.id))
    elif not paid and row is not None:
        s.delete(row)
    s.flush()
    return True


# --- deadlines ------------------------------------------------------------------------------------------------------

# What the date means for each kind, as the line under the title says it.
DEADLINE_VERB = {"ausweis": "läuft ab", "vertrag": "kündbar bis", "versicherung": "Kündigung bis", "garantie": "bis"}


def until(due: date, today: date) -> str:
    """How far away a date is, as the right column of the Fristen card: "in 69 T.", "in 4 Mt.", or the year."""
    days = (due - today).days
    if days < 0:
        return "abgelaufen"
    if days == 0:
        return "heute"
    if days <= 90:
        return f"in {days} T."
    if days <= 240:
        return f"in {round(days / 30.44)} Mt."
    return str(due.year)


def deadline_dict(x: Deadline, today: date) -> dict:
    right = until(x.due, today)
    # When the right column already shows the year, the line under the title leaves it out.
    when = x.due.strftime("%d.%m.") if right == str(x.due.year) else x.due.strftime("%d.%m.%Y")
    detail = f"{DEADLINE_VERB[x.kind]} {when}" + (f" · {x.note}" if x.note else "")
    return {"id": str(x.id), "kind": x.kind, "title": x.title, "due": x.due.isoformat(), "note": x.note,
            "document_id": str(x.document_id) if x.document_id else None, "detail": detail, "until": right}


def next_per_kind(items: list[Deadline]) -> list[Deadline]:
    """The Start card: the next date of each kind, in the order ID, contract, insurance, warranty (as on the mock).
    ``items`` must be sorted by date."""
    first: dict[str, Deadline] = {}
    for x in items:
        first.setdefault(x.kind, x)
    return [first[k] for k in DEADLINE_KINDS if k in first]


def deadlines(s: Session, today: date, include_past: bool = False) -> list[Deadline]:
    q = select(Deadline).order_by(Deadline.due, Deadline.title)
    if not include_past:
        q = q.where(Deadline.due >= today - timedelta(days=30))
    return list(s.scalars(q))


# --- photos ---------------------------------------------------------------------------------------------------------

PHOTO_EXT = ("jpg", "jpeg", "png", "webp", "heic", "tif", "tiff")
SHOWABLE = ("jpg", "jpeg", "png", "webp")  # the browser can show these as they are
_TAKEN = re.compile(r"Aufgenommen: (\d{2})\.(\d{2})\.(\d{4})")


def on_this_day(s: Session, p: Principal, today: date, window: int = 3) -> dict | None:
    """Photos taken around today's date in an earlier year (EXIF date, "Aufgenommen:" in the extracted text), the
    nearest year first (3 years back is tried first, as on the mock). The label is the folder most of them are in."""
    for back in (3, 1, 2, 4, 5, 6, 7, 8, 9, 10):
        try:
            centre = today.replace(year=today.year - back)
        except ValueError:  # 29 February
            centre = today.replace(year=today.year - back, day=28)
        days = [centre + timedelta(days=i) for i in range(-window, window + 1)]
        patterns = [f"%Aufgenommen: {d.strftime('%d.%m.%Y')}%" for d in days]
        rows = s.execute(select(Document.id, Document.rel_path, Document.ext, Document.name)
                         .join(DocumentPage, DocumentPage.document_id == Document.id)
                         .where(_visible(p), func.lower(Document.ext).in_(PHOTO_EXT), DocumentPage.page_no == 1,
                                or_(*[DocumentPage.text.like(pt) for pt in patterns]))
                         .order_by(Document.rel_path)).all()
        if not rows:
            continue
        folders = Counter(r.rel_path.rsplit("/", 1)[0] if "/" in r.rel_path else "" for r in rows)
        folder, count = folders.most_common(1)[0]
        label = folder.rsplit("/", 1)[-1] if folder else "Fotos"
        label = re.sub(r"^\d{4}[-_ .]?(\d{2})?[-_ .]*", "", label).strip() or label  # "2023-12 Ferien" -> "Ferien"
        in_folder = [r for r in rows if (r.rel_path.rsplit("/", 1)[0] if "/" in r.rel_path else "") == folder]
        shown = [r for r in in_folder if r.ext.lower() in SHOWABLE][:4]
        return {"years": back, "label": label, "folder": folder, "count": count,
                "photos": [{"id": str(r.id), "name": r.name} for r in shown]}
    return None


# --- clean-up -------------------------------------------------------------------------------------------------------

_SCREENSHOT = ("bildschirmfoto%", "screenshot%", "bildschirmaufnahme%", "capture d’écran%", "capture d'écran%")
_BACKUP = re.compile(r"(?i)(backup|sicherung|time machine|\.sparsebundle|\.backupbundle)")


def cleanup(s: Session, p: Principal, now: datetime | None = None) -> dict:
    """What could go: duplicate copies (bytes beyond the first copy), screenshots older than a year, and backup
    folders not touched for a year (the largest one by name). Only shown; Dossra deletes nothing."""
    from ..api.admin_duplicates import find_groups

    now = now or datetime.now(UTC)
    groups = find_groups(s, p)
    year_ago = now - timedelta(days=365)
    shots = s.execute(select(func.count(), func.coalesce(func.sum(Document.size), 0)).where(
        _visible(p), Document.mtime < year_ago, func.lower(Document.ext).in_(("png", "jpg", "jpeg", "heic")),
        or_(*[func.lower(Document.name).like(x) for x in _SCREENSHOT]))).one()
    # Backup folders: the path up to the first folder whose name says backup, and the folder below it if there is
    # one (Backups/Laptop-2021). Only folders whose newest file is older than a year count as old.
    folders: dict[str, list[int | datetime]] = {}
    for path, size, mtime in s.execute(select(Document.rel_path, Document.size, Document.mtime).where(
            _visible(p), Document.rel_path.op("~*")(_BACKUP.pattern[4:]))):
        parts = path.split("/")
        for i, part in enumerate(parts[:-1]):
            if _BACKUP.search(part):
                key = "/".join(parts[:i + 2]) if i + 2 < len(parts) else "/".join(parts[:i + 1])
                agg = folders.setdefault(key, [0, mtime])
                agg[0] += size
                agg[1] = max(agg[1], mtime)
                break
    old = [(k, v[0]) for k, v in folders.items() if v[1] < year_ago]
    old.sort(key=lambda kv: -kv[1])
    return {
        "duplicates": {"groups": len(groups), "bytes": sum(g.wasted for g in groups)},
        "screenshots": {"count": shots[0], "bytes": int(shots[1])},
        "backups": {"count": len(old), "bytes": sum(b for _, b in old),
                    "largest": {"name": old[0][0].rsplit("/", 1)[-1], "path": old[0][0], "bytes": old[0][1]}
                    if old else None},
    }
