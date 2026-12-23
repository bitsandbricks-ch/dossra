"""The catalogue of public data modules: the Schweiz base module and one module per canton (Idee 17).

A module has parts. Each module and each part can be switched on and off on System › Funktionen › Daten aus Bund und
Kantonen; a part is used only when it and its module are on. Off means: not queried, nothing stored.

Every part names its source and how we may use it (``access``). We check a source's terms *before* we add it here,
and write what we found in ``terms`` with a link, so the office can see it on the page.

How a part is used (``mode``):

- ``feed``: a job fetches it regularly and stores the entries in ``data_item``; it has its own result group in search.
- ``link``: searched elsewhere in Dossra or on the public map; the result group links there with the search text.
- ``site``: a job asks the source what lies at each project's address and stores one entry per hit in
  ``data_item`` (``geodata/sites.py``); the hits have their own result group in search, per project.
- ``later``: used per parcel on the Grundstück tab and the maps, not in the search.
- ``pending``: we may not fetch it yet (no interface, or access must be requested); nothing is queried.

To add a part: add a ``Part`` below, check the source's terms first, and for ``feed`` write a fetcher in
``geodata/fetchers.py``, for ``site`` a check in ``geodata/sites.py``. To add a canton: add a ``Module`` with
``canton="XX"`` and its parts. Keys never change once shipped (they are stored in ``data_setting``).
"""

from __future__ import annotations

from dataclasses import dataclass

# --- access types (card 5 "Zugang je Quelle" on the mock) ------------------------------------------------------------


@dataclass(frozen=True)
class Access:
    key: str
    label: str
    icon: str


DOWNLOAD = Access("download", "Download, offen", "↓")
MAP_SERVICE = Access("kartendienst", "Nur Kartendienst", "◫")
FAIR_USE = Access("fair_use", "Fair use", "≈")
ON_REQUEST = Access("anfrage", "Anfrage nötig", "✉")
ACCESS_TYPES = (DOWNLOAD, MAP_SERVICE, FAIR_USE, ON_REQUEST)

MODES = ("feed", "site", "link", "later", "pending")


@dataclass(frozen=True)
class Part:
    key: str
    name: str
    description: str
    source: str
    access: Access
    # What the source's terms say, in one or two sentences, and where we read them.
    terms: str
    terms_url: str
    mode: str
    own_search: bool = False
    default_on: bool = True
    # mode "link": where the result group points. "{q}" is replaced by the search text.
    link_label: str | None = None
    link_url: str | None = None


@dataclass(frozen=True)
class Module:
    key: str
    name: str
    subtitle: str
    parts: tuple[Part, ...]
    canton: str | None = None
    badge: str | None = None
    default_on: bool = True


GEOADMIN_TERMS = "https://www.geo.admin.ch/en/general-terms-of-use-fsdi"
GEODIENSTE_TERMS = "https://www.geodienste.ch/terms-of-use"
AMTSBLATT_TERMS = "https://www.amtsblattportal.ch/static/agb_de.pdf"
SWISSTOPO_TERMS = "https://www.swisstopo.admin.ch/ogd-conditions"
SZ_GEODATA_TERMS = "https://www.sz.ch/public/upload/assets/8203/Nutzungsbestimmungen_Geobasisdaten_Kanton.pdf"
SZ_OPEN_DATA = ("https://geodienste.ch/pdfs/SZ/planerischer_gewaesserschutz/portrayal/"
                "Open%20Data%20Lizenz%20AFU.pdf")
SZ_SERVICES = ("https://www.sz.ch/verwaltung/umweltdepartement/amt-fuer-geoinformation/geoportal-webgis/"
               "daten-und-dienste.html/8756-8758-8802-9447-9448-9462-10699")

