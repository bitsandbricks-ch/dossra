"""Words for the codes of the federal building register GWR (Merkmalskatalog GWR, BFS)."""

from __future__ import annotations

# genh1: energy source of heating 1
ENERGY = {
    7500: "keine", 7501: "Luft (Wärmepumpe)", 7510: "Erdwärme", 7511: "Erdwärmesonde", 7512: "Erdregister",
    7513: "Wasser", 7520: "Gas", 7530: "Öl", 7540: "Holz", 7541: "Stückholz", 7542: "Holzpellets",
    7543: "Holzschnitzel", 7550: "Abwärme", 7560: "Elektrizität", 7570: "Sonne (thermisch)", 7580: "Fernwärme",
    7581: "Fernwärme (Hochtemperatur)", 7582: "Fernwärme (Niedertemperatur)", 7598: "unbestimmt", 7599: "andere",
}
# gkat: building category
CATEGORY = {1010: "Provisorische Unterkunft", 1020: "Wohngebäude", 1030: "Wohngebäude mit Nebennutzung",
            1040: "Gebäude mit teilweiser Wohnnutzung", 1060: "Gebäude ohne Wohnnutzung", 1080: "Sonderbau"}


def label(codes: dict[int, str], value: str | None) -> str | None:
    """'7540' -> 'Holz'. The register stores the code; text (demo data) stays as it is, an unknown code is None."""
    if value and value.isdigit():
        return codes.get(int(value))
    return value
