"""The typed handoff between nodes, what a node returns, and the document state it updates (E3).

A node never hands text to another node. What crosses an edge is a :class:`Handoff`: the
sender, numbers (``confidence``, ``score``), counts (``attempt``), flags (``refused``), our own
tokens (a class, a verdict, a decision, a failure kind, the request to the receiver), the
schema field ids the receiver is asked for, the schema violations as ``(field, rule)`` tokens
(HF-047: rule tokens, never values), and blob refs. Document and model text lives only in the
blob store and is reached through a blob's sha256. Every token field must be a short token
(lower-case letters, digits and ``_``, at most :data:`TOKEN_MAX_LENGTH` characters; a field id
may be dotted), and the sender a policy node name (E2's ``NODE_NAME``, at most
:data:`TOKEN_MAX_LENGTH` characters) or ``START``, so anything else (spaces, capitals,
punctuation, a longer run) is refused when the envelope is built, before anything can write it
to the record (the E3 leak test). A refusal echoes neither a refused value nor a refused key.
A lower-case word copied from a document is still token-shaped and would pass: that is a known
gap, which closed vocabularies for the token fields would close.

The routing fields (:meth:`Handoff.routing_fields`) are exactly the E2 catalog
:data:`~mailroom_engine.policy.conditions.HANDOFF_FIELDS`, with the kinds it names (a test
holds the two equal). ``confidence`` is ``float | None``: an absent confidence and ``0.0`` are
different values (HF-006).

A node returns a :class:`NodeResult`: what it reports, the blobs it wrote, and a
:class:`StateUpdate` holding only the state keys it changes (a partial update; a key it does
not set is left alone, a key set to ``None`` is cleared). The runner owns ``sender`` and
``attempt`` and copies the class and subclass from the updated state, so a node cannot claim
another node's name or reset its own attempt count.

Each edge is written as one ``handoff`` event (:mod:`mailroom_engine.runner`): ``node`` is the
sender, ``attempt`` the attempt, ``cause`` the review cause of the route, ``outputs`` the blob
refs, and ``payload`` (:meth:`Handoff.event_payload`) everything else plus the receiver and
how the route was chosen. :func:`handoff_from_event` reads the envelope back from the event.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator, Mapping
from typing import Annotated, Any, Literal, NoReturn, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    GetCoreSchemaHandler,
    StringConstraints,
    ValidationError,
)
from pydantic_core import InitErrorDetails, core_schema

from mailroom_common.errors import IntegrityError
from mailroom_engine.policy.schema import END, NODE_NAME, START
from mailroom_record import BlobRef, Event

__all__ = [
    "ROUTE_VIA",
    "TOKEN_MAX_LENGTH",
    "Attempts",
    "DocState",
    "Handoff",
    "MalformedHandoff",
    "NodeResult",
    "StateUpdate",
    "Violation",
    "handoff_from_event",
]

#: The longest token or field id the envelope admits (a sha256 hex digest is 64 characters).
TOKEN_MAX_LENGTH = 64
#: One of our own tokens: a class, a verdict, a decision, a failure kind, a rule, a request.
Token = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]+$", max_length=TOKEN_MAX_LENGTH)]
#: A schema field id, dotted for a nested field (``parties.name``).
FieldId = Annotated[
    str, StringConstraints(pattern=r"^[a-z0-9_]+(\.[a-z0-9_]+)*$", max_length=TOKEN_MAX_LENGTH)
]
#: A policy node name (the compiler's own ``NODE_NAME``, capped like a token), or ``START`` for the entry.
Sender = Annotated[
    str, StringConstraints(pattern=rf"^({NODE_NAME.pattern}|{START})$", max_length=TOKEN_MAX_LENGTH)
]
#: How the receiver of an edge was chosen: a policy rule, a route's default, or a plain edge.
RouteVia = Literal["rule", "default", "edge"]
ROUTE_VIA: tuple[RouteVia, ...] = ("rule", "default", "edge")


class MalformedHandoff(IntegrityError):
    """A stored event is not a well-formed ``handoff`` event (:func:`handoff_from_event`)."""

    code = "malformed_handoff"


def _finite(value: float | None) -> float | None:
    if value is not None and not math.isfinite(value):
        raise ValueError("must be a finite number or None")
    return value


Number = Annotated[float | None, AfterValidator(_finite)]


def _is_index(value: object) -> bool:
    """A whole number of at least 0 (a count or a rule index), never a bool."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_sender(value: object) -> bool:
    """A policy node name of at most :data:`TOKEN_MAX_LENGTH` characters, or ``START``."""
    return isinstance(value, str) and len(value) <= TOKEN_MAX_LENGTH and bool(_SENDER.fullmatch(value))


