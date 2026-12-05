"""mailroom_labels.eda.cooccurrence: phi, lift, pairs, clusters and within-subclass phi.

Guards: phi and lift on tables with known answers; a pair counts only documents where both
items are known and only items inside the share band; average linkage merges by mean phi and
gives the same clusters whatever order the pairs come in; within-subclass phi skips small
subclasses.
"""

from __future__ import annotations

import itertools

import pytest

from mailroom_labels.eda.cooccurrence import (
    PresenceRow,
    average_linkage,
    pair_stats,
    phi_and_lift,
    within_subclass_phi,
)


@pytest.mark.parametrize(
    ("table", "phi", "lift"),
    [
        ((5, 0, 0, 5), 1.0, 2.0),  # always together
        ((0, 5, 5, 0), -1.0, 0.0),  # never together
        ((2, 2, 2, 2), 0.0, 1.0),  # independent
        ((3, 0, 0, 0), None, 1.0),  # one margin empty: no phi
        ((0, 0, 0, 4), None, None),  # neither present: no lift
    ],
    ids=["together", "apart", "independent", "constant", "absent"],
)
def test_phi_and_lift_on_known_tables(
    table: tuple[int, int, int, int], phi: float | None, lift: float | None
) -> None:
    got_phi, got_lift = phi_and_lift(*table)
    assert (None if got_phi is None else round(got_phi, 6)) == phi
    assert (None if got_lift is None else round(got_lift, 6)) == lift


def test_a_pair_counts_only_known_documents_inside_the_share_band() -> None:
    rows = [
        PresenceRow("s", frozenset({"a", "b"}), frozenset({"a", "b", "c"})),
        PresenceRow("s", frozenset(), frozenset({"a", "b", "c"})),
        PresenceRow("s", frozenset({"a"}), frozenset({"a"})),  # b unknown here: not in the a+b pair
        PresenceRow("s", frozenset({"c"}), frozenset({"a", "b", "c"})),
    ]
    pairs = pair_stats(rows, ["a", "b", "c", "never"], min_share=0.1, max_share=0.9)
    ab = next(p for p in pairs if (p["a"], p["b"]) == ("a", "b"))
    assert (ab["documents"], ab["both"]) == (3, 1)
    assert all("never" not in (p["a"], p["b"]) for p in pairs)  # share 0 is outside the band


PAIRS = [
    {"a": "x", "b": "y", "phi": 0.9},
    {"a": "y", "b": "z", "phi": 0.3},
    {"a": "x", "b": "z", "phi": 0.2},
    {"a": "p", "b": "q", "phi": 0.5},
    {"a": "q", "b": "x", "phi": -0.4},
]


@pytest.mark.parametrize(
    ("cut", "expected"),
    [
        (0.20, [["x", "y", "z"], ["p", "q"]]),
        (0.6, [["x", "y"]]),
        (0.9, [["x", "y"]]),  # a mean phi equal to the cut still merges
        (0.91, []),
    ],
    ids=["low-cut", "mid-cut", "cut-at-phi", "cut-above-phi"],
)
def test_average_linkage_merges_while_the_mean_phi_reaches_the_cut(
    cut: float, expected: list[list[str]]
) -> None:
    assert average_linkage(PAIRS, min_mean_phi=cut) == expected


def test_average_linkage_ignores_the_order_of_the_pairs() -> None:
    first = average_linkage(PAIRS, min_mean_phi=0.2)
    for order in itertools.permutations(PAIRS):
        assert average_linkage(list(order), min_mean_phi=0.2) == first


def test_within_subclass_phi_skips_small_subclasses() -> None:
    rows = [PresenceRow("big", frozenset({"a", "b"} if i % 2 else set())) for i in range(10)]
    rows += [PresenceRow("small", frozenset({"a"})) for _ in range(3)]
    assert within_subclass_phi(rows, "a", "b", min_docs=5) == {"big": 1.0}
