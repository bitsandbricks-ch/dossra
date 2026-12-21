"""Grundlagen rules without a database: packs, paid standards, where a file cites an entry, deadline notes."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from dossra.modules import grundlagen as gl


def test_paid_standards_are_recognised_by_number_or_publisher():
    for code in ("SIA 265", "SN EN 1995-1-1", "EN 1990", "ISO 19650-2", "DIN 18040-1", "SIA 380/1"):
        assert gl.is_paid(code, None), code
    assert gl.is_paid("Merkblatt 2051", "SIA")
    for code, pub in (("VKF-BSR 16-15", "VKF"), ("SR 235.1", "Fedlex"), ("EU 2016/679", "EU"), ("MA-07", "Büro")):
        assert not gl.is_paid(code, pub), code


def test_default_pack_comes_from_the_number():
    assert gl.default_pack("SIA 265") == "bau_ch"
    assert gl.default_pack("VKF-BSR 16-15", "VKF") == "bau_ch"
    assert gl.default_pack("SN EN 1995-1-1") == "technik"
    assert gl.default_pack("ISO 19650-2") == "technik"
    assert gl.default_pack("SR 220") == "recht_ch"
    assert gl.default_pack("EU 2016/679") == "eu_recht"


def test_full_text_is_refused_for_paid_standards_only():
    assert gl.check_full_text("SIA 265", "SIA", "https://example.org/sia265.pdf", None)
    assert gl.check_full_text("ISO 19650-2", "ISO", None, "Normen/iso.pdf")
    assert gl.check_full_text("SR 235.1", "Fedlex", "https://www.fedlex.admin.ch/eli/cc/2022/491/de", None) is None
    assert gl.check_full_text("SIA 265", "SIA", None, None) is None  # register entry alone is fine


def test_text_mode():
    entry = SimpleNamespace(code="SR 235.1", publisher="Fedlex", full_text_url="https://fedlex.admin.ch", file_path=None)
    assert gl.text_mode(entry) == "volltext"
    entry.full_text_url = None
    assert gl.text_mode(entry) == "register"
    paid = SimpleNamespace(code="SIA 265", publisher="SIA", full_text_url="https://x", file_path=None)
    assert gl.text_mode(paid) == "register"  # even if a link slipped into the database


def test_where_a_file_cites_an_entry():
    assert gl.cited_where("Gemäss <b>DSG</b> Art. 19 informieren wir", "2") == "Art. 19"
    assert gl.cited_where("nach SIA 265 Ziffer 3.1.2 bemessen", None) == "Ziff. 3.1.2"
    assert gl.cited_where("siehe <b>SIA</b> <b>265</b>", "4") == "S. 4"
    assert gl.cited_where("", None) == ""


def test_deadline_note():
    today = date(2026, 12, 21)
    entry = SimpleNamespace(deadline=date(2027, 3, 29))
    assert gl.deadline_note(entry, today) == "Frist in 98 Tagen, Erinnerung am 27.02."
    entry.deadline = date(2027, 1, 5)
    assert gl.deadline_note(entry, today) == "Frist in 15 Tagen (05.01.2027)"
    entry.deadline = date(2028, 1, 1)
    assert gl.deadline_note(entry, today) is None  # too far ahead
    entry.deadline = date(2026, 12, 1)
    assert gl.deadline_note(entry, today) is None  # past
