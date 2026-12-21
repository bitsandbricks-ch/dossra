"""Search quality on a small fixed set of files: German word forms, spellings, compounds, the query language,
snippets, ranking and permissions. Fast; runs everywhere. The same checks over the demo share are in
test_search_demo.py.
"""

import unicodedata
from datetime import UTC, datetime

import pytest

from dossra.search.index import IndexDoc, SearchIndex
from dossra.search.service import Searcher

ALL = ["projekte", "buero-leitung"]


def _doc(doc_id, name, path, content, *, groups=("projekte",), project=None, year=2024, ext=None, page=1, label="S. 1"):
    return IndexDoc(key=f"{doc_id}:{page}", kind="file", doc_id=doc_id, title=name.rsplit(".", 1)[0].replace("_", " "),
                    name=name, path=path, content=content, groups=list(groups), mtime=datetime(year, 6, 1, tzinfo=UTC),
                    page=page, page_label=label, ext=ext or name.rsplit(".", 1)[-1].lower(), source="test",
                    projects=[project] if project else [])


CORPUS = [
    _doc("gelaender", "Detail_Treppe.pdf", "Projekte/2104_Haus_Muster/03_Bauprojekt",
         "Die Geländerhöhe beträgt 1.00 m. Das Glasgeländer wird mit Punkthaltern befestigt.", project="2104"),
    _doc("bruestung", "Brüstungen_Fenster.pdf", "Projekte/2104_Haus_Muster/03_Bauprojekt",
         "Brüstungen aus Holz bei allen Fenstern im Obergeschoss.", project="2104"),
    _doc("brandschutz", "Brandschutzkonzept.pdf", "Projekte/2503_MFH_Schoental/03_Bauprojekt",
         "Brandschutzkonzept nach VKF. Fluchtwege und Brandabschnitte, Treppenhaus EI 30.", project="2503", year=2025),
    _doc("protokoll", "Protokoll_Bausitzung_03.docx", "Projekte/2503_MFH_Schoental/07_Protokolle",
         "Protokoll der Bausitzung. Fassade: Muster Holz-Metall-Fenster freigegeben. Beton der Decke geprüft.",
         project="2503", year=2025, label="Dokument"),
    _doc("ausfuehrung", "Werkvertrag_Baumeister.pdf", "Projekte/2503_MFH_Schoental/06_Ausfuehrung",
         "Werkvertrag für die Ausführung der Baumeisterarbeiten an der Dorfstraße 5.", project="2503"),
    _doc("haeuser", "Notiz.txt", "Projekte/_Diverses", "Zwei Häuser mit Wärmedämmung aus Steinwolle.", year=2019),
    _doc("beton", "Offerte_Beton.pdf", "Projekte/_Diverses", "Offerte Beton C25/30 für die Bodenplatte.", year=2019),
    _doc("holz_beton", "Vergleich_Holz_Beton.xlsx", "Projekte/_Diverses",
         "Variantenvergleich Holz und Beton für die Decke.", year=2021, label="Blatt Vergleich"),
    _doc("foto", "IMG_2104_Fassade.jpg", "Projekte/2104_Haus_Muster/08_Fotos", "", project="2104"),
    # NFD file name, as macOS writes it: ü is u + combining mark.
    _doc("nfd", unicodedata.normalize("NFD", "Notiz Bürogebäude Säntis.docx"), "Projekte/_Diverses",
         unicodedata.normalize("NFD", "Ausnützungsziffer für das Bürogebäude."), label="Dokument"),
    _doc("lohn", "Lohnliste_2026.xlsx", "_Office/Personal", "Lohnliste Jahreslohn Pensum Fassade",
         groups=["buero-leitung"], label="Blatt Löhne"),
    _doc("niemand", "Geheim.pdf", "_Office/Archiv", "Fassade ohne Freigabe", groups=[]),
    _doc("alle", "Hausordnung.pdf", "_Office", "Hausordnung Büro Fassade", groups=["*"]),
    _doc("lang", "Baubeschrieb.pdf", "Projekte/_Diverses",
         ("Allgemeine Angaben zum Bauvorhaben. " * 40) + "Der Sonnenschutz besteht aus Lamellenstoren. "
         + ("Weitere Angaben folgen. " * 40)),
]


