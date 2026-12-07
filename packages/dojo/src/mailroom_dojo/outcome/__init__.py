"""Document outcomes and the archive gate's numbers (Dojo D6, issue #50).

What happened to each document, not only how well its fields were extracted. From a sealed run
and the :class:`~mailroom_dojo.runs.Scorecard` ``score_run`` gave it, :func:`grade_run` grades
every scored document as correct, review, unscorable, wrong or crash at the quality bar, with a
cause code and a utility (a class mismatch is a wrong archive, flagged while the class label
tier is unpublished), once per label slice (trusted: gold and ground truth; silver; never
pooled, ADR-0026), and reports the review, correct-archive and wrong-archive rates with exact
binomial intervals, the wrong-archive Wilson upper bound and the mean utility, for the run and
per class.

- ``bars.py``: :class:`OutcomeBars`, the quality bar, the scorable-field minimum and the utility
  of each outcome, read from the threshold registry (``measures.outcome.*``), never from code;
- ``routes.py``: :class:`RouteSelectors` and :func:`read_route`, where the route and review
  causes sit in the record and the closed vocabulary of cause tokens (data, like the outcome
  selectors);
- ``grade.py``: :func:`grade_document`, the outcome rules and cause codes;
- ``gate.py``: :func:`grade_run` and its :class:`OutcomeReport`.

Usage::

    card = score_run(run, labels, profile, lineages, table, pins=pins)
    bars = OutcomeBars.from_registry(load_registry("config/thresholds.yaml"))
    report = grade_run(run, card, bars, table)
    report.counts("trusted")        # {"correct": .., "review": .., ...}
    report.headline(table)          # never the silver slice

Not here yet (the follow-up chunk of #50): the behaviour of each oversight step, review volume
per cause family and review hours, and the v1 and slice-100 r2 reproductions.
"""

from .bars import OUTCOMES, REGISTRY_IDS, OutcomeBars
from .gate import OUTCOME_FORMAT, OutcomeReport, OutcomeRow, exact_interval, grade_run
from .grade import GRADED_BUCKETS, SLICE_TIERS, DocumentOutcome, grade_document
from .routes import LEGACY_ROUTES, ROUTES, UNLISTED_CAUSE, Route, RouteSelectors, read_route

__all__ = [
    "GRADED_BUCKETS",
    "LEGACY_ROUTES",
    "OUTCOMES",
    "OUTCOME_FORMAT",
    "REGISTRY_IDS",
    "ROUTES",
    "SLICE_TIERS",
    "UNLISTED_CAUSE",
    "DocumentOutcome",
    "OutcomeBars",
    "OutcomeReport",
    "OutcomeRow",
    "Route",
    "RouteSelectors",
    "exact_interval",
    "grade_document",
    "grade_run",
    "read_route",
]
