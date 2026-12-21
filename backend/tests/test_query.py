from dossra.search.query import And, Not, Or, Term, parse


def test_german_and_english_operators():
    assert isinstance(parse("Holz UND Beton"), And)
    assert isinstance(parse("Holz AND Beton"), And)
    assert isinstance(parse("Holz ODER Beton"), Or)
    assert isinstance(parse("Holz OR Beton"), Or)


def test_not_and_minus():
    n = parse("Holz NICHT Beton")
    assert isinstance(n, And) and any(isinstance(x, Not) for x in n.children)
    m = parse("Holz -Beton")
    assert isinstance(m, And) and any(isinstance(x, Not) for x in m.children)


def test_phrase_field_and_broken_input():
    t = parse('"Brüstung aus Holz"')
    assert isinstance(t, Term) and t.phrase
    f = parse("projekt:2104")
    assert isinstance(f, Term) and f.field == "projekt"
    assert parse('(Holz ODER "Beton') is not None  # unbalanced input still searches
