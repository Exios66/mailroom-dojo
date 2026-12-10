"""The typed handoff envelope and the partial state update (step E3).

Guards: the envelope's routing fields are exactly the E2 catalog with its kinds; free text is
refused in every string field; ``None`` and ``0.0`` confidence stay apart (HF-006); a partial
update changes only the keys it sets; and an envelope written as a ``handoff`` event reads back
equal.
"""

from __future__ import annotations

import hashlib
import itertools
import math
import traceback
from pathlib import Path
from typing import Any, cast

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from mailroom_common.errors import MailroomError
from mailroom_engine import DocState, Handoff, NodeResult, StateUpdate, Violation, handoff_from_event
from mailroom_engine.handoff import ROUTE_VIA, TOKEN_MAX_LENGTH, Attempts, MalformedHandoff
from mailroom_engine.policy import HANDOFF_FIELDS, FieldKind
from mailroom_engine.policy.schema import NODE_NAME, START
from mailroom_record import BlobRef, Event
from node_testkit import Record

_EXAMPLES = itertools.count()
SHA = hashlib.sha256(b"synthetic").hexdigest()
REF = BlobRef(sha256=SHA, role="original", size=9)

tokens = st.from_regex(r"[a-z0-9_]{1,12}", fullmatch=True)
field_ids = st.from_regex(r"[a-z0-9_]{1,8}(\.[a-z0-9_]{1,8}){0,2}", fullmatch=True)
numbers = st.none() | st.floats(allow_nan=False, allow_infinity=False)


NO_BLOBS: st.SearchStrategy[tuple[BlobRef, ...]] = st.just(())


def handoffs(blobs: st.SearchStrategy[tuple[BlobRef, ...]] = NO_BLOBS) -> st.SearchStrategy[Handoff]:
    return st.builds(
        Handoff,
        sender=st.sampled_from(["START", "sort", "extract", "judge"]),
        attempt=st.integers(0, 50),
        confidence=numbers,
        score=numbers,
        doc_class=st.none() | tokens,
        doc_subclass=st.none() | tokens,
        verdict=st.none() | tokens,
        decision=st.none() | tokens,
        failure=st.none() | tokens,
        refused=st.booleans(),
        request=st.none() | tokens,
        requested_fields=st.lists(field_ids, max_size=4).map(tuple),
        violations=st.lists(st.builds(Violation, field=field_ids, rule=tokens), max_size=3).map(tuple),
        blobs=blobs,
    )


_KIND_CHECK = {
    FieldKind.NUMBER: lambda v: v is None or (isinstance(v, float) and not isinstance(v, bool)),
    FieldKind.COUNT: lambda v: isinstance(v, int) and not isinstance(v, bool),
    FieldKind.TOKEN: lambda v: v is None or isinstance(v, str),
    FieldKind.FLAG: lambda v: isinstance(v, bool),
}


@given(handoffs())
def test_routing_fields_are_exactly_the_e2_catalog_with_its_kinds(handoff: Handoff) -> None:
    """The envelope carries every field a rule may read, of the kind the catalog names, and no
    other (the catalog in ``policy/conditions.py`` is unchanged by E3)."""
    fields = handoff.routing_fields()
    assert set(fields) == set(HANDOFF_FIELDS)
    for name, kind in HANDOFF_FIELDS.items():
        assert _KIND_CHECK[kind](fields[name]), (name, kind, fields[name])


SENTINEL = "Zq9 SENTINEL text from a document"
KEY_TEXT = "Zq9 SENTINEL key from a document"
TEXT_KEYED: dict[str, Any] = {KEY_TEXT: 1}


