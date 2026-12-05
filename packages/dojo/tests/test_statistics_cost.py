"""The cost-minimising cutoff, its cross-fit by class and the cost sweep (threshold method
plan, tasks 2 to 4; the review ceiling and the signal check of the predecessor lessons, L3).

Every row here is synthetic. A row is archived when its score is at or above the cutoff; a
cutoff of ``None`` means review every document.
"""

from __future__ import annotations

import dataclasses
import math
import random
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st

from mailroom_dojo.statistics.calibration import clopper_pearson_upper
from mailroom_dojo.statistics.risk_coverage import aurc, optimal_aurc
from mailroom_dojo.statistics.cost import (
    ClassFit,
    Costs,
    FitRow,
    cross_fit_by_class,
    cutoff_at_min_cost,
    cutoff_within_ceiling,
    doc_cost,
    sweep,
)

COSTS = Costs(wrong_archive=20, missed_key_field=2, dollars_per_review=1.5)


def row(
    doc_id: str,
    score: float,
    *,
    wrong: bool = False,
    missed: int = 0,
    spend: float = 0.0,
    doc_class: str = "letter",
    scorable: bool = True,
) -> FitRow:
    """A synthetic gold calibration row for the archive cutoff."""
    return FitRow(
        doc_id=doc_id,
        doc_class=doc_class,
        score=score,
        archive_wrong=wrong,
        missed_key_fields=missed,
        spend_usd=spend,
        scorable=scorable,
        label_tier="gold",
        split="calibration",
        decision_point="route.archive_cutoff",
    )


def mean_cost(rows: list[FitRow], cutoff: float | None, costs: Costs = COSTS) -> Fraction:
    """Exact mean cost of a cutoff, the slow way (one pass per candidate)."""
    total = sum(
        (Fraction(doc_cost(r, cutoff is not None and r.score >= cutoff, costs)) for r in rows), Fraction(0)
    )
    return total / len(rows)


# --- Task 2: the cost-minimising cutoff ---------------------------------------------------------


def test_doc_cost_charges_archives_reviews_and_spend():
    """An archive costs its wrong archive and missed fields, a review costs 1; spend is added either way."""
    wrong = row("a", 0.9, wrong=True, missed=3, spend=0.75)
    assert doc_cost(wrong, True, COSTS) == 20 + 2 * 3 + 0.5
    assert doc_cost(wrong, False, COSTS) == 1 + 0.5


def test_known_answer():
    """Five rows with one right answer: archiving the top two (cutoff 0.8) is cheapest."""
    rows = [
        row("a", 0.9),
        row("b", 0.8),
        row("c", 0.7, wrong=True),
        row("d", 0.6),
        row("e", 0.5, wrong=True),
    ]
    assert cutoff_at_min_cost(rows, COSTS) == 0.8


def test_tie_goes_to_higher_cutoff():
    """Two cutoffs with the same mean cost: the higher one (more review) wins."""
    # Archiving the 0.8 row saves 1 review but costs one missed field at 1: the same cost.
    costs = Costs(wrong_archive=20, missed_key_field=1, dollars_per_review=1.5)
    rows = [row("a", 0.9), row("b", 0.8, missed=1), row("c", 0.7, wrong=True)]
    assert mean_cost(rows, 0.9, costs) == mean_cost(rows, 0.8, costs)
    assert cutoff_at_min_cost(rows, costs) == 0.9


def test_tie_with_review_all_goes_to_review_all():
    """Archiving a row whose cost equals a review ties with reviewing everything: review all."""
    costs = Costs(wrong_archive=20, missed_key_field=1, dollars_per_review=1.5)
    rows = [row("a", 0.9, missed=1), row("b", 0.5, wrong=True)]
    assert cutoff_at_min_cost(rows, costs) is None


def test_tie_on_decimal_costs_is_exact():
    """Regression (fit review, finding 6): 0.1 + 3 x 0.3 is exactly one review, a tie, so review all.

    Float arithmetic made that archive cost 0.9999999999999999 and archived the wrong row.
    """
    costs = Costs(wrong_archive=0.1, missed_key_field=0.3, dollars_per_review=1.0)
    wrong = row("a", 0.9, wrong=True, missed=3)
    assert doc_cost(wrong, True, costs) == 1
    assert cutoff_at_min_cost([wrong], costs) is None


def test_no_correct_archive_returns_none():
    """When every row would be a wrong archive, no cutoff beats reviewing everything."""
    rows = [row("a", 0.9, wrong=True), row("b", 0.6, wrong=True)]
    assert cutoff_at_min_cost(rows, COSTS) is None
    assert cutoff_at_min_cost([], COSTS) is None


