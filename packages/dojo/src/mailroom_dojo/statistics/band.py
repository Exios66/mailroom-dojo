"""The judge band: two cutoffs per class and subclass (judge band design, 2026-12-04).

A band decision point sends each document to one of three places by its score: at or above
``high`` it is archived, from ``low`` up to ``high`` the judge decides (its pass archives, its
flag sends to review), and below ``low`` a person reviews it. ``low <= high`` always: ``low ==
high`` is an archive cutoff with no judge step, and both ``None`` is review-all.

Each document's cost is in review units, as for the cutoff (:mod:`.cost`): an archive costs
``wrong_archive`` when it is wrong plus ``missed_key_field`` per missed key field, a review costs
1, and a judged document costs the judge's spend (``judge_spend_usd / dollars_per_review``) plus
the archive cost when the judge passes it or a review when it flags it. So a judge miss (it
passes an unsafe document) costs what that archive costs, and a false alarm (it flags a safe
one) a review. The pipeline spend is added to every document and never moves a band. Every
number is read as the exact decimal it is written as, so a tie is a tie.

:func:`band_at_min_cost` searches every pair of candidate cutoffs (the distinct scores and
"above every score") with ``low <= high`` in one sorted pass. Ties go to more review (the higher
``low``), then to fewer archives on the score alone (the higher ``high``).

:func:`cross_fit_band` fits a band per (class, subclass) and reports its outcome out of fold,
with the folds dealt exactly as :func:`~.cost.cross_fit_by_class` deals them (scorable rows
sorted by document id, shuffled with ``random.Random(seed)``, every ``folds``-th to one fold). A
subclass with ``min_documents`` scorable rows or more is fitted on its own rows (``fitted``). A
smaller one takes the band fitted on every scorable row of its own class (``class_pooled``) when
``class_pool`` is true and that pool has ``min_documents`` rows, and never a band fitted on
another class's rows; otherwise it reviews everything (``too_few``). The pool proves the judge's
bar for a pooled subclass, which keeps the judge step only when its own out-of-fold misses per
own pass under the pool's fold bands are at most the bar (no own pass does not contradict);
otherwise it takes the pool's judge-free band, ``judge_unreliable`` (owner decision,
2026-12-04). Before a band is fitted, the score's signal is checked on all the fitting rows
(L3): none gives ``no_signal`` and review-all in every fold (a cautious direction, so those
figures are not strictly out of fold). When it passes, each fold is also gated on its own
training rows: a fold whose training rows fail it gets no band and reviews its held-out rows. A
subclass with no correct document to archive is ``review_all``.

The judge's quality bar: on the fitting rows, out of fold, the share of the judge's passes
that are unsafe (a wrong archive or a missed key field) has a Clopper-Pearson upper bound. A
band keeps its judge step only when that bound exists and is at most
``judge_max_miss_rate_upper``; the bar is applied only to a band that judges (``low != high``),
so a band with no judge zone, review-all included, keeps its basis. Otherwise the band is
refitted with no judge step (``low == high``, the cheapest archive cutoff alone):
``judge_unreliable`` when the judge missed at least once, ``judge_unproven`` when it never
missed but has too few passes to prove the bar (no pass at all included). No evidence means no
judge step. Like the signal check, the bar is decided on all the fitting rows, so when it fails
no fold judges (a cautious direction: a held-out label can take the judge step away but never
grant it, so those figures are not strictly out of fold). When it passes, each fold keeps its
judge step only when its own training rows prove the bar in an inner cross-fit (same seed, folds
and bar); a fold whose training rows do not gets the judge-free band fitted on them, so a
held-out row's own label never decides its own fold's judge step.

:func:`judge_quality` gives the judge's miss and false-alarm rates per class over every
scorable row: the judge is not fitted, so its verdicts are not tuned to these rows.
:func:`sweep_band` reruns the cross-fit with one cost changed at a time.

Pure and deterministic: no global state or clock, and the only randomness is the seeded shuffle.
"""

