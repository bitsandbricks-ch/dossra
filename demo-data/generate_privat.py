#!/usr/bin/env python3
"""Demo data for privat mode (Idee 18, docs/privat.md): a family NAS of the made-up family Muster.

    python3 demo-data/generate_privat.py

Writes demo-data/out/Dossra-Privat/ (the share) and demo-data/out/seed-privat.json (deadlines, Steuerordner lines,
one bill marked paid) for ``dossra seed demo-data/out/seed-privat.json --source Familien-NAS``.

Everything is invented; every file says DEMODATEN. Dates follow today's date, so the Start page always has a tax
folder for the current tax year and holiday photos from "heute vor 3 Jahren". Deterministic for a given day.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import random
import shutil
from pathlib import Path

from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

OUT = Path(__file__).resolve().parent / "out"


def tax_year(today: dt.date) -> int:
    return today.year if today.month >= 10 else today.year - 1


def touch(path: Path, when: dt.datetime) -> None:
    ts = when.timestamp()
    os.utime(path, (ts, ts))


def pdf(path: Path, lines: list[str], when: dt.datetime) -> None:
    """A one-page text PDF. Lines starting with '#' are headings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setTitle(lines[0].lstrip("# "))
    y = 270 * mm
    for ln in lines:
        if ln.startswith("#"):
            c.setFont("Helvetica-Bold", 13)
            ln = ln.lstrip("# ")
            y -= 3 * mm
        else:
            c.setFont("Helvetica", 10)
        c.drawString(22 * mm, y, ln)
        y -= 6 * mm
    c.setFont("Helvetica", 7)
    c.drawString(22 * mm, 12 * mm, "DEMODATEN – Familie Muster, erfunden für Dossra")
    c.save()
    touch(path, when)


def qr_bill(path: Path, creditor: str, iban: str, amount: str, due: dt.date, subject: str, when: dt.datetime) -> None:
    pdf(path, [
        f"# {creditor}",
        f"Rechnung: {subject}",
        "Familie Muster, Musterweg 1, 6440 Brunnen",
        f"Zahlbar bis {due.strftime('%d.%m.%Y')}",
        "",
        "Empfangsschein",
        "Konto / Zahlbar an",
        iban,
        creditor,
        "Zahlteil",
        "Währung Betrag",
        f"CHF {amount}",
    ], when)


def photo(path: Path, when: dt.datetime, seed: int) -> None:
    """A small landscape (sky, mountains, meadow) with the EXIF date Dossra reads."""
    rnd = random.Random(seed)
    w, h = 480, 360
    img = Image.new("RGB", (w, h), (rnd.randint(150, 200), rnd.randint(180, 215), rnd.randint(215, 240)))
    d = ImageDraw.Draw(img)
    snow = rnd.random() < 0.7
    for k in range(3):
        base = 170 + k * 40
        pts = [(0, h)] + [(x, base - rnd.randint(0, 90 - k * 20)) for x in range(0, w + 60, 60)] + [(w, h)]
        g = 120 + k * 25
        d.polygon(pts, fill=(g - 20, g - 10, g + 5) if k < 2 else ((235, 238, 242) if snow else (110, 140, 95)))
    d.text((8, h - 16), "DEMODATEN", fill=(90, 90, 90))
    exif = Image.Exif()
    stamp = when.strftime("%Y:%m:%d %H:%M:%S")
    exif[0x0132] = stamp
    exif[0x010E] = "DEMODATEN Ferien Engadin"
    exif.get_ifd(0x8769)[0x9003] = stamp
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, "JPEG", quality=80, exif=exif)
    touch(path, when)


