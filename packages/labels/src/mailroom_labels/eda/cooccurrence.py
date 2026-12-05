"""Presence co-occurrence: which items (fields or clauses) are present on the same documents.

Everything works on ``PresenceRow``s: a document's subclass, the items present on it, and the
items known on it (``None``: every item is known, as for CUAD clauses on an annotated contract
or for document-level field presence). A pair or share is counted over the rows where every
item involved is known.

- ``item_counts``: per item, present and known documents;
- ``pair_stats``: for every pair of items whose share lies in ``[min_share, max_share]``, the
  documents with both, phi (the Pearson correlation of the two presence indicators) and lift
  (observed both over expected both); sorted by phi, highest first, then by name;
- ``average_linkage``: clusters of items, merging the two clusters with the highest mean
  pairwise phi while that mean is at least ``min_mean_phi`` (a pair not listed counts as phi 0);
- ``within_subclass_phi``: a pair's phi inside each subclass with at least ``min_docs`` rows,
  so a pair that only reflects subclass membership shows up as one that vanishes inside
  subclasses.

Where the profile offers a field only on some subclasses (insurance claims, corporate records),
field co-occurrence mirrors that offer: fields offered together co-occur by construction. Lift
there is a check of the profile, not a discovery.

Deterministic: items are sorted, ties are broken by name, and the clustering scans pairs in a
fixed order.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

__all__ = [
    "PresenceRow",
    "average_linkage",
    "item_counts",
    "pair_stats",
    "phi_and_lift",
    "within_subclass_phi",
]

_PLACES = 4


@dataclass(frozen=True)
class PresenceRow:
    subclass: str
    present: frozenset[str]
    #: The items known on the document; None when every item is.
    known: frozenset[str] | None = None

    def knows(self, *items: str) -> bool:
        return self.known is None or all(i in self.known for i in items)


def item_counts(rows: Sequence[PresenceRow], items: Iterable[str]) -> dict[str, tuple[int, int]]:
    """``{item: (present, known)}``."""
    out = {}
    for item in sorted(items):
        known = [r for r in rows if r.knows(item)]
        out[item] = (sum(item in r.present for r in known), len(known))
    return out


def phi_and_lift(n11: int, n10: int, n01: int, n00: int) -> tuple[float | None, float | None]:
    """Phi and lift of a 2x2 presence table (None where a margin is empty)."""
    n = n11 + n10 + n01 + n00
    a, b = n11 + n10, n11 + n01  # first present, second present
    den = a * (n - a) * b * (n - b)
    phi = None if den == 0 else (n11 * n00 - n10 * n01) / math.sqrt(den)
    lift = None if a == 0 or b == 0 else n11 * n / (a * b)
    return phi, lift


def _table(rows: Sequence[PresenceRow], a: str, b: str) -> tuple[int, int, int, int]:
    n11 = n10 = n01 = n00 = 0
    for r in rows:
        if not r.knows(a, b):
            continue
        pa, pb = a in r.present, b in r.present
        n11 += pa and pb
        n10 += pa and not pb
        n01 += pb and not pa
        n00 += not pa and not pb
    return n11, n10, n01, n00


def _round(x: float | None) -> float | None:
    return None if x is None else round(x, _PLACES)


def pair_stats(
    rows: Sequence[PresenceRow], items: Iterable[str], *, min_share: float, max_share: float
) -> list[dict[str, Any]]:
    """Every pair of items with a share in ``[min_share, max_share]`` (see the module docstring)."""
    counts = item_counts(rows, items)
    eligible = [i for i, (p, k) in counts.items() if k and min_share <= p / k <= max_share]
    out: list[dict[str, Any]] = []
    for a, b in itertools.combinations(eligible, 2):
        n11, n10, n01, n00 = _table(rows, a, b)
        phi, lift = phi_and_lift(n11, n10, n01, n00)
        out.append(
            {
                "a": a,
                "b": b,
                "documents": n11 + n10 + n01 + n00,
                "both": n11,
                "phi": _round(phi),
                "lift": _round(lift),
            }
        )
    out.sort(key=lambda p: (-(p["phi"] if p["phi"] is not None else -2.0), p["a"], p["b"]))
    return out


def average_linkage(pairs: Sequence[Mapping[str, Any]], *, min_mean_phi: float) -> list[list[str]]:
    """Average-linkage clusters of the items named in ``pairs`` (see the module docstring):
    clusters of two or more items, each sorted, listed largest first, then by first item."""
    phi: dict[tuple[str, str], float] = {}
    items: set[str] = set()
    for p in pairs:
        items.update((p["a"], p["b"]))
        value = float(p["phi"]) if p["phi"] is not None else 0.0
        phi[(p["a"], p["b"])] = phi[(p["b"], p["a"])] = value
    clusters = [[i] for i in sorted(items)]
    while len(clusters) > 1:
        best: tuple[float, int, int] | None = None
        for i, j in itertools.combinations(range(len(clusters)), 2):
            mean = sum(phi.get((x, y), 0.0) for x in clusters[i] for y in clusters[j]) / (
                len(clusters[i]) * len(clusters[j])
            )
            if best is None or mean > best[0]:
                best = (mean, i, j)
        assert best is not None
        if best[0] < min_mean_phi:
            break
        _, i, j = best
        clusters[i] = sorted(clusters[i] + clusters[j])
        del clusters[j]
    merged = [c for c in clusters if len(c) > 1]
    return sorted(merged, key=lambda c: (-len(c), c[0]))


def within_subclass_phi(
    rows: Sequence[PresenceRow], a: str, b: str, *, min_docs: int
) -> dict[str, float | None]:
    """``{subclass: phi}`` for each subclass with at least ``min_docs`` rows (None where one
    item is constant inside it)."""
    by_sub: dict[str, list[PresenceRow]] = {}
    for r in rows:
        by_sub.setdefault(r.subclass, []).append(r)
    out = {}
    for sub, sub_rows in sorted(by_sub.items()):
        if len(sub_rows) < min_docs:
            continue
        out[sub] = _round(phi_and_lift(*_table(sub_rows, a, b))[0])
    return out