@pytest.mark.parametrize(
    "field",
    [
        "verdict",
        "decision",
        "failure",
        "request",
        "doc_class",
        "doc_subclass",
        "requested_fields",
        "violations",
    ],
)
def test_free_text_is_refused_in_every_string_field(field: str) -> None:
    """Text that is not one of our tokens never enters an envelope (the leak test's first wall)."""
    value: Any = SENTINEL
    if field == "requested_fields":
        value = (SENTINEL,)
    refusals: list[pytest.ExceptionInfo[ValidationError]] = []
    if field == "violations":
        with pytest.raises(ValidationError) as on_rule:
            Violation(field="amount", rule=SENTINEL)
        with pytest.raises(ValidationError) as on_field:
            Violation(field=SENTINEL, rule="required")
        refusals += [on_rule, on_field]
    else:
        target = StateUpdate if field in ("doc_class", "doc_subclass") else NodeResult
        with pytest.raises(ValidationError) as refused:
            target(**{field: value})
        refusals.append(refused)
    for caught in refusals:  # the refusal does not echo the text (str() would, for a short input)
        assert SENTINEL not in str(caught.value) and SENTINEL not in repr(caught.value.errors())


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(lambda text: NodeResult(verdict=text), id="token"),
        pytest.param(lambda text: StateUpdate(doc_subclass=text), id="state_token"),
        pytest.param(lambda text: Violation(field="amount", rule=text), id="violation_rule"),
        pytest.param(lambda text: NodeResult(requested_fields=(text,)), id="field_id"),
        pytest.param(lambda text: NodeResult(requested_fields=(f"x.{text[2:]}",)), id="dotted"),
        pytest.param(lambda text: Handoff(sender=text), id="sender"),
    ],
)
def test_a_token_is_at_most_the_cap_long(build: Any) -> None:
    """A token-shaped string longer than ``TOKEN_MAX_LENGTH`` (64) is refused, so a long run of
    lower-case document text cannot pass as a token; 64 characters still fit a sha256 hex. The
    sender (a policy node name) has the same cap (regression, E3 second review)."""
    assert TOKEN_MAX_LENGTH == 64
    build("a" * TOKEN_MAX_LENGTH)
    with pytest.raises(ValidationError):
        build("a" * (TOKEN_MAX_LENGTH + 1))


@given(st.text(min_size=1, max_size=40))
def test_any_string_an_envelope_accepts_is_token_shaped(text: str) -> None:
    try:
        result = NodeResult(verdict=text)
    except ValidationError:
        return
    assert result.verdict is not None and all(
        c in "abcdefghijklmnopqrstuvwxyz0123456789_" for c in result.verdict
    )


SENDER_EDGES = ["START", "sort", "a1_b", "1sort", "_sort", "Sort", "sort\n", "start", "", "a" * 65]


@given(st.sampled_from(SENDER_EDGES) | st.text(max_size=12))
def test_a_sender_is_exactly_a_policy_node_name_or_start(text: str) -> None:
    """A sender is accepted exactly when E2's compiler admits it as a node name of at most
    ``TOKEN_MAX_LENGTH`` characters, or it is ``START``."""
    try:
        Handoff(sender=text)
        accepted = True
    except ValidationError:
        accepted = False
    named = NODE_NAME.fullmatch(text) is not None and len(text) <= TOKEN_MAX_LENGTH
    assert accepted == (text == START or named)


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf, True])
def test_a_confidence_must_be_a_finite_number_or_none(value: Any) -> None:
    with pytest.raises(ValidationError):
        NodeResult(confidence=value)


state_updates = st.builds(
    lambda chosen, cls, sub: StateUpdate(
        **{k: v for k, v in (("doc_class", cls), ("doc_subclass", sub)) if k in chosen}
    ),
    st.sets(st.sampled_from(["doc_class", "doc_subclass"])),
    st.none() | tokens,
    st.none() | tokens,
)


@given(st.none() | tokens, st.none() | tokens, state_updates)
def test_a_partial_update_changes_exactly_the_keys_it_sets(
    cls: str | None, sub: str | None, update: StateUpdate
) -> None:
    state = DocState(
        doc_id="d", original=REF, doc_class=cls, doc_subclass=sub, attempts=Attempts({"sort": 1})
    )
    after = state.apply(update)
    for key in ("doc_class", "doc_subclass"):
        expected = getattr(update, key) if key in update.model_fields_set else getattr(state, key)
        assert getattr(after, key) == expected
    assert (after.doc_id, after.original, after.attempts, after.blobs) == (
        state.doc_id,
        state.original,
        state.attempts,
        state.blobs,
    )


def test_an_update_cannot_touch_runner_owned_state() -> None:
    """A node cannot reset its attempts or rewrite the document's identity through an update."""
    owned: dict[str, Any] = {"attempts": {}, "doc_id": "other", "blobs": ()}
    for key, value in owned.items():
        with pytest.raises(ValidationError):
            StateUpdate(**{key: value})


