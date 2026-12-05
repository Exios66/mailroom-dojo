"""mailroom_common.contracts: each check kind, contract refusals and report hygiene."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import pytest

from mailroom_common.contracts import (
    CHECKER_VERSION,
    ContractError,
    StageContract,
    check_run,
    load_contract,
)

RUN = {"run_id": "r1", "origin": "imported_sandbox"}
DOC = "a" * 64


def _contract(*rules: dict[str, Any], **top: Any) -> StageContract:
    body: dict[str, Any] = {
        "contract": "stages",
        "lineage": "test",
        "version": 1,
        "origins": ["imported_sandbox"],
        "run_doc_ids": ["_run"],
    }
    body.update(top)
    body["rules"] = list(rules)
    return StageContract.model_validate(body)


def _event(seq: int = 0, doc_id: str = DOC, **fields: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "run_id": "r1",
        "doc_id": doc_id,
        "seq": seq,
        "kind": "decision",
        "node": "n",
        "payload": {},
        "decision": None,
        "outputs": [],
        "cause": None,
    }
    base.update(fields)
    return base


RANGE: dict[str, Any] = {
    "id": "S1.range",
    "stage": "S1",
    "severity": "error",
    "class": "output",
    "check": "number_range",
    "params": {"path": "decision[].p", "min": 0, "max": 1, "allow_null": True},
}


@pytest.mark.parametrize(
    ("decision", "reasons"),
    [
        ([{"p": 0.5}], []),
        ([{"p": 0}, {"p": 1}], []),
        ({"p": 0.5}, []),  # a lone decision object is read like a one-item list
        ([{"p": None}], []),
        ([{"p": 1.5}], ["out_of_range"]),
        ([{"p": -0.1}], ["out_of_range"]),
        ([{"p": math.nan}], ["not_finite"]),
        ([{"p": "0.5"}], ["not_a_number"]),
        ([{"p": True}], ["not_a_number"]),
        ([{"q": 0.5}], ["missing"]),
        (None, ["missing"]),
        ([{"p": 10**400}], ["out_of_range"]),  # regression: isfinite on a huge int raised OverflowError
        ([{"p": -(10**400)}], ["out_of_range"]),
        ([{"p": 1}, {"p": 2}], ["out_of_range"]),  # an int compared exactly, not through float
        ("0.5", ["wrong_type"]),  # regression: a wrong-type container read as "missing"
        (7, ["wrong_type"]),
        ([[{"p": 0.5}]], ["wrong_type"]),
        ([1, 2], ["wrong_type"]),  # one failure per event and reason
        ([None, {"p": 0.5}], ["wrong_type"]),  # a null inside a list is a defect, not absent
    ],
    ids=[
        "mid",
        "bounds",
        "lone-object",
        "null",
        "above",
        "below",
        "nan",
        "string",
        "bool",
        "no-key",
        "no-decision",
        "huge-int",
        "huge-negative-int",
        "int-above",
        "decision-string",
        "decision-int",
        "nested-list",
        "list-of-ints",
        "null-in-list",
    ],
)
def test_number_range_flags_each_defect(decision: Any, reasons: list[str]) -> None:
    """number_range: a probability outside 0..1, non-finite, non-numeric or missing fails with its token."""
    report = check_run(_contract(RANGE), RUN, [_event(decision=decision)])
    assert [f.reason for f in report.results[0].examples] == reasons
    assert report.ok is (not reasons)


def test_number_range_optional_and_null_switches() -> None:
    """optional lets a missing value pass; allow_null false refuses a null."""
    rule = {**RANGE, "params": {"path": "decision[].p", "min": 0, "max": 1, "optional": True}}
    report = check_run(_contract(rule), RUN, [_event(decision=[{"q": 1}]), _event(1, decision=[{"p": None}])])
    assert [f.reason for f in report.results[0].examples] == ["null"]


def test_optional_never_hides_a_wrong_type() -> None:
    """regression: an optional range rule passed a decision of the wrong type as "missing"."""
    rule = {**RANGE, "params": {"path": "decision[].p", "min": 0, "max": 1, "optional": True}}
    report = check_run(_contract(rule), RUN, [_event(decision="oops"), _event(1, decision=[{"q": 1}])])
    assert [f.reason for f in report.results[0].examples] == ["wrong_type"]
    assert report.zeroed_documents() == {DOC}


def test_required_field_reports_a_wrong_type_parent() -> None:
    """required_field: a path through a string or number fails as wrong_type, not missing."""
    rule = {
        "id": "S5.stage",
        "stage": "S5",
        "severity": "error",
        "class": "output",
        "check": "required_field",
        "params": {"path": "decision.stage"},
    }
    report = check_run(_contract(rule), RUN, [_event(decision="done"), _event(1, decision=None)])
    assert [f.reason for f in report.results[0].examples] == ["wrong_type", "missing"]


def test_a_non_mapping_event_is_refused() -> None:
    """check_run refuses an event that is not an object instead of crashing on it."""
    with pytest.raises(ContractError):
        check_run(_contract(RANGE), RUN, [_event(), ["not", "an", "event"]])  # type: ignore[list-item]


def test_contract_hash_follows_the_rules() -> None:
    """The report's contract hash is the contract's config hash and changes with any rule."""
    from mailroom_common.config import config_hash

    contract = _contract(RANGE)
    report = check_run(contract, RUN, [_event()])
    assert report.contract_hash == config_hash(contract)
    changed = _contract({**RANGE, "params": {**RANGE["params"], "max": 2}})
    assert check_run(changed, RUN, [_event()]).contract_hash != report.contract_hash


def test_one_event_failing_twice_counts_its_document_once() -> None:
    """A reason repeated within one event counts once for it; a second event counts again."""
    events = [_event(decision=[{"p": 2}, {"p": 3}]), _event(1, decision=[{"p": 4}])]
    report = check_run(_contract(RANGE), RUN, events)
    result = report.results[0]
    assert (dict(result.reasons), result.failed) == ({"out_of_range": 2}, 2)
    assert report.zeroed_documents() == {DOC}


def test_a_listed_document_with_no_events_is_reported_absent() -> None:
    """regression: a document the run header lists but whose events are all missing was
    invisible; a document-scope rule now reports it absent."""
    rule = {
        "id": "S0.intake",
        "stage": "S0",
        "severity": "error",
        "class": "integrity",
        "check": "required_event",
        "match": {"kind": ["handoff"]},
    }
    lost = "b" * 64
    run = {**RUN, "document_ids": [DOC, lost, "_run"]}
    report = check_run(_contract(rule), run, [_event(kind="handoff")])
    assert report.documents == 2
    assert [(f.doc_id, f.reason) for f in report.results[0].examples] == [(lost, "absent")]


def test_a_contract_must_name_its_run_doc_ids() -> None:
    """Which doc ids are run-level is the contract's own setting, never a code default."""
    from pydantic import ValidationError

    body = {
        "contract": "stages",
        "lineage": "t",
        "version": 1,
        "origins": ["imported_sandbox"],
        "rules": [RANGE],
    }
    StageContract.model_validate({**body, "run_doc_ids": ["_run"]})  # valid with it
    with pytest.raises(ValidationError, match="run_doc_ids"):
        StageContract.model_validate(body)