@pytest.fixture(scope="module")
def searcher(tmp_path_factory):
    index = SearchIndex(tmp_path_factory.mktemp("index"))
    by_doc: dict[str, list[IndexDoc]] = {}
    for d in CORPUS:
        by_doc.setdefault(d.doc_id, []).append(d)
    index.replace_many(by_doc)
    return Searcher(index)


def ids(searcher, q, groups=ALL, **kw):
    r = searcher.search(q, groups=groups, limit=50, **kw)
    assert r.error is None, r.error
    return [h.doc_id for h in r.hits]


# --- German words ------------------------------------------------------------------------------------------------

def test_word_forms(searcher):
    assert "haeuser" in ids(searcher, "Haus")  # Häuser -> Haus
    assert "bruestung" in ids(searcher, "Brüstung")  # Brüstungen -> Brüstung
    assert "bruestung" in ids(searcher, "Fenster")  # Fenstern -> Fenster


def test_other_spellings(searcher):
    assert "ausfuehrung" in ids(searcher, "Ausfuehrung")  # ue for ü, in the text
    assert "ausfuehrung" in ids(searcher, "Ausführung")  # ü for ue, in the folder name 06_Ausfuehrung
    assert "ausfuehrung" in ids(searcher, "Dorfstrasse")  # Swiss ss for ß
    assert "haeuser" in ids(searcher, "Waermedaemmung")
    assert "brandschutz" in ids(searcher, "Schöntal")  # folder 2503_MFH_Schoental


def test_compounds(searcher):
    assert "gelaender" in ids(searcher, "Geländer")  # in Geländerhöhe and Glasgeländer
    assert "haeuser" in ids(searcher, "Dämmung")  # in Wärmedämmung
    assert "brandschutz" in ids(searcher, "Brandschutz Konzept")
    assert "gelaender" not in ids(searcher, "Gel")  # short words do not match inside others


def test_macos_umlauts(searcher):
    assert "nfd" in ids(searcher, "Bürogebäude")
    assert "nfd" in ids(searcher, "Ausnützungsziffer")
    assert "nfd" in ids(searcher, '"Bürogebäude Säntis"')


# --- query language ----------------------------------------------------------------------------------------------

def test_and_is_default(searcher):
    assert set(ids(searcher, "Holz Beton")) == {"holz_beton", "protokoll"}
    assert set(ids(searcher, "Holz UND Beton")) == set(ids(searcher, "Holz AND Beton")) == {"holz_beton", "protokoll"}


def test_or(searcher):
    both = set(ids(searcher, "Steinwolle ODER Bodenplatte"))
    assert both == {"haeuser", "beton"}
    assert set(ids(searcher, "Steinwolle OR Bodenplatte")) == both
    assert set(ids(searcher, "Steinwolle | Bodenplatte")) == both


def test_not(searcher):
    with_beton = set(ids(searcher, "Beton"))
    assert "holz_beton" in with_beton
    assert "holz_beton" not in ids(searcher, "Beton NICHT Holz")
    assert "holz_beton" not in ids(searcher, "Beton NOT Holz")
    assert "holz_beton" not in ids(searcher, "Beton -Holz")
    assert "beton" in ids(searcher, "Beton -Holz")


def test_lowercase_words_are_words(searcher):
    # "oder" in small letters is not an operator; as a small word it is ignored, so this is Steinwolle AND Bodenplatte.
    assert ids(searcher, "Steinwolle oder Bodenplatte") == []


def test_grouping(searcher):
    assert set(ids(searcher, "(Steinwolle ODER Bodenplatte) Offerte")) == {"beton"}


def test_phrase_is_exact(searcher):
    assert ids(searcher, '"Geländerhöhe beträgt 1.00 m"') == ["gelaender"]
    assert ids(searcher, '"Brüstung"') == []  # exact: Brüstungen is another word
    assert ids(searcher, '„Holz und Beton"') == ["holz_beton"]  # German quotes, small words kept in phrases
    assert ids(searcher, '"Dorfstrasse 5"') == ["ausfuehrung"]  # exact still treats ß as ss


def test_wildcards(searcher):
    assert set(ids(searcher, "Brüst*")) == {"bruestung"}
    assert set(ids(searcher, "Bruest*")) == {"bruestung"}
    assert "gelaender" in ids(searcher, "Gel?nderh*")
    # "*" alone lists everything visible (Mike 2026-12-21): see test_star_alone_lists_every_visible_file.