_SENDER = re.compile(rf"{NODE_NAME.pattern}|{START}")


class Attempts(Mapping[str, int]):
    """A read-only count of runs per node: no method changes it, so a node handed the state cannot
    reset its own count. Each key is a sender name and each count an int of at least 0 (checked
    here, so direct construction cannot skip it). Equal to any mapping with the same items,
    hashable and picklable."""

    __slots__ = ("_pairs",)
    _pairs: tuple[tuple[str, int], ...]

    def __init__(self, counts: Mapping[str, int] | None = None) -> None:
        pairs = dict(counts or {})
        for node, count in pairs.items():  # ValueError, so pydantic reports it as a value_error
            if not _is_sender(node):
                raise ValueError("an attempts key is not a node name")
            if not _is_index(count):
                raise ValueError("an attempts count is not a whole number of at least 0")
        object.__setattr__(self, "_pairs", tuple(sorted(pairs.items())))

    def __getitem__(self, node: str) -> int:
        for name, count in self._pairs:
            if name == node:
                return count
        raise KeyError(node)

    def __iter__(self) -> Iterator[str]:
        return (name for name, _ in self._pairs)

    def __len__(self) -> int:
        return len(self._pairs)

    def __hash__(self) -> int:
        return hash(self._pairs)

    def __repr__(self) -> str:
        return f"Attempts({dict(self._pairs)!r})"

    def __setattr__(self, name: str, value: object) -> NoReturn:
        raise AttributeError("Attempts is read-only")

    def __delattr__(self, name: str) -> NoReturn:
        raise AttributeError("Attempts is read-only")

    def __reduce__(self) -> tuple[type[Attempts], tuple[dict[str, int]]]:
        return (Attempts, (dict(self._pairs),))

    def ran(self, node: str) -> Attempts:
        """A new count with one more run of ``node``."""
        return Attempts({**self, node: self.get(node, 0) + 1})

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source: Any, handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        counts = core_schema.dict_schema(core_schema.str_schema(), core_schema.int_schema(ge=0))
        return core_schema.union_schema(
            [core_schema.is_instance_schema(cls), core_schema.no_info_after_validator_function(cls, counts)],
            serialization=core_schema.plain_serializer_function_ser_schema(dict),
        )


def _scrubbed(exc: ValidationError) -> ValidationError:
    """``exc`` with nothing from the refused input: each error's ``input`` is ``None`` and each
    ``loc`` element that is not an index or one of this module's own field names (an extra key, an
    attempts key, a schema branch tag) is the fixed token ``"<key>"``."""
    details: list[InitErrorDetails] = []
    for error in exc.errors(include_url=False, include_input=False):
        loc = tuple(
            part if isinstance(part, int) or part in _FIELD_NAMES else "<key>" for part in error["loc"]
        )
        detail = InitErrorDetails(type=error["type"], loc=loc, input=None)
        if "ctx" in error:
            detail["ctx"] = error["ctx"]
        details.append(detail)
    return ValidationError.from_exception_data(exc.title, details)


