# Suchen in Dossra

Dossra durchsucht die Dateien auf dem NAS und das Normenregister. Du siehst nur Dateien, die du auch auf dem NAS
öffnen darfst. Jeder Treffer nennt Datei, Ordner und Seite. Findet Dossra nichts, steht dort «nicht gefunden».
Dossra ist eine Recherchehilfe, keine Prüfung, ob etwas einer Norm entspricht.

## Kurz und knapp

| Du tippst | Dossra findet |
| --- | --- |
| `Treppe Geländer` | Dateien mit beiden Wörtern |
| `Treppe ODER Rampe` | Dateien mit dem einen oder dem anderen Wort |
| `Geländer NICHT Glas` oder `Geländer -Glas` | Dateien mit «Geländer», aber ohne «Glas» |
| `"Geländerhöhe 1.00 m"` | genau diese Wörter in dieser Reihenfolge |
| `Brüst*` | Brüstung, Brüstungen, Brüstungshöhe … |
| `Gel?nder` | ein Buchstabe ist offen |
| `Brandschuzkonzept~` | auch mit Tippfehler |
| `(Holz ODER Beton) Decke` | Klammern fassen zusammen |
| `projekt:2503 Protokoll` | nur im Projekt 2503 |
| `typ:pdf`, `-typ:jpg` | nur PDF, keine Fotos |

## Fragen

Du kannst auch eine Frage stellen: `Welcher Abbrand gilt nach TEST 901?` Dossra sucht dann mit den wichtigen Wörtern
daraus (Abbrand, TEST 901). Hat dein Büro KI-Antworten eingeschaltet, steht über den Treffern eine kurze Antwort. Die ganze
Antwort findest du im Reiter «KI-Antwort»:

- Endet die Frage mit einem Fragezeichen, kommt die Antwort von selbst. Sonst klickst du auf «Mit KI beantworten»
  oder öffnest den Reiter «KI-Antwort», dort kommt sie immer von selbst.
- Jede Aussage nennt ihre Quelle mit Seite und Ausgabe oder Datum. Ein Klick zeigt rechts die Stelle, auf die sie sich
  stützt. Steht nichts dazu in den Dateien, erscheint keine Antwort.
- Unter der Antwort kannst du weiter fragen, zum Beispiel «Und bei Stützen?» oder «Fass das als Tabelle zusammen». Die KI
  weiss dann noch, worum es ging.
- Die KI bekommt nur deine Fragen, das Gespräch und einzelne Textstellen aus Dateien, die du öffnen darfst. «Ansehen» zeigt sie dir.
- SIA-Normen und andere bezahlte Normen liest die KI nicht.
- Die KI kann eine Stelle falsch verstehen. Massgebend ist das Original.

## Reiter

Über den Treffern wählst du, was du sehen willst: Alle, KI-Antwort, Dateien, Normen, Projekte, Bilder, Pläne oder
3D-Modelle, dazu Daten aus Bund und Kantonen wie Ausschreibungen. Die Filter direkt unter dem Suchfeld (Dateityp, Projekt,
Quelle, Tag, Geändert) gelten für alle Reiter. Ein Reiter erscheint nur, wenn es dazu Treffer gibt.

## Wörter

Mehrere Wörter müssen alle vorkommen. Gross- und Kleinschreibung spielt keine Rolle.

- **Wortformen**: `Haus` findet auch Häuser, `Brüstung` auch Brüstungen, `Fenster` auch Fenstern.
- **Schreibweisen**: `Ausführung` und `Ausfuehrung` sind gleich, ebenso `Strasse` und `Straße`,
  `Schöntal` und `Schoental`. So findest du auch Ordner wie `06_Ausfuehrung`.
- **Zusammengesetzte Wörter**: `Geländer` findet auch Geländerhöhe und Glasgeländer, `Dämmung` auch
  Wärmedämmung, `Konzept` auch Brandschutzkonzept. Diese Treffer stehen weiter unten als Treffer mit dem ganzen Wort.
  Bei sehr kurzen Wörtern (unter 4 Buchstaben) sucht Dossra nicht in anderen Wörtern.