def test_fuzzy(searcher):
    assert "bruestung" in ids(searcher, "Brustungen~")
    assert "brandschutz" in ids(searcher, "Brandschuzkonzept~")  # long word: 2 typos by default
    assert "brandschutz" not in ids(searcher, "Brandschuzkonzept")
    assert "beton" in ids(searcher, "Bodenplate~1")


def test_fields(searcher):
    assert set(ids(searcher, "projekt:2503")) == {"brandschutz", "protokoll", "ausfuehrung"}
    assert set(ids(searcher, "typ:xlsx")) == {"holz_beton", "lohn"}
    assert set(ids(searcher, "typ:.XLSX")) == {"holz_beton", "lohn"}
    assert ids(searcher, "titel:Protokoll") == ["protokoll"]
    assert ids(searcher, "datei:Brandschutzkonzept") == ["brandschutz"]
    assert set(ids(searcher, "ordner:Ausführung")) == {"ausfuehrung"}
    assert "foto" in ids(searcher, "Fassade")  # file name only
    assert "foto" not in ids(searcher, "inhalt:Fassade")  # text only
    assert set(ids(searcher, "jahr:2019")) == {"haeuser", "beton"}
    assert set(ids(searcher, "jahr:2019-2021")) == {"haeuser", "beton", "holz_beton"}
    assert "Jahr" in searcher.search("jahr:letztes", groups=ALL).error.capitalize()


def test_field_groups_and_negated_fields(searcher):
    assert set(ids(searcher, "titel:(Protokoll ODER Offerte)")) == {"protokoll", "beton"}
    assert "foto" not in ids(searcher, "Fassade -typ:jpg")
    assert "protokoll" in ids(searcher, "Fassade -typ:jpg")
    assert "foto" not in ids(searcher, "Fassade NICHT typ:jpg")


def test_unknown_field_is_text(searcher):
    assert "brandschutz" in ids(searcher, "VKF:Brandschutzkonzept")


def test_small_words_ignored(searcher):
    assert ids(searcher, "Protokoll der Bausitzung") == ids(searcher, "Protokoll Bausitzung") == ["protokoll"]
    assert ids(searcher, "Offerte für die Bodenplatte") == ["beton"]


@pytest.mark.parametrize("q", ['(Holz ODER "Beton', "))((", "NICHT", "ODER ODER", ":", "titel:", '"', "-", "~", "Holz~3",
                               "projekt:", "a" * 400, "C:\\Daten\\Plan.pdf", "UND Holz", "Holz ODER"])
def test_broken_input_never_fails(searcher, q):
    r = searcher.search(q, groups=ALL)
    assert isinstance(r.hits, list)


# --- results ------------------------------------------------------------------------------------------------------

def test_title_ranks_above_text(searcher):
    hits = ids(searcher, "Brandschutzkonzept")
    assert hits[0] == "brandschutz"
    assert ids(searcher, "Protokoll")[0] == "protokoll"


def test_whole_word_ranks_above_compound(searcher):
    r = searcher.search("Beton", groups=ALL)
    assert [h.doc_id for h in r.hits][0] in {"beton", "holz_beton"}
    r = searcher.search("Fenster", groups=ALL)
    assert r.hits[0].doc_id == "bruestung"  # in the file name; "Holz-Metall-Fenster" is in the text only


def test_snippets_mark_the_words(searcher):
    r = searcher.search("Sonnenschutz", groups=ALL)
    s = r.hits[0].snippet
    assert "<b>Sonnenschutz</b>" in s
    assert not s.startswith("Allgemeine")  # cut around the hit, not the start of the file
    assert "<b>Brandschutzkonzept</b>" in searcher.search("Konzept", groups=ALL).hits[0].snippet  # compound
    assert "<b>Ausführung</b>" in searcher.search("Ausfuehrung", groups=ALL).hits[0].snippet  # other spelling
    assert "<b>Brüstungen</b>" in searcher.search("Brüst*", groups=ALL).hits[0].snippet  # whole word


def test_snippets_escape_html(tmp_path):
    index = SearchIndex(tmp_path)
    index.replace_document("x", [_doc("x", "a.txt", "", "<script>alert(1)</script> Bewehrung")])
    s = Searcher(index).search("Bewehrung", groups=ALL).hits[0].snippet
    assert "<script>" not in s and "<b>Bewehrung</b>" in s


