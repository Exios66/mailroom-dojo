"""The review desk's cause catalog agrees with the review cause families, both ways.

Guards the conflicts the reviews found while the families were built: a cause the desk queues for
a person must count as a review and be one a production policy may park on; a cause the desk
refuses (a provider outage, which makes a document wait, R1) must not count as a review; and a
counted cause the desk cannot queue yet is a named, listed gap, never a silent one.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from mailroom_desk.policy import OUTAGE_TOKENS  # type: ignore[import-untyped]
from mailroom_dictionaries import load_dictionary

CATALOG = Path(__file__).resolve().parent.parent / "config" / "review" / "default.yaml"

#: Counted, routable causes the desk catalog does not list yet. The desk refuses them
#: (``UnknownCause``) until a desk change gives each a priority and an SLA, an owner's choice
#: (docs/plans/2026-12-04-predecessor-lessons-design.md, L1). Remove a cause here when the
#: catalog gains it; adding one needs the same note.
DESK_GAPS = {"low_extraction_confidence", "parse_error", "guardrail"}


def _flags(cause: str) -> tuple[bool, bool]:
    family = load_dictionary("review_causes").get(cause).attributes["family"]  # type: ignore[union-attr]
    attributes = load_dictionary("review_cause_families").get(family).attributes  # type: ignore[union-attr]
    return attributes["counts_as_review"], attributes["production_route"]


def _queued() -> set[str]:
    catalog = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    return {row["token"] for row in catalog["causes"]}


def test_every_cause_the_desk_queues_counts_as_a_review() -> None:
    queued = _queued() & set(load_dictionary("review_causes"))
    assert len(queued) >= 20, sorted(queued)
    wrong = {cause: _flags(cause) for cause in sorted(queued) if _flags(cause) != (True, True)}
    assert not wrong, f"the desk queues these causes, but their family does not count them: {wrong}"


def test_every_counted_cause_is_queued_by_the_desk_or_a_named_gap() -> None:
    counted = {cause for cause in load_dictionary("review_causes") if _flags(cause) == (True, True)}
    assert counted - _queued() == DESK_GAPS
    assert counted >= DESK_GAPS  # a gap cause cannot quietly stop counting


def test_a_cause_the_desk_refuses_is_not_a_review() -> None:
    refused = OUTAGE_TOKENS & set(load_dictionary("review_causes"))
    assert refused, "the desk's outage tokens should include a review cause"
    for cause in sorted(refused):
        assert _flags(cause)[0] is False, cause