SCHWEIZ = Module(
    key="ch",
    name="Schweiz",
    subtitle="Grundpaket für alle Kantone",
    parts=(
        Part("ch.baugesuche", "Baugesuche und Bewilligungen",
             "Baugesuche aus den Amtsblättern der gewählten Kantone, täglich (jetzt: Schwyz, Obwalden, Nidwalden, Zürich, Zug)",
             "Amtsblattportal (SECO)", FAIR_USE,
             "Das Amtsblattportal bietet eine Schnittstelle; Nutzung auch gewerblich erlaubt (AGB 07.06.2024, Ziff. 3). "
             "Quelle nennen und darauf hinweisen, dass es keine amtliche Veröffentlichung ist. Dossra speichert nur "
             "Titel, Gemeinde, Datum und Link, keine Namen von Bauherrschaften oder Eigentümern.",
             AMTSBLATT_TERMS, mode="feed", own_search=True),
        Part("ch.ausschreibungen", "Ausschreibungen", "öffentliche Aufträge, Filter nach BKP und Region",
             "simap.ch", FAIR_USE,
             "Offene Schnittstelle ohne Anmeldung, ohne festes Limit. Bedingungen: Inhalte unverändert und getrennt "
             "von eigenen Texten zeigen, mit dem Hinweis «keine amtliche Publikation». simap.ch kann später Gebühren "
             "verlangen (ein Monat Vorlauf).",
             "https://www.simap.ch/api/specifications/simap.yaml", mode="feed", own_search=True),
        Part("ch.gwr", "Gebäuderegister (GWR)", "Baujahr, Wohnungen, Heizung, Energie pro Gebäude",
             "BFS / housing-stat", DOWNLOAD,
             "Öffentliche GWR-Daten (Stufe A) sind frei nutzbar, mit Quellenangabe BFS. Abfrage pro Gebäude über "
             "geo.admin.ch (Fair use).",
             "https://www.bfs.admin.ch/de/administrative-daten-gwr", mode="link", own_search=True,
             link_label="Gebäude in Grundstücke suchen", link_url="/grundstuecke?q={q}"),
        Part("ch.inventare", "Ortsbilder und Inventare", "ISOS, Kulturgüter (KGS), IVS, BLN, UNESCO an der Projektadresse",
             "BAK, BABS, ASTRA, BAFU", FAIR_USE,
             "Bundesinventare als Kartenebenen auf geo.admin.ch: kostenlos, ohne Anmeldung, Fair use (keine Abfragen "
             "mit hoher Intensität). Quelle angeben: BAK (ISOS), BABS (KGS), ASTRA (IVS), BAFU (BLN).",
             GEOADMIN_TERMS, mode="site", own_search=True),
        Part("ch.gefahren", "Naturgefahren und Baugrund",
             "Gefahrenkarte des Kantons und seismische Baugrundklasse an der Projektadresse",
             "Kantone (geodienste.ch), BAFU", FAIR_USE,
             "Gefahrenkarten über geodienste.ch: in fast allen Kantonen frei, Quellenangabe Pflicht; höchstens "
             "10 Abfragen pro Minute. Uri und Liechtenstein erlauben gewerbliche Nutzung nur mit Bewilligung: dort "
             "nicht abgefragt. Baugrundklassen: geo.admin.ch, Fair use, Quelle BAFU.",
             GEODIENSTE_TERMS, mode="site", own_search=True),
        Part("ch.altlasten", "Belastete Standorte", "Kataster der belasteten Standorte an der Projektadresse",
             "Kantone (geodienste.ch), BAV, VBS, BAZL", FAIR_USE,
             "Kataster der Kantone über geodienste.ch: in allen Kantonen frei, Quellenangabe Pflicht; höchstens "
             "10 Abfragen pro Minute. Kataster des Bundes (öV, Militär, Flugplätze) auf geo.admin.ch, Fair use.",
             GEODIENSTE_TERMS, mode="site", own_search=True),
        Part("ch.nutzungsplanung", "Zonen und Überlagerungen",
             "Grundnutzung, Gestaltungspläne, Gefahrenzonen und weitere Festlegungen an der Projektadresse",
             "Kantone (geodienste.ch)", FAIR_USE,
             "Nutzungsplanung der Kantone über geodienste.ch: frei, Quellenangabe Pflicht; höchstens 10 Abfragen pro "
             "Minute. Zürich, Glarus und Tessin sind noch im Aufbau. Massgebend ist der ÖREB-Auszug.",
             GEODIENSTE_TERMS, mode="site", own_search=True),
        Part("ch.laerm", "Bahnlärm", "Lärmbelastung durch die Eisenbahn an Fassaden nahe der Projektadresse",
             "BAV", FAIR_USE,
             "Lärmbelastungskataster Eisenbahn auf geo.admin.ch: kostenlos, Fair use, Quelle BAV. Strassenlärm lässt "
             "sich nicht pro Punkt abfragen und bleibt auf der Karte.", GEOADMIN_TERMS, mode="site", own_search=True),
        Part("ch.karten", "Karten und 3D", "Landeskarte, Luftbild, Terrain, 3D-Gebäude", "swisstopo", DOWNLOAD,
             "Offene Behördendaten: frei nutzbar, auch gewerblich, mit Quellenangabe «© swisstopo».",
             SWISSTOPO_TERMS, mode="later"),
        Part("ch.sonne", "Sonne, Radon, Erdbeben", "sonnendach, Radonkarte, Erdbebenzonen", "BFE, BAG, SED", FAIR_USE,
             "Kartenebenen auf geo.admin.ch: kostenlos, ohne Anmeldung, Fair use. Quelle angeben.", GEOADMIN_TERMS,
             mode="later"),
        Part("ch.gemeindezahlen", "Gemeindezahlen", "Bevölkerung, Leerwohnungsziffer, Bautätigkeit", "BFS", DOWNLOAD,
             "Offene Daten auf opendata.swiss (Nutzung frei, Quelle angeben).",
             "https://opendata.swiss/en/terms-of-use", mode="later", default_on=False),
        Part("ch.klima", "Klima", "Norm-Temperaturen, Messreihen", "MeteoSwiss", DOWNLOAD,
             "Offene Daten von MeteoSchweiz (Nutzung frei, Quelle angeben).",
             "https://opendata.swiss/en/terms-of-use", mode="later", default_on=False),
    ),
)

