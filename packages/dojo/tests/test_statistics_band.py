"""The judge band per class and subclass (judge band design, 2026-12-04).

Every row here is synthetic. A band archives at or above ``high``, sends ``low`` up to ``high``
to the judge and reviews below ``low``.
"""

from __future__ import annotations

import dataclasses
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st

from mailroom_dojo.statistics.band import (
    Band,
    BandFit,
    band_at_min_cost,
    cross_fit_band,
    cross_fit_band_with_actions,
    judge_quality,
    sweep_band,
)
from mailroom_dojo.statistics.calibration import clopper_pearson_upper
from mailroom_dojo.statistics.cost import Costs, FitRow, cutoff_at_min_cost

COSTS = Costs(wrong_archive=20, missed_key_field=2, dollars_per_review=1.5)
FIT = {
    "folds": 5,
    "seed": 42,
    "confidence": 0.95,
    "min_documents": 60,
    "signal_min_auroc_lower": 0.5,
    "review_ceiling_share": 1.0,
    "judge_max_miss_rate_upper": 1.0,
    "class_pool": True,
}


def row(
    doc_id: str,
    score: float,
    *,
    wrong: bool = False,
    missed: int = 0,
    judge_pass: bool | None = None,
    judge_spend: float = 0.0,
    doc_class: str = "letter",
    doc_subclass: str = "notice",
    scorable: bool = True,
) -> FitRow:
    """A synthetic gold calibration row at the judge band; by default the judge passes exactly the
    safe rows."""
    return FitRow(
        doc_id=doc_id,
        doc_class=doc_class,
        score=score,
        archive_wrong=wrong,
        missed_key_fields=missed,
        spend_usd=0.0,
        scorable=scorable,
        label_tier="gold",
        split="calibration",
        decision_point="route.judge_band",
        doc_subclass=doc_subclass,
        judge_pass=(not wrong and not missed) if judge_pass is None else judge_pass,
        judge_spend_usd=judge_spend,
    )


def keyed(fits: list[BandFit]) -> dict[tuple[str, str], BandFit]:
    return {(fit.doc_class, fit.doc_subclass): fit for fit in fits}


def total_cost(rows: list[FitRow], low: float | None, high: float | None, costs: Costs = COSTS) -> Fraction:
    """Exact total cost of a band, the slow way: each row's action, priced on its own."""
    total = Fraction(0)
    for item in rows:
        archive = (
            Fraction(str(costs.wrong_archive)) * item.archive_wrong
            + Fraction(str(costs.missed_key_field)) * item.missed_key_fields
        )
        if high is not None and item.score >= high:
            total += archive
        elif low is not None and item.score >= low:
            total += Fraction(str(item.judge_spend_usd)) / Fraction(str(costs.dollars_per_review))
            total += archive if item.judge_pass else 1
        else:
            total += 1
    return total


ROWS = st.lists(
    st.tuples(
        st.sampled_from([0.1, 0.3, 0.5, 0.7, 0.9]),
        st.booleans(),
        st.integers(0, 2),
        st.booleans(),
        st.sampled_from([0.0, 0.75, 1.5, 3.0]),
    ),
    max_size=12,
)


@given(ROWS)
def test_band_is_the_cheapest_ordered_pair_ties_to_more_review(spec):
    """Against a brute force over every pair: the band has the least exact cost, low <= high, and
    a tie goes to the higher low (more review), then the higher high (fewer score archives). With
    no judge step the band is the cutoff fit's own answer."""
    rows = [
        row(f"d{i}", score, wrong=wrong, missed=missed, judge_pass=passes, judge_spend=spend)
        for i, (score, wrong, missed, passes, spend) in enumerate(spec)
    ]
    cutoffs: list[float | None] = [None, *sorted({item.score for item in rows}, reverse=True)]
    best = min(
        (total_cost(rows, cutoffs[j], cutoffs[i]), j, i) for j in range(len(cutoffs)) for i in range(j + 1)
    )
    band = band_at_min_cost(rows, COSTS)
    assert band == Band(low=cutoffs[best[1]], high=cutoffs[best[2]])
    if band.low is None:
        assert band.high is None
    elif band.high is not None:
        assert band.low <= band.high
    plain = band_at_min_cost(rows, COSTS, judge=False)
    assert plain.low == plain.high == cutoff_at_min_cost(rows, COSTS)


