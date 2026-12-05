"""mailroom_labels.eda.families: the derivation's uniting rules applied to counted labels.

Guards: a family item passes only with the share gap, the lift and the member quorum the
derivation rules set; a member not offered the field counts at share zero while the outside
pools only offering subclasses; a CUAD item counts annotated contracts only; a subclass add is
checked as a family of one.
"""

from __future__ import annotations

import json
from fractions import Fraction
from typing import Any

import pytest

from labels_testkit import eda_data
from mailroom_labels.eda.families import family_check, family_scan, subclass_add_check
from mailroom_labels.schema_families import FamilyPolicy

POLICY = FamilyPolicy(
    min_share_gap=Fraction("0.15"),
    min_lift=Fraction("1.5"),
    member_min_share=Fraction("0.30"),
    member_quorum=Fraction("0.67"),
    member_min_docs=3,
    max_adds=3,
    subclass_max_adds=1,
)


def _docs(shares: dict[str, tuple[int, int]], offered: tuple[str, ...] | None = None) -> Any:
    """``{subclass: (valued, documents)}`` of field ``f``; every document is labelled where the
    field is offered."""
    docs = []
    for sub, (valued, n) in shares.items():
        for i in range(n):
            cells: dict[str, Any] = {}
            if offered is None or sub in offered:
                cells["f"] = "v" if i < valued else None
            docs.append((f"{sub}-{i}", "k", sub, "dev", cells))
    return eda_data(docs, {"k": {"f": ("name", offered)}})


@pytest.mark.parametrize(
    ("shares", "failing"),
    [
        ({"a": (8, 10), "b": (7, 10), "c": (1, 10), "d": (1, 10)}, []),
        ({"a": (8, 10), "b": (1, 10), "c": (1, 10), "d": (1, 10)}, ["family_member_quorum"]),  # b under 0.30
        ({"a": (5, 10), "b": (5, 10), "c": (4, 10), "d": (4, 10)}, ["family_share_gap", "family_lift"]),
        ({"a": (9, 10), "b": (9, 10), "c": (7, 10), "d": (7, 10)}, ["family_lift"]),  # gap 0.2, lift 1.29
    ],
    ids=["unites", "one-member", "no-gap", "low-lift"],
)
def test_a_family_item_needs_the_gap_the_lift_and_the_quorum(
    shares: dict[str, tuple[int, int]], failing: list[str]
) -> None:
    got = family_check(_docs(shares), "k", ["a", "b"], "f", POLICY)
    assert got["failing"] == failing
    assert got["passes"] is (not failing)


def test_a_member_not_offered_counts_at_zero_and_the_outside_pools_only_offering_subclasses() -> None:
    data = _docs({"a": (9, 10), "b": (0, 10), "c": (1, 10), "d": (0, 10)}, offered=("a", "c"))
    got = family_check(data, "k", ["a", "b"], "f", POLICY)
    assert (got["share"], got["outside"]) == (0.9, 0.1)  # d is not offered: not in the outside pool
    assert (got["members_reaching"], got["members_eligible"]) == (1, 2)  # b counts, at share zero
    assert "family_member_quorum" in got["failing"]


def test_a_cuad_item_counts_annotated_contracts_only() -> None:
    def cuad(present: bool) -> str:
        return json.dumps({"X": ["span"] if present else [], "Y": ["span"]})

    docs = [(f"a{i}", "c", "a", "dev", {"cuad": cuad(True)}) for i in range(4)]
    docs += [(f"u{i}", "c", "a", "dev", {"cuad": "{}"}) for i in range(10)]  # unlabelled: left out
    docs += [(f"b{i}", "c", "b", "dev", {"cuad": cuad(i == 0)}) for i in range(4)]
    data = eda_data(docs, {"c": {"cuad": ("free_text", None)}})
    got = family_check(data, "c", ["a"], "X", POLICY, clause_field="cuad")
    assert (got["share"], got["outside"], got["member_documents"]) == (1.0, 0.25, 4)
    scan = family_scan(data, "c", ["a"], ["X", "Y"], POLICY, clause_field="cuad")
    assert [r["item"] for r in scan if r["passes"]] == ["X"]


def test_a_subclass_add_is_checked_as_a_family_of_one() -> None:
    data = _docs({"a": (6, 10), "b": (5, 10), "c": (4, 10)})
    got = subclass_add_check(data, "k", "a", "f", POLICY)
    assert (got["valued"], got["labelled"], got["share"], got["outside"]) == (6, 10, 0.6, 0.45)
    assert got["failing"] == ["family_lift"]  # the gap of 0.15 meets its bar; a lift of 1.33 does not