SCHWYZ = Module(
    key="sz",
    name="Kanton Schwyz",
    subtitle="SZ",
    canton="SZ",
    badge="Pilot",
    parts=(
        Part("sz.zonen", "Zonen und Bauvorschriften", "Zonenplan, Baulinien, Baureglemente der Gemeinden, PBG",
             "geodienste.ch, Gemeinden", MAP_SERVICE,
             "Kanton Schwyz: WMS/WFS (wms.geo.sz.ch, wfs.geo.sz.ch) gebührenfrei, Quelle angeben. Baureglemente als "
             "PDF bei den Gemeinden.", SZ_GEODATA_TERMS, mode="link", own_search=True,
             link_label="Zone in Grundstücke suchen", link_url="/grundstuecke?q={q}"),
        Part("sz.grundstuecke", "Grundstücke", "Amtliche Vermessung, ÖREB, Link zur Eigentümerauskunft",
             "geodienste.ch, ÖREB SZ", MAP_SERVICE,
             "AV-Kartendienst gebührenfrei, Quelle «Amtliche Vermessung Schweiz». Eigentümer nur über die Abfrage des "
             "Kantons; Dossra speichert keine Eigentümer.", SZ_SERVICES, mode="link", own_search=True,
             link_label="In Grundstücke suchen", link_url="/grundstuecke?q={q}"),
        Part("sz.importe", "Eigene Auszüge vom Kanton", "Exporte des Kantons beim Grundstück hochladen",
             "Kanton Schwyz, eigene Dateien", DOWNLOAD,
             "Geobasisdaten des Kantons Schwyz: gebührenfrei, Quelle angeben. Für bestellte Daten gelten zusätzlich "
             "die Bedingungen der Lieferung. Keine Eigentümerdaten.", SZ_GEODATA_TERMS, mode="later"),
        Part("sz.umwelt", "Umwelt", "Gewässerschutz, Gewässerraum, Waldabstand und Planungszonen an der Projektadresse",
             "Kanton Schwyz (geodienste.ch)", FAIR_USE,
             "Open-Data-Lizenz des Kantons Schwyz (5.12.2018): kostenlos, auch gewerblich, Quellenangabe Pflicht. "
             "Über geodienste.ch höchstens 10 Abfragen pro Minute.", SZ_OPEN_DATA, mode="site", own_search=True),
        Part("sz.denkmal", "Denkmal und Archäologie",
             "Kantonales Inventar geschützter Bauten und archäologische Fundstellen an der Projektadresse",
             "Geoportal SZ", MAP_SERVICE,
             "Kartendienste des Kantons, gebührenfrei, Quelle angeben.", SZ_GEODATA_TERMS, mode="site",
             own_search=True),
        Part("sz.amtsblatt", "Amtsblatt", "Planauflagen und weitere Rubriken; Baugesuche siehe Schweiz",
             "Amtsblatt SZ", FAIR_USE,
             "amtsblatt.sz.ch läuft seit 2026 auf dem Amtsblattportal, mit Schnittstelle (AGB 07.06.2024). Baugesuche "
             "kommen über «Baugesuche und Bewilligungen»; weitere Rubriken folgen bei Bedarf.", AMTSBLATT_TERMS,
             mode="later"),
        Part("sz.foerderung", "Förderung", "Gebäudeprogramm, Energieberatung", "Energiefachstelle SZ", FAIR_USE,
             "Öffentliche Webseiten; nur als Link und Änderungsmeldung, kein Abzug von Inhalten.",
             "https://www.sz.ch", mode="later", default_on=False),
    ),
)


