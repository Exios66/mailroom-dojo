"""What a parked document counts as, from all of its review causes.

The families in ``review_cause_families`` are per cause; a parked document usually carries
several. This module is the one rule that turns a document's cause list into one disposition,
so every reader (the Dojo's review rate, the desk, the engine) counts the same way:

1. ``error``: any cause of the ``operational`` family. An outage that also left an empty
   extraction (``transient_exhausted`` with ``hollow_extraction``) is an error row, not a review.
2. ``review``: otherwise, any cause whose family counts as a review, or a composite
   ``decision_point:<slot>:<cause>`` token (a park a policy's decision slot chose).
3. ``oracle_only``: every cause reads the labels. Never dropped: it is its own visible row, so a
   label-reading cause cannot hide a park (the predecessor added ``sorter_low_confidence`` only
   when no other cause was present, so a ``class_miss`` could stand alone).

An unknown cause token is refused, never guessed. Design:
``docs/plans/2026-12-04-predecessor-lessons-design.md``, section 3, L1.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

from mailroom_dictionaries.dictionary import DictionarySet, VocabularyError, shipped_dictionaries

__all__ = ["DECISION_POINT_PREFIX", "Disposition", "park_disposition"]

Disposition = Literal["error", "review", "oracle_only"]

#: Prefix of the composite cause a decision slot adds (``decision_point:<slot>:<cause>``).
DECISION_POINT_PREFIX = "decision_point:"


def park_disposition(causes: Iterable[str], dictionaries: DictionarySet | None = None) -> Disposition:
    """The disposition of one parked document from its cause tokens (see the module docstring).

    Raises :class:`ValueError` for an empty list (every park carries a cause) and
    :class:`VocabularyError` for a token that is neither a review cause nor a decision point.
    """
    members = dictionaries if dictionaries is not None else shipped_dictionaries()
    review_causes = members["review_causes"]
    families = members["review_cause_families"]
    tokens = list(causes)
    if not tokens:
        raise ValueError("a parked document carries at least one review cause; got none")
    kinds: set[str] = set()
    for token in tokens:
        if token.startswith(DECISION_POINT_PREFIX):
            kinds.add("review")
            continue
        entry = review_causes.get(token)
        if entry is None or token not in review_causes:
            raise VocabularyError(f"unknown review cause {token[:80]!r}", known=list(review_causes.keys()))
        family = families.get(entry.attributes["family"])
        if family is None:  # pragma: no cover - the set check refuses this at load
            raise VocabularyError(f"review cause {token!r} names an unknown family")
        if family.key == "operational":
            kinds.add("error")
        elif family.attributes["counts_as_review"]:
            kinds.add("review")
        else:
            kinds.add("oracle")
    if "error" in kinds:
        return "error"
    if "review" in kinds:
        return "review"
    return "oracle_only"
