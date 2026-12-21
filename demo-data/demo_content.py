"""Fictional content for the Dossra demo dataset.

The office "Muster Architektur AG", its projects, clients, partners, people,
firms and every document are invented for testing Dossra. Places are real
Swiss municipalities so address and canton features can be tested.
"""

DEMO_NOTICE = "DEMODATEN – fiktiver Inhalt für Dossra-Tests. Firma, Projekte und Personen sind erfunden."
OFFICE = "Muster Architektur AG"
OFFICE_ADDRESS = "Beispielgasse 1, 6430 Schwyz"
MAIL_DOMAIN = "muster-architektur.example"

# status: aktiv | abgeschlossen | archiviert
# stage: last phase folder that exists (1 = Akquise ... 7 = Protokolle/Abschluss)
PROJECTS = [
    {
        "number": "0901", "slug": "Gasthaus_Seeblick_Instandsetzung", "name": "Gasthaus Seeblick «Zeitfenster»",
        "kind": "Instandsetzung und Anbau Gastronomie", "phase": "Abgeschlossen", "status": "archiviert",
        "address": "Seestrasse 40", "zip": "6442", "place": "Gersau", "municipality": "Gersau", "canton": "SZ",
        "lat": 46.9934, "lon": 8.5249, "start": "2009-03", "end": "2009-11",
        "client": "Öffentliche Bauherrschaft (Demo)", "public_client": True,
        "partners": ["Grünraum Landschaftsarchitekten (Demo)"], "services": ["Architektur", "Bauleitung"],
        "construction": "Instandsetzung eines historischen Gasthauses, neuer Anbau mit Holzakzenten",
        "terms": ["Gasthaus", "Denkmalpflege", "Wettbewerb", "Anlegestelle", "Gastronomie"],
        "tags": ["Tourismus", "Umbau", "Denkmalpflege"], "norms": ["SIA 112", "SIA 118", "VKF-BSR 15-15"],
        "units": None, "volume_chf": 2_400_000,
    },
    {
        "number": "1402", "slug": "Besucherzentrum_Waldpfad", "name": "Besucherzentrum Waldpfad",
        "kind": "Neubau Besucherzentrum", "phase": "Abgeschlossen", "status": "archiviert",
        "address": "Waldweg 3", "zip": "6436", "place": "Muotathal", "municipality": "Muotathal",
        "canton": "SZ", "lat": 46.9750, "lon": 8.7800, "start": "2014-08", "end": "2015-06",
        "client": "Stiftung Waldpfad (Demo)", "public_client": True,
        "partners": [], "services": ["Architektur", "Bauleitung"],
        "construction": "Holzskulptur mit Schindelfassade, Ausstellungsraum mit Eingangsfoyer",
        "terms": ["Schindelfassade", "Waldpfad", "Ausstellungsraum", "Holzschindeln", "Lärche"],
        "tags": ["Öffentlich", "Neubau", "Holzbau"], "norms": ["SIA 265", "SIA 118", "SIA 500"],
        "units": None, "volume_chf": 650_000,
    },
    {
        "number": "1701", "slug": "Schulhaus_Mattli_Erweiterung", "name": "Schulhaus Mattli Erweiterung",
        "kind": "Erweiterungsbau Schulanlage", "phase": "Abgeschlossen", "status": "archiviert",
        "address": "Schulweg 8", "zip": "6422", "place": "Steinen", "municipality": "Steinen", "canton": "SZ",
        "lat": 47.0497, "lon": 8.6116, "start": "2017-05", "end": "2017-08",
        "client": "Öffentliche Bauherrschaft (Demo)", "public_client": True,
        "partners": [], "services": ["Architektur", "Bauleitung"],
        "construction": "Holzelementbau, Hohlkastenelemente als Decken, vorfabrizierte Holzrahmenwände",
        "terms": ["Hohlkastenelemente", "Holzrahmenbau", "Schulbetrieb", "Raumakustik", "Sommerferien"],
        "tags": ["Öffentlich", "Erweiterung", "Holzbau"], "norms": ["SIA 265", "SIA 181", "VKF-BSR 15-15", "VKF-BSR 16-15"],
        "units": None, "volume_chf": 1_850_000,
    },
    {
        "number": "1703", "slug": "Wohnueberbauung_Seeweg_Brunnen", "name": "Wohnüberbauung Seeweg",
        "kind": "Ersatzneubau Mehrfamilienhaus", "phase": "Abgeschlossen", "status": "archiviert",
        "address": "Seeweg 5", "zip": "6440", "place": "Brunnen", "municipality": "Ingenbohl", "canton": "SZ",
        "lat": 46.9938, "lon": 8.6047, "start": "2017-11", "end": "2018-10",
        "client": "Private Bauherrschaft (Demo)", "public_client": False,
        "partners": [], "services": ["Architektur", "Bauleitung"],
        "construction": "Massivbau, zwei Baukörper auf gemeinsamem Sockel, Parkierung im Erdgeschoss",
        "terms": ["Massivbau", "Sockelgeschoss", "Seesicht", "Mauerwerk", "Ersatzneubau"],
        "tags": ["Wohnen", "Neubau", "Massivbau"], "norms": ["SIA 266", "SIA 181", "SIA 180", "SIA 380/1"],
        "units": 9, "volume_chf": 5_300_000,
    },
    {
        "number": "2003", "slug": "MFH_Sonnmatt_Brunnen", "name": "MFH Sonnmatt",
        "kind": "Neubau Mehrfamilienhaus", "phase": "Abgeschlossen", "status": "abgeschlossen",
        "address": "Sonnmattweg 12", "zip": "6440", "place": "Brunnen", "municipality": "Ingenbohl",
        "canton": "SZ", "lat": 46.9978, "lon": 8.6109, "start": "2020-09", "end": "2022-03",
        "client": "Private Bauherrschaft (Demo)", "public_client": False,
        "partners": [], "services": ["Architektur", "Bauleitung"],
        "construction": "Fassade aus Faserbetonplatten, umlaufende Balkone, 11 Mietwohnungen",
        "terms": ["Faserbetonplatten", "Balkon", "Mietwohnungen", "Tiefgarage", "Föhn"],
        "tags": ["Wohnen", "Neubau"], "norms": ["SIA 181", "SIA 180", "SIA 380/1", "SIA 358"],
        "units": 11, "volume_chf": 6_100_000,
    },
    {
        "number": "2205", "slug": "MFH_Lindenhof_Oberaegeri", "name": "MFH Lindenhof",
        "kind": "Neubau Mehrfamilienhaus", "phase": "Garantie", "status": "abgeschlossen",
        "address": "Lindenweg 4", "zip": "6315", "place": "Oberägeri", "municipality": "Oberägeri",
        "canton": "ZG", "lat": 47.1364, "lon": 8.6178, "start": "2022-10", "end": "2023-12",
        "client": "Private Bauherrschaft (Demo)", "public_client": False,
        "partners": [], "services": ["Architektur", "Bauleitung"],
        "construction": "Holzelementbau mit Massivholzelementen",
        "terms": ["Massivholzelemente", "Massivholz", "Holzelementbau", "Garantieabnahme", "Ägerisee"],
        "tags": ["Wohnen", "Neubau", "Holzbau"], "norms": ["SIA 265", "SIA 181", "SIA 380/1", "VKF-BSR 14-15"],
        "units": 6, "volume_chf": 3_900_000,
    },
    {
        "number": "2402", "slug": "Doppelkindergarten_Feld_Brunnen", "name": "Doppelkindergarten Feld",
        "kind": "Neubau Doppelkindergarten", "phase": "Garantie", "status": "abgeschlossen",
        "address": "Feldstrasse 2", "zip": "6440", "place": "Brunnen", "municipality": "Ingenbohl",
        "canton": "SZ", "lat": 46.9962, "lon": 8.6074, "start": "2024-09", "end": "2025-06",
        "client": "Gemeinde (Demo)", "public_client": True,
        "partners": ["Partner Architekten AG (Demo)"], "services": ["Architektur (mit Partner Architekten)", "Bauleitung"],
        "construction": "Neubau in Holzbauweise, zwei Kindergarteneinheiten",
        "terms": ["Kindergarten", "Garderobe", "Gruppenraum", "Hindernisfrei", "Spielplatz"],
        "tags": ["Öffentlich", "Neubau", "Holzbau"], "norms": ["SIA 265", "SIA 500", "SIA 181", "VKF-BSR 16-15"],
        "units": None, "volume_chf": 3_200_000,
    },
    {
        "number": "2404", "slug": "Bankfiliale_Dorfplatz_Umbau", "name": "Bankfiliale Dorfplatz Umbau Kundenzone",
        "kind": "Umbau Kundenzone (nur Bauleitung)", "phase": "Abgeschlossen", "status": "abgeschlossen",
        "address": "Dorfplatz 1", "zip": "6436", "place": "Muotathal", "municipality": "Muotathal",
        "canton": "SZ", "lat": 46.9767, "lon": 8.7653, "start": "2024-04", "end": "2024-08",
        "client": "Regionalbank (Demo)", "public_client": False,
        "partners": ["Innenraum Studio (Demo)"], "services": ["Bauleitung"],
        "construction": "Umbau im Bestand, Innenausbau Kundenzone, Planung durch Innenarchitektur-Büro",
        "terms": ["Kundenzone", "Innenausbau", "Bankbetrieb", "Etappierung", "Akustikdecke"],
        "tags": ["Gewerbe", "Umbau", "Bauleitung"], "norms": ["SIA 118", "SIA 500"],
        "units": None, "volume_chf": 780_000,
    },
    {
        "number": "2406", "slug": "EFH_Bergsicht_Sedrun", "name": "EFH Bergsicht",
        "kind": "Neubau Einfamilienhaus", "phase": "Bauprojekt", "status": "aktiv",
        "address": "Via Demo 1", "zip": "7188", "place": "Sedrun", "municipality": "Tujetsch", "canton": "GR",
        "lat": 46.6797, "lon": 8.7739, "start": "2026-04", "end": "2027-10",
        "client": "Private Bauherrschaft (Demo)", "public_client": False,
        "partners": [], "services": ["Architektur", "Bauleitung"],
        "construction": "Holzbau auf Betonsockel, Bergklima, Schneelast beachten",
        "terms": ["Schneelast", "Zweitwohnung", "Ortsbild", "Betonsockel", "Strickbau"],
        "tags": ["Wohnen", "Neubau", "Holzbau", "Ferien"], "norms": ["SIA 261", "SIA 265", "SIA 380/1", "TEST 901:2026"],
        "units": 1, "volume_chf": 1_450_000,
    },
    {
        "number": "2503", "slug": "MFH_Obstgarten_Oberarth", "name": "MFH Obstgarten",
        "kind": "Neubau Mehrfamilienhaus mit Tiefgarage", "phase": "Ausführung", "status": "aktiv",
        "address": "Obstgartenweg 7", "zip": "6414", "place": "Oberarth", "municipality": "Arth", "canton": "SZ",
        "lat": 47.0557, "lon": 8.5327, "start": "2025-08", "end": "2027-01",
        "client": "Private Bauherrschaft (Demo)", "public_client": False,
        "partners": [], "services": ["Architektur", "Projektleitung", "Bauleitung"],
        "construction": "4 Geschosse, 8 Wohnungen, Verputzfassade, Treppenhaus in Holzbau, UG in Beton",
        "terms": ["Tiefgarage", "Treppenhaus", "Verputzfassade", "Bodenplatte", "Wohnungsübergabe"],
        "tags": ["Wohnen", "Neubau"], "norms": ["SIA 262", "SIA 265", "SIA 181", "SIA 358", "VKF-BSR 16-15", "TEST 901:2019"],
        "units": 8, "volume_chf": 4_700_000,
    },
]