from __future__ import annotations

import dataclasses
import math
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

from ._checks import validate_confidence, validate_count
from .calibration import clopper_pearson_upper
from .cost import (
    COST_NAMES,
    Costs,
    FitRow,
    RankingSignal,
    _archive_cost,
    _check_ceiling,
    _check_costs,
    _check_row,
    _exact,
    _finite_real,
    _safe_to_archive,
    _signal,
)
from .signal_check import has_signal

__all__ = [
    "Band",
    "BandFit",
    "JudgeQuality",
    "action",
    "band_at_min_cost",
    "cross_fit_band",
    "cross_fit_band_with_actions",
    "judge_quality",
    "sweep_band",
]


@dataclass(frozen=True)
class Band:
    """Archive at or above ``high``, judge from ``low`` up to ``high``, review below ``low``."""

    low: float | None
    high: float | None


Action = Literal["archive", "judge", "review"]


def action(row: FitRow, band: Band) -> Action:
    """Where ``band`` sends ``row``."""
    if band.high is not None and row.score >= band.high:
        return "archive"
    if band.low is not None and row.score >= band.low:
        return "judge"
    return "review"


def _check_judge(row: FitRow) -> None:
    if not isinstance(row.doc_subclass, str) or not row.doc_subclass:
        raise ValueError(f"doc_subclass of {row.doc_id} must be a non-empty string")
    if not isinstance(row.judge_pass, bool):
        raise ValueError(f"judge_pass of {row.doc_id} must be true or false")
    if (
        row.judge_spend_usd is None
        or _finite_real(row.judge_spend_usd, f"judge_spend_usd of {row.doc_id}") < 0
    ):
        raise ValueError(f"judge_spend_usd of {row.doc_id} must be a non-negative number")


def _judge_spend(row: FitRow, costs: Costs) -> Fraction:
    assert row.judge_spend_usd is not None  # _check_judge ran
    return _exact(row.judge_spend_usd) / _exact(costs.dollars_per_review)


def _judge_cost(row: FitRow, costs: Costs) -> Fraction:
    decision = _archive_cost(row, costs) if row.judge_pass else Fraction(1)
    return decision + _judge_spend(row, costs)


def _unsafe(row: FitRow) -> bool:
    return not _safe_to_archive(row)


def band_at_min_cost(rows: Sequence[FitRow], costs: Costs, *, judge: bool = True) -> Band:
    """The band with the lowest total cost over the scorable rows.

    Over the distinct scores ``v_1 > ... > v_m``, a pair ``(i, j)`` with ``0 <= i <= j <= m``
    archives the rows of the top ``i`` scores, judges those of the next ``j - i`` and reviews the
    rest; its cost is ``A[i] - J[i] + J[j] - R[j]`` plus a constant, where ``A``, ``J`` and ``R``
    are prefix sums of the archive, judge and review costs. For each ``j`` the cheapest ``i <= j``
    is a running minimum, so the search is one pass. Ties go to the smaller ``j`` (more review),
    then the smaller ``i`` (fewer archives). With ``judge=False`` only ``i == j`` is searched (the
    cheapest archive cutoff with no judge step).
    """
    _check_costs(costs)
    scorable = [row for row in rows if row.scorable]
    for row in scorable:
        _check_row(row)
        _check_judge(row)
    ordered = sorted(scorable, key=lambda row: row.score, reverse=True)
    values: list[float] = []
    archive = [Fraction(0)]
    judged = [Fraction(0)]
    review = [Fraction(0)]
    index = 0
    while index < len(ordered):
        score = ordered[index].score
        archive_sum, judge_sum, review_sum = archive[-1], judged[-1], review[-1]
        while index < len(ordered) and ordered[index].score == score:
            archive_sum += _archive_cost(ordered[index], costs)
            judge_sum += _judge_cost(ordered[index], costs)
            review_sum += 1
            index += 1
        values.append(float(score))
        archive.append(archive_sum)
        judged.append(judge_sum)
        review.append(review_sum)
    best: tuple[Fraction, int, int] | None = None
    best_i, best_head = 0, Fraction(0)
    for j in range(len(values) + 1):
        head = archive[j] - judged[j]
        if judge:
            if head < best_head:
                best_i, best_head = j, head
            cost = best_head + judged[j] - review[j]
            i = best_i
        else:
            cost, i = archive[j] - review[j], j
        if best is None or cost < best[0]:
            best = (cost, i, j)
    assert best is not None  # the loop runs at least once (j = 0)
    _, i, j = best
    return Band(low=values[j - 1] if j else None, high=values[i - 1] if i else None)