def test_all_equal_scores_is_deterministic():
    """One distinct score gives one archiving candidate; the answer does not depend on row order."""
    rows = [row(f"d{index}", 0.7, wrong=index == 0) for index in range(10)]
    first = cutoff_at_min_cost(rows, COSTS)
    assert first is None  # 9 right archives save 9 reviews; 1 wrong costs 20
    rows = [row(f"d{index}", 0.7, wrong=index == 0) for index in range(30)]
    assert cutoff_at_min_cost(rows, COSTS) == 0.7
    assert all(cutoff_at_min_cost(list(reversed(rows)), COSTS) == 0.7 for _ in range(2))


def test_spend_adds_the_same_to_every_cutoff():
    """Model spend is paid whether a document is archived or reviewed, so it never moves the cutoff."""
    generator = random.Random(7)
    rows = [row(f"d{i}", round(generator.random(), 2), wrong=generator.random() < 0.2) for i in range(80)]
    spent = [row(r.doc_id, r.score, wrong=r.archive_wrong, spend=generator.random() * 3) for r in rows]
    assert cutoff_at_min_cost(spent, COSTS) == cutoff_at_min_cost(rows, COSTS)


def test_unscorable_rows_do_not_move_the_cutoff():
    """An unscorable row has no outcome to charge, so it is left out of the cost."""
    rows = [row("a", 0.9), row("b", 0.8), row("c", 0.7, wrong=True)]
    assert cutoff_at_min_cost([*rows, row("z", 0.75, wrong=True, scorable=False)], COSTS) == 0.8


@pytest.mark.parametrize(
    ("costs", "message"),
    [
        (
            Costs(wrong_archive=-1, missed_key_field=2, dollars_per_review=1.5),
            "wrong_archive must not be negative",
        ),
        (
            Costs(wrong_archive=20, missed_key_field=float("nan"), dollars_per_review=1.5),
            "missed_key_field must be a finite number",
        ),
        (
            Costs(wrong_archive=20, missed_key_field=2, dollars_per_review=0),
            "dollars_per_review must be positive",
        ),
    ],
    ids=["negative-cost", "nan-cost", "zero-dollars-per-review"],
)
def test_bad_costs_are_refused(costs, message):
    """A negative or non-finite cost, or a non-positive dollars per review, is refused, naming the
    cost (PR #67 bot review: any ValueError used to pass)."""
    with pytest.raises(ValueError, match=message):
        cutoff_at_min_cost([row("a", 0.9)], costs)


def test_non_finite_score_is_refused():
    """A NaN score would sort anywhere: refused rather than archived by accident."""
    with pytest.raises(ValueError, match="score"):
        cutoff_at_min_cost([row("a", float("nan"))], COSTS)


def test_integer_score_a_float_cannot_hold_is_refused():
    """Regression (PR #67 review): 2**53 + 1 rounds to 2**53 as a cutoff, so the cutoff could archive
    a row the exact search kept apart; refused. 2**53 itself is exact and still fits."""
    with pytest.raises(ValueError, match="score of b must be a number a float holds exactly"):
        cutoff_at_min_cost([row("a", 2**53), row("b", 2**53 + 1, wrong=True)], COSTS)
    assert cutoff_at_min_cost([row("a", 2**53), row("b", 0.1, wrong=True)], COSTS) == 2**53


fit_rows = st.lists(
    st.tuples(
        st.sampled_from([0.1, 0.3, 0.5, 0.7, 0.9, 0.95]),
        st.booleans(),
        st.integers(min_value=0, max_value=3),
    ),
    min_size=1,
    max_size=40,
)
cost_values = st.sampled_from([0, 0.5, 1, 2, 5, 20, 100])


@given(fit_rows, cost_values, cost_values)
def test_chosen_cutoff_is_optimal(raw, wrong_cost, missed_cost):
    """The chosen cutoff's mean cost is no greater than any candidate's, and no higher candidate ties it."""
    costs = Costs(wrong_archive=wrong_cost, missed_key_field=missed_cost, dollars_per_review=1.5)
    rows = [row(f"d{i}", score, wrong=wrong, missed=missed) for i, (score, wrong, missed) in enumerate(raw)]
    chosen = cutoff_at_min_cost(rows, costs)
    candidates: list[float | None] = [None, *sorted({r.score for r in rows})]
    best = mean_cost(rows, chosen, costs)
    assert all(best <= mean_cost(rows, candidate, costs) for candidate in candidates)
    higher = [c for c in candidates if c is None or (chosen is not None and c > chosen)]
    assert all(mean_cost(rows, c, costs) > best for c in higher if c != chosen)