def test_page_is_named(searcher):
    h = searcher.search("Brandschutzkonzept", groups=ALL).hits[0]
    assert h.page_label == "S. 1"


def test_pages_grouped_into_one_document(tmp_path):
    index = SearchIndex(tmp_path)
    index.replace_document("lv", [_doc("lv", "LV.pdf", "", f"Position {i} Gerüst", page=i, label=f"S. {i}")
                                  for i in range(1, 6)])
    r = Searcher(index).search("Gerüst", groups=ALL)
    assert r.total_documents == 1 and r.total_pages == 5
    assert len(r.hits) == 1 and len(r.hits[0].pages) == 5


def test_paging(searcher):
    first = ids(searcher, "Fassade", offset=0)
    page1 = [h.doc_id for h in searcher.search("Fassade", groups=ALL, offset=0, limit=2).hits]
    page2 = [h.doc_id for h in searcher.search("Fassade", groups=ALL, offset=2, limit=2).hits]
    assert page1 + page2 == first[:4]


# --- permissions -------------------------------------------------------------------------------------------------

def test_permissions_filter_every_search(searcher):
    assert "lohn" in ids(searcher, "Lohnliste", groups=["buero-leitung"])
    assert ids(searcher, "Lohnliste", groups=["projekte"]) == []
    assert "lohn" not in ids(searcher, "Fassade", groups=["projekte"])
    assert "lohn" not in ids(searcher, "typ:xlsx", groups=["projekte"])
    assert "lohn" not in ids(searcher, "-Holz", groups=["projekte"])  # NOT alone must not open the filter
    assert "lohn" not in ids(searcher, "Lohn* ODER Lohnliste~", groups=["projekte"])


def test_empty_groups_mean_nobody(searcher):
    for g in (ALL, ["buero-leitung"], [], ["*"]):
        assert "niemand" not in ids(searcher, "Fassade", groups=g)


def test_everyone_rule(searcher):
    assert "alle" in ids(searcher, "Hausordnung", groups=[])
    assert ids(searcher, "Brandschutzkonzept", groups=[]) == []


def test_counts_follow_permissions(searcher):
    assert searcher.search("Fassade", groups=["projekte"]).total_documents < searcher.search(
        "Fassade", groups=ALL).total_documents


def test_project_scope(searcher):
    assert set(ids(searcher, "Fassade", project_numbers=["2104"])) == {"foto"}
    assert ids(searcher, "Fassade", project_numbers=[]) == []
    assert "protokoll" not in ids(searcher, "Fassade", hidden_projects=["2503"])
    assert set(ids(searcher, "Fassade", ext=["JPG"])) == {"foto"}


def test_star_alone_lists_every_visible_file(searcher):
    r = searcher.search("*", groups=["projekte"], limit=50)
    assert r.error is None
    got = {h.doc_id for h in r.hits}
    assert {"gelaender", "foto", "alle"} <= got
    assert not got & {"lohn", "niemand"}  # permissions still apply
    assert set(ids(searcher, "*", year="2019")) == {"haeuser", "beton"}
    years = [h.mtime.year for h in r.hits]
    assert years == sorted(years, reverse=True)  # newest first
    assert "beton" not in ids(searcher, "* NICHT Offerte", year="2019")


def test_files_without_text_come_after_files_with_text(tmp_path):
    index = SearchIndex(tmp_path)
    index.replace_many({
        # Found by its name only: not read yet, too big or failed (page 0, no text).
        "offerte": [_doc("offerte", "Holzbau_Offerte.pdf", "Projekte/_Diverses", "", page=0, label="")],
        "bericht": [_doc("bericht", "Bericht.pdf", "Projekte/_Diverses", "Holzbau mit Brettsperrholz")],
    })
    hits = Searcher(index).search("Holzbau", groups=ALL).hits
    assert [(h.doc_id, h.has_text) for h in hits] == [("bericht", True), ("offerte", False)]


def test_wildcards_around_a_letter(searcher):
    # Mike's lab: "*a*" found nothing. The query works; his account had no NAS groups, and nobody without groups
    # sees a file (the page now says so).
    assert len(ids(searcher, "*a*")) > 5
    assert [h.doc_id for h in searcher.search("*a*", groups=[]).hits] == ["alle"]  # only files open to everyone