# Fictional staff. Any match with real people is coincidental.
USERS = [
    ("Urs Brunner", "Geschäftsleitung", "admin", ["projekte", "buero-leitung"]),
    ("Claudia Hofer", "Geschäftsleitung", "admin", ["projekte", "buero-leitung"]),
    ("Daniel Wyss", "Projektleiter", "member", ["projekte"]),
    ("Petra Lehmann", "Projektleiterin", "member", ["projekte"]),
    ("Marco Graf", "Bauleiter", "member", ["projekte", "bauleitung"]),
    ("Simon Roth", "Bauleiter", "member", ["projekte", "bauleitung"]),
    ("Nadia Kunz", "Bauleiterin", "member", ["projekte", "bauleitung"]),
    ("Laura Zbinden", "Architektin", "member", ["projekte"]),
    ("Jonas Baumann", "Architekt", "member", ["projekte"]),
    ("Sarah Frei", "Zeichnerin EFZ", "member", ["projekte"]),
    ("Fabian Huber", "Zeichner EFZ", "member", ["projekte"]),
    ("Elena Weber", "Administration", "member", ["projekte", "administration"]),
    ("Luca Meier", "Lernender Zeichner Architektur", "member", ["lernende"]),
    ("Mia Studer", "Lernende Zeichnerin Architektur", "member", ["lernende"]),
    ("Partner Architekten (Demo)", "Externer Partner", "member", ["extern-partner"]),
]