def screenshot(path: Path, when: dt.datetime) -> None:
    img = Image.new("RGB", (640, 400), (246, 246, 247))
    ImageDraw.Draw(img).text((20, 20), "Bildschirmfoto DEMODATEN", fill=(24, 24, 27))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, "PNG")
    touch(path, when)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--today", help="YYYY-MM-DD (default: today)")
    a = ap.parse_args()
    today = dt.date.fromisoformat(a.today) if a.today else dt.date.today()
    year = tax_year(today)
    now = dt.datetime.combine(today, dt.time(9, 0))
    root = OUT / "Dossra-Privat"
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True)
    tax = root / "Steuern" / str(year)
    early = dt.datetime(year + 1, 1, 15, 9) if today.year > year else now - dt.timedelta(days=20)

    # Steuerordner: the Lohnausweis is still missing, one of two bank statements is here.
    pdf(tax / f"Säule 3a Bescheinigung {year}.pdf", [
        "# Beispielbank AG", f"Bescheinigung über Beiträge an die gebundene Vorsorge (Säule 3a) {year}",
        "Vorsorgenehmerin: Lea Muster", "Vorsorgekonto 3a Nr. 3A-0001-DEMO",
        f"Total Einzahlungen {year} CHF 7'258.00"], early)
    pdf(tax / f"Krankenkasse Prämienübersicht {year}.pdf", [
        "# Krankenkasse Muster", f"Prämienübersicht {year} für die Steuererklärung",
        "Versicherte Personen: Lea Muster, Noah Muster", "Grundversicherung und Zusatzversicherungen"], early)
    pdf(tax / f"Kontoauszug Privatkonto 31.12.{year}.pdf", [
        "# Beispielbank AG", f"Kontoauszug per 31.12.{year}", "Privatkonto CH00 0000 0000 0000 0000 1",
        f"Saldo per 31.12.{year} CHF 12'480.35"], early)
    for i, (org, amount) in enumerate([("Stiftung Bergwald", "150.00"), ("Verein Tierheim Muster", "200.00"),
                                       ("Hilfswerk Beispiel", "130.00")], start=1):
        pdf(tax / f"Spendenbestätigung {i} {org}.pdf", [
            f"# {org}", f"Spendenbestätigung {year}", "Spenderin: Familie Muster, Musterweg 1, 6440 Brunnen",
            f"Spende CHF {amount}"], now - dt.timedelta(days=40 * i))
    pdf(tax / f"Weiterbildung Kursbestätigung Oktober {year}.pdf", [
        "# Kursschule Muster", f"Bestätigung Weiterbildung, Kurs Oktober {year}",
        "Teilnehmer: Noah Muster", "Kurs: Projektleitung Grundlagen, 4 Tage", "Rechnung Total CHF 1'450.00"],
        dt.datetime(year, 10, 30, 10))
    # Last year's papers: not part of this year's folder.
    pdf(root / "Steuern" / str(year - 1) / f"Lohnausweis {year - 1}.pdf", [
        "# Muster Treuhand AG", f"Lohnausweis {year - 1}", "Arbeitnehmerin: Lea Muster"],
        dt.datetime(year, 1, 20, 9))

    # QR bills
    bills = root / "Rechnungen" / str(today.year)
    qr_bill(bills / "Elektrizitätswerk Q4.pdf", "Elektrizitätswerk Musterdorf", "CH44 3199 9123 0008 8901 2",
            "184.50", today + dt.timedelta(days=10), "Strom Oktober bis Dezember", now - dt.timedelta(days=12))
    qr_bill(bills / "Krankenkasse Januar.pdf", "Krankenkasse Muster", "CH21 3080 8001 2345 6782 7",
            "612.40", today + dt.timedelta(days=15), "Monatsbeitrag Januar", now - dt.timedelta(days=6))
    qr_bill(bills / "Gemeinde Wasser.pdf", "Gemeinde Wasser", "CH93 0076 2011 6238 5295 7",
            "96.00", today - dt.timedelta(days=5), "Wassergebühren 2. Halbjahr", now - dt.timedelta(days=30))

    # Documents behind the deadlines
    pdf(root / "Dokumente" / "Garantie Waschmaschine Quittung.pdf", [
        "# Haushaltgeräte Muster AG", "Quittung Waschmaschine WM-DEMO 8 kg", "Garantie 2 Jahre",
        "Total CHF 1'290.00"], now - dt.timedelta(days=560))

    # Photos: holidays three years ago, around today's date
    centre = dt.datetime.combine(today.replace(year=today.year - 3), dt.time(10, 0))
    trip = root / "Fotos" / f"{centre.year}-{centre.month:02d} Ferien Engadin"
    for i in range(42):
        when = centre + dt.timedelta(days=(i % 5) - 2, minutes=37 * i)
        photo(trip / f"IMG_{4100 + i}.jpg", when, seed=i)
    # A phone import with copies of four of them (duplicates)
    for i in range(4):
        dst = root / "Fotos" / "Handy-Import" / f"IMG_{4100 + i}.jpg"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(trip / f"IMG_{4100 + i}.jpg", dst)

    # Clean-up candidates: old screenshots and an old laptop backup
    for i in range(12):
        when = now - dt.timedelta(days=400 + 9 * i)
        screenshot(root / "Bilder" / "Bildschirmfotos" / f"Bildschirmfoto {when:%Y-%m-%d} um 10.{i:02d}.png", when)
    backup = root / "Backups" / "Laptop-2021"
    for sub, n in (("Dokumente", 6), ("Schreibtisch", 4)):
        for i in range(n):
            f = backup / sub / f"Datei {i + 1}.txt"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("DEMODATEN Sicherung vom alten Laptop\n" * (200 * (i + 1)), encoding="utf-8")
            touch(f, dt.datetime(2021, 11, 3, 18))

    seed = {
        # Sign-in passwords are set in the admin screen (System › Benutzer); the seed sets none.
        "users": [{"email": "lea@familie-muster.ch", "name": "Lea Muster", "role": "admin", "nas_groups": ["familie"]},
                  {"email": "noah@familie-muster.ch", "name": "Noah Muster", "nas_groups": ["familie"]}],
        "tax_items": [
            {"label": "Lohnausweis", "set": {"label": f"Lohnausweis {year}"}},
            {"label": "Krankenkasse Prämien", "set": {"detail": "2 Personen"}},
            {"label": "Kontoauszüge 31.12.", "set": {"detail": "2 Konten", "expected": 2}},
            {"label": "Weiterbildung", "set": {"detail": f"Kurs Okt. {year}"}},
        ],
        "deadlines": [
            {"kind": "ausweis", "title": "Pass", "due": (today + dt.timedelta(days=114)).isoformat()},
            {"kind": "vertrag", "title": "Handyabo", "due": (today + dt.timedelta(days=69)).isoformat()},
            {"kind": "versicherung", "title": "Hausrat", "due": dt.date(today.year + 1, 9, 30).isoformat()},
            {"kind": "garantie", "title": "Garantie Waschmaschine", "due": (today + dt.timedelta(days=163)).isoformat(),
             "note": "Quittung + Anleitung", "file": "Dokumente/Garantie Waschmaschine Quittung.pdf"},
        ],
        "paid_bills": [{"file": f"Rechnungen/{today.year}/Gemeinde Wasser.pdf",
                        "paid_on": (today - dt.timedelta(days=7)).isoformat()}],
    }
    (OUT / "seed-privat.json").write_text(json.dumps(seed, ensure_ascii=False, indent=2), encoding="utf-8")
    n = sum(1 for p in root.rglob("*") if p.is_file())
    print(f"{n} Dateien in {root}, Seed in {OUT / 'seed-privat.json'}")


if __name__ == "__main__":
    main()
