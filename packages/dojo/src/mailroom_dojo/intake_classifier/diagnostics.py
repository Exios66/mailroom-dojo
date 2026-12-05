"""How well the intake classifier did on labelled documents: the diagnostics of issue #79.

Accuracy with its Wilson interval, top-k accuracy, calibration (ECE and Brier, raw and
temperature-scaled), the largest confusions, a per-group breakdown (the class of a
``class/subclass`` label by default) and the labels the classifier never saw in training.
Pure: predictions and labels in, a frozen report out. No document text is read or kept.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from ..statistics.bootstrap import wilson_ci
from ..statistics.calibration import brier_score, expected_calibration_error
from .model import Prediction

__all__ = ["Diagnostics", "GroupScore", "class_of", "diagnose"]


def class_of(label: str) -> str:
    """The class part of a ``class/subclass`` label (the label itself when it has no ``/``)."""
    return label.split("/", 1)[0]


@dataclass(frozen=True)
class GroupScore:
    """Correct predictions over documents for one group of true labels."""

    group: str
    correct: int
    total: int

    def to_dict(self) -> dict[str, Any]:
        return {"group": self.group, "correct": self.correct, "total": self.total}


@dataclass(frozen=True)
class Diagnostics:
    """The classifier's scores on one labelled set. Counts first, rates derived from them."""

    n: int
    correct: int
    accuracy: float
    accuracy_ci: tuple[float, float] | None
    top_k: int
    top_k_correct: int
    ece_raw: float | None
    ece_calibrated: float | None
    brier_raw: float | None
    brier_calibrated: float | None
    unseen_label_documents: int
    seen_label_documents: int
    accuracy_on_seen_labels: float | None
    accuracy_on_seen_labels_ci: tuple[float, float] | None
    confusions: tuple[tuple[str, str, int], ...]
    by_group: tuple[GroupScore, ...]
    by_label: tuple[GroupScore, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "n": self.n,
            "correct": self.correct,
            "accuracy": self.accuracy,
            "accuracy_ci": None if self.accuracy_ci is None else list(self.accuracy_ci),
            "top_k": self.top_k,
            "top_k_correct": self.top_k_correct,
            "ece_raw": self.ece_raw,
            "ece_calibrated": self.ece_calibrated,
            "brier_raw": self.brier_raw,
            "brier_calibrated": self.brier_calibrated,
            "unseen_label_documents": self.unseen_label_documents,
            "seen_label_documents": self.seen_label_documents,
            "accuracy_on_seen_labels": self.accuracy_on_seen_labels,
            "accuracy_on_seen_labels_ci": (
                None if self.accuracy_on_seen_labels_ci is None else list(self.accuracy_on_seen_labels_ci)
            ),
            "confusions": [{"expected": e, "predicted": p, "count": c} for e, p, c in self.confusions],
            "by_group": [score.to_dict() for score in self.by_group],
            "by_label": [score.to_dict() for score in self.by_label],
        }


def _scores(keys: Sequence[str], hits: Sequence[bool]) -> tuple[GroupScore, ...]:
    totals: Counter[str] = Counter(keys)
    correct: Counter[str] = Counter(key for key, hit in zip(keys, hits, strict=True) if hit)
    return tuple(GroupScore(key, correct[key], totals[key]) for key in sorted(totals))


def diagnose(
    predictions: Sequence[Prediction],
    truths: Sequence[str],
    trained_labels: Sequence[str],
    *,
    top_k: int = 3,
    confusions: int = 10,
    group_of: Callable[[str], str] = class_of,
) -> Diagnostics:
    """Score ``predictions`` against ``truths`` (same order and length, one or more).

    A true label outside ``trained_labels`` counts as wrong (never a top-1 or top-k hit, even when
    a prediction names it) and is also counted in ``unseen_label_documents``, so the accuracy on
    the labels the classifier could predict is reported beside the headline. Confusions are the
    ``confusions`` largest ``(expected, predicted)`` cells, ties in label order.
    """
    if len(predictions) != len(truths):
        raise ValueError("predictions and truths must have the same length")
    if not predictions:
        raise ValueError("diagnostics need at least one document")
    if top_k < 1 or confusions < 0:
        raise ValueError("top_k must be at least 1 and confusions zero or more")
    known = set(trained_labels)
    hits = [
        truth in known and prediction.label == truth
        for prediction, truth in zip(predictions, truths, strict=True)
    ]
    n, correct = len(hits), sum(hits)
    seen = [hit for hit, truth in zip(hits, truths, strict=True) if truth in known]
    interval = wilson_ci(correct / n, n)
    seen_interval = wilson_ci(sum(seen) / len(seen), len(seen)) if seen else None
    cells = Counter(
        (truth, prediction.label)
        for prediction, truth, hit in zip(predictions, truths, hits, strict=True)
        if not hit
    )
    ranked_cells = sorted(cells.items(), key=lambda item: (-item[1], item[0]))[:confusions]
    return Diagnostics(
        n=n,
        correct=correct,
        accuracy=round(correct / n, 6),
        accuracy_ci=None if interval is None else (interval.lo, interval.hi),
        top_k=top_k,
        top_k_correct=sum(
            t in known and p.in_top(t, top_k) for p, t in zip(predictions, truths, strict=True)
        ),
        ece_raw=expected_calibration_error(
            (p.raw_confidence, h) for p, h in zip(predictions, hits, strict=True)
        ),
        ece_calibrated=expected_calibration_error(
            (p.confidence, h) for p, h in zip(predictions, hits, strict=True)
        ),
        brier_raw=brier_score((p.raw_confidence, h) for p, h in zip(predictions, hits, strict=True)),
        brier_calibrated=brier_score((p.confidence, h) for p, h in zip(predictions, hits, strict=True)),
        unseen_label_documents=n - len(seen),
        seen_label_documents=len(seen),
        accuracy_on_seen_labels=round(sum(seen) / len(seen), 6) if seen else None,
        accuracy_on_seen_labels_ci=None if seen_interval is None else (seen_interval.lo, seen_interval.hi),
        confusions=tuple((expected, predicted, count) for (expected, predicted), count in ranked_cells),
        by_group=_scores([group_of(truth) for truth in truths], hits),
        by_label=_scores(list(truths), hits),
    )