def test_a_report_survives_pickle_and_deepcopy() -> None:
    """A report can cross a process boundary (a gateway hands reports between workers)."""
    import copy
    import pickle

    report = check_run(_contract(RANGE), RUN, [_event(decision=[{"p": 2}])])
    for clone in (pickle.loads(pickle.dumps(report)), copy.deepcopy(report)):
        assert clone.to_dict() == report.to_dict()


def test_a_rule_scoped_to_some_runs_skips_the_others() -> None:
    """match.run limits a rule by the run header: another run is not checked at all."""
    rule = {**RANGE, "match": {"run": {"kind": ["full_pipeline"]}}}
    bad = [_event(decision=[{"p": 2}])]
    full = check_run(_contract(rule), {**RUN, "kind": "full_pipeline"}, bad)
    other = check_run(_contract(rule), {**RUN, "kind": "specialist_only"}, bad)
    assert (full.results[0].failed, other.results[0].checked, other.ok) == (1, 0, True)


def test_reversed_range_bounds_are_refused() -> None:
    """A rule with min above max would fail every value; checking with it is refused."""
    rule = {**RANGE, "params": {**RANGE["params"], "min": 2, "max": 1}}
    with pytest.raises(ContractError):
        check_run(_contract(rule), RUN, [_event()])