def test_star_alone_shows_no_norms(tmp_path):
    index = SearchIndex(tmp_path)
    index.replace_many({"n1": [IndexDoc(key="norm:n1", kind="norm", doc_id="n1", title="TEST 901 Holzbau", name="TEST 901",
                                        path="2026", content="Holzbau", groups=["*"], mtime=datetime(2026, 1, 1, tzinfo=UTC),
                                        ext="norm")]})
    assert Searcher(index).search("*", groups=["projekte"]).norms == []


def test_year_and_source_filters(searcher):
    assert set(ids(searcher, "Beton", year="2019")) == {"beton"}
    assert set(ids(searcher, "Beton", year="2019-2021")) == {"beton", "holz_beton"}
    assert set(ids(searcher, "Beton", sources=["test"])) == set(ids(searcher, "Beton"))
    assert ids(searcher, "Beton", sources=["andere"]) == []
    assert searcher.search("Beton", groups=ALL, year="neunzehn").error


def test_filters_do_not_hide_norms(tmp_path):
    index = SearchIndex(tmp_path)
    index.replace_many({"n1": [IndexDoc(key="norm:n1", kind="norm", doc_id="n1", title="TEST 901 Holzbau", name="TEST 901",
                                        path="2026", content="Holzbau", groups=["*"], mtime=datetime(2026, 1, 1, tzinfo=UTC),
                                        ext="norm")]})
    r = Searcher(index).search("Holzbau", groups=["projekte"], sources=["x"], year="2019")
    assert [n.doc_id for n in r.norms] == ["n1"]


def test_norms_are_separate_and_filtered(tmp_path):
    index = SearchIndex(tmp_path)
    index.replace_many({
        "n1": [IndexDoc(key="norm:n1", kind="norm", doc_id="n1", title="TEST 901 Holzbau", name="TEST 901", path="2026",
                        content="Holzbau Bemessung", groups=["*"], mtime=datetime(2026, 1, 1, tzinfo=UTC), ext="norm")],
        "n2": [IndexDoc(key="norm:n2", kind="norm", doc_id="n2", title="INTERN 1 Holzbau", name="INTERN 1", path="2026",
                        content="Holzbau intern", groups=["buero-leitung"], mtime=datetime(2026, 1, 1, tzinfo=UTC),
                        ext="norm")],
        "f": [_doc("f", "Holzbau.pdf", "", "Holzbau")],
    })
    r = Searcher(index).search("Holzbau", groups=["projekte"])
    assert [h.doc_id for h in r.hits] == ["f"]
    assert [n.doc_id for n in r.norms] == ["n1"]
    assert Searcher(index).search("Holzbau", groups=["projekte"], offset=20).norms == []


def test_new_schema_empties_the_index_and_asks_for_a_rebuild(tmp_path):
    index = SearchIndex(tmp_path)
    index.replace_document("x", [_doc("x", "a.txt", "", "Bewehrung")])
    assert not index.needs_rebuild
    (tmp_path / "schema_version").write_text("1")
    index._writer = None  # release the lock, as a restart would
    del index
    again = SearchIndex(tmp_path)
    assert again.needs_rebuild and again.num_docs() == 0
    assert not SearchIndex(tmp_path).needs_rebuild


def test_index_without_version_file_is_rebuilt(tmp_path):
    from dossra.search.index import SearchIndex

    SearchIndex(tmp_path)  # writes meta.json and schema_version
    (tmp_path / "schema_version").unlink()
    assert SearchIndex(tmp_path).needs_rebuild
    assert not SearchIndex(tmp_path).needs_rebuild  # once rebuilt, the version is recorded