Basis = Literal[
    "fitted", "class_pooled", "too_few", "review_all", "no_signal", "judge_unreliable", "judge_unproven"
]


@dataclass(frozen=True)
class BandFit:
    """One (class, subclass) band and its out-of-fold outcome.

    ``low`` and ``high`` are fitted on all the rows ``fitted_on`` names (``subclass``: its own,
    ``class``: every row of its class; ``None`` when no band was fitted). Every count, rate and
    cost is out of fold over the subclass's own ``n`` scorable rows: ``archived`` on the score
    alone, ``judged``, ``judge_passed`` (archived by the judge), ``reviewed`` (below ``low`` or
    flagged), ``wrong`` and ``missed_key_fields`` over every archive, and ``missed_archives``,
    the archives that missed at least one key field (as in
    :class:`~mailroom_dojo.statistics.cost.ClassFit`). ``wrong_rate`` and ``missed_rate`` are
    per archive (on the score or passed by the judge). ``judge_misses`` are
    unsafe passes; ``judge_false_alarms`` are flagged safe documents out of ``judged_safe``.
    Rates carry one-sided upper bounds; one with no denominator is ``None``. ``gate_passes``,
    ``gate_misses`` and ``gate_miss_rate_upper`` are the quality bar's own figures on the
    fitting rows (the class pool's, for a pooled subclass), before any collapse;
    ``own_gate_passes`` and ``own_gate_misses`` are this subclass's own share of them.
    ``unscorable_reviewed`` counts the unscorable documents the final band reviews (below
    ``low``, or judged and flagged), as the projections do. ``mean_cost`` (review units per
    document) and ``mean_spend_usd`` include the pipeline spend and the judge's spend on the
    documents it saw. ``aurc`` and ``aurc_optimal`` are the risk-coverage measures of the score on
    the same rows and the same "safe to archive" outcome as ``auroc`` (report only, no band reads
    them; ``None`` when the signal check is undefined).
    """

    doc_class: str
    doc_subclass: str
    low: float | None
    high: float | None
    basis: Basis
    fitted_on: Literal["subclass", "class"] | None
    n: int
    unscorable: int
    unscorable_reviewed: int
    archived: int
    judged: int
    judge_passed: int
    reviewed: int
    wrong: int
    missed_key_fields: int
    missed_archives: int
    judge_misses: int
    judge_false_alarms: int
    judged_safe: int
    mean_cost: float | None
    mean_spend_usd: float | None
    wrong_rate: float | None
    wrong_rate_upper: float | None
    missed_rate: float | None
    missed_rate_upper: float | None
    review_rate: float | None
    review_rate_upper: float | None
    judge_share: float | None
    judge_share_upper: float | None
    judge_miss_rate: float | None
    judge_miss_rate_upper: float | None
    judge_false_alarm_rate: float | None
    judge_false_alarm_rate_upper: float | None
    gate_passes: int
    gate_misses: int
    gate_miss_rate_upper: float | None
    own_gate_passes: int
    own_gate_misses: int
    auroc: float | None
    auroc_lower: float | None
    positives: int
    negatives: int
    ceiling_breached: bool
    # Last, with defaults, so a construction written before they existed still works.
    aurc: float | None = None
    aurc_optimal: float | None = None