# --- Task 3: cross-fit, pooling and bounds -------------------------------------------------------

FIT = {
    "folds": 5,
    "seed": 42,
    "confidence": 0.95,
    "min_documents": 60,
    "signal_min_auroc_lower": 0.5,
    "review_ceiling_share": 1.0,
}


def by_class(fits: list[ClassFit]) -> dict[str, ClassFit]:
    return {fit.doc_class: fit for fit in fits}


def test_rates_are_out_of_fold():
    """A planted row that alone moves the in-sample cutoff does not change its own fold's decision."""
    rows = [row(f"w{i:03d}", 0.1 + i / 1000, wrong=True) for i in range(80)]
    planted = row("planted", 0.99)
    fit = by_class(cross_fit_by_class([*rows, planted], COSTS, **FIT))["letter"]
    assert cutoff_at_min_cost(rows, COSTS) is None
    assert fit.cutoff == 0.99  # the final cutoff is fitted on every row, the planted one included
    assert fit.basis == "fitted"
    assert (fit.archived, fit.reviewed, fit.n) == (0, 81, 81)  # its own fold never saw it


def test_pooled_rates_are_out_of_fold():
    """The pooled twin of the test above (PR #67 adversarial review, finding 1): a planted row in a
    class below ``min_documents`` alone moves the pooled cutoff, and is still reviewed in its own
    fold, whose pooled training rows never saw it."""
    wrong = [row(f"w{i:03d}", 0.1 + i / 1000, wrong=True, doc_class="big") for i in range(80)]
    planted = row("planted", 0.99, doc_class="small")
    fits = by_class(cross_fit_by_class([*wrong, planted], COSTS, **FIT))
    assert cutoff_at_min_cost(wrong, COSTS) is None
    small = fits["small"]
    assert (small.basis, small.cutoff) == ("pooled", 0.99)  # fitted on every row, the planted one included
    assert (small.archived, small.reviewed, small.n) == (0, 1, 1)  # its own fold never saw it


def test_a_fold_whose_training_rows_lack_a_signal_reviews_its_rows():
    """Regression (PR #67 review): the signal check ran on every row, so a held-out row's own label
    could pass the gate for its fold. The one wrong row's fold trains on safe rows only (no
    signal there), so that fold reviews all its rows; the other folds archive theirs."""
    rows = [row(f"r{i:03d}", 0.9) for i in range(100)] + [row("w", 0.1, wrong=True)]
    fit = by_class(cross_fit_by_class(rows, COSTS, **FIT))["letter"]
    assert (fit.basis, fit.cutoff, fit.wrong) == ("fitted", 0.9, 0)
    assert fit.reviewed in (20, 21) and fit.archived == 101 - fit.reviewed


def test_folds_beyond_the_rows_cost_nothing_and_change_nothing(monkeypatch):
    """Regression (PR #67 bot review): every fold index up to ``folds`` was fitted, held-out rows
    or not, so ``method.folds: 1000000`` ran a million training fits per class and sweep value.
    Only occupied folds are fitted: past one fold per row the result is that of one fold per row,
    and the number of training fits stays bounded by the rows."""
    from mailroom_dojo.statistics import cost

    rows = [row(f"r{i:03d}", 0.5 + i / 100, wrong=i < 10, doc_class=f"c{i % 2}") for i in range(30)]
    settings = {**FIT, "min_documents": 10}
    expected = cross_fit_by_class(rows, COSTS, **{**settings, "folds": len(rows)})
    assert {fit.basis for fit in expected} == {"fitted"}
    real_signal, calls = cost._signal, []

    def counted(fit_rows, confidence, **options):
        calls.append(len(fit_rows))
        if len(calls) > 1000:
            raise AssertionError("a training fit ran for a fold with no rows")
        return real_signal(fit_rows, confidence, **options)

    monkeypatch.setattr(cost, "_signal", counted)
    assert cross_fit_by_class(rows, COSTS, **{**settings, "folds": 1_000_000}) == expected