# project number -> {user name: role}
PROJECT_ROLES = {
    "0901": {"Urs Brunner": "leitung"},
    "1402": {"Urs Brunner": "leitung", "Marco Graf": "mitarbeit"},
    "1701": {"Claudia Hofer": "leitung", "Simon Roth": "mitarbeit"},
    "1703": {"Daniel Wyss": "leitung", "Marco Graf": "mitarbeit"},
    "2003": {"Daniel Wyss": "leitung", "Nadia Kunz": "mitarbeit", "Sarah Frei": "mitarbeit"},
    "2205": {"Petra Lehmann": "leitung", "Simon Roth": "mitarbeit", "Fabian Huber": "mitarbeit"},
    "2402": {"Claudia Hofer": "leitung", "Nadia Kunz": "mitarbeit", "Laura Zbinden": "mitarbeit",
             "Partner Architekten (Demo)": "mitarbeit", "Luca Meier": "lesen"},
    "2404": {"Marco Graf": "leitung"},
    "2406": {"Petra Lehmann": "leitung", "Jonas Baumann": "mitarbeit", "Mia Studer": "lesen"},
    "2503": {"Daniel Wyss": "leitung", "Simon Roth": "mitarbeit", "Jonas Baumann": "mitarbeit",
             "Sarah Frei": "mitarbeit", "Luca Meier": "lesen"},
}

