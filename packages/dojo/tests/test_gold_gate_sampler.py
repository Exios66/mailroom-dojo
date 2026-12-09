"""The audit sampler: rate, minimum and cap; strata and pooling; seeded, order-free draws (G6)."""

from __future__ import annotations

import math
import random
from collections import Counter, defaultdict
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st

from gold_gate_testkit import REGISTRY_PATH, cells_from_counts, make_cell
from mailroom_dojo.gold_gate import (
    AuditPolicy,
    GateInputError,
    audit_manifest,
    class_target,
    draw_audit,
    load_audit_policy,
)

POLICY = AuditPolicy(rate=Fraction(1, 10), min_per_class=59, stratum_min_cells=5)


@pytest.mark.parametrize(
    ("n_cells", "expected"),
    [(10, 10), (59, 59), (100, 59), (590, 59), (591, 60), (600, 60), (1000, 100), (2345, 235)],
)
def test_the_class_target_is_the_rate_or_the_minimum_capped_at_all_cells(n_cells, expected):
    """max(ceil(rate x N), min_per_class), capped at N; 0.10 of 600 is 60, never 61 from float error."""
    assert class_target(n_cells, POLICY) == expected


def test_the_policy_is_read_from_the_threshold_registry(tmp_path):
    """The sampler takes its numbers from the registry file, so changing the file changes the policy."""
    text = REGISTRY_PATH.read_text(encoding="utf-8")
    entry = "gold_gate.audit_rate:\n    {value: 0.10,"
    assert entry in text
    changed = tmp_path / "thresholds.yaml"
    changed.write_text(text.replace(entry, "gold_gate.audit_rate:\n    {value: 0.25,"), encoding="utf-8")
    assert load_audit_policy(changed).rate == Fraction(1, 4)
    assert load_audit_policy(REGISTRY_PATH).rate == Fraction(1, 10)


def _check_draw(cells, policy, draw):
    by_class = defaultdict(list)
    for cell in cells:
        by_class[cell.doc_class].append(cell)
    drawn_keys = [cell.key for cell in draw.cells]
    assert len(drawn_keys) == len(set(drawn_keys))
    assert set(drawn_keys) <= {cell.key for cell in cells}
    pairs = Counter((cell.doc_class, cell.subclass, cell.field) for cell in cells)
    for allocation in draw.classes:
        strata = [s for s in draw.strata if s.doc_class == allocation.doc_class]
        owed = sum(1 for s in strata if s.cells >= policy.stratum_min_cells)
        n = len(by_class[allocation.doc_class])
        expected = min(n, max(math.ceil(policy.rate * n), policy.min_per_class, owed))
        assert allocation.target == expected
        assert allocation.drawn == expected == sum(s.drawn for s in strata)
        assert sum(1 for c in draw.cells if c.doc_class == allocation.doc_class) == expected
        for stratum in strata:
            assert stratum.drawn <= stratum.cells
            if stratum.cells >= policy.stratum_min_cells:
                assert stratum.drawn >= 1, stratum
        own = {s.stratum for s in strata if not s.pooled}
        pooled = [s.stratum for s in strata if s.pooled]
        assert len(pooled) == len(set(pooled))  # one pooled stratum per field
        for (doc_class, subclass, field), count in pairs.items():
            if doc_class != allocation.doc_class:
                continue
            if count >= policy.stratum_min_cells:
                assert f"{subclass}/{field}" in own
            else:
                assert f"*/{field}" in pooled


@given(
    counts=st.dictionaries(
        st.tuples(
            st.sampled_from(["c1", "c2"]),
            st.sampled_from(["s1", "s2", "s3", "s4"]),
            st.sampled_from(["f1", "f2"]),
        ),
        st.integers(min_value=1, max_value=40),
        min_size=1,
    ),
    rate=st.sampled_from([Fraction(1, 10), Fraction(1, 4), Fraction(1, 2)]),
    min_per_class=st.integers(min_value=1, max_value=60),
    stratum_min=st.integers(min_value=1, max_value=8),
    seed=st.integers(min_value=0, max_value=2**31),
)
def test_the_allocation_meets_the_rate_the_minimum_and_one_per_stratum(
    counts, rate, min_per_class, stratum_min, seed
):
    """Property: each class draws exactly its target; every stratum of at least the minimum size gets
    one; small (subclass, field) pairs pool per field; no stratum gives more than it has."""
    policy = AuditPolicy(rate=rate, min_per_class=min_per_class, stratum_min_cells=stratum_min)
    cells = cells_from_counts(counts)
    _check_draw(cells, policy, draw_audit(cells, policy, seed))


@given(seed=st.integers(min_value=0, max_value=2**31), shuffle_seed=st.integers(min_value=0, max_value=1000))
def test_the_draw_does_not_depend_on_input_order(seed, shuffle_seed):
    """The same seed gives the same draw however the cells are ordered."""
    cells = cells_from_counts({("c1", "s1", "f1"): 40, ("c1", "s2", "f1"): 3, ("c1", "s1", "f2"): 25})
    policy = AuditPolicy(rate=Fraction(1, 10), min_per_class=12, stratum_min_cells=5)
    shuffled = cells[:]
    random.Random(shuffle_seed).shuffle(shuffled)
    assert draw_audit(cells, policy, seed) == draw_audit(shuffled, policy, seed)


