"""Where the intake classifier and the sorter disagree on a document's class (issue #79).

The classifier runs after the sorter as an independent second opinion; it is never shown to
the sorter. The classifier's class is the class holding the most of its probability
(a subclass model's ``class/subclass`` labels are summed by class, so a class split across
sibling subclasses still counts as certain). A document is *flagged* when that class differs
from the sorter's and its mass is at least ``min_confidence``. The temperature is fitted at
the model's own label level, so for a class model the mass is a calibrated probability; for a
subclass model it is a sum of calibrated subclass probabilities, and the floor is a ranking
threshold, not a calibrated class-level claim. With labels, the
report also says what the flags would have done: sorter errors caught, false alarms (a right
sorter answer flagged) and silent misses (both wrong and agreeing, which no cross-check can
see). Pure: mappings by document id in, a frozen report out.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..statistics.bootstrap import wilson_ci
from .diagnostics import class_of
from .model import Prediction

__all__ = ["DisagreementReport", "class_vote", "disagreement_report"]


def class_vote(prediction: Prediction) -> tuple[str, float]:
    """The class with the most probability mass in ``prediction.ranked``, and that mass.
    Ties go to the class of the higher-ranked label."""
    mass: dict[str, float] = {}
    for label, probability in prediction.ranked:
        key = class_of(label)
        mass[key] = mass.get(key, 0.0) + probability
    best = max(mass, key=lambda key: mass[key])  # dict order is rank order, so ties keep the first
    return best, mass[best]


def _rate(count: int, n: int) -> dict[str, Any]:
    interval = wilson_ci(count / n, n) if n else None
    return {
        "count": count,
        "n": n,
        "rate": round(count / n, 6) if n else None,
        "ci": None if interval is None else [interval.lo, interval.hi],
    }


@dataclass(frozen=True)
class DisagreementReport:
    """Counts over the paired documents; ``flagged_ids`` is sorted. Label-based counts are
    ``None`` when no labels were given."""

    n: int
    unpaired: int
    min_confidence: float
    agreed: int
    disagreed: int
    flagged: int
    flagged_ids: tuple[str, ...]
    labelled: int | None
    sorter_errors: int | None
    errors_flagged: int | None
    false_alarms: int | None
    silent_misses: int | None

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "n": self.n,
            "unpaired": self.unpaired,
            "min_confidence": self.min_confidence,
            "agreement": _rate(self.agreed, self.n),
            "flag_rate": _rate(self.flagged, self.n),
            "flagged_ids": list(self.flagged_ids),
        }
        if self.labelled is not None:
            assert self.sorter_errors is not None and self.errors_flagged is not None
            assert self.false_alarms is not None and self.silent_misses is not None
            right = self.labelled - self.sorter_errors
            result["labelled"] = {
                "n": self.labelled,
                "sorter_accuracy": _rate(right, self.labelled),
                "errors_caught": _rate(self.errors_flagged, self.sorter_errors),
                "false_alarms": _rate(self.false_alarms, right),
                "flag_precision": _rate(self.errors_flagged, self.errors_flagged + self.false_alarms),
                "silent_misses": _rate(self.silent_misses, self.labelled),
            }
        return result


def disagreement_report(
    classifier: Mapping[str, Prediction],
    sorter: Mapping[str, str],
    truth: Mapping[str, str] | None = None,
    *,
    min_confidence: float = 0.0,
    allow_unpaired: bool = False,
) -> DisagreementReport:
    """Compare the classifier's class with the sorter's class, document by document.

    Documents are paired by id. A document in one mapping only is refused (``ValueError``)
    unless ``allow_unpaired``, when it is left out and counted in ``unpaired``. A subclass
    prediction (``class/subclass``) is compared by its class. With ``truth`` (true class per id),
    every paired document must have a label.
    """
    if (
        isinstance(min_confidence, bool)
        or not math.isfinite(min_confidence)
        or not 0.0 <= min_confidence <= 1.0
    ):
        raise ValueError("min_confidence must be a number in [0, 1]")
    paired = sorted(set(classifier) & set(sorter))
    unpaired = len(set(classifier) ^ set(sorter))
    if unpaired and not allow_unpaired:
        raise ValueError(f"{unpaired} documents are in only one of the classifier and sorter inputs")
    if not paired:
        raise ValueError("no document is in both the classifier and the sorter inputs")
    if truth is not None:
        missing = [doc_id for doc_id in paired if doc_id not in truth]
        if missing:
            raise ValueError(f"{len(missing)} paired documents have no label")
    agreed = 0
    flagged: list[str] = []
    errors = caught = alarms = silent = 0
    for doc_id in paired:
        guess, mass = class_vote(classifier[doc_id])
        answer = class_of(sorter[doc_id])
        agrees = guess == answer
        agreed += agrees
        flag = not agrees and mass >= min_confidence
        if flag:
            flagged.append(doc_id)
        if truth is not None:
            true_class = class_of(truth[doc_id])
            if answer != true_class:
                errors += 1
                caught += flag
                silent += agrees
            else:
                alarms += flag
    labelled = None if truth is None else len(paired)
    return DisagreementReport(
        n=len(paired),
        unpaired=unpaired,
        min_confidence=float(min_confidence),
        agreed=agreed,
        disagreed=len(paired) - agreed,
        flagged=len(flagged),
        flagged_ids=tuple(flagged),
        labelled=labelled,
        sorter_errors=None if truth is None else errors,
        errors_flagged=None if truth is None else caught,
        false_alarms=None if truth is None else alarms,
        silent_misses=None if truth is None else silent,
    )