# Fictional contractors per BKP.
FIRMS = {
    "211": "Beispiel Bau AG", "214": "Muster Holzbau AG", "221": "Demo Fenster AG",
    "224": "Fiktiv Bedachungen GmbH", "226": "Probe Fassaden AG", "230": "Demo Elektro GmbH",
    "240": "Muster Wärmetechnik AG", "250": "Fiktiv Sanitär AG", "271": "Beispiel Gipser GmbH",
    "281": "Demo Bodenbeläge AG", "285": "Muster Malerei GmbH", "421": "Probe Gartenbau AG",
}

BKP = [
    ("1", "Vorbereitungsarbeiten", 0.04), ("211", "Baumeisterarbeiten", 0.22), ("214", "Montagebau in Holz", 0.14),
    ("221", "Fenster, Aussentüren", 0.06), ("224", "Bedachungsarbeiten", 0.04), ("226", "Fassadenputze / Bekleidungen", 0.05),
    ("230", "Elektroanlagen", 0.06), ("240", "Heizungs- und Lüftungsanlagen", 0.06), ("250", "Sanitäranlagen", 0.07),
    ("271", "Gipserarbeiten", 0.04), ("281", "Bodenbeläge", 0.04), ("285", "Malerarbeiten", 0.02),
    ("4", "Umgebung", 0.05), ("5", "Baunebenkosten", 0.06), ("9", "Ausstattung", 0.05),
]