- **Kleine Wörter** wie der, die, das, und, oder, für, mit werden ignoriert: `Protokoll der Bausitzung` sucht
  Protokoll und Bausitzung. In Anführungszeichen zählen sie mit.

Ein Wort im Dateinamen oder Titel zählt mehr als ein Wort im Text. Ein Wort im Ordnernamen zählt etwas mehr als im
Text.

## Verknüpfen

Die Verknüpfungen schreibst du in Grossbuchstaben, deutsch oder englisch:

| Deutsch | Englisch | Zeichen | Bedeutung |
| --- | --- | --- | --- |
| `UND` | `AND` | `+Wort` | beide (das ist auch ohne UND so) |
| `ODER` | `OR` | `\|` | eines davon |
| `NICHT` | `NOT` | `-Wort` | ohne |

Klein geschrieben sind «und», «oder», «nicht» normale Wörter. Mit Klammern legst du fest, was zusammengehört:
`(Holz ODER Beton) Decke NICHT Abbruch`.

## Genaue Suche

- `"Geländerhöhe 1.00 m"` findet genau diese Wörter in dieser Reihenfolge, ohne andere Wortformen. `"Brüstung"`
  findet also nicht Brüstungen. Auch «…» und „…" gehen.
- `Brüst*` steht für beliebig viele Buchstaben, `Gel?nder` für einen. `*` geht auch vorne: `*schutz`.
  Platzhalter gelten für ganze Wörter ohne Wortformen. `*` allein zeigt alle Dateien, die du sehen darfst; zusammen mit den Filtern (Projekt, Quelle, Jahr, Typ) z. B. alle PDFs einer Quelle. Normen erscheinen dabei nicht.
- `Wort~` erlaubt Tippfehler: einen Buchstaben bei kurzen Wörtern, zwei ab 8 Buchstaben. `Wort~1` oder `Wort~2`
  legt es fest.

## Reihenfolge der Treffer

Jeder Treffer bekommt eine Relevanz von 0 bis 1000 (Maus auf den Balken: «Relevanz 742 von 1000»):

| Wo das Wort steht | Punkte | dazu je Stelle, bis 10 Stellen |
| --- | --- | --- |
| im Text der Datei | 500 | bis 150 |
| im Dateinamen | 200 | bis 50 |
| im Ordnerpfad | 80 | bis 20 |

- Ein Treffer im Text steht immer vor einem Treffer nur im Namen, und der vor einem Treffer nur im Ordner.
- Je öfter das Wort vorkommt, desto weiter oben (bis 10 Stellen zählen).
- Bei mehreren Wörtern zählt der Durchschnitt. Gleich viele Punkte: die Suchmaschine entscheidet (BM25).
- «Sortieren: Neueste» ordnet stattdessen nach Datum. Normen bekommen ihre Punkte gleich, aus ihrem
  Registereintrag (nie aus Normtext).

## Gleiche Dateien

Liegt dieselbe Datei an mehreren Orten, zeigt Dossra sie nur einmal: die älteste, mit dem Vermerk «4 Kopien». Ein Klick
darauf zeigt, wo die Kopien liegen. Gleich heisst: der Inhalt stimmt genau überein, der Name darf anders sein.

- Gezählt werden nur Kopien, die auch zur Suche und zu den Filtern passen und die du öffnen darfst.
- In einem Ordner (Dateien) siehst du weiterhin jede Datei.

## Felder

Mit einem Feld suchst du nur an einer Stelle. Nach dem Doppelpunkt kommt kein Leerschlag.

| Feld | Sucht in | Beispiel |
| --- | --- | --- |
| `projekt:` | Projektnummer oder Projektname | `projekt:2503`, `projekt:Schöntal` |
| `titel:` | Titel der Datei | `titel:Protokoll` |
| `datei:` | Dateiname | `datei:Brandschutzkonzept` |
| `ordner:` | Ordnerpfad | `ordner:Ausführung`, `ordner:"07_Protokolle"` |
| `inhalt:` | nur im Text, nicht im Namen | `inhalt:Fassade` |
| `typ:` | Dateityp | `typ:pdf`, `typ:xlsx`, `typ:ifc` |
| `jahr:` | Jahr der letzten Änderung | `jahr:2023`, `jahr:2020-2023` |
| `tag:` | Tags, die jemand der Datei gegeben hat, mit Untertags | `tag:Plan`, `tag:"Phase 3"` |
| `zone:`, `es:`, `egrid:`, `parzelle:`, `baugrundklasse:` | Dateien von Projekten, deren Grundstück passt (Reiter «Grundstück») | `zone:W3`, `es:II Lärm` |