@dataclass(frozen=True)
class _Fitting:
    """A band fitted on one set of rows: the final band, each fold's band, and the quality bar."""

    basis: Basis
    band: Band
    folds: list[Band] | None
    signal: RankingSignal
    gate_passes: int = 0
    gate_misses: int = 0
    gate_upper: float | None = None
    #: The fold bands the quality bar counted the judge's passes under (before any collapse).
    gate_folds: list[Band] | None = None


@dataclass(frozen=True)
class _Settings:
    folds: int
    seed: int
    fold_of: Mapping[str, int]
    costs: Costs
    confidence: float
    signal_min: float
    bar: float


def _deal(rows: Sequence[FitRow], seed: int, folds: int) -> dict[str, int]:
    """Each row's fold: sorted by document id, shuffled with ``random.Random(seed)``, every
    ``folds``-th to one fold (as :func:`~.cost.cross_fit_by_class` deals them)."""
    shuffled = sorted(rows, key=lambda row: row.doc_id)
    random.Random(seed).shuffle(shuffled)
    return {row.doc_id: index % folds for index, row in enumerate(shuffled)}


def _judges(band: Band) -> bool:
    """Whether ``band`` has a judge zone (``low != high``)."""
    return band.low != band.high


def _judge_record(rows: Sequence[FitRow], folds: Sequence[Band], settings: _Settings) -> tuple[int, int]:
    """The judge's out-of-fold passes and misses on ``rows`` under ``folds``."""
    passes = misses = 0
    for row in rows:
        if action(row, folds[settings.fold_of[row.doc_id]]) == "judge" and row.judge_pass:
            passes += 1
            misses += _unsafe(row)
    return passes, misses


def _proven(passes: int, misses: int, settings: _Settings) -> tuple[bool, float | None]:
    """Whether the judge's miss-rate upper bound exists and is at most the bar, and the bound."""
    upper = clopper_pearson_upper(misses, passes, confidence=settings.confidence)
    return upper is not None and upper <= settings.bar, upper


def _proven_on_training_rows(train: Sequence[FitRow], settings: _Settings) -> bool:
    """The judge's quality bar on one fold's training rows alone: an inner cross-fit of those
    rows with the same seed, folds and bar, so the fold's held-out labels never prove it."""
    inner = dataclasses.replace(settings, fold_of=_deal(train, settings.seed, settings.folds))
    folds = _fold_bands(train, inner, judge=True)
    return _proven(*_judge_record(train, folds, inner), inner)[0]


def _fold_bands(
    rows: Sequence[FitRow], settings: _Settings, *, judge: bool, gate_judge: bool = False
) -> list[Band]:
    """Each fold's band, fitted on the rows of every other fold. A fold whose training rows fail
    the signal check gets no band (its rows are reviewed), so a held-out row's own label never
    passes the gate for its fold. With ``gate_judge``, a fold whose band judges keeps its judge
    step only when its training rows prove the judge's bar on their own; otherwise it gets the
    judge-free band fitted on those rows."""
    out: list[Band] = []
    for fold in range(settings.folds):
        train = [row for row in rows if settings.fold_of[row.doc_id] != fold]
        if not has_signal(_signal(train, settings.confidence, ranking=False), settings.signal_min):
            out.append(Band(None, None))
            continue
        band = band_at_min_cost(train, settings.costs, judge=judge)
        if gate_judge and _judges(band) and not _proven_on_training_rows(train, settings):
            band = band_at_min_cost(train, settings.costs, judge=False)
        out.append(band)
    return out


