"""Who may see a file. The NAS decides: a file's groups come from the folder rules (most specific prefix wins), and a
person finds a file only if one of their NAS groups is among them. An empty group list means nobody, never everybody.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol

EVERYONE = "*"  # explicit rule value: every signed-in person


class _Rule(Protocol):
    path_prefix: str
    groups: list[str]


def norm_prefix(p: str) -> str:
    p = p.replace("\\", "/").strip("/")
    return p


def under(rel_path: str, prefix: str) -> bool:
    rel, pre = norm_prefix(rel_path), norm_prefix(prefix)
    return pre == "" or rel == pre or rel.startswith(pre + "/")


def groups_for(rel_path: str, default_groups: list[str], rules: Iterable[_Rule]) -> list[str]:
    best: _Rule | None = None
    for r in rules:
        if not under(rel_path, r.path_prefix):
            continue
        if best is None or len(norm_prefix(r.path_prefix)) > len(norm_prefix(best.path_prefix)):
            best = r
    groups = best.groups if best is not None else default_groups
    return sorted({g.strip() for g in groups if g.strip()})


def may_see(user_groups: Iterable[str], doc_groups: Iterable[str]) -> bool:
    dg = set(doc_groups)
    return EVERYONE in dg or bool(dg & set(user_groups))