class _Frozen(BaseModel):
    """Every model here: frozen, strict, no extra keys, a nested instance validated again (so one
    built with ``model_construct`` cannot pass unchecked), and a refusal that never echoes its input.

    Validation itself is pydantic's, unchanged (so each model loads its own JSON). Each entry point
    (the constructor, ``model_validate``, ``model_validate_json``, ``model_validate_strings``)
    catches the ``ValidationError`` and raises :func:`_scrubbed` in its place, outside the handler,
    so no chained exception carries the original. A nested model's refusal is scrubbed by the
    outermost entry point. Calling ``__pydantic_validator__`` or a ``TypeAdapter`` directly
    bypasses this; nothing in the engine does.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, revalidate_instances="always")

    def __init__(self, /, **data: Any) -> None:
        try:
            super().__init__(**data)
            return
        except ValidationError as exc:
            refused = _scrubbed(exc)
        raise refused

    # This __init__ only validates, as pydantic's own does, so pydantic must not route nested and
    # JSON validation through it (it would re-validate parsed JSON lists in Python mode and refuse
    # them for tuples). The flag is how pydantic's ``RootModel`` marks the same kind of __init__.
    __init__.__pydantic_base_init__ = True  # type: ignore[attr-defined]

    @classmethod
    def model_validate(cls, obj: Any, **options: Any) -> Self:
        try:
            return super().model_validate(obj, **options)
        except ValidationError as exc:
            refused = _scrubbed(exc)
        raise refused

    @classmethod
    def model_validate_json(cls, json_data: str | bytes | bytearray, **options: Any) -> Self:
        try:
            return super().model_validate_json(json_data, **options)
        except ValidationError as exc:
            refused = _scrubbed(exc)
        raise refused

    @classmethod
    def model_validate_strings(cls, obj: Any, **options: Any) -> Self:
        try:
            return super().model_validate_strings(obj, **options)
        except ValidationError as exc:
            refused = _scrubbed(exc)
        raise refused


class Violation(_Frozen):
    """One schema violation in a retry handoff (HF-047): the field and the rule it broke."""

    field: FieldId
    rule: Token


class _Report(_Frozen):
    """The fields a node reports for the edge it leaves by (shared by result and handoff)."""

    confidence: Number = None
    score: Number = None
    verdict: Token | None = None
    decision: Token | None = None
    failure: Token | None = None
    refused: bool = False
    request: Token | None = None
    requested_fields: tuple[FieldId, ...] = ()
    violations: tuple[Violation, ...] = ()
    blobs: tuple[BlobRef, ...] = ()


class StateUpdate(_Frozen):
    """A partial update of :class:`DocState`: only the keys set when it was built are applied."""

    doc_class: Token | None = None
    doc_subclass: Token | None = None


class NodeResult(_Report):
    """What a node returns: its report for the outgoing edge and its partial state update."""

    update: StateUpdate = Field(default_factory=StateUpdate)


class DocState(_Frozen):
    """One document's state during a walk. The runner owns ``attempts`` (read-only) and ``blobs``."""

    doc_id: Annotated[str, StringConstraints(min_length=1)]
    original: BlobRef
    doc_class: Token | None = None
    doc_subclass: Token | None = None
    attempts: Attempts = Field(default_factory=Attempts)
    blobs: tuple[BlobRef, ...] = ()

    def apply(self, update: StateUpdate) -> DocState:
        """This state with exactly the keys ``update`` set replaced (a partial update)."""
        changed = {key: getattr(update, key) for key in update.model_fields_set}
        return self.model_copy(update=changed)

    def after_run(self, node: str, result: NodeResult) -> DocState:
        """The state after ``node`` ran once and returned ``result``."""
        moved = self.apply(result.update)
        return moved.model_copy(
            update={"attempts": self.attempts.ran(node), "blobs": (*self.blobs, *result.blobs)}
        )