MEETING_ITEMS = [
    "Terminprogramm: Der Rohbau liegt {d} Arbeitstage hinter dem Plan. Unternehmer {firm211} legt bis nächste Sitzung ein Aufholprogramm vor.",
    "Brandschutz: Die Ausführung der Brandabschnitte gemäss Brandschutzkonzept (Feuerwiderstand EI 30) wird durch die Bauleitung kontrolliert.",
    "Schallschutz: Trittschallmessung in Wohnung {w} vereinbaren. Anforderungen gemäss Projektvereinbarung, erhöhte Anforderungen.",
    "Bemusterung Bodenbeläge findet am {date} statt. Bauherrschaft entscheidet zwischen Eiche geölt und Feinsteinzeug.",
    "Fenster: Lieferfrist {firm221} beträgt 8 Wochen ab Freigabe der Werkpläne. Freigabe durch Bauleitung bis Ende Woche.",
    "Wetter: Wegen Föhnsturm wurde das Gerüst zusätzlich verankert. Keine Schäden festgestellt.",
    "Kosten: Mehrkosten für Zusatzwunsch Bauherrschaft (Cheminée) werden separat offeriert. Kein Auftrag ohne schriftliche Bestellung.",
    "Sicherheit: Absturzsicherung am Treppenauge ergänzen. Verantwortlich {firm211}, sofort.",
    "Holzbau: Montage der Elemente durch {firm214} ab KW {kw}. Kranstandort mit Bauleitung abgestimmt.",
    "Mängel: Offene Punkte aus der Mängelliste (RealView-Export) werden bis zur Abnahme behoben.",
    "Hindernisfreiheit: Schwellenlose Ausgänge zu Terrasse und Veranda prüfen, maximal 25 mm Anschlag.",
    "Akonto: Zahlungsfreigabe Akontorechnung Nr. {n} von {firm230} erfolgt nach Prüfung durch Bauleitung.",
]

DEFECTS = [
    ("Fensterbank aussen Kratzer", "221"), ("Silikonfuge Dusche unvollständig", "250"),
    ("Steckdose ohne Abdeckung", "230"), ("Parkett Fuge offen beim Übergang Korridor", "281"),
    ("Abrieb Decke Flecken", "271"), ("Malerarbeiten Treppenhaus Nachbesserung", "285"),
    ("Storen klemmt", "221"), ("Heizverteiler nicht beschriftet", "240"),
    ("Dachrand Blechanschluss undicht", "224"), ("Fassadenplatte beschädigt", "226"),
    ("Rasen nicht angewachsen", "421"), ("Holzbalken Oberfläche Verfärbung", "214"),
]

# Invented demo norms in the style of a Swiss standard. NOT SIA text.
TEST_NORMS = [
    {
        "code": "TEST 901", "edition": "2026", "previous": "2019",
        "title": "Demonorm Holzbau – Bemessung und Ausführung (fiktiv)",
        "topics": ["Holzbau", "Tragwerk"], "keywords": ["Holzfeuchte", "Brettschichtholz", "Verbindungsmittel", "Brandschutz"],
        "sections": [
            ("1 Geltungsbereich", "Diese Demonorm regelt fiktive Anforderungen an Tragwerke aus Holz. Sie dient ausschliesslich zum Testen der Suche in Dossra und hat keine Rechtswirkung."),
            ("2 Begriffe", "Holzfeuchte: Massenanteil Wasser bezogen auf das Darrgewicht. Brettschichtholz: verleimte Lamellen aus Nadelholz."),
            ("3 Baustoffe", "Die Holzfeuchte beim Einbau darf im Demo-Beispiel 16 % nicht überschreiten. Für Bauteile im Freien gilt die Nutzungsklasse 3."),
            ("4 Verbindungsmittel", "Stahlteile sind im Demo-Beispiel gegen Korrosion zu schützen. Randabstände sind nach Tabelle 4.1 dieser Demonorm einzuhalten."),
            ("5 Brandschutz", "Für den Feuerwiderstand gilt im Demo-Beispiel ein Abbrand von 0.7 mm pro Minute. Massgebend sind die Vorschriften der Kantone."),
            ("6 Ausführung", "Holzbauteile sind während der Montage vor Nässe zu schützen. Die Bauleitung dokumentiert die Holzfeuchte bei Anlieferung."),
        ],
        "changes": "Ausgabe 2026: Abbrandrate von 0.65 auf 0.7 mm/min erhöht, Kapitel 6 Ausführung neu.",
    },
    {
        "code": "TEST 902", "edition": "2025", "previous": None,
        "title": "Demonorm Schallschutz im Wohnungsbau (fiktiv)",
        "topics": ["Bauphysik", "Schallschutz"], "keywords": ["Trittschall", "Luftschall", "Haustechnik", "Messung"],
        "sections": [
            ("1 Geltungsbereich", "Diese Demonorm beschreibt fiktive Schallschutzanforderungen. Sie dient nur Testzwecken."),
            ("2 Anforderungen", "Für Luftschall und Trittschall gilt im Demo-Beispiel ein Grenzwert von L' = 50 dB bei erhöhten Anforderungen."),
            ("3 Haustechnik", "Geräusche aus haustechnischen Anlagen dürfen im Demo-Beispiel 28 dB(A) nicht überschreiten."),
            ("4 Nachweis", "Die Messung erfolgt nach Bezug der Wohnungen. Das Messprotokoll ist der Bauherrschaft abzugeben."),
        ],
        "changes": None,
    },
    {
        "code": "TEST 903", "edition": "2024", "previous": None,
        "title": "Demonorm Hindernisfreies Bauen (fiktiv)",
        "topics": ["Hindernisfreiheit"], "keywords": ["Schwelle", "Rampe", "Türbreite", "Rollstuhl"],
        "sections": [
            ("1 Geltungsbereich", "Fiktive Anforderungen an hindernisfreie Bauten, nur für Tests."),
            ("2 Zugänge", "Für Rollstuhl-Nutzende gilt: Schwellen sind im Demo-Beispiel höchstens 25 mm hoch. Rampen haben höchstens 6 % Neigung."),
            ("3 Türen", "Die lichte Türbreite beträgt im Demo-Beispiel mindestens 80 cm."),
            ("4 Sanitärräume", "Ein Wendekreis von 140 cm ist im Demo-Beispiel freizuhalten."),
        ],
        "changes": None,
    },
]

