"""Clause-level analyses: CUAD clause presence on contracts, MAUD deal points on mergers, and
the share tests both share with field presence (subclass profiles and the core test).

**CUAD** (``cuad_presence``): a contract's ``cuad_clause_labels`` is a JSON mapping (stored as
text) of the 41 CUAD categories to their spans. A category is present when its spans are not
empty. A mapping that is empty (``"{}"``), or whose spans are all empty, or a contract without
the field, is **unlabelled**, never "no clause": such a contract is not a CUAD contract, and it
never enters a share's denominator (the merger and contract design's survey: 91 contracts).

**MAUD** (``maud_answers``, ``deal_points``, ``answer_table``, ``cross_table_point``): a
merger's ``maud_clause_labels`` maps each deal point to ``{answer, valid_classes, ...}``. An answer is counted by its token, never by its
text: ``a:`` and the first 8 hex digits of the sha256 of the answer, or ``x:`` and the same for
an answer outside the document's ``valid_classes``. (Not the answer's position in
``valid_classes``: that list's order differs between documents for some deal points.) Per deal
point: documents answered, answer forms, the dominant share, and Cramer's V between the answer
and the merger subclass (the type of consideration), over the documents of a known
consideration only (``unknown_subclasses`` such as ``other`` are left out). Cramer's V on a
sparse table is inflated: a table where more than ``small_cell_max_share`` of the cells expect
fewer than ``small_cell_expected`` documents is flagged ``small_cell``.

**Shares** (``item_shares``, ``subclass_profiles``, ``core_test``) work on
``PresenceRow``s from ``mailroom_labels.eda.cooccurrence``, so they apply to clauses and to
fields alike. The core test (merger and contract design, section 4a): an item is a core
candidate when its share reaches ``min_share`` in every subclass with at least
``min_subclass_docs`` known documents.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from hashlib import sha256
from typing import Any

from mailroom_labels.eda.cooccurrence import PresenceRow, item_counts
from mailroom_labels.eda.data import EdaData
from mailroom_labels.eda.profiling import ratio
from mailroom_record.hashing import canonical_json

__all__ = [
    "clause_rows",
    "core_test",
    "cramers_v",
    "cross_table_point",
    "cuad_presence",
    "deal_points",
    "item_shares",
    "maud_answers",
    "subclass_profiles",
]


def _parse(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


def cuad_presence(value: Any) -> frozenset[str] | None:
    """The CUAD categories present, or None when the contract is unlabelled (see the module
    docstring)."""
    parsed = _parse(value)
    if not isinstance(parsed, dict) or not any(parsed.values()):
        return None
    return frozenset(str(k) for k, spans in parsed.items() if spans)


def cuad_categories(value: Any) -> frozenset[str]:
    parsed = _parse(value)
    return frozenset(str(k) for k in parsed) if isinstance(parsed, dict) else frozenset()


def clause_rows(data: EdaData, doc_class: str, field: str) -> tuple[list[PresenceRow], list[str], int]:
    """The CUAD presence rows of a class (annotated documents only), the sorted categories, and
    the number of unlabelled documents."""
    rows: list[PresenceRow] = []
    categories: set[str] = set()
    unlabelled = 0
    for r in data.rows_of(doc_class):
        cell = r.cells.get(field)
        present = None if cell is None else cuad_presence(cell.value)
        if present is None:
            unlabelled += 1
            continue
        categories |= cuad_categories(cell.value) if cell is not None else frozenset()
        rows.append(PresenceRow(subclass=r.subclass or "(none)", present=present))
    return rows, sorted(categories), unlabelled


def item_shares(rows: Sequence[PresenceRow], items: Iterable[str]) -> list[dict[str, Any]]:
    """Per item: present, known and share, sorted by share (highest first), then name."""
    out: list[dict[str, Any]] = [
        {"item": i, "present": p, "documents": k, "share": ratio(p, k)}
        for i, (p, k) in item_counts(rows, items).items()
    ]
    out.sort(key=lambda r: (-(r["share"] or 0.0), r["item"]))
    return out


def _by_subclass(rows: Sequence[PresenceRow]) -> dict[str, list[PresenceRow]]:
    out: dict[str, list[PresenceRow]] = {}
    for r in rows:
        out.setdefault(r.subclass, []).append(r)
    return dict(sorted(out.items()))


def subclass_profiles(
    rows: Sequence[PresenceRow],
    items: Iterable[str],
    *,
    min_docs: int,
    min_present: int,
    min_gap: float,
    min_lift: float,
    top: int,
) -> dict[str, dict[str, Any]]:
    """Per subclass: its documents and the items that set it apart from the rest of the class
    (share gap and lift over the rest, on enough documents), best gap first. A subclass under
    ``min_docs`` documents lists none (``too_few``)."""
    items = sorted(items)
    subs = _by_subclass(rows)
    out: dict[str, dict[str, Any]] = {}
    for sub, sub_rows in subs.items():
        if len(sub_rows) < min_docs:
            out[sub] = {"documents": len(sub_rows), "too_few": True, "items": []}
            continue
        rest = [r for r in rows if r.subclass != sub]
        found: list[dict[str, Any]] = []
        for item in items:
            p_in, k_in = item_counts(sub_rows, [item])[item]
            p_out, k_out = item_counts(rest, [item])[item]
            if not k_in or not k_out or p_in < min_present:
                continue
            s_in, s_out = p_in / k_in, p_out / k_out
            lift = s_in / s_out if s_out else None
            if s_in - s_out >= min_gap and (lift is None or lift >= min_lift):
                found.append(
                    {
                        "item": item,
                        "share": round(s_in, 4),
                        "rest": round(s_out, 4),
                        "lift": None if lift is None else round(lift, 4),
                        "present": p_in,
                    }
                )
        found.sort(key=lambda f: (-(f["share"] - f["rest"]), f["item"]))
        out[sub] = {"documents": len(sub_rows), "too_few": False, "items": found[:top]}
    return out


def core_test(
    rows: Sequence[PresenceRow], items: Iterable[str], *, min_subclass_docs: int, min_share: float
) -> list[dict[str, Any]]:
    """Per item (sorted by overall share, highest first): its overall share, the lowest share
    over the subclasses with at least ``min_subclass_docs`` known documents and which one, the
    subclasses under ``min_share`` (``[subclass, share, documents]``), and ``passes``."""
    subs = _by_subclass(rows)
    out = []
    for row in item_shares(rows, items):
        item = row["item"]
        per = []
        for sub, sub_rows in subs.items():
            p, k = item_counts(sub_rows, [item])[item]
            if k >= min_subclass_docs:
                per.append((round(p / k, 4), sub, k))
        below = sorted(x for x in per if x[0] < min_share)
        low = min(per, default=None)
        out.append(
            {
                "item": item,
                "share": row["share"],
                "subclasses_tested": len(per),
                "min_share": None if low is None else low[0],
                "min_subclass": None if low is None else low[1],
                "below": [[s, v, n] for v, s, n in below],
                "passes": bool(per) and not below,
            }
        )
    return out


# --------------------------------------------------------------------------------------------
# MAUD


def maud_answers(value: Any) -> dict[str, str] | None:
    """``{deal point: answer token}`` (see the module docstring). None when the value is not a
    MAUD mapping; an unanswered deal point is left out."""
    parsed = _parse(value)
    if not isinstance(parsed, dict):
        return None
    out = {}
    for point, body in parsed.items():
        if not isinstance(body, dict):
            continue
        answer = body.get("answer")
        if answer is None or (isinstance(answer, str) and not answer.strip()):
            continue
        valid = body.get("valid_classes")
        prefix = "a" if isinstance(valid, list) and answer in valid else "x"
        digest = sha256(canonical_json(answer)).hexdigest()[:8]
        out[str(point)] = f"{prefix}:{digest}"
    return out


def cramers_v(pairs: Sequence[tuple[str, str]]) -> tuple[float | None, int, float]:
    """Cramer's V of ``(row, column)`` observations: ``(V, cells, smallest expected count)``,
    V None when the table has a single row or column."""
    n = len(pairs)
    if not n:
        return None, 0, 0.0
    rows = Counter(r for r, _ in pairs)
    cols = Counter(c for _, c in pairs)
    table = Counter(pairs)
    chi = 0.0
    smallest = math.inf
    for r, nr in rows.items():
        for c, nc in cols.items():
            e = nr * nc / n
            smallest = min(smallest, e)
            chi += (table[(r, c)] - e) ** 2 / e
    k = min(len(rows), len(cols)) - 1
    v = math.sqrt(chi / (n * k)) if k > 0 else None
    return v, len(rows) * len(cols), smallest


def _small_cells(pairs: Sequence[tuple[str, str]], expected_below: float) -> float:
    n = len(pairs)
    rows = Counter(r for r, _ in pairs)
    cols = Counter(c for _, c in pairs)
    cells = len(rows) * len(cols)
    if not cells:
        return 0.0
    small = sum(1 for nr in rows.values() for nc in cols.values() if nr * nc / n < expected_below)
    return small / cells


def deal_points(
    data: EdaData,
    doc_class: str,
    field: str,
    *,
    unknown_subclasses: frozenset[str],
    small_cell_expected: float,
    small_cell_max_share: float,
) -> dict[str, Any]:
    """The MAUD deal-point table of a class (see the module docstring): the documents with
    MAUD answers by subclass, and one row per deal point, sorted by Cramer's V (highest first,
    None last), then by name."""
    answered_docs: list[tuple[str, dict[str, str]]] = []
    for r in data.rows_of(doc_class):
        cell = r.cells.get(field)
        answers = None if cell is None else maud_answers(cell.value)
        if answers:
            answered_docs.append((r.subclass or "(none)", answers))
    points = sorted({p for _, a in answered_docs for p in a})
    out_points: list[dict[str, Any]] = []
    for point in points:
        obs = [(sub, a[point]) for sub, a in answered_docs if point in a]
        forms = Counter(answer for _, answer in obs)
        known = [(sub, answer) for sub, answer in obs if sub not in unknown_subclasses]
        v, cells, _ = cramers_v(known)
        small = _small_cells(known, small_cell_expected) if known else 0.0
        out_points.append(
            {
                "deal_point": point,
                "answered": len(obs),
                "forms": len(forms),
                "dominant_share": ratio(max(forms.values()), len(obs)),
                "known_consideration": len(known),
                "cramers_v": None if v is None else round(v, 4),
                "cells": cells,
                "small_cell_share": round(small, 4),
                "small_cell": bool(known) and small > small_cell_max_share,
            }
        )
    out_points.sort(key=lambda p: (p["cramers_v"] is None, -(p["cramers_v"] or 0.0), p["deal_point"]))
    by_sub = Counter(sub for sub, _ in answered_docs)
    return {
        "documents_answered": len(answered_docs),
        "documents_by_subclass": dict(sorted(by_sub.items())),
        "unknown_subclasses": sorted(unknown_subclasses),
        "deal_points": out_points,
    }


def cross_table_point(table: Mapping[str, Any]) -> str | None:
    """The deal point whose cross-table a reader is shown first: the most answered one in a
    ``deal_points`` table, ties kept in the table's order (the higher V first); None when no
    deal point was answered."""
    points = list(table["deal_points"])
    if not points:
        return None
    return str(max(points, key=lambda p: p["answered"])["deal_point"])


def answer_table(
    data: EdaData, doc_class: str, field: str, point: str, *, unknown_subclasses: frozenset[str]
) -> dict[str, dict[str, int]]:
    """``{subclass: {answer token: documents}}`` for one deal point: the cross-table behind its
    Cramer's V (the documents of ``unknown_subclasses`` left out, as in ``deal_points``), tokens
    only."""
    out: dict[str, Counter[str]] = {}
    for r in data.rows_of(doc_class):
        sub = r.subclass or "(none)"
        if sub in unknown_subclasses:
            continue
        cell = r.cells.get(field)
        answers = None if cell is None else maud_answers(cell.value)
        if answers and point in answers:
            out.setdefault(sub, Counter())[answers[point]] += 1
    return {sub: dict(sorted(c.items())) for sub, c in sorted(out.items())}


def presence_rows_of_fields(
    data: EdaData, doc_class: str, *, exclude: Iterable[str] = ()
) -> tuple[list[PresenceRow], list[str]]:
    """Document-level field presence rows of a class (every field known on every document) and
    the fields they cover (profile fields minus ``exclude``)."""
    skip = set(exclude)
    names = sorted(n for n in data.fields.get(doc_class, {}) if n not in skip)
    rows = [
        PresenceRow(subclass=r.subclass or "(none)", present=frozenset(n for n in r.valued if n in names))
        for r in data.rows_of(doc_class)
    ]
    return rows, names