def _canton(code: str, name: str, *, free: str, terms_url: str, umwelt: str, umwelt_terms: str = "",
            extra: tuple[Part, ...] = ()) -> Module:
    """A canton with the parts every canton has: parcels, own exports and Umwelt; ``extra`` holds the rest (heritage,
    gazette). ``free``: one sentence on what the canton's terms allow. ``umwelt``: the topics it offers."""
    kt = code.lower()
    return Module(
        key=kt, name=f"Kanton {name}", subtitle=code, canton=code,
        parts=(
            Part(f"{kt}.grundstuecke", "Grundstücke", "Parzellen suchen, Link zur Grundbuchauskunft",
                 f"geo.admin.ch, Kanton {name}", MAP_SERVICE,
                 f"{free} Auskunft über Eigentümer nur beim Grundbuch; Dossra speichert keine Eigentümer.", terms_url,
                 mode="link", own_search=True, link_label="In Grundstücke suchen",
                 link_url="/grundstuecke?q={q}"),
            Part(f"{kt}.importe", "Eigene Auszüge vom Kanton", "Exporte des Kantons beim Grundstück hochladen",
                 f"Kanton {name}, eigene Dateien", DOWNLOAD,
                 f"{free} Für bestellte Daten gelten zusätzlich die Bedingungen der Lieferung. Keine Eigentümerdaten.",
                 terms_url, mode="later"),
            Part(f"{kt}.umwelt", "Umwelt", f"{umwelt} an der Projektadresse", f"Kanton {name} (geodienste.ch)",
                 FAIR_USE, " ".join(x for x in (free, "Über geodienste.ch höchstens 10 Abfragen pro Minute.",
                                                umwelt_terms) if x),
                 GEODIENSTE_TERMS, mode="site", own_search=True),
            *extra,
        ),
    )


def _gazette(code: str, terms: str, url: str) -> Part:
    return Part(f"{code.lower()}.amtsblatt", "Amtsblatt", "Baugesuche, Planauflagen", f"Amtsblatt {code}", ON_REQUEST,
                terms, url, mode="pending", own_search=True)


UR_TERMS = "https://documents.lisag.ch/PDF/Nutzungsbestimmungen/Nutzungsbestimmungen_GIS_Uri.pdf"
UR_FREE = "Offene Verwaltungsdaten des GIS Uri: frei, auch gewerblich, Quelle «Lisag AG»."
URI = _canton(
    "UR", "Uri", free=UR_FREE, terms_url=UR_TERMS, umwelt="Gewässerschutz, Waldabstand und Planungszonen",
    umwelt_terms="Der Gewässerraum ist in Uri noch im Aufbau.",
    extra=(
        Part("ur.denkmal", "Denkmal und Archäologie",
             "Kantonales Schutzinventar und archäologische Funderwartungsgebiete an der Projektadresse",
             "GIS Uri (Lisag AG)", MAP_SERVICE, UR_FREE, UR_TERMS, mode="site", own_search=True),
        _gazette("UR", "Das Amtsblatt Uri erscheint als PDF und ist nicht auf dem Amtsblattportal. Automatische "
                       "Abfrage erst nach Rückfrage bei der Standeskanzlei Uri.", "https://www.ur.ch/amtsblatt"),
    ),
)

LU_TERMS = "https://geoportal.lu.ch/geodaten/nutzungsbedingungen"
LU_FREE = "Offene Geodaten des Kantons Luzern: frei, auch gewerblich, Quelle «© rawi Kanton Luzern»."
LUZERN = _canton(
    "LU", "Luzern", free=LU_FREE, terms_url=LU_TERMS, umwelt="Gewässerschutz und Planungszonen",
    umwelt_terms="Gewässerraum und Waldabstandslinien bietet Luzern dort noch nicht an.",
    extra=(
        Part("lu.denkmal", "Denkmal und Archäologie",
             "Denkmalverzeichnis, Bauinventar und archäologische Fundstellen an der Projektadresse",
             "Geoportal Kanton Luzern", MAP_SERVICE, LU_FREE, LU_TERMS, mode="site", own_search=True),
        _gazette("LU", "Das Luzerner Kantonsblatt ist nicht auf dem Amtsblattportal. Automatische Abfrage erst nach "
                       "Rückfrage bei der Staatskanzlei Luzern.", "https://www.lu.ch/"),
    ),
)

