"""DXF drawings: text on the plan, title block attributes and layer names become searchable; a broken file gives a
German error."""

from __future__ import annotations

import io

import ezdxf
import pytest

from dossra.extract import ExtractError, extract


def _dxf() -> bytes:
    doc = ezdxf.new("R2010")
    doc.layers.add("A-RAUM-NAME")
    msp = doc.modelspace()
    msp.add_text("Gruppenraum", dxfattribs={"layer": "A-RAUM-NAME"})
    msp.add_mtext("Brandabschnitt\\PEI 30 Türe")
    block = doc.blocks.new("PLANKOPF")
    block.add_attdef("PLAN", (0, 0))
    msp.add_blockref("PLANKOPF", (0, 0)).add_auto_attribs({"PLAN": "Grundriss Erdgeschoss"})
    paper = doc.layouts.new("Plan A1")
    paper.add_text("Massstab 1:100")
    s = io.StringIO()
    doc.write(s)
    return s.getvalue().encode("utf-8")


def test_dxf_text_title_block_layers_and_layouts():
    out = extract(_dxf(), "dxf")
    labels = [p.label for p in out.pages]
    assert labels == ["Modell", "Layout Plan A1"]
    model = out.pages[0].text
    for word in ("Gruppenraum", "Brandabschnitt", "EI 30 Türe", "Grundriss Erdgeschoss", "A-RAUM-NAME"):
        assert word in model
    assert "Massstab 1:100" in out.pages[1].text


def test_broken_dxf_is_a_german_error():
    with pytest.raises(ExtractError, match="DXF-Datei ist beschädigt"):
        extract(b"not a dxf at all", "dxf")


def test_damaged_but_repairable_dxf_does_not_crash():
    out = extract(b"0\nSECTION\n2\nENTITIES\n0\nLINE\n10\nkaputt\n", "dxf")
    assert out.pages == [] or out.pages[0].label == "Modell"