def test_small_class_uses_pooled_cutoff():
    """Below min_documents a class takes the cutoff fitted on every class (59 rows), at it its own (60)."""
    big = [row(f"a{i:03d}", (0.5, 0.7, 0.9)[i % 3], doc_class="big") for i in range(120)]
    big += [row(f"b{i:03d}", 0.4, wrong=True, doc_class="big") for i in range(100)]
    for size, basis, cutoff in ((59, "pooled", 0.5), (60, "fitted", 0.3)):
        small = [
            row(f"s{i:03d}", (0.6, 0.3, 0.1)[i % 3], wrong=i % 3 == 2, doc_class="small") for i in range(size)
        ]
        fit = by_class(cross_fit_by_class(big + small, COSTS, **FIT))["small"]
        assert (fit.basis, fit.cutoff, fit.n) == (basis, cutoff, size)
        # The AURC is read from the rows the cutoff came from: every class's when pooled.
        source = big + small if basis == "pooled" else small
        safe = [not r.archive_wrong and r.missed_key_fields == 0 for r in source]
        assert (fit.aurc, fit.aurc_optimal) == (aurc([r.score for r in source], safe), optimal_aurc(safe))
        own = aurc([r.score for r in small], [not r.archive_wrong for r in small])
        assert (fit.aurc == own) is (basis == "fitted")  # the pool's AURC is not the class's own


def test_class_with_no_correct_archive_is_review_all():
    """No correct archive at any cutoff, or no scorable document at all: review all, never a cutoff of 0."""
    wrong = [row(f"w{i:03d}", i / 100, wrong=True, doc_class="bad") for i in range(80)]
    empty = [row("u1", 0.9, doc_class="empty", scorable=False)]
    fits = by_class(cross_fit_by_class(wrong + empty, COSTS, **FIT))
    bad, none = fits["bad"], fits["empty"]
    assert (bad.basis, bad.cutoff, bad.archived, bad.reviewed, bad.review_rate) == (
        "review_all",
        None,
        0,
        80,
        1.0,
    )
    assert (none.basis, none.cutoff, none.n, none.unscorable) == ("review_all", None, 0, 1)
    assert none.review_rate is None and none.wrong_rate is None


def test_pooled_cutoff_that_archives_nothing_correct_is_review_all():
    """A small class whose rows all sit below the pooled cutoff archives nothing correct: review all."""
    big = [row(f"a{i:03d}", 0.9, doc_class="big") for i in range(100)]
    big += [row(f"b{i:03d}", 0.4, wrong=True, doc_class="big") for i in range(100)]
    small = [row(f"s{i:03d}", 0.2, doc_class="small") for i in range(10)]
    fit = by_class(cross_fit_by_class(big + small, COSTS, **FIT))["small"]
    assert (fit.basis, fit.cutoff, fit.archived) == ("review_all", None, 0)


def test_a_class_with_nothing_safe_to_archive_is_review_all():
    """Regression (PR #67 adversarial review): "nothing correct to archive" counted a row that
    misses a key field as correct, though the signal check calls it unsafe. A small class whose
    rows are never wrong archives but each miss a key field took the pooled cutoff (0.9) and
    archived all ten; a large one was called ``no_signal``; a small one whose one safe row sits
    below the pooled cutoff archived its unsafe rows. All three review all, as ``review_all``."""
    big = [row(f"a{i:03d}", 0.9, doc_class="big") for i in range(100)]
    big += [row(f"b{i:03d}", 0.4, wrong=True, doc_class="big") for i in range(100)]
    small = [row(f"s{i:03d}", 0.95, missed=1, doc_class="small") for i in range(10)]
    large = [row(f"l{i:03d}", 0.95 - i / 1000, missed=1, doc_class="large") for i in range(80)]
    mixed = [row(f"m{i:03d}", 0.95, missed=1, doc_class="mixed") for i in range(10)]
    mixed.append(row("m999", 0.3, doc_class="mixed"))
    fits = by_class(cross_fit_by_class(big + small + large + mixed, COSTS, **FIT))
    assert fits["big"].cutoff == 0.9
    for name in ("small", "large", "mixed"):
        assert (fits[name].basis, fits[name].cutoff, fits[name].archived) == ("review_all", None, 0)


def test_rates_carry_clopper_pearson_bounds():
    """Wrong rate is per archive and review rate per document, each with its exact upper bound;
    the out-of-fold archives' missed key fields are counted, with the share of archives that
    missed one and its bound (finding 6), and the mean cost carries the spend.

    100 safe rows and 10 that each miss two key fields sit at 0.9; 20 wrong rows at 0.2. Every
    row spends 0.75 USD. Every fold archives the 110 rows at 0.9: 20 missed fields at 2 units
    and 20 reviews, plus 0.75 / 1.5 = 0.5 units of spend per document (PR #67 adversarial
    review, finding 2: neither the spend in the mean cost nor the missed count was pinned)."""
    rows = [row(f"r{i:03d}", 0.9, spend=0.75) for i in range(100)]
    rows += [row(f"x{i:03d}", 0.9, missed=2, spend=0.75) for i in range(10)]
    rows += [row(f"w{i:03d}", 0.2, wrong=True, spend=0.75) for i in range(20)]
    fit = by_class(cross_fit_by_class(rows, COSTS, **FIT))["letter"]
    assert (fit.archived, fit.wrong, fit.reviewed, fit.missed_key_fields) == (110, 0, 20, 20)
    assert fit.wrong_rate == 0.0
    assert fit.wrong_rate_upper == clopper_pearson_upper(0, 110, confidence=0.95)
    assert fit.review_rate == 20 / 130
    assert fit.review_rate_upper == clopper_pearson_upper(20, 130, confidence=0.95)
    assert fit.mean_cost == pytest.approx((20 + 20 * 2) / 130 + 0.5)
    assert fit.mean_spend_usd == pytest.approx(0.75)
    # missed_rate: the share of archives that missed at least one key field (10 of 110), bounded.
    assert (fit.missed_archives, fit.missed_rate) == (10, 10 / 110)
    assert fit.missed_rate_upper == clopper_pearson_upper(10, 110, confidence=0.95)