class Handoff(_Report):
    """The envelope that crosses one edge (see the module docstring)."""

    sender: Sender
    attempt: Annotated[int, Field(ge=0)] = 0
    doc_class: Token | None = None
    doc_subclass: Token | None = None

    @classmethod
    def start(cls, *, decision: str | None = None) -> Handoff:
        """The handoff that enters the graph; ``decision`` carries a desk decision on resume."""
        return cls(sender=START, decision=decision)

    @classmethod
    def from_result(cls, sender: str, state: DocState, result: NodeResult) -> Handoff:
        """The handoff ``sender`` leaves by, after its run updated ``state`` to the one given."""
        report = result.model_dump(exclude={"update", "blobs", "violations"})
        return cls(
            **report,
            violations=result.violations,
            blobs=result.blobs,
            sender=sender,
            attempt=state.attempts.get(sender, 0),
            doc_class=state.doc_class,
            doc_subclass=state.doc_subclass,
        )

    def routing_fields(self) -> dict[str, Any]:
        """The fields a policy rule may read (exactly ``HANDOFF_FIELDS``)."""
        return {
            "confidence": self.confidence,
            "score": self.score,
            "attempt": self.attempt,
            "doc_class": self.doc_class,
            "doc_subclass": self.doc_subclass,
            "verdict": self.verdict,
            "decision": self.decision,
            "failure": self.failure,
            "refused": self.refused,
        }

    def event_payload(self, *, to: str, via: RouteVia, rule: int | None) -> dict[str, Any]:
        """The ``handoff`` event's payload: every envelope field the event's own fields lack."""
        return {
            "to": to,
            "via": via,
            "rule": rule,
            **{key: value for key, value in self.routing_fields().items() if key != "attempt"},
            "request": self.request,
            "requested_fields": list(self.requested_fields),
            "violations": [violation.model_dump() for violation in self.violations],
        }


#: The envelope fields a ``handoff`` event carries in its own fields, never in its payload.
_EVENT_OWNED = frozenset({"sender", "attempt", "blobs"})
#: A receiver: a policy node name, or ``END``.
_RECEIVER = re.compile(rf"{NODE_NAME.pattern}|{END}")


#: Every field name of the models here: the ``loc`` parts a scrubbed refusal keeps.
_FIELD_NAMES = frozenset(
    name
    for model in (Violation, StateUpdate, NodeResult, DocState, Handoff, BlobRef)
    for name in model.model_fields
)


def handoff_from_event(event: Event) -> tuple[Handoff, str]:
    """The envelope a ``handoff`` event carries, and its receiver (``to``).

    Raises :class:`MalformedHandoff` when the event is not a ``handoff`` event or its payload is
    not a well-formed envelope: a key missing; a receiver that is not a policy node name or
    ``END``; a route kind not in :data:`ROUTE_VIA`; a ``rule`` that is not a rule index exactly
    when the route kind is ``"rule"``; field lists that are not lists; ``sender``, ``attempt`` or
    ``blobs`` in the payload (the event's own fields carry them); a value of the wrong type or a
    string that is not a token. The error names the event and the problem, never a payload value
    or key, and chains no exception.
    """
    where = {"doc_id": event.doc_id, "seq": event.seq}
    if event.kind != "handoff":
        raise MalformedHandoff("not a handoff event", kind=event.kind, **where)
    payload = dict(event.payload)
    try:
        receiver, via, rule = payload.pop("to"), payload.pop("via"), payload.pop("rule")
        requested, violations = payload.pop("requested_fields"), payload.pop("violations")
    except KeyError as exc:
        raise MalformedHandoff("a handoff event lacks a key", key=str(exc.args[0]), **where) from None
    owned = sorted(_EVENT_OWNED & payload.keys())
    if owned:
        raise MalformedHandoff(
            "a handoff event's payload repeats a field the event owns", key=owned[0], **where
        )
    if not (
        isinstance(receiver, str) and len(receiver) <= TOKEN_MAX_LENGTH and _RECEIVER.fullmatch(receiver)
    ):
        raise MalformedHandoff("a handoff event's receiver is not a node name or END", **where)
    if via not in ROUTE_VIA:
        raise MalformedHandoff("a handoff event's route kind is not one of ROUTE_VIA", **where)
    if (via == "rule") != (rule is not None) or not (rule is None or _is_index(rule)):
        raise MalformedHandoff("a handoff event's rule is not the index of the rule it names", **where)
    if not (isinstance(requested, list) and isinstance(violations, list)):
        raise MalformedHandoff("a handoff event's field lists are not lists", **where)
    try:
        handoff = Handoff.model_validate(
            {
                **payload,
                "requested_fields": tuple(requested),
                "violations": tuple(Violation(**v) for v in violations),
                "sender": event.node,
                "attempt": event.attempt,
                "blobs": tuple(event.outputs),
            }
        )
    except (TypeError, ValueError) as exc:  # a ValidationError here is already scrubbed
        raise MalformedHandoff(
            "a handoff event's payload is not a valid envelope", problem=type(exc).__name__, **where
        ) from None
    return handoff, receiver