def test_the_runner_stamps_sender_attempt_and_class() -> None:
    """``from_result`` takes the sender and attempt from the runner and the class from the state."""
    state = DocState(doc_id="d", original=REF).after_run("extract", NodeResult())
    state = state.after_run("extract", NodeResult(update=StateUpdate(doc_class="merger")))
    handoff = Handoff.from_result("extract", state, NodeResult(confidence=0.0, failure="transient"))
    assert (handoff.sender, handoff.attempt, handoff.doc_class, handoff.confidence) == (
        "extract",
        2,
        "merger",
        0.0,
    )
    assert Handoff.from_result("extract", state, NodeResult()).confidence is None  # HF-006: absent is not 0.0


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(data=st.data())
def test_an_envelope_written_as_an_event_reads_back_equal(tmp_path: Path, data: st.DataObject) -> None:
    """Every envelope field lands in the event and comes back unchanged, None and 0.0 apart."""
    record = Record(tmp_path / f"r{next(_EXAMPLES)}")
    _, ref = record.document(b"a synthetic document")
    handoff = data.draw(handoffs(st.sampled_from([(), (ref,)])))
    via = data.draw(st.sampled_from(ROUTE_VIA))
    rule = data.draw(st.integers(0, 9)) if via == "rule" else None
    with record.log.open_writer(record.run_id, "w") as writer:
        event = writer.append(
            doc_id="d",
            node=handoff.sender,
            kind="handoff",
            attempt=handoff.attempt,
            outputs=handoff.blobs,
            payload=handoff.event_payload(to="judge", via=via, rule=rule),
        )
    stored = next(iter(record.log.iter_events(record.run_id, "d")))
    assert stored == event
    assert handoff_from_event(stored) == (handoff, "judge")


def _stored_handoff(tmp_path: Path) -> Event:
    record = Record(tmp_path)
    handoff = Handoff(sender="extract", attempt=1, requested_fields=("amount",))
    with record.log.open_writer(record.run_id, "w") as writer:
        return writer.append(
            doc_id="d",
            node="extract",
            kind="handoff",
            attempt=1,
            payload=handoff.event_payload(to="judge", via="default", rule=None),
        )


@pytest.mark.parametrize(
    ("kind", "change"),
    [
        pytest.param("error", {}, id="wrong_kind"),
        pytest.param("handoff", {"drop": "to"}, id="missing_receiver"),
        pytest.param("handoff", {"drop": "via"}, id="missing_via"),
        pytest.param("handoff", {"drop": "requested_fields"}, id="missing_requested_fields"),
        pytest.param("handoff", {"requested_fields": 5}, id="requested_fields_not_a_list"),
        pytest.param("handoff", {"violations": ["amount"]}, id="violation_not_a_mapping"),
        pytest.param("handoff", {"violations": [{"field": "amount"}]}, id="violation_without_rule"),
        pytest.param("handoff", {"confidence": "high"}, id="confidence_not_a_number"),
        pytest.param("handoff", {"verdict": "Not A Token"}, id="verdict_not_a_token"),
        pytest.param("handoff", {"to": 5}, id="receiver_not_a_string"),
        pytest.param("handoff", {"to": KEY_TEXT}, id="receiver_free_text"),
        pytest.param("handoff", {"to": START}, id="receiver_start"),
        pytest.param("handoff", {"to": "a" * (TOKEN_MAX_LENGTH + 1)}, id="receiver_too_long"),
        pytest.param("handoff", {"via": KEY_TEXT}, id="via_not_a_route_kind"),
        pytest.param("handoff", {"via": "rule", "rule": "first"}, id="rule_not_an_int"),
        pytest.param("handoff", {"via": "rule", "rule": True}, id="rule_a_bool"),
        pytest.param("handoff", {"via": "rule", "rule": -1}, id="rule_negative"),
        pytest.param("handoff", {"rule": 0}, id="rule_without_via_rule"),
        pytest.param("handoff", {"via": "rule"}, id="via_rule_without_rule"),
        pytest.param("handoff", {"requested_fields": "amount"}, id="requested_fields_a_string"),
        pytest.param("handoff", {"sender": "judge"}, id="payload_sender"),
        pytest.param("handoff", {"attempt": 9}, id="payload_attempt"),
        pytest.param("handoff", {"blobs": []}, id="payload_blobs"),
        pytest.param("handoff", {KEY_TEXT: 1}, id="extra_text_key"),
        pytest.param(
            "handoff", {"violations": [{"field": "a", "rule": "b", KEY_TEXT: 1}]}, id="violation_text_key"
        ),
    ],
)
def test_a_malformed_stored_event_is_refused_with_a_named_error(
    tmp_path: Path, kind: str, change: dict[str, Any]
) -> None:
    """A stored event that is not a well-formed handoff raises ``MalformedHandoff`` (a
    ``MailroomError``), never a bare ``KeyError``, ``TypeError`` or ``ValueError``, and the error
    echoes neither the payload's values nor its keys, in its message or its traceback."""
    event = _stored_handoff(tmp_path)
    payload = dict(event.payload)
    if "drop" in change:
        del payload[change["drop"]]
    else:
        payload.update(change)
    malformed = event.model_copy(update={"kind": kind, "payload": payload})
    with pytest.raises(MalformedHandoff) as refused:
        handoff_from_event(malformed)
    assert isinstance(refused.value, MailroomError)
    assert _echoes(refused.value, "Not A Token") == [] and _echoes(refused.value, KEY_TEXT) == []
    assert refused.value.__cause__ is None  # nothing chained: the traceback shows only this error


