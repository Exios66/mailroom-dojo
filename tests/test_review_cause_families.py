"""The review desk's cause catalog agrees with the review cause families.

Guards the conflict a review found while the families were built: a cause the desk queues for a
person must count as a review and be one a production policy may park on, and a cause the desk
refuses (a provider outage, which makes a document wait, R1) must not count as a review.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from mailroom_dictionaries import load_dictionary

CATALOG = Path(__file__).resolve().parent.parent / "config" / "review" / "default.yaml"

#: The causes the desk loader refuses (config/review/default.yaml, header comment).
DESK_REFUSES = {"transient_exhausted"}


def _flags(cause: str) -> tuple[bool, bool]:
    family = load_dictionary("review_causes").get(cause).attributes["family"]  # type: ignore[union-attr]
    attributes = load_dictionary("review_cause_families").get(family).attributes  # type: ignore[union-attr]
    return attributes["counts_as_review"], attributes["production_route"]


def test_every_cause_the_desk_queues_counts_as_a_review() -> None:
    catalog = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    causes = load_dictionary("review_causes")
    queued = {row["token"] for row in catalog["causes"]} & set(causes)
    assert len(queued) >= 20, sorted(queued)
    wrong = {cause: _flags(cause) for cause in sorted(queued) if _flags(cause) != (True, True)}
    assert not wrong, f"the desk queues these causes, but their family does not count them: {wrong}"


def test_a_cause_the_desk_refuses_is_not_a_review() -> None:
    for cause in sorted(DESK_REFUSES):
        assert _flags(cause)[0] is False, cause