def test_a_different_seed_gives_a_different_draw():
    """Changing the seed changes which cells are drawn."""
    cells = cells_from_counts({("c1", "s1", "f1"): 200})
    policy = AuditPolicy(rate=Fraction(1, 10), min_per_class=10, stratum_min_cells=5)
    draws = {frozenset(c.key for c in draw_audit(cells, policy, seed).cells) for seed in (1, 2, 3)}
    assert len(draws) == 3


def test_largest_remainders_and_ties_follow_the_documented_rule():
    """Owed strata get one first, then quotas by largest remainder; a tie goes to the larger stratum,
    then to the stratum label in sorted order."""
    cells = cells_from_counts(
        {("c", "a", "f"): 500, ("c", "b", "f"): 300, ("c", "d", "f"): 195, ("c", "e", "f"): 5}
    )
    draw = draw_audit(cells, AuditPolicy(rate=Fraction(1, 10), min_per_class=59, stratum_min_cells=5), seed=1)
    assert {s.stratum: s.drawn for s in draw.strata} == {"a/f": 50, "b/f": 30, "d/f": 19, "e/f": 1}
    tied = cells_from_counts({("c", "x", "f"): 10, ("c", "w", "f"): 10})
    draw = draw_audit(tied, AuditPolicy(rate=Fraction(1, 10), min_per_class=3, stratum_min_cells=5), seed=1)
    assert {s.stratum: s.drawn for s in draw.strata} == {"w/f": 2, "x/f": 1}


def test_an_equal_deficit_goes_to_the_larger_stratum():
    """A pooled 3-cell stratum and an owed 13-cell one tie on deficit (0.3 each, target/N = 1/10):
    the last cell goes to the larger stratum, not to the label that sorts first ('*/f1')."""
    cells = cells_from_counts(
        {("c", "s1", "f1"): 3, ("c", "s2", "f2"): 13, ("c", "s3", "f2"): 12, ("c", "s4", "f2"): 12}
    )
    draw = draw_audit(cells, AuditPolicy(rate=Fraction(1, 10), min_per_class=1, stratum_min_cells=5), seed=1)
    assert draw.classes[0].target == 4
    assert {s.stratum: s.drawn for s in draw.strata} == {"*/f1": 0, "s2/f2": 2, "s3/f2": 1, "s4/f2": 1}


def test_owed_strata_can_leave_another_stratum_below_its_quota_floor():
    """Strata of 4, 4 and 22 cells with a target of 3 draw 1, 1 and 1: the owed cells come first,
    so the 22-cell stratum ends below the floor (2) of its quota 2.2, as the docstring says."""
    cells = cells_from_counts({("c", "a", "f"): 4, ("c", "b", "f"): 4, ("c", "z", "f"): 22})
    draw = draw_audit(cells, AuditPolicy(rate=Fraction(1, 10), min_per_class=1, stratum_min_cells=4), seed=1)
    assert draw.classes[0].target == 3
    assert {s.stratum: s.drawn for s in draw.strata} == {"a/f": 1, "b/f": 1, "z/f": 1}


def test_small_strata_pool_per_field_and_a_small_class_is_taken_whole():
    """Pairs under the stratum minimum join one pooled stratum per field; a class under its
    target is drawn whole."""
    cells = cells_from_counts(
        {("c", "s1", "f1"): 2, ("c", "s2", "f1"): 3, ("c", "s3", "f2"): 4, ("c", "s4", "f2"): 6}
    )
    draw = draw_audit(cells, POLICY, seed=5)
    assert {(s.stratum, s.pooled, s.cells, s.drawn) for s in draw.strata} == {
        ("*/f1", True, 5, 5),
        ("*/f2", True, 4, 4),
        ("s4/f2", False, 6, 6),
    }


def test_strata_whose_joined_labels_collide_stay_apart_in_the_record():
    """Regression (#101, Bugbot): ids may hold ``/``, so ``a/b`` + ``c`` and ``a`` + ``b/c`` both
    read ``a/b/c``; each stratum records its subclass and field apart, in the draw and the manifest."""
    cells = cells_from_counts({("cls_a", "a/b", "c"): 5, ("cls_a", "a", "b/c"): 5})
    draw = draw_audit(cells, POLICY, seed=7)
    pairs = [(s.subclass, s.field) for s in draw.strata]
    assert sorted(pairs) == [("a", "b/c"), ("a/b", "c")]
    manifest = audit_manifest(draw, POLICY, cells, registry_sha256="0" * 64, split="dev")
    assert sorted((s["subclass"], s["field"]) for s in manifest["strata"]) == sorted(pairs)


def test_a_duplicate_cell_is_refused():
    """The same (document, field) twice in the sampler's input is refused."""
    cell = make_cell("DOC-1")
    with pytest.raises(GateInputError, match="twice"):
        draw_audit([cell, cell], POLICY, seed=1)