def test_the_report_names_its_checker_version() -> None:
    """Two reports under one contract hash can be told apart by the checker that wrote them."""
    report = check_run(_contract(RANGE), RUN, [_event()])
    assert report.to_dict()["checker_version"] == CHECKER_VERSION == report.checker_version


def test_required_field_missing_and_null() -> None:
    """required_field: an absent or null path fails; allow_null lets the null through."""
    rule = {
        "id": "S5.cause",
        "stage": "S5",
        "severity": "error",
        "class": "integrity",
        "check": "required_field",
        "params": {"path": "cause"},
    }
    events = [_event(0, cause="Timeout"), _event(1, cause=None), _event(2)]
    del events[2]["cause"]
    report = check_run(_contract(rule), RUN, events)
    assert [(f.seq, f.reason) for f in report.results[0].examples] == [(1, "null"), (2, "missing")]
    lenient = {**rule, "params": {"path": "cause", "allow_null": True}}
    assert [f.reason for f in check_run(_contract(lenient), RUN, events).results[0].examples] == ["missing"]


@pytest.mark.parametrize(
    ("decision", "reasons"),
    [
        ({"stage": "review", "causes": ["low"]}, []),
        ({"stage": "archived", "causes": []}, []),
        ({"stage": "review", "causes": []}, ["empty"]),
        ({"stage": "review"}, ["missing"]),
        ({"stage": "review", "causes": 3}, ["wrong_type"]),
        ({"stage": "review", "causes": "low"}, ["wrong_type"]),  # regression: a string passed
        ({"stage": "review", "causes": {"low": 1}}, ["wrong_type"]),  # regression: an object passed
    ],
    ids=["has-cause", "not-review", "empty", "absent", "wrong-type", "string", "object"],
)
def test_nonempty_when_only_applies_under_its_condition(decision: dict[str, Any], reasons: list[str]) -> None:
    """nonempty_when: a document that ended in review must name a cause; others are not checked."""
    rule = {
        "id": "S6.cause",
        "stage": "S6",
        "severity": "error",
        "class": "integrity",
        "check": "nonempty_when",
        "params": {"when_path": "decision.stage", "when_equals": "review", "path": "decision.causes"},
    }
    report = check_run(_contract(rule), RUN, [_event(kind="output", decision=decision)])
    assert [f.reason for f in report.results[0].examples] == reasons


STAGE_ONE_OF: dict[str, Any] = {
    "id": "S5.stage",
    "stage": "S5",
    "severity": "error",
    "class": "output",
    "check": "one_of",
    "params": {"path": "decision.stage", "values": ["archived", "review", "failed"]},
}


@pytest.mark.parametrize(
    ("decision", "reasons"),
    [
        ({"stage": "archived"}, []),
        ({"stage": "review"}, []),
        ({"stage": "Review"}, ["not_allowed"]),  # regression: a wrong-case stage passed as present
        ({"stage": ""}, ["not_allowed"]),
        ({"stage": 5}, ["not_allowed"]),
        ({"stage": True}, ["not_allowed"]),
        ({"stage": ["review"]}, ["not_allowed"]),
        ({"stage": None}, ["null"]),
        ({}, ["missing"]),
        ("review", ["wrong_type"]),
    ],
    ids=[
        "archived",
        "review",
        "wrong-case",
        "empty",
        "int",
        "bool",
        "list",
        "null",
        "absent",
        "wrong-parent",
    ],
)
def test_one_of_accepts_only_its_listed_values(decision: Any, reasons: list[str]) -> None:
    """one_of: a value outside the closed list fails, as does an absent or null one."""
    report = check_run(_contract(STAGE_ONE_OF), RUN, [_event(kind="output", decision=decision)])
    assert [f.reason for f in report.results[0].examples] == reasons


