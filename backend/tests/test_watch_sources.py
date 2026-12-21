"""Telling watch sources apart and reading their answers, without a database or network."""

from __future__ import annotations

from urllib.parse import parse_qs

import httpx

from dossra.modules import watch_sources as ws


def test_fedlex_links_give_the_eli():
    assert ws.fedlex_eli("https://www.fedlex.admin.ch/eli/cc/1979/1573_1573_1573/de") == "cc/1979/1573_1573_1573"
    assert ws.fedlex_eli("https://www.fedlex.admin.ch/eli/cc/1991/1184_1184_1184/de#art_33") == "cc/1991/1184_1184_1184"
    assert ws.fedlex_eli("https://fedlex.data.admin.ch/eli/cc/27/317_321_377") == "cc/27/317_321_377"
    assert ws.fedlex_eli("https://www.fedlex.admin.ch/de/home") is None
    assert ws.fedlex_eli("https://www.fedlex.admin.ch/eli/cc/1979/x>y") is None  # nothing odd reaches the query


def test_eurlex_links_give_the_celex_number():
    assert ws.celex("https://eur-lex.europa.eu/eli/reg/2016/679/oj") == "32016R0679"
    assert ws.celex("https://eur-lex.europa.eu/eli/dir/2010/31/oj") == "32010L0031"
    assert ws.celex("https://eur-lex.europa.eu/eli/dec/2011/833/oj") == "32011D0833"
    assert ws.celex("https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:32011R0305") == "32011R0305"
    assert ws.celex("https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=celex%3A32011r0305") == "32011R0305"
    assert ws.celex("https://eur-lex.europa.eu/homepage.html") is None


def test_source_is_detected_from_the_link():
    assert ws.detect_source("https://www.fedlex.admin.ch/eli/cc/2022/491/de") == "fedlex"
    assert ws.detect_source("https://eur-lex.europa.eu/eli/reg/2011/305/oj") == "eurlex"
    assert ws.detect_source("https://www.bsvonline.ch/rss/de.xml") == "rss"
    assert ws.detect_source("https://www.sz.ch/planungs-und-baugesetz") == "seite"


def test_version_text_and_link():
    assert ws.version_text("fedlex", "2026-07-01") == "Fassung gültig ab 01.07.2026"
    assert ws.version_text("eurlex", "02011R0305-20260529") == "konsolidierte Fassung vom 29.05.2026"
    url = "https://www.fedlex.admin.ch/eli/cc/1979/1573_1573_1573/de"
    assert ws.version_link("fedlex", url, "2026-07-01") == (
        "https://www.fedlex.admin.ch/eli/cc/1979/1573_1573_1573/20260701/de")
    assert ws.version_link("eurlex", "https://eur-lex.europa.eu/eli/reg/2011/305/oj", "02011R0305-20260529") == (
        "https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:02011R0305-20260529")
    assert ws.version_link("seite", "https://x.ch/a", None) == "https://x.ch/a"


RSS = """\ufeff<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel><title>Brandschutzvorschriften</title>
  <item><guid>a</guid><link>https://www.bsvonline.ch/de/aktuell/alt</link><title>Älter</title>
    <pubDate>Fri, 13 Nov 2026 00:00:00 Z</pubDate></item>
  <item><guid>b</guid><link>https://www.bsvonline.ch/de/aktuell/neu</link><title>Verzeichnisse überarbeitet</title>
    <pubDate>Tue, 24 Nov 2026 00:00:00 Z</pubDate></item>
  <item><guid>c</guid><title>Ohne Datum</title></item>
</channel></rss>"""

ATOM = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>Kanton</title>
  <entry><title>Teilrevision PBG</title><link href="https://kanton.example/pbg"/><updated>2026-12-01T08:00:00Z</updated></entry>
</feed>"""


def test_feed_items_newest_first():
    items = ws.feed_items(RSS)
    assert [i["date"] for i in items] == ["2026-11-24", "2026-11-13"]
    assert items[0] == {"date": "2026-11-24", "title": "Verzeichnisse überarbeitet",
                        "link": "https://www.bsvonline.ch/de/aktuell/neu"}
    assert ws.feed_items(ATOM) == [{"date": "2026-12-01", "title": "Teilrevision PBG", "link": "https://kanton.example/pbg"}]


def _sparql_answer(rows: list[dict]) -> httpx.Response:
    return httpx.Response(200, json={"head": {}, "results": {"bindings": rows}})


def test_fedlex_and_eurlex_ask_once_for_all_acts():
    seen = []

    def answer(req: httpx.Request) -> httpx.Response:
        query = parse_qs(req.content.decode())["query"][0]
        seen.append((req.url.host, query))
        if req.url.host == "fedlex.data.admin.ch":
            return _sparql_answer([{"act": {"value": "https://fedlex.data.admin.ch/eli/cc/1979/1573_1573_1573"},
                                    "latest": {"value": "2026-07-01"}}])
        return _sparql_answer([{"celex": {"value": "32011R0305"}, "latest": {"value": "02011R0305-20260529"}}])

    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        assert ws.fedlex_latest(client, ["cc/1979/1573_1573_1573", "cc/2022/491"]) == {
            "cc/1979/1573_1573_1573": "2026-07-01"}
        assert ws.eurlex_latest(client, ["32011R0305", "32016R0679"]) == {"32011R0305": "02011R0305-20260529"}
    assert len(seen) == 2
    assert "<https://fedlex.data.admin.ch/eli/cc/2022/491>" in seen[0][1]
    assert '"32016R0679"^^xsd:string' in seen[1][1]
