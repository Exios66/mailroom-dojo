"""Where a document's route (archived or sent to review) and its review causes sit in the record.

The record is domain-free (R4): route values are data. :class:`RouteSelectors` names, as data,
the decision key that holds the route, which of its values mean "archived" and which "review",
and the key that holds the review causes, so another lineage is a new selector value, never a
branch in code. :data:`LEGACY_ROUTES` matches the record importer's shape for a sandbox run
(``mailroom_record.importer.sandbox_run``): the item event's ``decision`` holds ``stage``
(``archived``, ``review`` or ``error``) and ``review_causes`` (a list of tokens).

:func:`read_route` reads the same final event as :func:`~mailroom_dojo.runs.read_outcome` (the
highest-``seq`` event whose node and kind the outcome selectors name). Its route is ``archive``,
``review``, ``unmapped`` (a value the selectors do not name, or not a string) or ``none`` (no
final event). Review causes keep only short tokens, in record order without repeats; the
importer stores free text as a ``{"sha256", "chars"}`` object, which is dropped, so no free text
is ever read.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from ..runs.outcomes import OutcomeSelectors
from ..runs.record_reader import Event

__all__ = ["LEGACY_ROUTES", "ROUTES", "Route", "RouteSelectors", "read_route"]

#: Every route :func:`read_route` returns.
ROUTES: tuple[str, ...] = ("archive", "review", "unmapped", "none")

_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}")


@dataclass(frozen=True)
class RouteSelectors:
    """The decision keys and values that carry a document's route (see the module doc)."""

    route_key: str
    archive_values: tuple[str, ...]
    review_values: tuple[str, ...]
    causes_key: str

    def __post_init__(self) -> None:
        for name in ("archive_values", "review_values"):
            value = getattr(self, name)
            if not isinstance(value, tuple) or not value or not all(isinstance(item, str) for item in value):
                raise TypeError(f"RouteSelectors.{name} must be a non-empty tuple of strings")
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
        }


#: The record importer's shape for a sandbox run.
LEGACY_ROUTES = RouteSelectors(
    route_key="stage", archive_values=("archived",), review_values=("review",), causes_key="review_causes"
)


@dataclass(frozen=True)
class Route:
    """A document's route (one of :data:`ROUTES`) and its review causes (tokens)."""

    route: str
    causes: tuple[str, ...] = ()


def _causes(raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, list):
        return ()
    kept: list[str] = []
    for item in raw:
        if isinstance(item, str) and _TOKEN.fullmatch(item) and item not in kept:
            kept.append(item)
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
    causes = _causes(decision.get(routes.causes_key))
    if isinstance(value, str) and value in routes.archive_values:
        return Route("archive", causes)
    if isinstance(value, str) and value in routes.review_values:
        return Route("review", causes)
    return Route("unmapped", causes)
