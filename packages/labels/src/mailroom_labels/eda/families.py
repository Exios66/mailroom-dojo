"""Family and subclass-add checks on the counted labels, with the derivation's own rules.

A family is a named group of a class's subclasses. Its candidates are the items (CUAD clauses
for contracts, profile fields otherwise) that unite the members and set them apart from the
rest of the class. The numbers and the verdict come from ``mailroom_labels.schema_families``
(``family_numbers``, ``uniting_failing``), the functions the schema derivation itself applies,
with the thresholds of ``derivation-rules.yaml``: the share gap, the lift, and the quorum of
members (with at least ``family_member_min_docs`` documents) whose share reaches
``family_member_min_share``. Shares are valued over labelled documents; a member whose scoring
profile does not offer the field counts at share zero, and the outside pools only the
subclasses that offer it, exactly as in the derivation. The rows already leave the excluded
sets out, so ``family_numbers`` is passed ``EdaData.excluded_sets`` and subtracts nothing.

This module checks the uniting rules only. It does not apply the evidence rules at family
scope, the field contract requirement, the calibration stability or the held-out replication a
subclass add needs: those belong to ``packages/labels/scripts/derive_schemas.py`` and its
calibration report, which read the held-out set where the owner sanctioned it. The EDA reads no
held-out document.

- ``subclass_counts``: per subclass, documents, labelled and valued of one item;
- ``family_check``: one item against one family (share, outside, gap, lift, members reaching
  and eligible, the failing rules, ``passes``);
- ``family_scan``: every item against one family, passing items first;
- ``subclass_add_check``: one item on one subclass against the rest of the class (a family of
  one: the same gap, lift and member-share rules).

Which families: the selection's (``schema-selection.yaml``) where it names them, else the EDA
config's ``family_hypotheses`` (contracts and mergers, from the merger and contract design).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from fractions import Fraction
from typing import Any

from mailroom_labels.eda.data import EdaData
from mailroom_labels.schema_families import (
    FamilyNumbers,
    FamilyPolicy,
    FieldMeta,
    family_numbers,
    reaching,
    uniting_failing,
)

__all__ = ["family_check", "family_scan", "subclass_add_check", "subclass_counts"]

_EMPTY: dict[str, Any] = {
    "documents_by_set": {},
    "valued_by_set": {},
    "valued_by_tier": {},
    "valued_by_set_by_tier": {},
}


def subclass_counts(
    data: EdaData, doc_class: str, item: str, *, clause_field: str | None = None
) -> tuple[dict[str, dict[str, Any]], FieldMeta]:
    """Per subclass, ``documents``, ``labelled`` and ``valued`` of one item, in the shape the
    family rules read, and the item's ``FieldMeta``. With ``clause_field`` the item is a CUAD
    category: only annotated documents count, all of them labelled."""
    from mailroom_labels.eda.clauses import cuad_presence

    rows = data.rows_of(doc_class)
    counts: dict[str, dict[str, Any]] = {}
    for r in rows:
        sub = r.subclass or "(none)"
        row = counts.setdefault(
            sub, {"documents": 0, "labelled": 0, "valued": 0, "dominant_share": None, **_EMPTY}
        )
        if clause_field is not None:
            cell = r.cells.get(clause_field)
            present = None if cell is None else cuad_presence(cell.value)
            if present is None:
                continue
            row["documents"] += 1
            row["labelled"] += 1
            row["valued"] += item in present
            continue
        row["documents"] += 1
        if item in r.cells:
            row["labelled"] += 1
            row["valued"] += r.cells[item].valued
    if clause_field is not None:
        meta = FieldMeta(item, doc_class, "label", "label", "class", None)
    else:
        ftype, offered_by = data.fields.get(doc_class, {}).get(item, ("unknown", None))
        meta = FieldMeta(
            item,
            doc_class,
            ftype,
            ftype,
            "class" if offered_by is None else "subclass",
            None if offered_by is None else frozenset(offered_by),
        )
    return dict(sorted(counts.items())), meta


def _number(x: Fraction | None) -> float | None:
    return None if x is None else round(float(x), 4)


def _result(numbers: FamilyNumbers, policy: FamilyPolicy) -> dict[str, Any]:
    failing = uniting_failing(numbers, policy)
    hit, eligible = reaching(numbers, policy)
    gap = None if numbers.share is None else numbers.share - numbers.outside
    return {
        "share": _number(numbers.share),
        "outside": _number(numbers.outside),
        "gap": _number(gap),
        "lift": _number(numbers.lift),
        "unbounded_lift": numbers.share is not None and numbers.share > 0 and numbers.outside == 0,
        "members_reaching": hit,
        "members_eligible": eligible,
        "failing": failing,
        "passes": not failing,
    }


def family_check(
    data: EdaData,
    doc_class: str,
    members: Sequence[str],
    item: str,
    policy: FamilyPolicy,
    *,
    clause_field: str | None = None,
) -> dict[str, Any]:
    """One item against one family (see the module docstring)."""
    counts, meta = subclass_counts(data, doc_class, item, clause_field=clause_field)
    others = [s for s in counts if s not in members]
    numbers = family_numbers(meta, counts, list(members), others, pooled_exclude_sets=data.excluded_sets)
    member_docs = sum(counts.get(m, {}).get("documents", 0) for m in members)
    return {"item": item, "member_documents": member_docs, **_result(numbers, policy)}


def family_scan(
    data: EdaData,
    doc_class: str,
    members: Sequence[str],
    items: Iterable[str],
    policy: FamilyPolicy,
    *,
    clause_field: str | None = None,
) -> list[dict[str, Any]]:
    """Every item against one family: passing items first, then by lift (unbounded first),
    then by name."""
    out = [
        family_check(data, doc_class, members, i, policy, clause_field=clause_field) for i in sorted(items)
    ]
    out.sort(
        key=lambda r: (
            not r["passes"],
            not r["unbounded_lift"],
            -(r["lift"] or 0.0),
            r["item"],
        )
    )
    return out


def subclass_add_check(
    data: EdaData,
    doc_class: str,
    subclass: str,
    item: str,
    policy: FamilyPolicy,
    *,
    clause_field: str | None = None,
) -> dict[str, Any]:
    """One item on one subclass against the rest of the class (a family of one), with the
    subclass's valued and labelled documents."""
    counts, meta = subclass_counts(data, doc_class, item, clause_field=clause_field)
    row = counts.get(subclass, {"labelled": 0, "valued": 0, "documents": 0})
    others = [s for s in counts if s != subclass]
    numbers = family_numbers(meta, counts, [subclass], others, pooled_exclude_sets=data.excluded_sets)
    return {
        "subclass": subclass,
        "item": item,
        "valued": row["valued"],
        "labelled": row["labelled"],
        **_result(numbers, policy),
    }


def families_of(
    selection_families: Mapping[str, Sequence[str]] | None, hypotheses: Any
) -> dict[str, tuple[str, ...]]:
    """The families to check for a class: the selection's when it names any, else the EDA
    config's hypotheses (``FamilyHypotheses.families``), else none."""
    if selection_families:
        return {k: tuple(v) for k, v in sorted(selection_families.items())}
    if hypotheses is not None:
        return {k: tuple(v) for k, v in sorted(hypotheses.families.items())}
    return {}
