"""Where a document's route (archived or sent to review) and its review causes sit in the record.

The record is domain-free (R4): route values are data. :class:`RouteSelectors` names, as data,
the decision key that holds the route, which of its values mean "archived" and which "review",
the key that holds the review causes, and the closed vocabulary of cause tokens a report may
carry, so another lineage is a new selector value, never a branch in code.
:data:`LEGACY_ROUTES` matches the record importer's shape for a sandbox run
(``mailroom_record.importer.sandbox_run``): the item event's ``decision`` holds ``stage``
(``archived``, ``review`` or ``error``) and ``review_causes`` (a list of tokens), and its
vocabulary is the keys of the dictionaries package's ``review_causes`` data (a test checks that
the two agree; the Dojo does not import that package).

:func:`read_route` reads the same final event as :func:`~mailroom_dojo.runs.read_outcome` (the
highest-``seq`` event whose node and kind the outcome selectors name). Its route is ``archive``,
``review``, ``unmapped`` (a value the selectors do not name, or not a string) or ``none`` (no
final event). Review causes are kept in record order without repeats: a string the vocabulary
names is kept as it is, any other string becomes :data:`UNLISTED_CAUSE`, and anything else (the
importer stores free text as a ``{"sha256", "chars"}`` object) is dropped. So a cause string
outside the vocabulary (a name, a host, free text) is never copied into a report; what the
vocabulary itself holds is the selectors' responsibility.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from ..runs.outcomes import OutcomeSelectors
from ..runs.record_reader import Event

__all__ = ["LEGACY_ROUTES", "ROUTES", "UNLISTED_CAUSE", "Route", "RouteSelectors", "read_route"]

#: Every route :func:`read_route` returns.
ROUTES: tuple[str, ...] = ("archive", "review", "unmapped", "none")

#: The fixed token a review cause outside the selectors' vocabulary is read as.
UNLISTED_CAUSE = "unlisted"


@dataclass(frozen=True)
class RouteSelectors:
    """The decision keys and values that carry a document's route (see the module doc)."""

    route_key: str
    archive_values: tuple[str, ...]
    review_values: tuple[str, ...]
    causes_key: str
    cause_vocabulary: tuple[str, ...]

    def __post_init__(self) -> None:
        for name in ("archive_values", "review_values", "cause_vocabulary"):
            value = getattr(self, name)
            if not isinstance(value, tuple) or not value or not all(isinstance(item, str) for item in value):
                raise TypeError(f"RouteSelectors.{name} must be a non-empty tuple of strings")
        if UNLISTED_CAUSE in self.cause_vocabulary:
            raise ValueError(
                f"{UNLISTED_CAUSE!r} is the token for a cause outside the vocabulary, not a cause"
            )
        for name in ("route_key", "causes_key"):
            if not isinstance(getattr(self, name), str) or not getattr(self, name):
                raise TypeError(f"RouteSelectors.{name} must be a non-empty string")
        overlap = set(self.archive_values) & set(self.review_values)
        if overlap:
            raise ValueError(f"a route value cannot mean both archive and review: {sorted(overlap)}")

    def to_dict(self) -> dict[str, Any]:
        """A plain dict for the report's provenance (value sets sorted, without repeats)."""
        return {
            "route_key": self.route_key,
            "archive_values": sorted(set(self.archive_values)),
            "review_values": sorted(set(self.review_values)),
            "causes_key": self.causes_key,
            "cause_vocabulary": sorted(set(self.cause_vocabulary)),
        }


#: The record importer's shape for a sandbox run; the vocabulary is the ``review_causes`` keys of
#: ``mailroom_dictionaries`` (data/review_causes.yaml, version 2).
LEGACY_ROUTES = RouteSelectors(
    route_key="stage",
    archive_values=("archived",),
    review_values=("review",),
    causes_key="review_causes",
    cause_vocabulary=(
        "class_miss",
        "subclass_miss",
        "extraction_miss",
        "judge_miss",
        "judge_partial",
        "schema_invalid",
        "guardrail",
        "parse_error",
        "reporting_incomplete",
        "needs_judge_review",
        "hollow_extraction",
        "sorter_low_confidence",
        "reviewer_unavailable",
        "reviewer_no_text",
        "reviewer_ineligible_label",
        "reviewer_disagreement",
        "reviewer_low_confidence",
        "transient_exhausted",
        "boss_conflict",
        "arbiter_escalated",
        "classification_arbiter_escalated",
        "unknown_class",
        "empty_document",
        "unsupported_extraction",
        "low_extraction_confidence",
        "judge_incomplete",
        "judge_error",
        "retries_exhausted",
        "chunk_failed",
        "out_of_vocabulary",
    ),
)


@dataclass(frozen=True)
class Route:
    """A document's route (one of :data:`ROUTES`) and its review causes (tokens)."""

    route: str
    causes: tuple[str, ...] = ()


def _causes(raw: Any, vocabulary: frozenset[str]) -> tuple[str, ...]:
    if not isinstance(raw, list):
        return ()
    kept: dict[str, None] = {}  # insertion-ordered, so repeats are dropped in linear time
    for item in raw:
        if isinstance(item, str):
            kept.setdefault(item if item in vocabulary else UNLISTED_CAUSE, None)
    return tuple(kept)


def read_route(events: Iterable[Event], outcome: OutcomeSelectors, routes: RouteSelectors) -> Route:
    """The route of one document's events (see the module doc)."""
    finals = [
        event for event in events if event.node in outcome.final_nodes and event.kind in outcome.final_kinds
    ]
    if not finals:
        return Route("none")
    final = max(finals, key=lambda event: event.seq)
    decision = final.decision if isinstance(final.decision, dict) else {}
    value = decision.get(routes.route_key)
    causes = _causes(decision.get(routes.causes_key), frozenset(routes.cause_vocabulary))
    if isinstance(value, str) and value in routes.archive_values:
        return Route("archive", causes)
    if isinstance(value, str) and value in routes.review_values:
        return Route("review", causes)
    return Route("unmapped", causes)