def test_row_order_does_not_change_the_result():
    """The fit sorts by document id before folding, so a shuffled input gives the same fits."""
    generator = random.Random(3)
    rows = [
        row(f"d{i:03d}", round(generator.random(), 2), wrong=generator.random() < 0.3, doc_class="ab"[i % 2])
        for i in range(150)
    ]
    first = cross_fit_by_class(rows, COSTS, **FIT)
    generator.shuffle(rows)
    assert cross_fit_by_class(rows, COSTS, **FIT) == first


def test_unscorable_rows_are_counted_not_scored():
    """Unscorable rows are counted per class and change no count, rate, cutoff or mean spend;
    ``mean_spend_usd`` is the scorable rows' mean spend (review 2, finding 8)."""
    generator = random.Random(5)
    rows = [
        row(f"d{i:03d}", round(generator.random(), 2), wrong=generator.random() < 0.2, spend=0.001 * (i % 7))
        for i in range(90)
    ]
    extra = [row(f"u{i}", 0.95, wrong=True, spend=0.5, scorable=False) for i in range(7)]
    plain = by_class(cross_fit_by_class(rows, COSTS, **FIT))["letter"]
    mixed = by_class(cross_fit_by_class(rows + extra, COSTS, **FIT))["letter"]
    assert mixed.unscorable == 7
    assert mixed == dataclasses.replace(plain, unscorable=7)
    assert mixed.mean_spend_usd == pytest.approx(math.fsum(item.spend_usd for item in rows) / 90)


def test_duplicate_document_ids_are_refused():
    """Two rows for one document would count it twice."""
    with pytest.raises(ValueError, match="d1"):
        cross_fit_by_class([row("d1", 0.5), row("d1", 0.6)], COSTS, **FIT)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"folds": 1}, "folds must be an integer of at least 2"),
        ({"min_documents": -1}, "min_documents must be between 0"),
        ({"confidence": 1.0}, r"confidence must be in \(0, 1\)"),
        ({"signal_min_auroc_lower": -0.1}, r"signal_min_auroc_lower must be in \[0, 1\]"),
        ({"signal_min_auroc_lower": 1.5}, r"signal_min_auroc_lower must be in \[0, 1\]"),
    ],
    ids=["one-fold", "negative", "conf", "auroc-floor-below-0", "auroc-floor-above-1"],
)
def test_bad_method_values_are_refused(change, message):
    """Fewer than two folds, a negative minimum, a confidence outside (0, 1) or an AUROC floor
    outside [0, 1] is refused, naming the value. Regression (PR #67 bot review): a negative floor
    let a reversed score's lower bound of 0 pass the signal check for a direct caller; and any
    ValueError used to pass here."""
    with pytest.raises(ValueError, match=message):
        cross_fit_by_class([row("d1", 0.5)], COSTS, **{**FIT, **change})


# --- The signal check before any cutoff (predecessor lessons design, L3) -------------------------


def test_flat_score_gets_no_cutoff_even_when_archiving_looks_cheap():
    """All scores equal: archiving everything is cheaper on these rows, but the score ranks nothing."""
    rows = [row(f"d{i:03d}", 0.7, wrong=i < 2) for i in range(100)]
    assert cutoff_at_min_cost(rows, COSTS) == 0.7
    fit = by_class(cross_fit_by_class(rows, COSTS, **FIT))["letter"]
    assert (fit.basis, fit.cutoff, fit.archived, fit.reviewed, fit.review_rate) == (
        "no_signal",
        None,
        0,
        100,
        1.0,
    )
    assert (fit.auroc, fit.positives, fit.negatives) == (0.5, 98, 2)
    assert fit.auroc_lower is not None and fit.auroc_lower < 0.5