def test_one_of_is_type_strict() -> None:
    """A bool is not the int 1 and the string "1" is not 1: equality alone would let both pass."""
    rule = {**STAGE_ONE_OF, "params": {"path": "decision.stage", "values": [1]}}
    events = [_event(i, kind="output", decision={"stage": v}) for i, v in enumerate([1, True, "1", 1.0])]
    report = check_run(_contract(rule), RUN, events)
    assert [(f.seq, f.reason) for f in report.results[0].examples] == [
        (1, "not_allowed"),
        (2, "not_allowed"),
        (3, "not_allowed"),
    ]


CAUSE_KNOWN: dict[str, Any] = {
    "id": "S6.known",
    "stage": "S6",
    "severity": "error",
    "class": "output",
    "check": "in_vocabulary",
    "params": {
        "path": "decision.causes[]",
        "vocabulary": "causes",
        "allow_patterns": ["^dp:[a-z.]+:[a-z_]+$"],
        "extra_values": ["local_only"],
        "opaque_keys": ["sha256", "chars"],
    },
}
CAUSES = {"causes": ("low", "judge_miss")}


@pytest.mark.parametrize(
    ("decision", "reasons"),
    [
        ({"causes": ["low", "judge_miss"]}, []),
        ({"causes": ["dp:extract.post:margin"]}, []),  # an allowed composite, checked by shape
        ({"causes": []}, []),
        ({}, []),  # absent: nonempty_when says whether causes are required
        ({"causes": ["lowish"]}, ["unknown_token"]),
        ({"causes": ["Low"]}, ["unknown_token"]),
        ({"causes": ["dp::margin"]}, ["unknown_token"]),
        ({"causes": [1]}, ["unknown_token"]),
        ({"causes": "low"}, ["wrong_type"]),
        ({"causes": ["local_only"]}, []),  # a contract's own extra value
        ({"causes": [{"sha256": "0" * 64, "chars": 90}]}, []),  # a writer's digest of a long token
        ({"causes": [{"sha256": "0" * 64}]}, ["unknown_token"]),  # not exactly the digest's keys
        ({"causes": ["dp:extract.post:margin\n"]}, ["unknown_token"]),  # the pattern must match whole
        ({"causes": [True]}, ["unknown_token"]),
    ],
    ids=[
        "known",
        "composite",
        "empty",
        "absent",
        "unknown",
        "wrong-case",
        "bad-composite",
        "int",
        "string",
        "extra-value",
        "digest",
        "partial-digest",
        "trailing-newline",
        "bool",
    ],
)
def test_in_vocabulary_accepts_only_known_tokens(decision: dict[str, Any], reasons: list[str]) -> None:
    """in_vocabulary: every item is a key of the named vocabulary or matches an allowed pattern."""
    report = check_run(
        _contract(CAUSE_KNOWN), RUN, [_event(kind="output", decision=decision)], vocabularies=CAUSES
    )
    assert [f.reason for f in report.results[0].examples] == reasons


def test_a_vocabulary_rule_without_its_vocabulary_is_refused() -> None:
    """A missing vocabulary is an error at the start of the check, never a silent pass."""
    with pytest.raises(ContractError, match="vocabulary not supplied"):
        check_run(_contract(CAUSE_KNOWN), RUN, [])
    with pytest.raises(ContractError, match="vocabulary not supplied"):
        check_run(_contract(CAUSE_KNOWN), RUN, [], vocabularies={"other": ("low",)})


def test_the_report_names_each_vocabulary_by_hash() -> None:
    """A changed vocabulary changes the report's provenance, like a changed contract does.

    The hash is pinned to the sorted keys as a JSON list, so it does not depend on set order.
    """
    first = check_run(_contract(CAUSE_KNOWN), RUN, [], vocabularies=CAUSES).to_dict()["vocabularies"]
    again = check_run(_contract(CAUSE_KNOWN), RUN, [], vocabularies={"causes": ["judge_miss", "low"]})
    other = check_run(_contract(CAUSE_KNOWN), RUN, [], vocabularies={"causes": ("low",)})
    assert first == {"causes": hashlib.sha256(json.dumps(["judge_miss", "low"]).encode()).hexdigest()}
    assert again.to_dict()["vocabularies"] == first  # order does not matter
    assert other.to_dict()["vocabularies"] != first