@settings(max_examples=60)
@given(handoffs(st.sampled_from([(), (REF,)])), st.sets(st.sampled_from(["sort", "extract"])))
def test_every_model_loads_its_own_json(handoff: Handoff, ran: set[str]) -> None:
    """Regression (E3 second review): strict validation still loads each model's own
    ``model_dump_json()`` (JSON lists into tuples, the attempts mapping), so scrubbing a refusal
    does not change what validation accepts."""
    result = NodeResult(
        **handoff.model_dump(include=set(NodeResult.model_fields) - {"update"}),
        update=StateUpdate(doc_class=handoff.doc_class),
    )
    state = DocState(doc_id="d", original=REF, doc_class=handoff.doc_class)
    for node in sorted(ran):
        state = state.after_run(node, result)
    for model in (handoff, result, state):
        assert type(model).model_validate_json(model.model_dump_json()) == model


def _echoes(error: BaseException, text: str) -> list[str]:
    """Where a refusal shows ``text``: its message, its error list, its JSON and its traceback."""
    shown = {"str": str(error), "traceback": "".join(traceback.format_exception(error))}
    if isinstance(error, ValidationError):
        shown |= {"errors": repr(error.errors()), "json": error.json()}
    return sorted(where for where, value in shown.items() if text in value)


@pytest.mark.parametrize(
    "build",
    [
        pytest.param(lambda: NodeResult(**TEXT_KEYED), id="extra_keyword"),
        pytest.param(lambda: NodeResult.model_validate({KEY_TEXT: 1}), id="extra_key"),
        pytest.param(lambda: StateUpdate.model_validate({"doc_class": "a", KEY_TEXT: 1}), id="update_key"),
        pytest.param(
            lambda: NodeResult(violations=cast(Any, ({"field": "a", "rule": "b", **TEXT_KEYED},))),
            id="nested_key",
        ),
        pytest.param(
            lambda: DocState(doc_id="d", original=REF, attempts=cast(Any, {KEY_TEXT: -1})), id="attempts_key"
        ),
        pytest.param(lambda: Handoff.model_validate_json(f'{{"{KEY_TEXT}": 1}}'), id="json_key"),
        pytest.param(lambda: Handoff.model_validate_json(f'{{"sender": "{KEY_TEXT}'), id="json_invalid"),
        pytest.param(lambda: NodeResult.model_validate_strings({KEY_TEXT: "1"}), id="strings_key"),
    ],
)
def test_a_refusal_echoes_no_refused_key_or_value(build: Any) -> None:
    """Regression (E3 second review): a refused mapping key (an extra key, an attempts key) and the
    raw text of invalid JSON appear in neither ``str()``, ``errors()``, ``json()`` nor the
    traceback, chained exceptions included."""
    with pytest.raises(ValidationError) as refused:
        build()
    assert _echoes(refused.value, KEY_TEXT) == []
    assert refused.value.__context__ is None and refused.value.__cause__ is None


@pytest.mark.parametrize(
    "counts",
    [
        pytest.param({KEY_TEXT: 1}, id="text_key"),
        pytest.param({"Sort": 1}, id="capital_key"),
        pytest.param({"a" * (TOKEN_MAX_LENGTH + 1): 1}, id="long_key"),
        pytest.param({5: 1}, id="int_key"),
        pytest.param({"sort": -1}, id="negative"),
        pytest.param({"sort": True}, id="bool_count"),
        pytest.param({"sort": 1.0}, id="float_count"),
    ],
)
def test_attempts_hold_only_node_names_and_counts_of_at_least_zero(counts: dict[Any, Any]) -> None:
    """Regression (E3 second review): an attempts key must be a sender name and a count a
    non-negative int, whether the mapping is built directly or through ``DocState``, and the
    refusal does not echo the key."""
    with pytest.raises(ValueError) as direct:
        Attempts(counts)
    with pytest.raises(ValidationError) as through_state:
        DocState(doc_id="d", original=REF, attempts=cast(Any, counts))
    assert _echoes(direct.value, KEY_TEXT) == [] and _echoes(through_state.value, KEY_TEXT) == []
    assert Attempts({"sort": 0, START: 1, "a" * TOKEN_MAX_LENGTH: 2})["sort"] == 0