def test_reversed_score_gets_no_cutoff():
    """A score that ranks the wrong archives highest (the predecessor's sorter) is never fitted."""
    rows = [row(f"r{i:03d}", 0.2 + i / 1000) for i in range(97)] + [
        row(f"w{i}", 0.9, wrong=True) for i in range(3)
    ]
    assert cutoff_at_min_cost(rows, COSTS) is not None
    fit = by_class(cross_fit_by_class(rows, COSTS, **FIT))["letter"]
    assert (fit.basis, fit.cutoff, fit.archived, fit.auroc) == ("no_signal", None, 0, 0.0)


def test_missed_key_field_is_not_safe_to_archive():
    """The signal is for "safe to archive": a right class with a missed key field counts as negative."""
    rows = [row(f"s{i:03d}", 0.9) for i in range(40)] + [row(f"m{i:03d}", 0.2, missed=1) for i in range(40)]
    fit = by_class(cross_fit_by_class(rows, COSTS, **FIT))["letter"]
    assert (fit.basis, fit.cutoff, fit.positives, fit.negatives, fit.auroc) == ("fitted", 0.9, 40, 40, 1.0)


def test_all_safe_class_has_undefined_signal():
    """With no negative the AUROC is undefined: the class reviews all rather than trust an untested score."""
    rows = [row(f"s{i:03d}", 0.9) for i in range(70)]
    fit = by_class(cross_fit_by_class(rows, COSTS, **FIT))["letter"]
    assert (fit.basis, fit.cutoff, fit.auroc, fit.auroc_lower, fit.negatives) == (
        "no_signal",
        None,
        None,
        None,
        0,
    )


def test_pooled_class_uses_the_pooled_signal():
    """A small class is checked on the rows its pooled cutoff is fitted on, so it inherits their signal."""
    flat = [row(f"a{i:03d}", 0.7, wrong=i < 3, doc_class="big") for i in range(100)]
    small = [row(f"s{i:03d}", (0.9, 0.1)[i % 2], wrong=i % 2 == 1, doc_class="small") for i in range(20)]
    fits = by_class(cross_fit_by_class(flat + small, COSTS, **FIT))
    assert fits["big"].basis == "no_signal"
    assert (fits["small"].positives, fits["small"].negatives) == (fits["big"].positives + 10, 13)


def test_small_class_without_a_pooled_signal_gets_no_cutoff():
    """Regression (fit review 2, finding 3): a class below min_documents is pooled only when the
    pooled rows carry a signal; flat scores everywhere leave it with no cutoff, even though
    archiving at the flat score is the cheapest choice on those rows."""
    flat = [row(f"a{i:03d}", 0.7, wrong=i < 2, doc_class="big") for i in range(100)]
    small = [row(f"s{i:03d}", 0.7, wrong=i == 0, doc_class="small") for i in range(20)]
    assert cutoff_at_min_cost(flat + small, COSTS) == 0.7
    fits = by_class(cross_fit_by_class(flat + small, COSTS, **FIT))
    assert (fits["small"].basis, fits["small"].cutoff, fits["small"].archived) == ("no_signal", None, 0)


# --- The review ceiling (predecessor lessons design, section 1e) ---------------------------------


@given(fit_rows, cost_values)
def test_a_ceiling_of_one_changes_nothing(raw, wrong_cost):
    """A ceiling of 1 allows every document to be reviewed: the unconstrained answer, never binding."""
    costs = Costs(wrong_archive=wrong_cost, missed_key_field=2, dollars_per_review=1.5)
    rows = [row(f"d{i}", score, wrong=wrong, missed=missed) for i, (score, wrong, missed) in enumerate(raw)]
    assert cutoff_within_ceiling(rows, costs, 1.0) == cutoff_at_min_cost(rows, costs)
    fits = cross_fit_by_class(rows, costs, **FIT)
    assert not any(fit.ceiling_breached or fit.ceiling_binds for fit in fits)


def ceiling_rows() -> list[FitRow]:
    """60 safe rows at 0.9 and 40 at 0.5, half of them wrong: the cheapest cutoff reviews 40%."""
    rows = [row(f"h{i:03d}", 0.9) for i in range(60)]
    return rows + [row(f"m{i:03d}", 0.5, wrong=i % 2 == 0) for i in range(40)]


def test_a_tight_ceiling_lowers_the_review_share():
    """With at most 20% review the fit archives down to 0.5, accepting the wrong archives that costs."""
    free = by_class(cross_fit_by_class(ceiling_rows(), COSTS, **FIT))["letter"]
    tight = by_class(cross_fit_by_class(ceiling_rows(), COSTS, **{**FIT, "review_ceiling_share": 0.2}))[
        "letter"
    ]
    assert (free.cutoff, free.review_rate, free.ceiling_breached) == (0.9, 0.4, False)
    assert (tight.cutoff, tight.review_rate, tight.ceiling_breached) == (0.5, 0.0, False)
    assert tight.wrong > free.wrong