def _fit_on(rows: Sequence[FitRow], basis: Basis, settings: _Settings) -> _Fitting:
    """The signal check, the band, its fold bands and the judge's quality bar on ``rows``.

    The bar is first decided on all of ``rows``, out of fold: when it fails, no fold judges (the
    cautious direction, so a held-out label can take a judge step away but never grant one).
    When it passes, each fold also keeps its judge step only when its own training rows prove the
    bar (:func:`_proven_on_training_rows`)."""
    signal = _signal(rows, settings.confidence)
    if not has_signal(signal, settings.signal_min):
        return _Fitting("no_signal", Band(None, None), None, signal)
    gate_folds = _fold_bands(rows, settings, judge=True)
    passes, misses = _judge_record(rows, gate_folds, settings)
    proven, upper = _proven(passes, misses, settings)
    band = band_at_min_cost(rows, settings.costs)
    if _judges(band) and not proven:
        # No evidence, or not enough, for the judge: no judge step.
        return _judge_free(
            _Fitting(basis, band, None, signal, passes, misses, upper, gate_folds),
            "judge_unreliable" if misses else "judge_unproven",
            rows,
            settings,
        )
    folds = _fold_bands(rows, settings, judge=True, gate_judge=True)
    return _Fitting(basis, band, folds, signal, passes, misses, upper, gate_folds)


def _judge_free(fitting: _Fitting, basis: Basis, rows: Sequence[FitRow], settings: _Settings) -> _Fitting:
    """``fitting`` with no judge step: the cheapest archive cutoff on ``rows`` and its fold
    bands, under ``basis``; the quality bar's figures and fold bands are kept."""
    return dataclasses.replace(
        fitting,
        basis=basis,
        band=band_at_min_cost(rows, settings.costs, judge=False),
        folds=_fold_bands(rows, settings, judge=False),
    )


def _contradicts(own: Sequence[FitRow], pooled: _Fitting, settings: _Settings) -> bool:
    """Whether a pooled subclass's own out-of-fold judge record contradicts the pool's proof:
    its own misses per own pass above the bar (no own pass does not contradict). Owner decision,
    2026-12-04."""
    if pooled.gate_folds is None:
        return False
    passes, misses = _judge_record(own, pooled.gate_folds, settings)
    return passes > 0 and Fraction(misses, passes) > _exact(settings.bar)


def _reviewed(row: FitRow, band: Band) -> bool:
    """Whether a person reviews ``row`` under ``band``: below ``low``, or judged and flagged."""
    where = action(row, band)
    return where == "review" or (where == "judge" and not row.judge_pass)


def _rate(count: int, total: int, confidence: float) -> tuple[float | None, float | None]:
    return (count / total if total else None), clopper_pearson_upper(count, total, confidence=confidence)