@pytest.mark.parametrize(
    "vocabularies",
    [
        {"causes": "low"},  # a string is not a collection of keys
        {"causes": None},
        {"causes": {"low": 1}},
        {"causes": ["low", 1]},
        {"causes": ["low", ""]},
        {"causes": ["a\nb"]},
        {"causes": ["low\ud800"]},
        [("causes", ["low"])],  # not a mapping
    ],
    ids=["string", "none", "mapping", "int-key", "empty-key", "newline-key", "surrogate-key", "pairs"],
)
def test_a_malformed_vocabulary_is_refused(vocabularies: Any) -> None:
    """A caller's mistake stops the check with ContractError, never a silent pass or a crash."""
    with pytest.raises(ContractError, match="vocabular"):
        check_run(_contract(CAUSE_KNOWN), RUN, [], vocabularies=vocabularies)


def test_required_event_per_document_and_output_role() -> None:
    """required_event: each document needs a matching event, with the named output role when set."""
    rule = {
        "id": "S0.intake",
        "stage": "S0",
        "severity": "error",
        "class": "integrity",
        "check": "required_event",
        "match": {"kind": ["handoff"], "node": ["dataset"]},
        "params": {"output_role": "original"},
    }
    good, no_role, absent = "a" * 64, "b" * 64, "c" * 64
    events = [
        _event(
            0,
            good,
            kind="handoff",
            node="dataset",
            outputs=[{"role": "original", "sha256": "0" * 64, "size": 1}],
        ),
        _event(0, no_role, kind="handoff", node="dataset", outputs=[]),
        _event(0, absent, kind="decision", node="classify"),
        _event(0, "_run", kind="handoff", node="start"),  # run-level events are not documents
    ]
    report = check_run(_contract(rule), RUN, events)
    assert report.documents == 3
    assert [(f.doc_id, f.reason) for f in report.results[0].examples] == [
        (no_role, "output_role_absent"),
        (absent, "absent"),
    ]
    assert report.excluded_documents() == {no_role, absent}
    assert not report.zeroed_documents()
    odd = _event(0, good, kind="handoff", node="dataset", outputs={"role": "original"})
    assert [f.reason for f in check_run(_contract(rule), RUN, [odd]).results[0].examples] == [
        "output_role_absent"
    ]  # a non-list outputs value names no role and does not crash


def test_warnings_never_make_a_document_unfit() -> None:
    """A failed warning rule is counted but keeps the report ok and the document in."""
    rule = {**RANGE, "severity": "warning"}
    report = check_run(_contract(rule), RUN, [_event(decision=[{"p": 2}])])
    assert report.ok and report.results[0].failed == 1 and not report.excluded_documents()


def test_examples_are_capped_but_counts_are_not() -> None:
    """max_examples caps the listed failures; failed counts every one."""
    events = [_event(i, decision=[{"p": 9}]) for i in range(5)]
    report = check_run(_contract(RANGE, max_examples=2), RUN, events)
    assert report.results[0].failed == 5 and len(report.results[0].examples) == 2


def test_report_never_carries_event_values() -> None:
    """Regression guard: no value read from an event (document or model text) reaches the report."""
    marker = "SECRET-MARKER-7f3a"
    rule = {
        "id": "S6.cause",
        "stage": "S6",
        "severity": "error",
        "class": "integrity",
        "check": "nonempty_when",
        "params": {"when_path": "decision.stage", "when_equals": "review", "path": "decision.causes"},
    }
    events = [
        _event(
            kind="output", decision={"stage": "review", "causes": "", "note": marker}, payload={"t": marker}
        ),
        _event(1, decision=[{"p": marker}]),
    ]
    report = check_run(_contract(rule, {**RANGE, "match": {"kind": ["decision"]}}), RUN, events)
    assert report.results[0].failed == 1 and report.results[1].failed == 1
    assert marker not in repr(report.to_dict()) and marker not in repr(report)