@pytest.mark.parametrize(
    ("wrong", "expected"),
    [(False, Band(low=0.5, high=None)), (True, Band(low=None, high=None))],
    ids=["judge-over-archive", "review-over-judge"],
)
def test_ties_go_to_the_more_conservative_action(wrong, expected):
    """A safe row the free judge passes costs 0 archived or judged: the judge wins. A wrong row it
    flags costs 1 judged or reviewed: review wins."""
    assert band_at_min_cost([row("d1", 0.5, wrong=wrong)], COSTS) == expected


def test_band_rates_and_the_judge_bars_passes_are_out_of_fold():
    """A planted safe row that alone opens the in-sample band is never judged in its own fold, so
    the judge has no out-of-fold pass to vouch for it: no evidence means no judge step
    (``judge_unproven``, the archive cutoff alone), and the planted row is reviewed out of fold."""
    rows = [row(f"w{i:03d}", 0.1 + i / 1000, wrong=True) for i in range(80)]
    planted = row("planted", 0.99)
    fit = keyed(cross_fit_band([*rows, planted], COSTS, **FIT))[("letter", "notice")]
    assert band_at_min_cost(rows, COSTS) == Band(None, None)
    assert band_at_min_cost([*rows, planted], COSTS) == Band(0.99, None)  # in sample it judges the plant
    assert (fit.gate_passes, fit.gate_misses, fit.gate_miss_rate_upper) == (0, 0, None)
    assert (fit.low, fit.high, fit.basis) == (0.99, 0.99, "judge_unproven")  # fitted on every row
    assert (fit.judged, fit.archived, fit.reviewed, fit.n) == (0, 0, 81, 81)  # its fold never saw it


def known_answer_rows() -> list[FitRow]:
    """Three score tiers whose band, (0.5, 0.9), every fold also picks, so the out-of-fold counts
    are the hand counts below. Each judge call costs 0.3 USD = 0.2 review units.

    - 0.9: 40 safe, 1 wrong the judge passes, 1 with a missed key field it flags. Archive 20 + 2
      = 22 beats judging 42 * 0.2 + 20 + 1 = 29.4 and review 42.
    - 0.5: 9 safe passed, 1 safe flagged (a false alarm), 2 wrong flagged, 1 missed key field
      passed (a miss). Judging 13 * 0.2 + 2 + 3 = 7.6 beats review 13 and archive 42.
    - 0.1: 10 wrong, all flagged. Review 10 beats judging 10 * 0.2 + 10 = 12.

    Plus one unscorable row, and a second subclass with nothing correct to archive."""
    spend = {"judge_spend": 0.3}
    rows = [row(f"h{i:02d}", 0.9, **spend) for i in range(40)]
    rows += [row("h-wrong", 0.9, wrong=True, judge_pass=True, **spend)]
    rows += [row("h-missed", 0.9, missed=1, **spend)]
    rows += [row(f"m{i:02d}", 0.5, **spend) for i in range(9)]
    rows += [row("m-alarm", 0.5, judge_pass=False, **spend)]
    rows += [row(f"m-wrong{i}", 0.5, wrong=True, **spend) for i in range(2)]
    rows += [row("m-miss", 0.5, missed=1, judge_pass=True, **spend)]
    rows += [row(f"l{i:02d}", 0.1, wrong=True, **spend) for i in range(10)]
    rows += [row("unscorable", 0.5, scorable=False, **spend)]
    rows += [row(f"x{i}", 0.3, wrong=True, doc_subclass="dead", **spend) for i in range(5)]
    return rows