def _band_fit(
    key: tuple[str, str],
    own: Sequence[FitRow],
    unscorable: Sequence[FitRow],
    fitting: _Fitting,
    fitted_on: Literal["subclass", "class"] | None,
    settings: _Settings,
    ceiling: Fraction,
    actions: dict[str, Action],
) -> BandFit:
    """Count one subclass's out-of-fold decisions under ``fitting``'s fold bands, and record each
    row's action in ``actions``."""
    archived = judged = passed = reviewed = wrong = missed = missed_archives = 0
    misses = false_alarms = judged_safe = 0
    cost_terms: list[Fraction] = []
    spend: list[float] = []
    for row in own:
        band = Band(None, None) if fitting.folds is None else fitting.folds[settings.fold_of[row.doc_id]]
        where = action(row, band)
        actions[row.doc_id] = where
        spend.append(row.spend_usd)
        cost = _exact(row.spend_usd) / _exact(settings.costs.dollars_per_review)
        if where == "judge":
            judged += 1
            judged_safe += _safe_to_archive(row)
            assert row.judge_spend_usd is not None  # checked by the search
            spend.append(row.judge_spend_usd)
            cost += _judge_cost(row, settings.costs)
            if row.judge_pass:
                passed += 1
                misses += _unsafe(row)
            else:
                reviewed += 1
                false_alarms += _safe_to_archive(row)
        elif where == "archive":
            archived += 1
            cost += _archive_cost(row, settings.costs)
        else:
            reviewed += 1
            cost += 1
        if where == "archive" or (where == "judge" and row.judge_pass):
            wrong += row.archive_wrong
            missed += row.missed_key_fields
            missed_archives += row.missed_key_fields > 0
        cost_terms.append(cost)
    n = len(own)
    confidence = settings.confidence
    own_gate = (0, 0) if fitting.gate_folds is None else _judge_record(own, fitting.gate_folds, settings)
    wrong_rate = _rate(wrong, archived + passed, confidence)
    missed_rate = _rate(missed_archives, archived + passed, confidence)
    review_rate = _rate(reviewed, n, confidence)
    judge_share = _rate(judged, n, confidence)
    miss_rate = _rate(misses, passed, confidence)
    alarm_rate = _rate(false_alarms, judged_safe, confidence)
    return BandFit(
        doc_class=key[0],
        doc_subclass=key[1],
        low=fitting.band.low,
        high=fitting.band.high,
        basis=fitting.basis,
        fitted_on=fitted_on,
        n=n,
        unscorable=len(unscorable),
        unscorable_reviewed=sum(_reviewed(item, fitting.band) for item in unscorable),
        archived=archived,
        judged=judged,
        judge_passed=passed,
        reviewed=reviewed,
        wrong=wrong,
        missed_key_fields=missed,
        missed_archives=missed_archives,
        judge_misses=misses,
        judge_false_alarms=false_alarms,
        judged_safe=judged_safe,
        mean_cost=float(sum(cost_terms, Fraction(0)) / n) if n else None,
        mean_spend_usd=math.fsum(spend) / n if n else None,
        wrong_rate=wrong_rate[0],
        wrong_rate_upper=wrong_rate[1],
        missed_rate=missed_rate[0],
        missed_rate_upper=missed_rate[1],
        review_rate=review_rate[0],
        review_rate_upper=review_rate[1],
        judge_share=judge_share[0],
        judge_share_upper=judge_share[1],
        judge_miss_rate=miss_rate[0],
        judge_miss_rate_upper=miss_rate[1],
        judge_false_alarm_rate=alarm_rate[0],
        judge_false_alarm_rate_upper=alarm_rate[1],
        gate_passes=fitting.gate_passes,
        gate_misses=fitting.gate_misses,
        gate_miss_rate_upper=fitting.gate_upper,
        own_gate_passes=own_gate[0],
        own_gate_misses=own_gate[1],
        auroc=fitting.signal.auroc,
        auroc_lower=fitting.signal.auroc_lower,
        positives=fitting.signal.positives,
        negatives=fitting.signal.negatives,
        aurc=fitting.signal.aurc,
        aurc_optimal=fitting.signal.aurc_optimal,
        ceiling_breached=reviewed > ceiling * n,
    )


def _check_rows(rows: Sequence[FitRow]) -> None:
    seen: set[str] = set()
    for row in rows:
        if row.doc_id in seen:
            raise ValueError(f"document {row.doc_id} has more than one row")
        seen.add(row.doc_id)
        _check_judge(row)


def cross_fit_band(
    rows: Sequence[FitRow],
    costs: Costs,
    *,
    folds: int,
    seed: int,
    confidence: float,
    min_documents: int,
    signal_min_auroc_lower: float,
    review_ceiling_share: float,
    judge_max_miss_rate_upper: float,
    class_pool: bool,
) -> list[BandFit]:
    """Fit a band per (class, subclass) and report its outcome out of fold, sorted by class and
    subclass. Every argument is required, so no decision rests on a library default. Two rows
    with one document id, and a row without its subclass or judge fields, are refused."""
    return cross_fit_band_with_actions(
        rows,
        costs,
        folds=folds,
        seed=seed,
        confidence=confidence,
        min_documents=min_documents,
        signal_min_auroc_lower=signal_min_auroc_lower,
        review_ceiling_share=review_ceiling_share,
        judge_max_miss_rate_upper=judge_max_miss_rate_upper,
        class_pool=class_pool,
    )[0]