def test_a_binding_ceiling_is_flagged_with_the_wrong_archives_it_forced():
    """A ceiling that moves the cutoff is flagged, with the extra wrong archives and mean cost it caused.

    Unconstrained, the cheapest cutoff is 0.9 (40% review). At most 20% review forces the cutoff
    down to 0.5, archiving the 20 wrong rows there: 20 x 20 review units, less the 40 reviews
    saved, over 100 fitting rows is 3.6 review units per document more.
    """
    tight = by_class(cross_fit_by_class(ceiling_rows(), COSTS, **{**FIT, "review_ceiling_share": 0.2}))[
        "letter"
    ]
    assert (tight.ceiling_binds, tight.ceiling_extra_wrong, tight.ceiling_breached) == (True, 20, False)
    assert tight.ceiling_extra_mean_cost == pytest.approx(3.6)
    free = by_class(cross_fit_by_class(ceiling_rows(), COSTS, **FIT))["letter"]
    assert (free.ceiling_binds, free.ceiling_extra_wrong, free.ceiling_extra_mean_cost) == (False, 0, 0.0)


def test_a_pooled_class_reports_only_its_own_share_of_the_ceiling_harm():
    """Regression (PR #67 bot review): two small classes share the pooled cutoff, and each
    reports the extra wrong archives and mean cost the binding ceiling caused on its own rows,
    so the per-class figures add up to the pooled total instead of repeating it.

    Pooled, the free cutoff is 0.9 and at most 20% review forces 0.5 (20 extra wrong archives).
    Class a holds 5 of them over 50 rows: (5 x 20 - 10 reviews saved) / 50 = 1.8 units per
    document. Class b holds 15: (15 x 20 - 30) / 50 = 5.4.
    """
    rows = ceiling_rows()
    rows = [
        dataclasses.replace(
            item, doc_class="a" if item.doc_id < "h040" or "m000" <= item.doc_id < "m010" else "b"
        )
        for item in rows
    ]
    fits = by_class(cross_fit_by_class(rows, COSTS, **{**FIT, "review_ceiling_share": 0.2}))
    assert {name: (fit.basis, fit.n) for name, fit in fits.items()} == {
        "a": ("pooled", 50),
        "b": ("pooled", 50),
    }
    assert (fits["a"].ceiling_binds, fits["a"].ceiling_extra_wrong) == (True, 5)
    assert (fits["b"].ceiling_binds, fits["b"].ceiling_extra_wrong) == (True, 15)
    assert fits["a"].ceiling_extra_mean_cost == pytest.approx(1.8)
    assert fits["b"].ceiling_extra_mean_cost == pytest.approx(5.4)


def test_a_pooled_class_the_ceiling_did_not_move_is_not_flagged():
    """Regression (PR #67 adversarial review): every pooled class was flagged ``ceiling_binds``
    when the pooled ceiling bound, even one whose rows sit above both cutoffs. Class c0 (100 rows)
    is fitted on its own; c1 (10 safe rows at 0.99) pools. Pooled, the free cutoff 0.9 reviews
    40 of 110 rows, so at most 30% forces 0.5; c1's rows are archived at both, so it is not moved."""
    c0 = [dataclasses.replace(item, doc_class="c0") for item in ceiling_rows()]
    c1 = [row(f"t{i:03d}", 0.99, doc_class="c1") for i in range(10)]
    fits = by_class(cross_fit_by_class(c0 + c1, COSTS, **{**FIT, "review_ceiling_share": 0.3}))
    assert (fits["c1"].basis, fits["c1"].cutoff) == ("pooled", 0.5)
    assert (fits["c1"].ceiling_binds, fits["c1"].ceiling_extra_wrong) == (False, 0)
    assert fits["c1"].ceiling_extra_mean_cost == 0.0


def test_a_zero_ceiling_archives_everything_and_says_so():
    """A ceiling of 0 is always met by archiving every row; the fit flags it as binding."""
    rows = ceiling_rows()
    assert cutoff_within_ceiling(rows, COSTS, 0.0) == 0.5
    fit = by_class(cross_fit_by_class(rows, COSTS, **{**FIT, "review_ceiling_share": 0.0}))["letter"]
    assert (fit.cutoff, fit.ceiling_binds, fit.ceiling_extra_wrong) == (0.5, True, 20)


