"""The one reader of model calls from a sealed run, for every launch path (issue #49, D5).

:func:`read_calls` turns each event of a call kind (``model_call`` by default) in the sealed
prefix into a :class:`ModelCall`, field for field from the record's own event schema
(``mailroom_record.models.Event``): agent, model, prompt id, attempt, ``tokens_in``,
``tokens_out``, ``tokens_cached``, ``latency_ms``, ``price_basis`` and ``cause``. The prompt
hash is the run header's ``prompt_hashes`` entry for the call's prompt id (None when the header
names none). There is one reader, not one per provider: the backend is the run header's
``backend`` label, a column of every row, never a branch here. A field the backend did not
report is None in the record and stays None here; nothing is filled in. The one exception: a
blank agent or model (empty or whitespace, which the record accepts) is read as None, none named.

A call's **completion class** comes from its ``cause`` token through :class:`CallSelectors`,
which are data (like ``OutcomeSelectors``): no cause, or a token in ``normal_causes``, is
``completed``; a token in ``length_finish_causes`` or ``context_overflow_causes`` is that class
(the old ``scorecard_honesty`` constants ``ERROR_CLASS_LENGTH_FINISH`` and
``ERROR_CLASS_CONTEXT_OVERFLOW``, D2 plan); any other token is ``other_error``. A backend whose
finish or error tokens differ is a new selector value, never a code change.

The default selectors map the record's own tokens and the common finish reasons a hosted
router normalises or passes through (OpenRouter's normalised set is ``stop``, ``length``,
``tool_calls``, ``content_filter`` and ``error``; the provider's raw reason may be recorded
instead):

- ``completed``: ``stop``, ``end_turn``, ``stop_sequence``, ``eos``, and the tool-call finishes
  ``tool_calls`` (OpenAI style), ``tool_use`` (Anthropic style) and ``function_call`` (the
  legacy OpenAI form): the model finished its turn by asking for a tool, a normal completion;
- ``length_finish``: ``length_finish``, ``length``, ``max_tokens``;
- ``context_overflow``: ``context_overflow``, ``context_length_exceeded``;
- ``other_error``: everything else, ``content_filter``, ``refusal`` and ``error`` included (a
  filtered, refused or failed call did not complete normally).

Every selector token must be a string that encodes as UTF-8: a lone surrogate could not be
hashed into a card's provenance, so it is refused when the selectors are built (``ValueError``
naming the field).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..runs.record_reader import SealedRun

__all__ = [
    "COMPLETION_CLASSES",
    "DEFAULT_CALL_SELECTORS",
    "CallSelectors",
    "ModelCall",
    "completion_class",
    "read_calls",
]

#: Every completion class, in report order.
COMPLETION_CLASSES: tuple[str, ...] = ("completed", "length_finish", "context_overflow", "other_error")


def encodes_as_utf8(text: str) -> bool:
    """Whether ``text`` encodes as UTF-8 (a lone surrogate does not, and cannot be hashed)."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


@dataclass(frozen=True)
class CallSelectors:
    """Which events are model calls, and which ``cause`` tokens fall in which completion class."""

    call_kinds: tuple[str, ...]
    normal_causes: tuple[str, ...]
    length_finish_causes: tuple[str, ...]
    context_overflow_causes: tuple[str, ...]

    def __post_init__(self) -> None:
        """Refuse a field that is not a tuple of strings, a token that does not encode as UTF-8
        (it could not be hashed), and a token in two classes."""
        seen: set[str] = set()
        for name in ("call_kinds", "normal_causes", "length_finish_causes", "context_overflow_causes"):
            value = getattr(self, name)
            if not isinstance(value, tuple) or not all(isinstance(item, str) for item in value):
                raise TypeError(f"CallSelectors.{name} must be a tuple of strings")
            for item in value:
                if not encodes_as_utf8(item):
                    raise ValueError(f"CallSelectors.{name}: {item!r} does not encode as UTF-8")
            if name != "call_kinds":
                if seen & set(value):
                    raise ValueError(f"CallSelectors.{name}: {sorted(seen & set(value))} is in two classes")
                seen |= set(value)

    def to_dict(self) -> dict[str, Any]:
        """A plain dict for a card's provenance; each sequence sorted and without repeats."""
        return {
            "call_kinds": sorted(set(self.call_kinds)),
            "normal_causes": sorted(set(self.normal_causes)),
            "length_finish_causes": sorted(set(self.length_finish_causes)),
            "context_overflow_causes": sorted(set(self.context_overflow_causes)),
        }


#: The record's own tokens (``length_finish``, ``context_overflow``) and the common finish-reason
#: spellings for the same cases, tool-call finishes among the completed ones (module doc). Not
#: compared with the old constants' values: the old repository is not available here (issue #49
#: report).
DEFAULT_CALL_SELECTORS = CallSelectors(
    call_kinds=("model_call",),
    normal_causes=("stop", "end_turn", "stop_sequence", "eos", "tool_calls", "tool_use", "function_call"),
    length_finish_causes=("length_finish", "length", "max_tokens"),
    context_overflow_causes=("context_overflow", "context_length_exceeded"),
)


def completion_class(cause: str | None, selectors: CallSelectors) -> str:
    """The completion class of a call whose ``cause`` is this token (see the module doc)."""
    if cause is None or cause in selectors.normal_causes:
        return "completed"
    if cause in selectors.length_finish_causes:
        return "length_finish"
    if cause in selectors.context_overflow_causes:
        return "context_overflow"
    return "other_error"


@dataclass(frozen=True)
class ModelCall:
    """One model call as the record holds it; None is a field the backend did not report."""

    doc_id: str
    seq: int
    agent: str | None
    model: str | None
    prompt_id: str | None
    prompt_hash: str | None
    attempt: int
    tokens_in: int | None
    tokens_out: int | None
    tokens_cached: int | None
    latency_ms: float | None
    price_basis: str | None
    completion: str


def _named(value: str | None) -> str | None:
    """The record's agent or model name, or None when it is blank (empty or whitespace)."""
    return value if value is not None and value.strip() else None


def read_calls(run: SealedRun, selectors: CallSelectors = DEFAULT_CALL_SELECTORS) -> tuple[ModelCall, ...]:
    """Every model call of the sealed prefix, in the prefix's order (doc id, then ``seq``)."""
    prompt_hashes = run.header.prompt_hashes
    return tuple(
        ModelCall(
            doc_id=event.doc_id,
            seq=event.seq,
            agent=_named(event.agent),
            model=_named(event.model),
            prompt_id=event.prompt_id,
            prompt_hash=None if event.prompt_id is None else prompt_hashes.get(event.prompt_id),
            attempt=event.attempt,
            tokens_in=event.tokens_in,
            tokens_out=event.tokens_out,
            tokens_cached=event.tokens_cached,
            latency_ms=event.latency_ms,
            price_basis=event.price_basis,
            completion=completion_class(event.cause, selectors),
        )
        for event in run.events()
        if event.kind in selectors.call_kinds
    )