def cross_fit_band_with_actions(
    rows: Sequence[FitRow],
    costs: Costs,
    *,
    folds: int,
    seed: int,
    confidence: float,
    min_documents: int,
    signal_min_auroc_lower: float,
    review_ceiling_share: float,
    judge_max_miss_rate_upper: float,
    class_pool: bool,
) -> tuple[list[BandFit], dict[str, Action]]:
    """:func:`cross_fit_band`, plus each row's action by document id: out of fold for a scorable
    row, by its subclass's final band for an unscorable one (which still passes the decision
    point). The fit's projections count reviews, judge calls and spend from it."""
    if isinstance(folds, bool) or not isinstance(folds, int) or folds < 2:
        raise ValueError(f"folds must be an integer of at least 2; got {folds!r}")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError(f"seed must be an integer; got {seed!r}")
    if not isinstance(class_pool, bool):
        raise ValueError(f"class_pool must be true or false; got {class_pool!r}")
    min_documents = validate_count(min_documents, "min_documents")
    confidence = validate_confidence(confidence)
    bar = _finite_real(judge_max_miss_rate_upper, "judge_max_miss_rate_upper")
    if not 0.0 <= bar <= 1.0:
        raise ValueError(f"judge_max_miss_rate_upper must be in [0, 1]; got {judge_max_miss_rate_upper!r}")
    signal_min = _finite_real(signal_min_auroc_lower, "signal_min_auroc_lower")
    if not 0.0 <= signal_min <= 1.0:
        raise ValueError(f"signal_min_auroc_lower must be in [0, 1]; got {signal_min_auroc_lower!r}")
    ceiling = _check_ceiling(review_ceiling_share)
    _check_costs(costs)
    _check_rows(rows)
    scorable = sorted((row for row in rows if row.scorable), key=lambda row: row.doc_id)
    settings = _Settings(
        folds=folds,
        seed=seed,
        fold_of=_deal(scorable, seed, folds),
        costs=costs,
        confidence=confidence,
        signal_min=signal_min,
        bar=bar,
    )
    keys = sorted({(row.doc_class, str(row.doc_subclass)) for row in rows})
    own_rows: dict[tuple[str, str], list[FitRow]] = {key: [] for key in keys}
    class_rows: dict[str, list[FitRow]] = {}
    for row in scorable:
        own_rows[(row.doc_class, str(row.doc_subclass))].append(row)
        class_rows.setdefault(row.doc_class, []).append(row)
    unscorable_rows: dict[tuple[str, str], list[FitRow]] = {}
    for row in rows:
        if not row.scorable:
            unscorable_rows.setdefault((row.doc_class, str(row.doc_subclass)), []).append(row)
    actions: dict[str, Action] = {}
    pools: dict[str, _Fitting | None] = {}
    pools_free: dict[str, _Fitting] = {}
    out: list[BandFit] = []
    for key in keys:
        own = own_rows[key]
        fitted_on: Literal["subclass", "class"] | None = None
        if not any(not row.archive_wrong for row in own):
            # No correct archive at any band (or no scorable row): nothing to rank.
            fitting = _Fitting("review_all", Band(None, None), None, _signal(own, confidence))
        elif len(own) >= min_documents:
            fitting, fitted_on = _fit_on(own, "fitted", settings), "subclass"
        else:
            # Never another class's rows: the pool is this subclass's own primary class.
            pool = class_rows.get(key[0], [])
            if key[0] not in pools:
                pools[key[0]] = (
                    _fit_on(pool, "class_pooled", settings)
                    if class_pool and len(pool) >= min_documents
                    else None
                )
            pooled = pools[key[0]]
            if pooled is None:
                fitting = _Fitting("too_few", Band(None, None), None, _signal(own, confidence))
            else:
                fitting, fitted_on = pooled, "class"
                if pooled.basis == "class_pooled" and _contradicts(own, pooled, settings):
                    # The pool proves the bar, but this subclass's own passes miss too often.
                    if key[0] not in pools_free:
                        pools_free[key[0]] = _judge_free(pooled, "judge_unreliable", pool, settings)
                    fitting = pools_free[key[0]]
        unscorable = unscorable_rows.get(key, [])
        out.append(_band_fit(key, own, unscorable, fitting, fitted_on, settings, ceiling, actions))
        for item in unscorable:
            actions[item.doc_id] = action(item, fitting.band)
    return out, actions