# Register rows for real norms: number, edition and title only, no text.
# Editions are unverified and must be checked against the SIA register.
REGISTER = [
    ("SIA 102", "2020", "Ordnung für Leistungen und Honorare der Architektinnen und Architekten", "SIA", ["Honorar", "Leistungen"]),
    ("SIA 112", "2014", "Modell Bauplanung", "SIA", ["Phasen", "Leistungen"]),
    ("SIA 118", "2013", "Allgemeine Bedingungen für Bauarbeiten", "SIA", ["Werkvertrag", "Abnahme", "Mängel"]),
    ("SIA 180", "2014", "Wärmeschutz, Feuchteschutz und Raumklima in Gebäuden", "SIA", ["Bauphysik"]),
    ("SIA 181", "2020", "Schallschutz im Hochbau", "SIA", ["Bauphysik", "Schallschutz"]),
    ("SIA 261", "2020", "Einwirkungen auf Tragwerke", "SIA", ["Tragwerk", "Schneelast"]),
    ("SIA 262", "2013", "Betonbau", "SIA", ["Tragwerk", "Beton"]),
    ("SIA 265", "2021", "Holzbau", "SIA", ["Tragwerk", "Holzbau"]),
    ("SIA 266", "2015", "Mauerwerk", "SIA", ["Tragwerk", "Mauerwerk"]),
    ("SIA 358", "2010", "Geländer und Brüstungen", "SIA", ["Sicherheit", "Absturz"]),
    ("SIA 380/1", "2016", "Heizwärmebedarf", "SIA", ["Energie"]),
    ("SIA 416", "2003", "Flächen und Volumen von Gebäuden", "SIA", ["Flächen"]),
    ("SIA 500", "2009", "Hindernisfreie Bauten", "SIA", ["Hindernisfreiheit"]),
    ("VKF-BSR 14-15", "2015", "Brandschutzrichtlinie Verwendung von Baustoffen", "VKF", ["Brandschutz"]),
    ("VKF-BSR 15-15", "2015", "Brandschutzrichtlinie Brandschutzabstände, Tragwerke, Brandabschnitte", "VKF", ["Brandschutz"]),
    ("VKF-BSR 16-15", "2015", "Brandschutzrichtlinie Flucht- und Rettungswege", "VKF", ["Brandschutz", "Fluchtweg"]),
]
