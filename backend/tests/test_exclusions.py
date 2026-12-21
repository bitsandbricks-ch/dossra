"""Search exclusion rules (System › Ausschlüsse, modules/exclusions.py): checking rules, matching paths, and hiding
files in search, always or only for some search words. Fast; no database. The API is in test_exclusions_api.py."""

from datetime import UTC, datetime

import pytest

from dossra.modules import exclusions
from dossra.search.index import IndexDoc, SearchIndex
from dossra.search.service import Searcher

ALL = ["projekte"]


def _doc(doc_id, rel_path, content, *, groups=("projekte",), source="nas"):
    folder, name = rel_path.rsplit("/", 1)
    return IndexDoc(key=f"{doc_id}:1", kind="file", doc_id=doc_id, title=name.rsplit(".", 1)[0], name=name,
                    path=folder, content=content, groups=list(groups), mtime=datetime(2024, 6, 1, tzinfo=UTC), page=1,
                    ext=name.rsplit(".", 1)[-1].lower(), source=source, rel_path=rel_path)


CORPUS = [
    _doc("aktuell", "Projekte/2503_Schoental/02_Offerten/Offerte_Brandschutz.pdf", "Offerte Brandschutzplaner"),
    _doc("archiv", "99_Archiv/Wettbewerbe/2019_Schulhaus/Offerte_Brandschutz.pdf", "Offerte Brandschutz alt"),
    _doc("archiv2", "99_Archiv/Wettbewerbe/2021_Werkhof/Fassade.pdf", "Fassade Holz"),
    _doc("vorlage", "Vorlagen/Briefpapier/Brief.docx", "Offerte Fassade Brandschutz Briefkopf"),
    _doc("alt", "Projekte/2503_Schoental/Plan_alt.pdf", "Fassade Plan"),
    _doc("bak", "Projekte/2503_Schoental/Plan.bak", "Fassade Sicherung"),
    _doc("umlaut", "Projekte/Ausführung/Notiz.txt", "Fassade Notiz"),
    _doc("andere", "99_Archiv/Wettbewerbe/Fassade_Cloud.pdf", "Fassade", source="cloud"),
    _doc("geheim", "99_Archiv/Wettbewerbe/Geheim.pdf", "Fassade Offerte", groups=["leitung"]),
]


@pytest.fixture(scope="module")
def searcher(tmp_path_factory):
    index = SearchIndex(tmp_path_factory.mktemp("index"))
    index.replace_many({d.doc_id: [d] for d in CORPUS})
    return Searcher(index)


def rule(kind, pattern, words=(), source=None, enabled=True):
    return {"id": pattern, **exclusions.clean_rule({"kind": kind, "pattern": pattern, "words": list(words),
                                                     "source": source, "enabled": enabled})}


def ids(searcher, q, rules, groups=ALL):
    r = searcher.search(q, groups=groups, limit=100, exclude=rules)
    return {h.doc_id for h in r.hits}, r


SOURCE = "00000000-0000-0000-0000-000000000001"


# --- checking rules -------------------------------------------------------------------------------------------------

def test_clean_rule_normalises():
    assert rule("ordner", "/99_Archiv\\Wettbewerbe/")["pattern"] == "99_Archiv/Wettbewerbe"
    assert rule("typ", ".BAK, tmp;.dwl")["pattern"] == "bak tmp dwl"
    assert rule("name", "*_alt.*", words=["Offerte", "offerte", " "])["words"] == ["Offerte"]


@pytest.mark.parametrize("data", [{"kind": "x", "pattern": "a"}, {"kind": "ordner", "pattern": " / "},
                                  {"kind": "name", "pattern": "**"}, {"kind": "typ", "pattern": ". ,"},
                                  {"kind": "ordner", "pattern": "a", "source": "kein-uuid"}])
def test_clean_rule_rejects(data):
    with pytest.raises(ValueError):
        exclusions.clean_rule(data)


