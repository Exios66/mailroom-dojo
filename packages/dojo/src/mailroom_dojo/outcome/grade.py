"""One document's outcome on one label slice: correct, review, unscorable, wrong or crash.

:func:`grade_document` takes a scored document's result from the scorecard
(:class:`~mailroom_dojo.runs.DocumentResult`: its bucket, outcome state, classes and per-field
scores with their tiers), its :class:`~.routes.Route` and the :class:`~.bars.OutcomeBars`, and
applies these rules in order (the sandbox archive gate's outcomes, master design "Document
outcome"; the order is this module's, see the score changelog):

1. **crash**: the final event is an error (cause ``mechanism:crashed``), there is none
   (``mechanism:no_final_event``), or the route value is one the selectors do not name
   (``mechanism:unmapped_route``);
2. **review**: the route is review; the cause is ``review:<first recorded review cause>``, or
   ``review:unstated`` when none was recorded;
3. the route is archive. Only the fields labelled on this slice count (trusted: gold and ground
   truth; silver: silver; ADR-0026, never pooled):

   - **unscorable** when fewer than ``min_labelled_fields`` are labelled on the slice
     (``labels:too_few_fields``): the labels cannot judge it, so no verdict rests on them;
   - when the predicted class is not the labelled class (an unread class included), the
     archive is **wrong** (``classification:wrong_class``; owner ruling of 2026-12-07: the
     outcomes and the archive gate count a misfiled archive in ``wrong_archive_rate``, which
     narrows the 2026-12-06 ruling on #48 for outcomes only). The verdict also rests on the class
     label, so on its tier (``class_tier``). While that tier is unpublished (None) the document
     is wrong on every slice, its ``tiers`` are the slice's field tiers alone (no tier is claimed
     for the class label) and it is flagged ``class_tier_unpublished``. Once the tier is
     published it is wrong on that tier's own slice, its ``tiers`` naming the class label's tier
     with the field tiers, and **unscorable** on the other slice
     (``classification:tier_off_slice``), so no slice's count rests on another slice's label;
   - **wrong** when the document score (the mean of its field scores on the slice) is below the
     quality bar. The cause separates format from capability (the old
     ``classify_extraction_failure``): ``format:contract`` when the stage contract zeroed the
     output, ``format:no_extraction`` when there was no extraction, else
     ``capability:below_bar``;
   - **correct** otherwise: a score at the bar is correct.

The utility is the outcome's registry weight; a correct archive earns that weight times its
document score. No label value is read: the field labels only through the scorecard's field
scores and tiers, and the class label only as the scorecard's labelled class compared with the
predicted one, judged at ``class_tier``. A class match is not checked against the tier: the
document is then graded on its field labels alone.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from ..runs.scorecard import DocumentResult
from ..values.summation import compensated_sum
from .bars import OutcomeBars
from .routes import Route

__all__ = ["GRADED_BUCKETS", "SLICE_TIERS", "DocumentOutcome", "grade_document"]

#: The scorecard buckets a document must be in to be graded: the scored ones.
GRADED_BUCKETS: tuple[str, ...] = (
    "scored",
    "scored_zero_output_error",
    "scored_zero_output_missing",
    "scored_zero_by_contract",
)

#: The tiers each label slice reads (ADR-0026).
SLICE_TIERS: Mapping[str, frozenset[str]] = MappingProxyType(
    {"trusted": frozenset({"gold", "ground_truth"}), "silver": frozenset({"silver"})}
)

_FORMAT_CAUSES: Mapping[str, str] = MappingProxyType(
    {"scored_zero_by_contract": "format:contract", "scored_zero_output_missing": "format:no_extraction"}
)


@dataclass(frozen=True)
class DocumentOutcome:
    """One document's outcome on one slice: tokens and numbers only.

    ``score`` is the document score on the slice (None when it has no labelled field there);
    ``fields`` counts its labelled fields on the slice and ``tiers`` names their tiers (and the
    class label's tier when a published one judged the verdict). ``class_tier_unpublished`` is
    True when the verdict also rests on a class label whose tier is not published yet (a class
    mismatch graded wrong while ``CLASS_LABEL_TIER`` is None).
    """

    doc_id: str
    doc_class: str
    slice: str
    outcome: str
    cause: str | None
    utility: float
    score: float | None
    fields: int
    tiers: frozenset[str]
    class_tier_unpublished: bool = False

    @property
    def scorable_archive(self) -> bool:
        """An archive the labels on this slice judged: correct or wrong, not crash."""
        return self.outcome in ("correct", "wrong")

    def to_dict(self) -> dict[str, object]:
        """A plain dict for JSON output (the score and utility unrounded)."""
        return {
            "doc_id": self.doc_id,
            "doc_class": self.doc_class,
            "slice": self.slice,
            "outcome": self.outcome,
            "cause": self.cause,
            "utility": self.utility,
            "score": self.score,
            "fields": self.fields,
            "tiers": sorted(self.tiers),
            "class_tier_unpublished": self.class_tier_unpublished,
        }


def grade_document(
    result: DocumentResult,
    route: Route,
    bars: OutcomeBars,
    slice_: str,
    *,
    class_tier: str | None = None,
) -> DocumentOutcome:
    """The outcome of one scored document on ``slice_`` (see the module doc for the rules).

    ``class_tier`` is the tier of the class label (None: not published, the default);
    :func:`~.gate.grade_run` passes the one ``score_run`` reads.
    """
    if result.bucket not in GRADED_BUCKETS:
        raise ValueError(f"{result.doc_id}: bucket {result.bucket!r} is not graded")
    if slice_ not in SLICE_TIERS:
        raise ValueError(f"slice must be one of {', '.join(SLICE_TIERS)}, not {slice_!r}")
    if class_tier is not None and not any(class_tier in tiers for tiers in SLICE_TIERS.values()):
        raise ValueError(f"class_tier must be None or a label tier, not {class_tier!r}")
    on_slice = [(score, tier) for _, score, tier in result.fields if tier in SLICE_TIERS[slice_]]
    tiers = frozenset(tier for _, tier in on_slice)
    score = compensated_sum([value for value, _ in on_slice]) / len(on_slice) if on_slice else None

    def done(
        outcome: str, cause: str | None, extra_tier: str | None = None, *, unpublished: bool = False
    ) -> DocumentOutcome:
        weight = bars.utility[outcome]
        utility = weight * score if outcome == "correct" and score is not None else weight
        return DocumentOutcome(
            doc_id=result.doc_id,
            doc_class=result.true_class or "",
            slice=slice_,
            outcome=outcome,
            cause=cause,
            utility=utility,
            score=score,
            fields=len(on_slice),
            tiers=tiers if extra_tier is None else tiers | {extra_tier},
            class_tier_unpublished=unpublished,
        )

    if result.outcome == "error":
        return done("crash", "mechanism:crashed")
    if result.outcome == "no_final_event" or route.route == "none":
        return done("crash", "mechanism:no_final_event")
    if route.route == "review":
        return done("review", f"review:{route.causes[0]}" if route.causes else "review:unstated")
    if route.route != "archive":
        return done("crash", "mechanism:unmapped_route")
    if len(on_slice) < bars.min_labelled_fields:
        return done("unscorable", "labels:too_few_fields")
    if result.predicted_class != result.true_class:
        if class_tier is None:
            return done("wrong", "classification:wrong_class", unpublished=True)
        if class_tier not in SLICE_TIERS[slice_]:
            return done("unscorable", "classification:tier_off_slice")
        return done("wrong", "classification:wrong_class", class_tier)
    assert score is not None  # at least min_labelled_fields >= 1 fields are on the slice
    if score < bars.quality_bar:
        return done("wrong", _FORMAT_CAUSES.get(result.bucket, "capability:below_bar"))
    return done("correct", None)