Felder lassen sich kombinieren und verneinen: `projekt:2503 ordner:Protokolle -typ:pdf`.
Mit Klammern gilt ein Feld für mehrere Wörter: `titel:(Protokoll ODER Notiz)`.
Englische Namen gehen auch: `project:`, `title:`, `file:`, `folder:`, `text:`, `type:`, `year:`.

## Beispiele aus dem Büroalltag

| Frage | Suche |
| --- | --- |
| Wo steht etwas zur Absturzsicherung bei Treppen? | `Treppe (Geländer ODER Brüstung)` |
| Welche Brandschutzkonzepte haben wir? | `datei:Brandschutzkonzept` |
| Protokolle zum Projekt Schöntal mit Mängeln | `projekt:2503 Protokoll Mängel` |
| Offerten Baumeister seit 2020 | `Offerte Baumeister jahr:2020-2026` |
| Kostenvoranschläge als Excel | `Kostenvoranschlag typ:xlsx` |
| Fassade, aber keine Fotos | `Fassade -typ:jpg -typ:png` |
| Ein Wort, das ich nicht sicher schreiben kann | `Ausnützungsziffer~` |
| Genau dieser Text | `"Hinterlüftete Fassade"` |

## Wenn du nichts findest

- Weniger Wörter eingeben: alle Wörter müssen vorkommen.
- Anführungszeichen weglassen, dann zählen auch andere Wortformen.
- `*` oder `~` anhängen.
- Eingescannte Dokumente sind erst nach der Texterkennung (OCR) durchsuchbar. Das kann nach dem Einlesen etwas
  dauern.
- Fotos und Videos findest du über ihre Angaben: Datum, Ort (GPS), Kamera, Titel, Stichwörter, Dauer, Auflösung.
  Text, der auf einem Foto zu sehen ist, wird nur gelesen, wenn das im System für diese Quelle eingeschaltet ist.
- Dateien, die du auf dem NAS nicht öffnen darfst, findest du auch in Dossra nicht.

## Ausschlüsse: Dateien von der Suche ausnehmen

Unter **System › Ausschlüsse** legen Admins Regeln fest, die für alle im Büro gelten. Eine Regel nennt

- **was**: einen Ordner (mit allen Unterordnern, z. B. `99_Archiv/Wettbewerbe`), einen Dateinamen mit Platzhaltern
  (`*_alt.*`, `Kopie von *`), Dateiendungen (`bak tmp`) oder eine einzelne Datei;
- **wo**: eine Quelle oder alle;
- **wann**: *immer* (die Dateien erscheinen nie in der Suche) oder *nur bei bestimmten Wörtern*: z. B. alte
  Wettbewerbe nur ausblenden, wenn jemand nach «Offerte» sucht. Auch andere Wortformen zählen («Offerten»).

Unter den Treffern steht, wie viele Dateien eine Regel ausgeblendet hat, mit **Trotzdem zeigen**. Admins können eine
Datei auch direkt per Rechtsklick auf einen Treffer ausnehmen («Von der Suche ausnehmen …»); die Suchwörter sind dann
schon eingetragen.

Regeln blenden nur aus: die Dateien bleiben auf dem NAS und im Index, eine Regel wirkt sofort, und Ausschalten bringt
die Dateien zurück. Was die NAS-Rechte verbergen, bleibt verborgen. Normen und der Ordner-Browser (Dateien) sind nicht
betroffen. Für eine einzelne Suche reicht die Suchsprache: `Offerte -ordner:Archiv`.

---

## For maintainers (English)

Code: `backend/src/dossra/search/`. Tests: `backend/tests/test_search_quality.py` (small fixed corpus, fast) and
`backend/tests/test_search_demo.py` (the demo share; generates it if `demo-data/out/` is missing).