def test_wrong_origin_is_refused() -> None:
    """A contract only checks runs from the origins it covers (engine runs need their own lineage)."""
    with pytest.raises(ContractError, match="origin"):
        check_run(_contract(RANGE), {"run_id": "r1", "origin": "engine"}, [])


@pytest.mark.parametrize(
    ("rules", "message"),
    [
        ([{**RANGE, "check": "no_such_check"}], "unknown check kind"),
        ([{**RANGE, "params": {"path": "decision[].p"}}], "invalid rule params"),
        ([{**RANGE, "params": {**RANGE["params"], "extra": 1}}], "invalid rule params"),
        ([{**RANGE, "params": {**RANGE["params"], "path": "Decision..p"}}], "invalid rule params"),
        ([RANGE, RANGE], "duplicate rule id"),
        ([{**RANGE, "stage": "S2"}], "must start with its stage"),
        ([{**STAGE_ONE_OF, "params": {"path": "decision.stage", "values": []}}], "invalid rule params"),
        (
            [{**CAUSE_KNOWN, "params": {**CAUSE_KNOWN["params"], "allow_patterns": ["(["]}}],
            "invalid rule params",
        ),
        ([{**CAUSE_KNOWN, "params": {**CAUSE_KNOWN["params"], "members": ["low"]}}], "invalid rule params"),
    ],
    ids=[
        "unknown-check",
        "missing-param",
        "extra-param",
        "bad-path",
        "duplicate-id",
        "stage-mismatch",
        "one-of-no-values",
        "vocabulary-bad-pattern",
        "vocabulary-members-in-file",
    ],
)
def test_malformed_contracts_are_refused(tmp_path: Path, rules: list[dict[str, Any]], message: str) -> None:
    """load_contract validates every rule's parameters up front, not at check time."""
    import json

    path = tmp_path / "v1.json"
    path.write_text(
        json.dumps(
            {
                "contract": "stages",
                "lineage": "t",
                "version": 1,
                "origins": ["imported_sandbox"],
                "run_doc_ids": ["_run"],
                "rules": rules,
            }
        )
    )
    with pytest.raises(ContractError, match=message):
        load_contract(path)


def test_output_failures_are_zeroed_not_excluded() -> None:
    """Regression guard (#44 review): a model's output defect keeps the document in, scored 0.

    Leaving it out would raise the headline whenever a model fails on hard documents.
    """
    intake = {
        "id": "S0.intake",
        "stage": "S0",
        "severity": "error",
        "class": "integrity",
        "check": "required_event",
        "match": {"kind": ["handoff"]},
    }
    broken_record, bad_output, both = "b" * 64, "c" * 64, "d" * 64
    events = [
        _event(0, broken_record, decision=[{"p": 0.5}]),
        _event(0, bad_output, kind="handoff"),
        _event(1, bad_output, decision=[{"p": 7}]),
        _event(0, both, decision=[{"p": 7}]),
    ]
    report = check_run(_contract(intake, {**RANGE, "match": {"kind": ["decision"]}}), RUN, events)
    assert report.excluded_documents() == {broken_record, both}
    assert report.zeroed_documents() == {bad_output}
    assert not report.ok
    summary = report.to_dict()
    assert (summary["excluded_documents"], summary["zeroed_documents"]) == (2, 1)


def test_a_rule_without_a_class_is_refused() -> None:
    """Every rule must say whether it guards the record or a model's output."""
    import pydantic

    rule = {k: v for k, v in RANGE.items() if k != "class"}
    with pytest.raises(pydantic.ValidationError):
        _contract(rule)


def test_failures_are_counted_by_kind() -> None:
    """The owner asked that every failure be classified: counts by class, stage and reason."""
    intake = {
        "id": "S0.intake",
        "stage": "S0",
        "severity": "error",
        "class": "integrity",
        "check": "required_event",
        "match": {"kind": ["handoff"]},
    }
    events = [
        _event(0, "b" * 64, decision=[{"p": 7}, {"p": math.inf}]),
        _event(0, "c" * 64, decision=[{"p": -1}]),
        _event(1, "c" * 64, kind="handoff"),
    ]
    report = check_run(_contract(intake, {**RANGE, "match": {"kind": ["decision"]}}), RUN, events)
    assert report.failure_summary() == [
        {"class": "output", "stage": "S1", "reason": "out_of_range", "severity": "error", "failures": 2},
        {"class": "integrity", "stage": "S0", "reason": "absent", "severity": "error", "failures": 1},
        {"class": "output", "stage": "S1", "reason": "not_finite", "severity": "error", "failures": 1},
    ]
    assert report.results[1].reasons == {"out_of_range": 2, "not_finite": 1}
    assert report.to_dict()["failure_summary"] == report.failure_summary()