def test_no_signal_class_above_the_ceiling_is_breached():
    """A no_signal class keeps reviewing all under any ceiling, so its review share breaches it."""
    flat = [row(f"d{i:03d}", 0.7, wrong=i < 2) for i in range(100)]
    fit = by_class(cross_fit_by_class(flat, COSTS, **{**FIT, "review_ceiling_share": 0.5}))["letter"]
    assert (fit.basis, fit.cutoff, fit.review_rate) == ("no_signal", None, 1.0)
    assert (fit.ceiling_breached, fit.ceiling_binds) == (True, False)


def test_ceiling_outside_zero_to_one_is_refused():
    """A share above 1 or below 0 is not a ceiling."""
    with pytest.raises(ValueError, match="review_ceiling_share"):
        cutoff_within_ceiling([row("a", 0.5)], COSTS, 1.5)


# --- Task 4: the cost sweep -----------------------------------------------------------------------


def sweep_rows() -> list[FitRow]:
    """Two classes whose wrong archives thin out as the score rises, so the costs move the cutoffs."""
    generator = random.Random(13)
    rows = []
    for index in range(200):
        score = round(generator.random(), 2)
        rows.append(
            row(
                f"d{index:03d}",
                score,
                wrong=generator.random() < 0.5 * (1 - score) ** 2,
                missed=int(generator.random() < 0.1),
                spend=0.01,
                doc_class="ab"[index % 2],
            )
        )
    return rows


SWEEPS = {
    "wrong_archive": [5, 10, 20, 50, 100],
    "missed_key_field": [0, 0.5, 1, 2, 5],
    "dollars_per_review": [0.5, 1, 1.5, 3, 5],
}


def test_sweep_row_at_current_value_equals_main_fit():
    """For each cost, the sweep row at the current value is exactly the main fit."""
    rows = sweep_rows()
    main = cross_fit_by_class(rows, COSTS, **FIT)
    result = sweep(rows, COSTS, SWEEPS, **FIT)
    assert sorted(result) == sorted(SWEEPS)
    for name, current in (("wrong_archive", 20), ("missed_key_field", 2), ("dollars_per_review", 1.5)):
        assert [value for value, _ in result[name]] == SWEEPS[name]
        assert dict(result[name])[current] == main


def test_sweep_holds_the_other_costs():
    """A sweep row changes only its own cost: it equals a fit at that one changed cost."""
    rows = sweep_rows()
    result = dict(sweep(rows, COSTS, {"wrong_archive": [5]}, **FIT)["wrong_archive"])
    changed = Costs(wrong_archive=5, missed_key_field=2, dollars_per_review=1.5)
    assert result[5] == cross_fit_by_class(rows, changed, **FIT)


def test_zero_missed_field_cost_is_allowed():
    """A missed key field may cost nothing; the sweep still fits every class."""
    result = sweep(sweep_rows(), COSTS, {"missed_key_field": [0]}, **FIT)
    [(value, fits)] = result["missed_key_field"]
    assert value == 0 and [fit.doc_class for fit in fits] == ["a", "b"]


def test_higher_wrong_archive_cost_never_lowers_the_cutoff():
    """A dearer wrong archive never archives more: per class the cutoff rises or stays (None is highest)."""
    result = sweep(sweep_rows(), COSTS, {"wrong_archive": SWEEPS["wrong_archive"]}, **FIT)["wrong_archive"]
    by_value = [by_class(fits) for _, fits in result]
    for doc_class in ("a", "b"):
        cutoffs = [
            math.inf if fits[doc_class].cutoff is None else fits[doc_class].cutoff for fits in by_value
        ]
        assert cutoffs == sorted(cutoffs)
        assert len(set(cutoffs)) > 1  # the fixture really moves


def test_unknown_cost_in_a_sweep_is_refused():
    """A sweep names one of the three costs."""
    with pytest.raises(ValueError, match="review_cost"):
        sweep(sweep_rows(), COSTS, {"review_cost": [1]}, **FIT)


@pytest.mark.parametrize("result_type", ["ClassFit", "BandFit"])
def test_aurc_fields_come_last_so_positional_results_bind_as_before(result_type):
    """Regression (PR #92 review): the AURC fields were added after every older field, so a
    positional construction written before them binds each older field (the ceiling fields
    included) as it did, and leaves both AURC fields at None."""
    from mailroom_dojo.statistics import band, cost

    kind = getattr(cost, result_type, None) or getattr(band, result_type)
    older = [field.name for field in dataclasses.fields(kind) if not field.name.startswith("aurc")]
    built = kind(*range(len(older)))
    assert [getattr(built, name) for name in older] == list(range(len(older)))
    assert built.aurc is None and built.aurc_optimal is None