GIS_DATEN_TERMS = ("https://www.gis-daten.ch/downloads/public/Richtlinien_Weisungen/"
                   "Nutzungsbestimmungen_Geodaten_und_Geodienste.pdf")
GIS_DATEN_FREE = ("Geodaten der GIS Daten AG: Quelle angeben. Die Bestimmungen verlangen für gewerbliche Nutzung eine "
                  "Bewilligung der GIS Daten AG.")
OBWALDEN = _canton("OW", "Obwalden", free=GIS_DATEN_FREE, terms_url=GIS_DATEN_TERMS,
                   umwelt="Gewässerschutz, Gewässerraum, Waldabstand und Planungszonen")

NIDWALDEN = _canton("NW", "Nidwalden", free=GIS_DATEN_FREE, terms_url=GIS_DATEN_TERMS,
                    umwelt="Gewässerschutz, Gewässerraum, Waldabstand und Planungszonen")

ZH_TERMS = "https://www.zh.ch/de/politik-staat/opendata/offene-geodaten.html"
ZH_FREE = "Offene Geodaten des Kantons Zürich: kostenlos und frei nutzbar, Quelle «Kanton Zürich» angeben."
ZUERICH = _canton(
    "ZH", "Zürich", free=ZH_FREE, terms_url=ZH_TERMS,
    umwelt="Gewässerschutz, Gewässerraum, Waldabstand und Planungszonen",
    extra=(
        Part("zh.denkmal", "Denkmal und Archäologie",
             "Denkmalschutzobjekte und archäologische Zonen an der Projektadresse", "GIS-ZH, Kanton Zürich",
             MAP_SERVICE, f"{ZH_FREE} Kommunale Inventare der Gemeinden sind nicht enthalten.", ZH_TERMS, mode="site",
             own_search=True),
    ),
)

AG_TERMS = "https://www.ag.ch/de/themen/staat-politik/daten-und-zahlen/geoportal/geodaten"
AG_FREE = "Geodaten des Kantons Aargau: freie Nutzung, Quellenangabe Pflicht."
AARGAU = _canton(
    "AG", "Aargau", free=AG_FREE, terms_url=AG_TERMS, umwelt="Gewässerschutz, Gewässerraum und Planungszonen",
    umwelt_terms="Waldabstandslinien bietet der Aargau dort nicht an.",
    extra=(
        Part("ag.denkmal", "Denkmal", "Kantonale Denkmalschutzobjekte und Bauinventar", "AGIS, Kanton Aargau",
             MAP_SERVICE, f"{AG_FREE} Der Kartendienst des Kantons ist zurzeit abgeschaltet.", AG_TERMS, mode="later"),
        _gazette("AG", "Das Amtsblatt Aargau ist nicht auf dem Amtsblattportal. Automatische Abfrage erst nach "
                       "Rückfrage bei der Staatskanzlei Aargau.", "https://www.ag.ch/"),
    ),
)

GL_TERMS = "https://geodienste.ch/pdfs/GL/planerischer_gewaesserschutz/portrayal/ktgl-ogd-geo-20260622.pdf"
GL_FREE = "Offene Geodaten des Kantons Glarus: frei, auch gewerblich, Quellenangabe Pflicht."
GLARUS = _canton(
    "GL", "Glarus", free=GL_FREE, terms_url=GL_TERMS, umwelt="Gewässerschutz, Gewässerraum und Waldabstand",
    umwelt_terms="Die Planungszonen sind in Glarus noch im Aufbau.",
    extra=(
        Part("gl.denkmal", "Denkmal und Archäologie",
             "Denkmalschutzobjekte und archäologische Zonen an der Projektadresse", "Geoportal Kanton Glarus",
             MAP_SERVICE, GL_FREE, GL_TERMS, mode="site", own_search=True),
        _gazette("GL", "Das Amtsblatt Glarus ist nicht auf dem Amtsblattportal. Automatische Abfrage erst nach "
                       "Rückfrage bei der Staatskanzlei Glarus.", "https://www.gl.ch/"),
    ),
)

