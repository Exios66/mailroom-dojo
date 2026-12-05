"""mailroom_labels.eda.clauses: CUAD presence, MAUD answer tokens, Cramer's V, the core test.

Guards: an empty or all-empty CUAD mapping is unlabelled and never dilutes a share; a MAUD
answer is a stable token whatever the order of its document's valid classes, and never its
text; Cramer's V on known tables; deal points leave unknown consideration out of V and flag
small cells only over the bar and count their own class only; an answer table counts its own
class only and leaves out the subclasses V leaves out; the cross-table point is the most answered
and exists for any number of deal points; the core test needs every large subclass
and passes nothing when no subclass is large enough; subclass profiles pick what sets a
subclass apart, on enough documents.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from labels_testkit import eda_data
from mailroom_labels.eda.clauses import (
    answer_table,
    clause_rows,
    core_test,
    cramers_v,
    cross_table_point,
    cuad_presence,
    deal_points,
    item_shares,
    maud_answers,
    subclass_profiles,
)
from mailroom_labels.eda.cooccurrence import PresenceRow


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("{}", None),
        (json.dumps({"A": [], "B": []}), None),
        (None, None),
        ("not json", None),
        (json.dumps({"A": ["span"], "B": []}), frozenset({"A"})),
        ({"A": ["span"], "B": ["span"]}, frozenset({"A", "B"})),
    ],
    ids=["empty-mapping", "all-empty", "none", "not-json", "one-present", "parsed"],
)
def test_cuad_presence_reads_unlabelled_as_none(value: Any, expected: frozenset[str] | None) -> None:
    assert cuad_presence(value) == expected


def test_an_unlabelled_contract_never_dilutes_a_clause_share() -> None:
    data = eda_data(
        [
            ("D1", "c", "s", "dev", {"cuad": json.dumps({"A": ["x"], "B": []})}),
            ("D2", "c", "s", "dev", {"cuad": "{}"}),
            ("D3", "c", "s", "dev", {}),
        ],
        {"c": {"cuad": ("free_text", None)}},
    )
    rows, cats, unlabelled = clause_rows(data, "c", "cuad")
    assert (len(rows), cats, unlabelled) == (1, ["A", "B"], 2)
    assert item_shares(rows, cats)[0] == {"item": "A", "present": 1, "documents": 1, "share": 1.0}


def test_a_maud_answer_is_a_stable_token_never_its_text() -> None:
    secret = "SENTINEL-ANSWER-91c2"
    first = {
        "P": {"answer": secret, "valid_classes": ["other", secret]},
        "Q": {"answer": "", "valid_classes": []},
    }
    second = {"P": {"answer": secret, "valid_classes": [secret, "other"]}}
    outside = {"P": {"answer": secret, "valid_classes": ["other"]}}
    a, b, c = (maud_answers(json.dumps(v)) for v in (first, second, outside))
    assert a == b and a is not None and set(a) == {"P"}  # the unanswered Q is left out
    assert a["P"].startswith("a:") and c is not None and c["P"].startswith("x:")
    assert secret not in json.dumps([a, c])


@pytest.mark.parametrize(
    ("pairs", "v"),
    [
        ([("r1", "c1")] * 5 + [("r2", "c2")] * 5, 1.0),
        ([("r1", "c1"), ("r1", "c2"), ("r2", "c1"), ("r2", "c2")] * 3, 0.0),
        ([("r1", "c1"), ("r2", "c1")], None),  # one column: no association to measure
    ],
    ids=["perfect", "independent", "one-column"],
)
def test_cramers_v_on_known_tables(pairs: list[tuple[str, str]], v: float | None) -> None:
    got = cramers_v(pairs)[0]
    assert (None if got is None else round(got, 6)) == v


def _maud(answer: str) -> str:
    return json.dumps({"P": {"answer": answer, "valid_classes": ["yes", "no"]}})


def test_deal_points_leave_unknown_consideration_out_of_v_and_flag_small_cells() -> None:
    docs = [(f"C{i}", "m", "cash", "dev", {"maud": _maud("yes")}) for i in range(10)]
    docs += [(f"S{i}", "m", "stock", "dev", {"maud": _maud("no")}) for i in range(10)]
    docs += [(f"O{i}", "m", "other", "dev", {"maud": _maud("no" if i % 2 else "yes")}) for i in range(6)]
    docs += [(f"N{i}", "n", "cash", "dev", {"maud": _maud("no")}) for i in range(4)]  # another class
    data = eda_data(docs, {"m": {"maud": ("free_text", None)}, "n": {"maud": ("free_text", None)}})
    table = deal_points(
        data,
        "m",
        "maud",
        unknown_subclasses=frozenset({"other"}),
        small_cell_expected=5,
        small_cell_max_share=0.2,
    )
    (point,) = table["deal_points"]
    assert (point["answered"], point["known_consideration"], point["forms"]) == (26, 20, 2)
    assert point["cramers_v"] == 1.0 and not point["small_cell"]
    sparse = deal_points(
        data,
        "m",
        "maud",
        unknown_subclasses=frozenset({"other"}),
        small_cell_expected=6,
        small_cell_max_share=0.2,
    )
    assert sparse["deal_points"][0]["small_cell"]


@pytest.mark.parametrize(
    ("points", "expected"),
    [
        ([], None),
        ([{"deal_point": "A", "answered": 3}], "A"),
        ([{"deal_point": "A", "answered": 3}, {"deal_point": "B", "answered": 5}], "B"),
        ([{"deal_point": "A", "answered": 5}, {"deal_point": "B", "answered": 5}], "A"),  # the higher V
    ],
    ids=["none-answered", "one-point", "most-answered", "tie-keeps-table-order"],
)
def test_the_cross_table_point_is_the_most_answered_on_any_number_of_points(
    points: list[dict[str, Any]], expected: str | None
) -> None:
    """Regression (PR #90 review): the notebook read the third deal point by position."""
    assert cross_table_point({"deal_points": points}) == expected


@pytest.mark.parametrize(
    ("max_share", "flagged"),
    [(0.5, False), (0.49, True)],  # half the cells expect 1 document: at the bar is not over it
    ids=["share-at-bar", "share-over-bar"],
)
def test_a_table_is_small_cell_only_over_the_bar(max_share: float, flagged: bool) -> None:
    docs = [
        (f"{sub}{i}", "m", sub, "dev", {"maud": _maud("no" if i == 0 else "yes")})
        for sub in ("cash", "stock")
        for i in range(10)
    ]
    data = eda_data(docs, {"m": {"maud": ("free_text", None)}})
    (point,) = deal_points(
        data,
        "m",
        "maud",
        unknown_subclasses=frozenset(),
        small_cell_expected=5,
        small_cell_max_share=max_share,
    )["deal_points"]
    assert (point["small_cell_share"], point["small_cell"]) == (0.5, flagged)


def test_an_answer_table_counts_tokens_of_its_own_class_only() -> None:
    docs = [
        ("M1", "m", "cash", "dev", {"maud": _maud("yes")}),
        ("M2", "m", "cash", "dev", {"maud": _maud("yes")}),
    ]
    docs += [("M3", "m", "stock", "dev", {"maud": _maud("no")}), ("M4", "m", "stock", "dev", {})]
    docs += [(f"N{i}", "n", "cash", "dev", {"maud": _maud("no")}) for i in range(3)]  # another class
    data = eda_data(docs, {"m": {"maud": ("free_text", None)}, "n": {"maud": ("free_text", None)}})
    yes, no = (maud_answers(_maud(a)) for a in ("yes", "no"))
    assert yes is not None and no is not None
    assert answer_table(data, "m", "maud", "P", unknown_subclasses=frozenset()) == {
        "cash": {yes["P"]: 2},
        "stock": {no["P"]: 1},
    }


def test_an_answer_table_leaves_out_the_subclasses_its_cramers_v_leaves_out() -> None:
    """Regression (PR #90 review): the table behind a deal point's V counted ``other`` deals."""
    docs = [(f"C{i}", "m", "cash", "dev", {"maud": _maud("yes")}) for i in range(3)]
    docs += [(f"S{i}", "m", "stock", "dev", {"maud": _maud("no")}) for i in range(2)]
    docs += [(f"O{i}", "m", "other", "dev", {"maud": _maud("no")}) for i in range(4)]
    data = eda_data(docs, {"m": {"maud": ("free_text", None)}})
    unknown = frozenset({"other"})
    table = answer_table(data, "m", "maud", "P", unknown_subclasses=unknown)
    (point,) = deal_points(
        data, "m", "maud", unknown_subclasses=unknown, small_cell_expected=1, small_cell_max_share=1.0
    )["deal_points"]
    assert set(table) == {"cash", "stock"}
    assert sum(n for row in table.values() for n in row.values()) == point["known_consideration"] == 5


@pytest.mark.parametrize(
    ("b_share", "min_subclass_docs", "passes", "tested"),
    [
        (3, 5, True, 2),  # 3 of 5 reaches 0.5 in the large subclass b
        (2, 5, False, 2),  # 2 of 5 does not
        (3, 6, False, 0),  # no subclass is large enough: nothing tested, so nothing passes
    ],
    ids=["every-large-subclass-reaches", "one-large-subclass-below", "no-subclass-tested"],
)
def test_the_core_test_needs_every_large_subclass(
    b_share: int, min_subclass_docs: int, passes: bool, tested: int
) -> None:
    rows = [PresenceRow("a", frozenset({"x"})) for _ in range(5)]
    rows += [PresenceRow("b", frozenset({"x"} if i < b_share else set())) for i in range(5)]
    rows += [PresenceRow("tiny", frozenset()) for _ in range(2)]  # under min_subclass_docs: not tested
    (row,) = core_test(rows, ["x"], min_subclass_docs=min_subclass_docs, min_share=0.5)
    assert row["passes"] is passes and row["subclasses_tested"] == tested


@pytest.mark.parametrize(
    ("min_present", "listed"),
    [(5, ["x"]), (8, ["x"]), (9, [])],  # x is on 8 of a's 8 documents
    ids=["well-above-bar", "at-bar", "below-bar"],
)
def test_a_subclass_profile_lists_what_sets_it_apart(min_present: int, listed: list[str]) -> None:
    rows = [PresenceRow("a", frozenset({"x", "common"})) for _ in range(8)]
    rows += [PresenceRow("b", frozenset({"common"} | ({"x"} if i == 0 else set()))) for i in range(8)]
    profiles = subclass_profiles(
        rows, ["x", "common"], min_docs=8, min_present=min_present, min_gap=0.15, min_lift=1.5, top=4
    )
    assert [i["item"] for i in profiles["a"]["items"]] == listed
    assert profiles["b"]["items"] == []