def test_band_counts_rates_and_costs_match_a_hand_count():
    """Known answer, exact: archives on the score and judge passes both count toward the wrong
    rate; a miss is an unsafe pass; a false alarm is a flagged safe document out of the judged safe
    ones; the mean cost includes the judge's spend; the unscorable row is counted on its own; a
    subclass with nothing correct to archive is review_all."""
    fits = keyed(cross_fit_band(known_answer_rows(), COSTS, **{**FIT, "min_documents": 10}))
    fit = fits[("letter", "notice")]
    assert (fit.low, fit.high, fit.basis, fit.fitted_on) == (0.5, 0.9, "fitted", "subclass")
    assert (fit.n, fit.unscorable) == (65, 1)
    assert (fit.archived, fit.judged, fit.judge_passed, fit.reviewed) == (42, 13, 10, 13)
    assert (fit.wrong, fit.missed_key_fields) == (1, 2)
    assert (fit.judge_misses, fit.judge_false_alarms, fit.judged_safe) == (1, 1, 10)
    assert fit.wrong_rate == 1 / 52  # 1 wrong over 42 score archives + 10 judge passes
    # PR #67 into PR #68: the missed-field rate is per archive too, the score archive h-missed and
    # the judge pass m-miss over the same 52 archives, with its own Clopper-Pearson bound
    assert (fit.missed_archives, fit.missed_rate) == (2, 2 / 52)
    assert fit.missed_rate_upper == clopper_pearson_upper(2, 52, confidence=FIT["confidence"])
    assert fit.judge_miss_rate == 1 / 10
    assert fit.judge_false_alarm_rate == 1 / 10
    assert (fit.review_rate, fit.judge_share) == (13 / 65, 13 / 65)
    # 22 (archives) + 13 * 0.2 (judge spend) + 2 (the miss) + 3 (flags) + 10 (reviews) = 39.6
    assert fit.mean_cost == float(Fraction("39.6") / 65)
    assert fit.mean_spend_usd == pytest.approx(13 * 0.3 / 65, rel=1e-12)
    assert (fit.gate_passes, fit.gate_misses) == (10, 1)
    dead = fits[("letter", "dead")]
    assert (dead.basis, dead.low, dead.high, dead.reviewed, dead.n) == ("review_all", None, None, 5, 5)
    # Reviewing every row exactly reaches a ceiling share of 1.0: only a review rate above the
    # ceiling is a breach (suite review 2026-12-08: ``>`` to ``>=`` survived the whole suite)
    assert (fit.ceiling_breached, dead.ceiling_breached) == (False, False)


def test_small_subclass_pools_within_its_own_class_only():
    """Below min_documents a subclass takes the band of its own class's rows, never one fitted on
    another class's; a class whose pool is also too small reviews all, however big the others."""
    big = [
        row(f"a{i:03d}", 0.3 + i / 200, wrong=i < 20, doc_class="a", doc_subclass="big") for i in range(80)
    ]
    small = [row(f"s{i:03d}", 0.6 + i / 100, doc_class="a", doc_subclass="small") for i in range(10)]
    other = [
        row(f"b{i:03d}", 0.5 + i / 500, wrong=i % 2 == 0, judge_pass=True, doc_class="b", doc_subclass="x")
        for i in range(200)
    ]
    tiny = [row(f"c{i:03d}", 0.9, doc_class="c", doc_subclass="y") for i in range(5)]
    rows = big + small + other + tiny
    fits = keyed(cross_fit_band(rows, COSTS, **FIT))
    pooled, alone = fits[("a", "small")], fits[("c", "y")]
    own_class = band_at_min_cost(big + small, COSTS)
    assert own_class != band_at_min_cost(rows, COSTS)  # the test can tell the two pools apart
    assert (pooled.basis, pooled.fitted_on, Band(pooled.low, pooled.high)) == (
        "class_pooled",
        "class",
        own_class,
    )
    assert (alone.basis, alone.low, alone.high, alone.reviewed, alone.n) == ("too_few", None, None, 5, 5)