ZG_TERMS = "https://zg.ch/de/planen-bauen/geoinformation/geoinformationen-nutzen/nutzungsbedingungen"
ZG_FREE = "Geodaten des Kantons Zug: frei, auch gewerblich, «Quelle: GIS Kanton Zug» angeben."
ZUG = _canton(
    "ZG", "Zug", free=ZG_FREE, terms_url=ZG_TERMS,
    umwelt="Gewässerschutz, Gewässerraum, Waldabstand und Planungszonen",
    extra=(
        Part("zg.denkmal", "Denkmal", "Geschützte und schützenswerte Bauten", "GIS Kanton Zug", MAP_SERVICE,
             f"{ZG_FREE} Der Kartendienst des Kantons weist automatische Abfragen zurzeit ab.", ZG_TERMS, mode="later"),
    ),
)

GR_TERMS = "https://www.gr.ch/DE/institutionen/verwaltung/dvs/alg/geoinformation/Seiten/Geodaten.aspx"
GR_FREE = "Geodaten des Kantons Graubünden auf geodienste.ch: freie Nutzung, Quellenangabe Pflicht."
GRAUBUENDEN = _canton(
    "GR", "Graubünden", free=GR_FREE, terms_url=GR_TERMS, umwelt="Gewässerschutz, Waldabstand und Planungszonen",
    umwelt_terms="Der Gewässerraum ist in Graubünden noch im Aufbau.",
    extra=(
        Part("gr.denkmal", "Denkmal und Archäologie", "Bauinventar und archäologische Zonen", "Geoportal Graubünden",
             MAP_SERVICE, f"{GR_FREE} Ob das Geoportal des Kantons automatische Abfragen erlaubt, ist noch offen.",
             GR_TERMS, mode="later"),
    ),
)

MODULES: tuple[Module, ...] = (SCHWEIZ, SCHWYZ, URI, LUZERN, OBWALDEN, NIDWALDEN, ZUERICH, AARGAU, GLARUS, ZUG, GRAUBUENDEN)

# All cantons, for the "Weitere Kantone" list. Neighbours of the pilot canton first, as on the mock.
CANTONS: tuple[tuple[str, str], ...] = (
    ("UR", "Uri"), ("LU", "Luzern"), ("OW", "Obwalden"), ("NW", "Nidwalden"), ("ZH", "Zürich"), ("AG", "Aargau"),
    ("GL", "Glarus"), ("ZG", "Zug"), ("GR", "Graubünden"), ("SZ", "Schwyz"), ("BE", "Bern"), ("SO", "Solothurn"),
    ("BS", "Basel-Stadt"), ("BL", "Basel-Landschaft"), ("SH", "Schaffhausen"), ("AR", "Appenzell Ausserrhoden"),
    ("AI", "Appenzell Innerrhoden"), ("SG", "St. Gallen"), ("TG", "Thurgau"), ("TI", "Tessin"), ("VD", "Waadt"),
    ("VS", "Wallis"), ("NE", "Neuenburg"), ("GE", "Genf"), ("JU", "Jura"), ("FR", "Freiburg"),
)

PARTS: dict[str, Part] = {p.key: p for m in MODULES for p in m.parts}
MODULE_OF: dict[str, Module] = {p.key: m for m in MODULES for p in m.parts}
MODULE_BY_KEY: dict[str, Module] = {m.key: m for m in MODULES}


CANTON_NAMES = dict(CANTONS)
CANTON_KEYS = frozenset(code.lower() for code, _ in CANTONS)


def default_on(key: str) -> bool:
    if key in CANTON_KEYS and key not in MODULE_BY_KEY:
        return True
    if key in MODULE_BY_KEY:
        return MODULE_BY_KEY[key].default_on
    return PARTS[key].default_on


def known(key: str) -> bool:
    """Whether the key has a switch: a module, a part, or a canton (also one whose module is not built yet)."""
    return key in MODULE_BY_KEY or key in PARTS or key in CANTON_KEYS


def canton_of(key: str) -> str | None:
    """"sz.zonen" and "sz" -> "SZ"; "ch.gwr" -> None."""
    code = key.split(".", 1)[0]
    return code.upper() if code in CANTON_KEYS else None