# --- run-scope checks (M1b, issue #38) ---------------------------------------------------


def _run_rule(rule_id: str, check: str, severity: str = "error", **extra: Any) -> dict[str, Any]:
    return {"id": rule_id, "stage": "S0", "severity": severity, "class": "integrity", "check": check, **extra}


DOC_B = "b" * 64


@pytest.mark.parametrize(
    ("listed", "events", "failed"),
    [
        ([], [], True),
        ([DOC], [], False),  # listed only: counted
        ([], [_event(0)], False),  # seen only: counted
        ([], [_event(0, doc_id="_run")], True),  # run-level events are not documents
    ],
    ids=["empty", "listed-only", "seen-only", "run-events-only"],
)
def test_min_documents_fails_the_run_itself(listed: list[str], events: list[Any], failed: bool) -> None:
    """An empty run fails on the run (no document), and its error refuses the run."""
    report = check_run(
        _contract(_run_rule("S0.docs", "min_documents", params={"min": 1})),
        {**RUN, "document_ids": listed},
        events,
    )
    (result,) = report.results
    assert (result.scope, result.checked) == ("run", 1)
    assert result.failed == int(failed) and result.run_failed is failed
    assert report.run_errors() == (("S0.docs",) if failed else ())
    assert report.ok is not failed
    assert not report.excluded_documents() and not report.zeroed_documents()
    if failed:
        assert [(f.doc_id, f.seq, f.reason) for f in result.examples] == [(None, None, "too_few")]


def test_documents_listed_names_each_unlisted_document() -> None:
    """A document with events the header does not list fails on itself and leaves the headline."""
    report = check_run(
        _contract(_run_rule("S0.listed", "documents_listed")),
        {**RUN, "document_ids": [DOC]},
        [_event(0), _event(0, doc_id=DOC_B), _event(0, doc_id="_run")],
    )
    (result,) = report.results
    assert (result.checked, result.failed, result.run_failed) == (2, 1, False)
    assert report.excluded_documents() == {DOC_B}
    assert report.run_errors() == ()


@pytest.mark.parametrize(
    ("header", "reasons"),
    [
        ({"backend": "openrouter", "source": {"spec_hash": "x"}, "models": {"a": "m"}}, []),
        ({"backend": "unknown", "source": {"spec_hash": "x"}, "models": {"a": "m"}}, ["placeholder"]),
        ({"backend": "", "source": {"spec_hash": "x"}, "models": {"a": "m"}}, ["empty"]),
        ({"backend": None, "source": {"spec_hash": "x"}, "models": {"a": "m"}}, ["null"]),
        ({"source": {"spec_hash": "x"}, "models": {"a": "m"}}, ["missing"]),
        ({"backend": "o", "source": {}, "models": {"a": "m"}}, ["missing"]),
        ({"backend": "o", "source": "flat", "models": {"a": "m"}}, ["wrong_type"]),
        ({"backend": "o", "source": {"spec_hash": "x"}, "models": {}}, ["empty"]),
    ],
    ids=["ok", "placeholder", "empty-string", "null", "missing", "missing-nested", "wrong-type", "empty-map"],
)
def test_header_field_flags_each_gap(header: dict[str, Any], reasons: list[str]) -> None:
    """Each way a header field can be lost is its own reason, on the run itself."""
    rules = [
        _run_rule(
            "S0.backend", "header_field", "warning", params={"path": "backend", "placeholders": ["unknown"]}
        ),
        _run_rule("S0.spec", "header_field", "warning", params={"path": "source.spec_hash"}),
        _run_rule("S0.models", "header_field", "warning", params={"path": "models"}),
    ]
    report = check_run(_contract(*rules), {**RUN, **header}, [_event(0)])
    got = [f.reason for r in report.results for f in r.examples]
    assert got == reasons
    assert all(f.doc_id is None for r in report.results for f in r.examples)
    assert report.ok and report.run_errors() == ()  # warnings never refuse a run