# --- matching -------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("r, path, ext, hit", [
    (("ordner", "99_Archiv"), "99_Archiv/Wettbewerbe/a.pdf", "pdf", True),
    (("ordner", "99_archiv/wettbewerbe"), "99_Archiv/Wettbewerbe/a.pdf", "pdf", True),  # case does not matter
    (("ordner", "99_Archiv"), "99_Archiv_neu/a.pdf", "pdf", False),  # whole folder names only
    (("ordner", "Ausfuehrung"), "Ausführung/a.pdf", "pdf", True),  # spelling: ü = ue
    (("name", "*_alt.*"), "Projekte/Plan_alt.pdf", "pdf", True),
    (("name", "*_alt.*"), "Projekte_alt.x/Plan.pdf", "pdf", False),  # the name, not a folder
    (("name", "Kopie von *"), "A/Kopie von Plan.pdf", "pdf", True),
    (("name", "Plan?.pdf"), "A/Plan2.pdf", "pdf", True),
    (("typ", "bak tmp"), "A/Plan.bak", "bak", True),
    (("typ", "bak tmp"), "A/Plan.pdf", "pdf", False),
    (("datei", "Vorlagen/Brief.docx"), "Vorlagen/Brief.docx", "docx", True),
    (("datei", "Vorlagen/Brief.docx"), "Vorlagen/Brief.docx.bak", "bak", False),
])
def test_matches(r, path, ext, hit):
    assert exclusions.matches(rule(*r), path, ext, SOURCE) is hit


def test_matches_source():
    r = rule("ordner", "A", source=SOURCE)
    assert exclusions.matches(r, "A/x.pdf", "pdf", SOURCE)
    assert not exclusions.matches(r, "A/x.pdf", "pdf", "00000000-0000-0000-0000-000000000002")


def test_applying_by_words(searcher):
    always, word, off = rule("ordner", "A"), rule("ordner", "B", words=["Offerte"]), rule("typ", "bak", enabled=False)
    assert exclusions.applying(searcher.index, [always, word, off], ["Fassade"]) == [always]
    # word forms count: Offerten -> Offerte
    assert exclusions.applying(searcher.index, [always, word, off], ["Offerten"]) == [always, word]


# --- search ---------------------------------------------------------------------------------------------------------

def test_always_rule_hides_folder_and_counts(searcher):
    found, r = ids(searcher, "Offerte", [rule("ordner", "99_Archiv/Wettbewerbe")])
    assert found == {"aktuell", "vorlage"}
    assert r.hidden == 1 and r.hidden_by == ["99_Archiv/Wettbewerbe"]  # "geheim" is not visible: not counted
    found, r = ids(searcher, "Offerte", [])
    assert "archiv" in found and r.hidden == 0


def test_word_rule_only_for_its_words(searcher):
    rules = [rule("ordner", "99_Archiv", words=["Offerte", "Brandschutz"])]
    assert "archiv" not in ids(searcher, "Offerten", rules)[0]
    assert "archiv2" in ids(searcher, "Fassade", rules)[0]  # other words: the folder is found
    assert "archiv" not in ids(searcher, "Brandschutz", rules)[0]


def test_name_type_file_rules(searcher):
    rules = [rule("name", "*_alt.*"), rule("typ", "bak"), rule("datei", "Vorlagen/Briefpapier/Brief.docx")]
    found, r = ids(searcher, "Fassade", rules)
    assert found.isdisjoint({"alt", "bak", "vorlage"}) and "umlaut" in found
    assert r.hidden == 3


def test_source_rule_only_in_its_source(searcher):
    found, _ = ids(searcher, "Fassade", [rule("ordner", "99_Archiv", source="00000000-0000-0000-0000-00000000000c")])
    assert {"archiv2", "andere"} <= found  # no file in that source
    sources_rule = {**rule("ordner", "99_Archiv"), "source": "cloud"}
    found, _ = ids(searcher, "Fassade", [sources_rule])
    assert "andere" not in found and "archiv2" in found


def test_star_lists_without_always_rules(searcher):
    found, _ = ids(searcher, "*", [rule("ordner", "99_Archiv"), rule("ordner", "Vorlagen", words=["Offerte"])])
    assert not any(i.startswith("archiv") for i in found)
    assert "vorlage" in found  # word rule: "*" has no words


def test_rules_never_widen_permissions(searcher):
    found, _ = ids(searcher, "Fassade", [rule("ordner", "Projekte")], groups=[])
    assert "geheim" not in found and "archiv2" not in found


def test_disabled_rule_does_nothing(searcher):
    assert "archiv" in ids(searcher, "Offerte", [rule("ordner", "99_Archiv", enabled=False)])[0]