@pytest.mark.parametrize(
    ("unsafe", "basis"), [(False, "class_pooled"), (True, "judge_unreliable")], ids=["clean", "contradicts"]
)
def test_a_pooled_subclass_keeps_the_judge_step_only_if_its_own_passes_agree(unsafe, basis):
    """Owner decision (2026-12-04, PR #68 adversarial review, P3): the class pool proves the bar,
    and a pooled subclass loses the judge step when its own out-of-fold record misses more than
    the bar (own misses / own passes above 0.10). A small subclass whose judge passes everything,
    half of it unsafe, takes the pool's judge-free band; with every row safe it keeps the pool's
    band and is judged."""
    rows = [
        row(f"a{i:03d}", i / 200, wrong=i < 60, doc_class="contract", doc_subclass="license")
        for i in range(200)
    ]
    rows += [
        row(
            f"b{i:03d}",
            0.30 + i / 100,
            wrong=unsafe and i % 2 == 0,
            judge_pass=True,
            doc_class="contract",
            doc_subclass="supply",
        )
        for i in range(40)
    ]
    fits = keyed(cross_fit_band(rows, COSTS, **{**FIT, "judge_max_miss_rate_upper": 0.10}))
    small = fits[("contract", "supply")]
    assert (small.basis, small.fitted_on) == (basis, "class")
    assert small.gate_miss_rate_upper is not None and small.gate_miss_rate_upper <= 0.10  # the pool proves it
    assert small.own_gate_passes > 0
    if unsafe:
        assert small.own_gate_misses / small.own_gate_passes > 0.10
        assert (small.judged, small.low) == (0, small.high)
    else:
        assert small.own_gate_misses == 0 and small.judged > 0


def test_class_pool_off_reviews_a_small_subclass():
    """policy.judge_band_class_pool 0: a subclass below min_documents gets no band."""
    rows = [row(f"a{i:03d}", 0.3 + i / 200, wrong=i < 20, doc_subclass="big") for i in range(80)]
    rows += [row(f"s{i:03d}", 0.6 + i / 100, doc_subclass="small") for i in range(10)]
    fit = keyed(cross_fit_band(rows, COSTS, **{**FIT, "class_pool": False}))[("letter", "small")]
    assert (fit.basis, fit.fitted_on, fit.low, fit.high, fit.reviewed) == ("too_few", None, None, None, 10)


def collapse_rows() -> list[FitRow]:
    """50 safe high-score rows and 50 mid-score rows among which 8 wrong ones are spread; the judge
    flags 5 of them and passes 3: cheaper than review at a wrong archive of 5, but a miss rate
    near 3 in 95."""
    rows = [row(f"h{i:03d}", 0.9 + i / 10000) for i in range(50)]
    for i in range(50):
        wrong = i % 6 == 0 and i < 48
        rows.append(row(f"m{i:03d}", 0.5 + i / 10000, wrong=wrong, judge_pass=not wrong or i < 18))
    return rows


@pytest.mark.parametrize(("bar", "basis"), [(1.0, "fitted"), (0.02, "judge_unreliable")])
def test_judge_quality_bar_collapses_the_band(bar, basis):
    """A judge whose out-of-fold miss-rate upper bound is above the bar loses its band: the fit
    keeps the archive cutoff alone (low == high) and no document is judged."""
    costs = dataclasses.replace(COSTS, wrong_archive=5)
    fit = keyed(cross_fit_band(collapse_rows(), costs, **{**FIT, "judge_max_miss_rate_upper": bar}))[
        ("letter", "notice")
    ]
    assert fit.basis == basis
    assert fit.gate_passes > 0 and fit.gate_misses > 0
    if basis == "fitted":
        assert fit.judged > 0 and fit.gate_miss_rate_upper <= bar
        assert fit.low is not None and (fit.high is None or fit.low < fit.high)
    else:
        assert fit.gate_miss_rate_upper > bar
        assert (fit.judged, fit.low) == (0, fit.high)


def unproven_rows() -> list[FitRow]:
    """60 safe high-score rows, 25 mid-score rows of which 3 are wrong and flagged by the judge,
    and 30 wrong low-score rows: the judge never misses, but on only 18 out-of-fold passes."""
    rows = [row(f"h{i:03d}", 0.9 + i / 10000, judge_spend=0.01) for i in range(60)]
    rows += [row(f"m{i:03d}", 0.5 + i / 10000, wrong=i % 12 == 0, judge_spend=0.01) for i in range(25)]
    rows += [row(f"l{i:03d}", 0.1 + i / 10000, wrong=True, judge_spend=0.01) for i in range(30)]
    return rows


