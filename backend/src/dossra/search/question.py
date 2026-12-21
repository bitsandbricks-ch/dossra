"""Questions in the search field: tell a question from plain search words, and take the search words out of it.

    "Welcher Abbrand gilt nach TEST 901, und welche Projekte stützen sich darauf?"  ->  ["Abbrand", "TEST 901"]

A question is searched with these words (api/search.py) and can be answered by the AI (modules/ai_answers.py). The
rules are lists on purpose, so anyone can see why a word was dropped: add a word to FILLER when it gets in the way.
"""

from __future__ import annotations

import re

from .query import OPS_AND, OPS_NOT, OPS_OR, STOPWORDS, Or, Term

# A search that starts with one of these is a question (from three words on).
STARTERS = {
    "was", "wer", "wen", "wem", "wessen", "wie", "wo", "woher", "wohin", "wann", "warum", "wieso", "weshalb", "wozu",
    "womit", "wofür", "worauf", "welche", "welcher", "welches", "welchen", "welchem", "wieviel", "wieviele",
    "gibt", "gilt", "gelten", "ist", "sind", "war", "hat", "haben", "kann", "können", "muss", "müssen", "darf",
    "dürfen", "soll", "sollen", "braucht", "brauchen", "steht", "stehen",
}
# Words that ask, but say nothing about what to look for.
FILLER = STARTERS | STOPWORDS | {
    "hoch", "gross", "viel", "viele", "lange", "oft", "ich", "du", "er", "sie", "es", "wir", "ihr", "man", "uns", "unser",
    "unsere", "unserer", "unseren", "euch", "sich", "mir", "dir", "dies", "diese", "dieser", "dieses", "diesem", "diesen",
    "darauf", "daran", "darin", "davon", "dazu", "dafür", "damit", "dort", "hier", "da", "wird", "werden", "wurde",
    "wurden", "waren", "sein", "seine", "laut", "gemäss", "gemäß", "durch", "gegen", "ohne", "unter", "zwischen", "vor",
    "bis", "seit", "auch", "noch", "nur", "schon", "nicht", "kein", "keine", "keinen", "mehr", "etwas", "alle", "allen",
    "sagt", "sagen", "stützen", "stützt", "beziehen", "bezieht", "verwenden", "verwendet", "erwähnen", "erwähnt",
    "enthalten", "enthält", "beträgt", "betragen", "macht", "machen", "geben", "finde", "finden", "bitte", "denn",
    "dass", "wenn", "ob", "so", "projekt", "projekte", "projekten", "datei", "dateien", "dokument", "dokumente",
    "dokumenten",
}
# In a follow-up question these say what to do with the answer, not what to look for ("Fass das als Tabelle zusammen").
FOLLOW_UP_FILLER = {
    "fass", "fasse", "zusammen", "zusammenfassen", "zusammenfassung", "tabelle", "liste", "übersicht", "kurz", "kürzer",
    "genau", "genauer", "ausführlich", "ausführlicher", "details", "detail", "erklär", "erkläre", "erklären", "zeig",
    "zeige", "mach", "vergleich", "vergleiche", "vergleichen", "sortier", "sortiere", "nochmals", "nochmal", "einfach",
    "einfacher", "sonst", "weitere", "anders", "andere", "anderen", "davor", "danach", "also", "eine", "neuste", "neueste",
    "älteste", "antwort", "quelle", "quellen",
}
MAX_WORDS = 12

# Number of a norm or rule: "SIA 265/1", "TEST 901", "VKF-BSR 16-15", "SN EN 1995-1-1", "SR 700". Kept as one phrase.
CODE = re.compile(r"\b[A-ZÄÖÜ]{2,}(?:[- ][A-ZÄÖÜ]{2,})?[- ]?\d+(?:[-/.]\d+)*\b")
_WORD = re.compile(r"[^\W_]+(?:[-./][^\W_]+)*")


def is_question(q: str) -> bool:
    """Three words or more that start like a question, or four or more that end with "?". Never when the search
    language is used (UND, "…", projekt:): then the person knows what they are searching for."""
    text = q.strip()
    if re.search(r'["«»„“()*~]|\b[A-Za-zÄÖÜäöü]+:\S', text):
        return False
    words = text.split()
    if any(w in OPS_AND | OPS_OR | OPS_NOT or w[0] in "-+" for w in words):
        return False
    if len(words) >= 3 and words[0].lower() in STARTERS:
        return True
    return len(words) >= 4 and text.endswith("?") and "?" not in text[:-1]


def search_words(q: str, follow_up: bool = False) -> list[str]:
    """The words worth searching, in their order, without doubles. Norm numbers stay together."""
    filler = FILLER | FOLLOW_UP_FILLER if follow_up else FILLER
    found: list[tuple[int, str]] = [(m.start(), m.group(0)) for m in CODE.finditer(q)]
    rest = CODE.sub(lambda m: " " * len(m.group(0)), q)
    for m in _WORD.finditer(rest):  # "Stützen" with a capital is the building part, not the verb
        w = m.group(0)
        if (w.lower() not in filler or w == "Stützen") and (len(w) > 1 or w.isdigit()):
            found.append((m.start(), w))
    seen: dict[str, str] = {}
    for _pos, w in sorted(found):
        seen.setdefault(w.lower(), w)
    return list(seen.values())[:MAX_WORDS]


def as_query(words: list[str], any_word: bool = False) -> str:
    """The words in the search language: all of them, or any of them."""
    return (" ODER " if any_word else " ").join(f'"{w}"' if " " in w else w for w in words)


def any_of(words: list[str]) -> Or:
    """The words as a parsed query, for the passages the AI gets: any word counts, more words rank higher."""
    return Or([Term(w, phrase=" " in w) for w in words])