@dataclass(frozen=True)
class JudgeQuality:
    """The judge's own error rates on one class's scorable rows, whatever the band.

    ``misses`` are unsafe documents among its ``passes``; ``false_alarms`` are safe documents it
    flags, out of ``safe``. Rates carry one-sided Clopper-Pearson upper bounds.
    """

    doc_class: str
    n: int
    passes: int
    misses: int
    miss_rate: float | None
    miss_rate_upper: float | None
    safe: int
    false_alarms: int
    false_alarm_rate: float | None
    false_alarm_rate_upper: float | None


def judge_quality(rows: Sequence[FitRow], *, confidence: float) -> list[JudgeQuality]:
    """Per class, sorted, the judge's miss rate per pass and false-alarm rate per safe document
    over every scorable row."""
    confidence = validate_confidence(confidence)
    _check_rows(rows)
    by_class: dict[str, list[FitRow]] = {}
    for row in rows:
        if row.scorable:
            by_class.setdefault(row.doc_class, []).append(row)
    out: list[JudgeQuality] = []
    for name in sorted({row.doc_class for row in rows}):
        mine = by_class.get(name, [])
        passes = sum(1 for row in mine if row.judge_pass)
        misses = sum(1 for row in mine if row.judge_pass and _unsafe(row))
        safe = sum(1 for row in mine if _safe_to_archive(row))
        alarms = sum(1 for row in mine if not row.judge_pass and _safe_to_archive(row))
        miss_rate, alarm_rate = _rate(misses, passes, confidence), _rate(alarms, safe, confidence)
        out.append(JudgeQuality(name, len(mine), passes, misses, *miss_rate, safe, alarms, *alarm_rate))
    return out


def sweep_band(
    rows: Sequence[FitRow],
    costs: Costs,
    sweeps: Mapping[str, Sequence[float]],
    *,
    folds: int,
    seed: int,
    confidence: float,
    min_documents: int,
    signal_min_auroc_lower: float,
    review_ceiling_share: float,
    judge_max_miss_rate_upper: float,
    class_pool: bool,
) -> dict[str, list[tuple[float, list[BandFit]]]]:
    """For each named cost and each of its values, the band cross-fit with only that cost
    changed. Keyed by cost name, each value in the order given; an unknown cost is refused."""
    unknown = sorted(set(sweeps) - set(COST_NAMES))
    if unknown:
        raise ValueError(f"unknown cost in a sweep: {', '.join(unknown)}")
    return {
        name: [
            (
                value,
                cross_fit_band(
                    rows,
                    dataclasses.replace(costs, **{name: value}),
                    folds=folds,
                    seed=seed,
                    confidence=confidence,
                    min_documents=min_documents,
                    signal_min_auroc_lower=signal_min_auroc_lower,
                    review_ceiling_share=review_ceiling_share,
                    judge_max_miss_rate_upper=judge_max_miss_rate_upper,
                    class_pool=class_pool,
                ),
            )
            for value in sweeps[name]
        ]
        for name in sorted(sweeps)
    }
