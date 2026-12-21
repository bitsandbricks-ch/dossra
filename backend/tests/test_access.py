from dataclasses import dataclass

from dossra.core.access import groups_for, may_see


@dataclass
class Rule:
    path_prefix: str
    groups: list[str]


def test_longest_prefix_wins():
    rules = [Rule("Projekte", ["projekte"]), Rule("Projekte/2402", ["projekte", "extern"]), Rule("_Office/Personal", ["leitung"])]
    assert groups_for("Projekte/2402/plan.pdf", ["alle"], rules) == ["extern", "projekte"]
    assert groups_for("Projekte/2104/plan.pdf", ["alle"], rules) == ["projekte"]
    assert groups_for("_Office/Personal/lohn.xlsx", ["alle"], rules) == ["leitung"]
    assert groups_for("Sonstiges/a.txt", ["alle"], rules) == ["alle"]


def test_prefix_matches_whole_folder_names_only():
    assert groups_for("Projekte2/a.txt", [], [Rule("Projekte", ["p"])]) == []


def test_empty_groups_mean_nobody_and_star_means_everyone():
    assert not may_see(["projekte"], [])
    assert may_see([], ["*"])
    assert may_see(["projekte"], ["leitung", "projekte"])
    assert not may_see(["projekte"], ["leitung"])