@pytest.mark.parametrize(("bar", "basis"), [(1.0, "fitted"), (0.10, "judge_unproven")])
def test_a_clean_judge_needs_enough_passes_to_keep_its_step(bar, basis):
    """0 misses in 18 out-of-fold passes bounds the miss rate at about 0.153 (95%), above a bar
    of 0.10: the judge is unproven, not unreliable, and the band keeps the archive cutoff alone. A
    bar exactly at the bound keeps the judge step (the bar is "at most")."""
    fit = keyed(cross_fit_band(unproven_rows(), COSTS, **{**FIT, "judge_max_miss_rate_upper": bar}))[
        ("letter", "notice")
    ]
    assert (fit.gate_passes, fit.gate_misses) == (18, 0)
    assert fit.gate_miss_rate_upper is not None and 0.15 < fit.gate_miss_rate_upper < 0.16
    assert fit.basis == basis
    if basis == "fitted":
        assert fit.judged > 0 and fit.low is not None and fit.high is not None and fit.low < fit.high
        at_bound = {**FIT, "judge_max_miss_rate_upper": fit.gate_miss_rate_upper}
        edge = keyed(cross_fit_band(unproven_rows(), COSTS, **at_bound))[("letter", "notice")]
        assert (edge.basis, edge.low, edge.high) == ("fitted", fit.low, fit.high)
    else:
        assert (fit.judged, fit.low) == (0, fit.high)


def test_a_band_with_no_judge_zone_is_not_relabelled_by_the_judge_bar():
    """Regression (PR #68 adversarial review, P4b): a judge too dear to use (2 review units a call)
    leaves the cheapest band with no judge zone (here review-all), so the bar has nothing to
    gate; it ran anyway, found no pass and relabelled the band ``judge_unproven``. The band keeps
    its basis, ``fitted``."""
    rows = [row(f"x{i:03d}", i / 100, wrong=i < 50 or i % 3 == 0, judge_spend=3.0) for i in range(100)]
    [fit] = cross_fit_band(rows, COSTS, **{**FIT, "judge_max_miss_rate_upper": 0.10})
    assert (fit.basis, fit.low, fit.high, fit.judged) == ("fitted", None, None, 0)
    assert fit.auroc_lower is not None and fit.auroc_lower > 0.5  # the score has a signal


def test_a_fold_whose_training_rows_lack_a_signal_reviews_its_rows():
    """Regression (PR #67 review, carried to the band): the signal check ran on every row, so a
    held-out row's own label could pass the gate for its fold. The one wrong row's fold trains on
    safe rows only (no signal there), so that fold reviews all its rows; the others do not."""
    rows = [row(f"r{i:03d}", 0.9) for i in range(100)] + [row("w", 0.1, wrong=True)]
    [fit] = cross_fit_band(rows, COSTS, **FIT)
    assert (fit.basis, fit.low, fit.high, fit.wrong) == ("fitted", 0.9, None, 0)
    assert fit.reviewed in (20, 21) and fit.archived + fit.judged == 101 - fit.reviewed


def gate_rows(clean: int, flagged: str | None = None) -> list[FitRow]:
    """100 wrong low-score rows, ``clean`` safe mid-score rows the judge passes and 40 wrong
    mid-score rows it flags: the band judges the mid scores, and the judge never misses. The row
    named ``flagged`` is turned into a wrong row the judge flags (one clean pass fewer)."""
    rows = [row(f"lo{i:03d}", 0.1 + i / 10000, wrong=True) for i in range(100)]
    rows += [row(f"mid{i:03d}", 0.5 + i / 10000) for i in range(clean)]
    rows += [row(f"midw{i:03d}", 0.5 + (i + 0.5) / 10000, wrong=True) for i in range(40)]
    return [
        dataclasses.replace(item, archive_wrong=True, judge_pass=False) if item.doc_id == flagged else item
        for item in rows
    ]