def test_content_ranks_above_file_name_above_folder(tmp_path):
    """Mike: a match in the text counts more than one in the file name, and that more than one in the folder path.
    The text match is in a long file on purpose: a short name must not win only because it is short."""
    index = SearchIndex(tmp_path)
    filler = "Allgemeine Angaben zum Bauvorhaben und zur Ausführung. " * 60
    docs = [
        _doc("im_ordner", "Notiz.pdf", "Projekte/2201_Sichtbeton_Pavillon/03_Bauprojekt", "Termine und Kosten."),
        _doc("im_namen", "Sichtbeton_Muster.pdf", "Projekte/2201_Pavillon/03_Bauprojekt", "Termine und Kosten."),
        _doc("im_text", "Baubeschrieb.pdf", "Projekte/2201_Pavillon/03_Bauprojekt",
             filler + "Die Wände werden in Sichtbeton ausgeführt. " + filler),
    ]
    index.replace_many({d.doc_id: [d] for d in docs})
    s = Searcher(index)
    assert ids(s, "Sichtbeton") == ["im_text", "im_namen", "im_ordner"]
    assert ids(s, "sichtbeton*") == ["im_text", "im_namen", "im_ordner"]  # prefix search too
    assert ids(s, "Sichtbetons") == ["im_text", "im_namen", "im_ordner"]  # another word form


def test_relevance_is_0_to_1000_and_grows_with_places():
    from dossra.search.service import relevance

    one = {"content": [1], "name": [0], "path": [0]}
    many = {"content": [12], "name": [0], "path": [0]}
    name_many = {"content": [0], "name": [5], "path": [3]}
    everywhere = {"content": [50], "name": [10], "path": [10]}
    assert relevance(one) == 515
    assert relevance(many) == 650
    assert relevance(name_many) < relevance(one)  # name and path together still below one place in the text
    assert relevance(everywhere) == 1000
    assert relevance({"content": [3, 0], "name": [0, 0], "path": [0, 0]}) < relevance(one)  # half the words
    assert relevance({"content": [], "name": [], "path": []}) == 0  # "*"


def test_more_places_in_the_text_rank_higher(tmp_path):
    index = SearchIndex(tmp_path)
    docs = [
        _doc("einmal", "Bericht_A.pdf", "Projekte/X", "Sichtbeton an der Nordfassade."),
        _doc("oft", "Bericht_B.pdf", "Projekte/X", "Sichtbeton innen, Sichtbeton aussen, Sichtbeton Typ 2, Sichtbeton."),
    ]
    index.replace_many({d.doc_id: [d] for d in docs})
    r = Searcher(index).search("Sichtbeton", groups=ALL)
    assert [h.doc_id for h in r.hits] == ["oft", "einmal"]
    assert all(500 <= h.score <= 1000 for h in r.hits)


def test_grundstueck_fields_find_files_of_matching_projects(tmp_path):
    """zone:W3, es:II … (modules/site.py): files of projects whose parcel matches; unknown values find nothing."""
    index = SearchIndex(tmp_path / "index")
    by_doc: dict[str, list[IndexDoc]] = {}
    for d in CORPUS:
        by_doc.setdefault(d.doc_id, []).append(d)
    index.replace_many(by_doc)
    site = {("zone", "w3"): ["2503"], ("es", "ii"): ["2104", "2503"]}
    s = Searcher(index, site_resolver=lambda f, v: site.get((f, v.lower()), []))
    assert set(ids(s, "zone:W3")) == {"brandschutz", "protokoll", "ausfuehrung"}
    assert ids(s, "zone:W3 Brandschutz") == ["brandschutz"]
    assert "gelaender" in ids(s, "es:II") and "haeuser" not in ids(s, "es:II")
    assert ids(s, "zone:K") == []
    assert ids(Searcher(index), "zone:W3") == []  # without a resolver: nothing, never everything


def test_only_in_folder_with_or_without_subfolders(searcher):
    """"Nur in: Ordner" (Idee 7): only files in that folder, and in its subfolders unless they are switched off."""
    def where(folder, subfolders=True):
        r = searcher.search("*", groups=ALL, folder=folder, subfolders=subfolders, limit=50)
        return sorted(h.doc_id for h in r.hits)

    assert where("Projekte/2503_MFH_Schoental") == ["ausfuehrung", "brandschutz", "protokoll"]
    assert where("Projekte/2503_MFH_Schoental/07_Protokolle") == ["protokoll"]
    assert where("Projekte/2503_MFH_Schoental", subfolders=False) == []  # no file sits directly in it
    assert where("Projekte/_Diverses/") == where("Projekte/_Diverses")  # a trailing slash does not matter
    assert where("_Office", subfolders=False) == ["alle"]  # NAS groups still apply: lohn is in a subfolder
    r = searcher.search("Fassade", groups=ALL, folder="Projekte")
    assert r.norms == []  # inside a folder there are no norms