@pytest.mark.parametrize(
    ("payload", "reasons"),
    [
        ({}, []),
        ({"torn": None}, []),
        ({"torn": []}, []),
        ({"torn": [{"file": "f", "bytes": 3}]}, ["not_empty"]),
        ({"torn": 0}, ["not_empty"]),
        ("flat", ["wrong_type"]),  # a payload that is not an object
    ],
    ids=["absent", "null", "empty", "listed", "a-number", "payload-not-an-object"],
)
def test_run_event_empty_reads_matching_run_events_only(payload: dict[str, Any], reasons: list[str]) -> None:
    """Only run-level events matching the rule are read; a document event with the same field is not."""
    rule = _run_rule(
        "S0.torn", "run_event_empty", "warning", match={"node": ["import"]}, params={"path": "payload.torn"}
    )
    events = [
        _event(4, doc_id="_run", node="import", payload=payload),
        _event(5, doc_id="_run", node="other", payload={"torn": ["x"]}),  # not matched
        _event(0, node="import", payload={"torn": ["x"]}),  # a document event: not read
    ]
    report = check_run(_contract(rule), RUN, events)
    (result,) = report.results
    assert result.checked == 1
    assert [(f.doc_id, f.seq, f.reason) for f in result.examples] == [(None, 4, r) for r in reasons]


@pytest.mark.parametrize(
    ("check", "params", "match", "refused"),
    [
        ("header_field", {"path": "models[]"}, {}, True),  # a [] path could resolve to nothing
        ("header_field", {"path": "backend"}, {"kind": ["output"]}, True),
        ("min_documents", {"min": 1}, {"node": ["import"]}, True),
        ("min_documents", {}, {}, True),  # the floor has no code default
        ("documents_listed", {}, {"kind": ["output"]}, True),
        ("run_event_empty", {"path": "payload.torn"}, {"node": ["import"]}, False),
        ("min_documents", {"min": 1}, {"run": {"kind": ["full_pipeline"]}}, False),
    ],
    ids=[
        "header-list-path",
        "header-kind",
        "docs-node",
        "docs-no-min",
        "listed-kind",
        "run-event-node",
        "run-condition",
    ],
)
def test_a_run_rule_refuses_a_filter_it_would_ignore(
    check: str, params: dict[str, Any], match: dict[str, Any], refused: bool
) -> None:
    """A run check that reads no event refuses match.kind and match.node, which would do nothing."""
    rule = _run_rule("S0.r", check, params=params, match=match)
    if refused:
        with pytest.raises(ContractError):
            check_run(_contract(rule), RUN, [])
    else:
        check_run(_contract(rule), RUN, [])


def test_run_rules_honour_run_conditions() -> None:
    """A run-scope rule limited to some runs checks nothing on the others."""
    rule = _run_rule(
        "S0.docs", "min_documents", params={"min": 1}, match={"run": {"kind": ["full_pipeline"]}}
    )
    report = check_run(_contract(rule), {**RUN, "kind": "specialist_only"}, [])
    assert report.results[0].checked == 0 and report.ok


def test_run_failures_carry_no_header_values() -> None:
    """Regression guard: a header value (a model or spec name) never reaches the report."""
    marker = "SECRET-MARKER-9c1d"
    rules = [
        _run_rule(
            "S0.backend", "header_field", "warning", params={"path": "backend", "placeholders": [marker]}
        ),
        _run_rule("S0.listed", "documents_listed"),
    ]
    report = check_run(_contract(*rules), {**RUN, "backend": marker, "document_ids": []}, [_event(0)])
    assert {r.rule_id for r in report.results if r.failed} == {"S0.backend", "S0.listed"}
    assert marker not in repr(report.to_dict()) and marker not in repr(report)