def test_a_held_out_rows_own_label_never_grants_its_fold_the_judge_step():
    """Regression (PR #68 adversarial review, P2): the judge's bar was decided on every fitting
    row, so a held-out row's own clean pass could lift the bound under the bar and give its own
    fold the judge step. With 30 clean rows the judge has 29 out-of-fold passes (bound 0.0981, at
    most the 0.10 bar) and 28 once mid010 is flagged (0.1015, above it); each fold's training rows
    alone hold too few passes to prove the bar, so no fold judges, and mid010's own action does
    not depend on its own label. With 40 clean rows every fold's training rows prove it."""
    bar = {**FIT, "judge_max_miss_rate_upper": 0.10}
    [fit], clean = cross_fit_band_with_actions(gate_rows(30), COSTS, **bar)
    [flagged_fit], flagged = cross_fit_band_with_actions(gate_rows(30, "mid010"), COSTS, **bar)
    assert (fit.basis, fit.gate_passes, flagged_fit.basis, flagged_fit.gate_passes) == (
        "fitted",
        29,
        "judge_unproven",
        28,
    )
    assert clean["mid010"] == flagged["mid010"] == "review"
    assert fit.judged == 0 and fit.low is not None and fit.low != fit.high  # every fold judge-free
    [proven] = cross_fit_band(gate_rows(40), COSTS, **bar)
    assert proven.basis == "fitted" and proven.judged > 0


def test_no_signal_gives_no_band():
    """Scores that rank nothing (the wrong rows score highest) get no band, though judging looks cheap."""
    rows = [row(f"d{i:03d}", 0.9 if i % 2 else 0.1, wrong=bool(i % 2)) for i in range(80)]
    fit = keyed(cross_fit_band(rows, COSTS, **FIT))[("letter", "notice")]
    assert (fit.basis, fit.low, fit.high, fit.reviewed) == ("no_signal", None, None, 80)


def test_judge_quality_counts_misses_per_pass_and_false_alarms_per_safe_document():
    """Known answer, asymmetric so a swapped numerator or denominator shows (PR #68 adversarial
    review): of five passes two are unsafe (0.4); of four safe documents one is flagged (0.25),
    while three are passed (0.75 if the false alarms counted passes)."""
    rows = [row(f"p-safe{i}", 0.5, judge_pass=True) for i in range(3)]
    rows += [row(f"p-wrong{i}", 0.5, wrong=True, judge_pass=True) for i in range(2)]
    rows += [
        row("f-safe", 0.5, judge_pass=False),
        row("f-missed", 0.5, missed=1, judge_pass=False),
        row("f-wrong", 0.5, wrong=True, judge_pass=False),
        row("unscorable", 0.5, judge_pass=False, scorable=False),
    ]
    (quality,) = judge_quality(rows, confidence=0.95)
    assert (quality.n, quality.passes, quality.misses, quality.safe, quality.false_alarms) == (8, 5, 2, 4, 1)
    assert (quality.miss_rate, quality.false_alarm_rate) == (0.4, 0.25)


@pytest.mark.parametrize("field", ["judge_pass", "judge_spend_usd", "doc_subclass"])
def test_a_row_without_its_judge_fields_is_refused(field):
    """A band needs the subclass, the judge's verdict and the judge's spend on every row."""
    bare = dataclasses.replace(row("d1", 0.5), **{field: None})
    with pytest.raises(ValueError, match=field):
        cross_fit_band([bare], COSTS, **FIT)


@pytest.mark.parametrize("floor", [-1.0, 2.0], ids=["auroc-floor-below-0", "auroc-floor-above-1"])
@pytest.mark.parametrize(
    "fit_band", [cross_fit_band, cross_fit_band_with_actions], ids=["band", "with-actions"]
)
def test_an_auroc_floor_outside_0_1_is_refused(fit_band, floor):
    """A negative floor would let a reversed score pass the signal check and get a band, as for
    the cutoff's cross-fit (commit 1a0e2d0)."""
    with pytest.raises(ValueError, match=r"signal_min_auroc_lower must be in \[0, 1\]"):
        fit_band([row("d1", 0.5)], COSTS, **{**FIT, "signal_min_auroc_lower": floor})


def test_band_sweep_at_the_current_value_is_the_main_fit():
    """The sweep changes one cost at a time: its step at the current value is the main fit."""
    rows = collapse_rows()
    swept = sweep_band(rows, COSTS, {"wrong_archive": [5, 20]}, **FIT)
    assert swept["wrong_archive"][1] == (20, cross_fit_band(rows, COSTS, **FIT))
    assert swept["wrong_archive"][0][1] == cross_fit_band(
        rows, dataclasses.replace(COSTS, wrong_archive=5), **FIT
    )
