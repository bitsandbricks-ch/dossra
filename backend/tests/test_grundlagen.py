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


def test_paid_full_text_only_from_the_office_copy_and_only_while_allowed():
    # Allowed (the office's default since 2026-12-21): a link or own file is fine, the text only from the own file.
    assert gl.check_full_text("SIA 265", "SIA", "https://example.org/sia265.pdf", None) is None
    assert gl.check_full_text("SIA 265", "SIA", None, "Normen/SIA 265.pdf", text_indexed=True) is None
    assert "eigenen Kopie" in gl.check_full_text("SIA 265", "SIA", "https://example.org/x.pdf", None,
                                                 text_indexed=True)
    # Switched off: register-only, as before.
    assert "nur als Register" in gl.check_full_text("ISO 19650-2", "ISO", None, "Normen/iso.pdf", paid_allowed=False)
    assert gl.check_full_text("SIA 265", "SIA", None, None, paid_allowed=False) is None  # register entry alone
    # Public texts are never refused.
    assert gl.check_full_text("VKF-BSR 16-15", "VKF", "https://www.bsvonline.ch/x.pdf", None, True, False) is None


def test_text_mode():
    entry = SimpleNamespace(code="SR 235.1", publisher="Fedlex", full_text_url="https://fedlex.admin.ch",
                            file_path=None, text_indexed=False, text_status=None, upload_name=None)
    assert gl.text_mode(entry) == "volltext"
    entry.text_indexed, entry.text_status = True, "wartet"
    assert gl.text_mode(entry) == "volltext"  # until the text is in
    entry.text_status = "geladen"
    assert gl.text_mode(entry) == "index"
    entry.text_indexed, entry.full_text_url = False, None
    assert gl.text_mode(entry) == "register"


def test_default_licence_note_names_source_and_terms():
    vkf = SimpleNamespace(code="VKF-BSR 16-15", publisher="VKF", file_path=None,
                          full_text_url="https://www.bsvonline.ch/x.pdf", upload_name=None)
    note = gl.default_licence_note(vkf, date(2026, 12, 21))
    assert "© VKF" in note and "nur Link" in note
    sia = SimpleNamespace(code="SIA 265", publisher="SIA", file_path="Normen/SIA 265.pdf", full_text_url=None, upload_name=None)
    assert "Eigene Kopie des Büros (Normen/SIA 265.pdf)" in gl.default_licence_note(sia)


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


def test_bundled_iso_entries_are_register_only():
    import json
    from importlib import resources

    from dossra.modules import grundlagen as gl
    rows = json.loads(resources.files("dossra.data").joinpath("norm_register.json").read_text("utf-8"))["norms"]
    iso = [r for r in rows if r["publisher"] == "ISO"]
    assert {r["pack"] for r in iso} == {"technik", "audit", "it"}
    assert {"ISO 9001", "ISO/IEC 27001", "ISO 19011", "ISO 16739-1"} <= {r["code"] for r in iso}
    for r in iso:  # paid: no text, no link to a download, only the catalogue page
        assert gl.is_paid(r["code"], r["publisher"]) and not r.get("text_indexed") and not r.get("full_text_url")
        assert r["viewer_url"].startswith("https://www.iso.org/standard/")
    assert len({r["code"] for r in rows}) == len(rows)