**Index** (`index.py`). One Tantivy document per page. Text fields exist twice:

- `title`, `name`, `path`, `content` use the `de` analyzer: lowercase + Snowball German stemmer. The stemmer folds
  umlauts and also maps ae/oe/ue (`Ausfuehrung` and `Ausführung` both become `ausfuhr`).
- `*_exact` and `exact` (all four joined) use the `exact` analyzer on `fold(text)`: ä/ö/ü become ae/oe/ue in Python,
  then lowercase + ASCII folding (ß -> ss, é -> e). Phrases, wildcards and fuzzy terms use these.

All text is NFC-normalised first (`clean()`), because macOS writes file names in NFD, which the tokenizer would split
inside the umlaut. Changing analyzers or fields means raising `SCHEMA_VERSION`: the index is then emptied on start
and `SearchIndex.needs_rebuild` is true, so the server should run the `index.rebuild` job.

**Query** (`query.py`). A small hand-written parser (tokenize -> AND/OR/NOT tree -> Tantivy query), so it never
throws on half-typed input. A plain word becomes a disjunction-max of:

1. term (or phrase, if the analyzer splits it like `1.00`) on each stemmed field, weights title 3, name 3,
   path 1.5, content 1;
2. the folded exact word (weight 0.8);
3. compounds: regex `.*stem.*` on each stemmed field (weight 0.3 of the field), only for stems with 4+ letters.
   `-ung` is cut first because the stemmer keeps it on short words only (Dämmung -> dammung, Wärmedämmung ->
   warmedamm).

Small words (`STOPWORDS`) are dropped from AND lists unless they are all there is. Unknown fields (`VKF:Fluchtweg`)
are searched as two words. To add a field: add it to `FIELDS` in `query.py` (index field name) and, if it is new, to
the schema in `index.py` (and raise `SCHEMA_VERSION`).

**Search** (`service.py`). Every query is ANDed with the visibility filter (the searcher's NAS groups, or `*`), for
files and norms alike. Up to `MAX_PAGE_HITS` pages are collected and grouped into documents, best page first.
Snippets come from Tantivy's highlighter on `content`; when it marks nothing (phrase, wildcard, compound or spelling
hits) `_fallback_snippet` finds the first match itself and marks whole words in either spelling.

**Exclusion rules** (`modules/exclusions.py`, stored in `app_setting` "search_exclusions"). Applied at query time:
`Searcher.search(exclude=rules)` picks the switched-on rules that apply (always, or a rule word whose German stem is
among the search words' stems) and adds each as a MustNot clause; files only, never norms. A rule becomes a regex on
the raw `relpath` field (`path_key(rel_path)`: folded, lowercase, `/`), or a term set on `ext` for file types, plus
the `source` term when the rule has a source. `matches()` runs the same regex in Python for the counts and examples
on the System page. `hidden` counts the files the rules took out (visible ones only, after all other filters);
`/api/search?ausschluss=aus` ignores the rules. The `relpath` field came with `SCHEMA_VERSION` 3: an older index is
rebuilt on start.

**Identical files.** `Searcher(copies_of=...)` gets `modules/duplicates.py` from the API: which of the matching files
are copies of another one, by `document.sha256` in the database (the index has no hash). Each group becomes one hit,
the oldest matching file, with the others in `copies`. By relevance the group keeps the place of its best file. All
counts (files, types, projects, filter menus) count a content once per value, so they equal what the filter then
shows; `hidden` still counts files. `/api/search?kopien=true` gives every file its own hit; the folder browser uses it. Files
without a hash yet are never folded.

**Known limits.** Compound and leading-wildcard queries scan the term dictionary; fine for an office archive
(the demo share answers in a few ms), watch it on very large shares. Document counts are exact up to
`MAX_PAGE_HITS` matching pages. There is no dictionary-based decompounding: a word is found inside a compound only
when its stem appears in it letter for letter (`Treppe` finds Treppenhaus; `Bad` does not find Badezimmer, the stem
is too short). Fuzzy and wildcard terms do not use word forms.
