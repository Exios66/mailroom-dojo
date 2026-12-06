"""Stage contracts: check what crosses each pipeline boundary against versioned rules.

A stage contract is a configuration file (``config/contracts/stages/<lineage>/v<N>.yaml``)
that says what events a run's documents must carry and what their ``payload``,
``decision`` and ``outputs`` must hold, and (run-scope rules) what the run header and the
run's own events must hold (design:
``docs/plans/2026-12-04-mailroom-mcp-gateway-design.md``, section 3). This module is
domain-free: it knows no document class, node or client. Rules name nodes and fields as
data, and each rule's ``check`` is a kind from :data:`CHECKS`, a small registry, so a new
kind is one registered function with its test.

The checker reads events as plain mappings (the JSON form of a record ``Event``: ``run_id``,
``doc_id``, ``seq``, ``kind``, ``node``, ``payload``, ``decision``, ``outputs``), so any
package can call it without importing the record. A report names the rule, the document
hash (none for a failure of the run itself), the event's sequence number and a reason
token. It never holds a value read from an event: no document text, extracted value or
model output can reach a report.

Usage::

    contract = load_contract(Path("config/contracts/stages/legacy/v2.yaml"))
    report = check_run(contract, run_header, events,   # dicts, e.g. Event.model_dump(mode="json")
                       vocabularies={"review_causes": review_cause_keys})
    report.ok                     # no rule with severity "error" failed
    report.excluded_documents()   # integrity failures: leave these documents out of headlines
    report.zeroed_documents()     # output failures: score the affected fields 0
    report.run_errors()           # run-scope error rules that failed on the run itself: refuse it
    report.to_dict()              # JSON-safe, for a report file or a gateway tool
"""

from __future__ import annotations

import functools
import hashlib
import json
import math
import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from mailroom_common.config import ConfigModel, config_hash, load_config
from mailroom_common.errors import MailroomError
from mailroom_common.registry import Registry

__all__ = [
    "CHECKS",
    "Check",
    "ContractError",
    "Failure",
    "Match",
    "Rule",
    "RuleResult",
    "RunView",
    "StageContract",
    "ContractReport",
    "check_run",
    "load_contract",
]

Severity = Literal["error", "warning"]
RuleClass = Literal["integrity", "output"]
Scope = Literal["event", "document", "run"]
_MISSING: Any = object()
_WRONG_TYPE: Any = object()  # a step into something that is neither an object nor a list

CHECKER_VERSION = 2
"""Bumped whenever the checker reads the same contract differently (version 2: ``wrong_type``,
exact ints, run-header conditions), so two reports under one contract hash can be told apart."""


class ContractError(MailroomError):
    """A contract is malformed, or does not apply to the run it was given."""

    code = "contract_error"


# --- the contract file -------------------------------------------------------------


class Match(ConfigModel):
    """Which events a rule looks at: every listed condition must hold."""

    kind: list[str] = Field(default_factory=list)
    node: list[str] = Field(default_factory=list)
    run: dict[str, list[str]] = Field(default_factory=dict)
    """Run-header conditions, such as ``{kind: [full_pipeline]}``: a run whose header field is
    not listed is not checked by the rule at all (it reports ``checked 0``)."""

    def matches(self, event: Mapping[str, Any]) -> bool:
        return (not self.kind or event.get("kind") in self.kind) and (
            not self.node or event.get("node") in self.node
        )

    def matches_run(self, run: Mapping[str, Any]) -> bool:
        return all(run.get(key) in allowed for key, allowed in self.run.items())


class Rule(ConfigModel):
    """One rule: an id such as ``S1.sort_confidence_range``, a severity and a check."""

    id: str = Field(pattern=r"^S[0-9]+\.[a-z0-9_]+$")
    stage: str = Field(pattern=r"^S[0-9]+$")
    severity: Severity
    rule_class: RuleClass = Field(alias="class")
    check: str
    match: Match = Field(default_factory=Match)
    params: dict[str, Any] = Field(default_factory=dict)
    description: str = ""


class StageContract(ConfigModel):
    """A versioned stage contract for one pipeline lineage."""

    contract: Literal["stages"]
    lineage: str = Field(pattern=r"^[a-z0-9_]+$")
    version: int = Field(ge=1)
    origins: list[str] = Field(min_length=1)
    run_doc_ids: list[str]
    """The doc ids that carry run-level events, not documents. Each contract names its own."""
    max_examples: int = Field(default=20, ge=0)
    rules: list[Rule] = Field(min_length=1)


# --- the report --------------------------------------------------------------------


@dataclass(frozen=True)
class Failure:
    """One failure: where (document hash, sequence number) and why (a token), never what.

    ``doc_id`` is ``None`` when a run-scope rule failed on the run itself (an empty run, a
    header that lacks a field, an import that skipped torn lines) rather than on a document.
    """

    doc_id: str | None
    seq: int | None
    reason: str


@dataclass(frozen=True)
class RuleResult:
    """A rule's counts and its first failures (up to the contract's ``max_examples``)."""

    rule_id: str
    stage: str
    severity: Severity
    rule_class: RuleClass
    scope: Scope
    checked: int
    failed: int
    examples: tuple[Failure, ...]
    failed_documents: frozenset[str] = field(repr=False)
    reasons: Mapping[str, int] = field(default_factory=dict)
    run_failed: bool = False
    """True when a failure was on the run itself (``doc_id`` ``None``), not on a document."""


@dataclass(frozen=True)
class ContractReport:
    """The result of :func:`check_run`. ``ok`` is true when no ``error`` rule failed."""

    lineage: str
    version: int
    contract_hash: str
    checker_version: int
    run_id: str
    documents: int
    results: tuple[RuleResult, ...]
    vocabularies: Mapping[str, str] = field(default_factory=dict)
    """The hash of each vocabulary a rule checked values against, by name."""

    @property
    def ok(self) -> bool:
        return not any(r.failed for r in self.results if r.severity == "error")

    def _failed(self, rule_class: RuleClass) -> frozenset[str]:
        out: set[str] = set()
        for r in self.results:
            if r.severity == "error" and r.rule_class == rule_class:
                out |= r.failed_documents
        return frozenset(out)

    def run_errors(self) -> tuple[str, ...]:
        """The ids of ``error`` rules that failed on the run itself, not on a document.

        Such a failure has no document to leave out, so a reader refuses the whole run (an
        empty run is never scored as a run with nothing wrong in it).
        """
        return tuple(r.rule_id for r in self.results if r.severity == "error" and r.run_failed)

    def excluded_documents(self) -> frozenset[str]:
        """Documents that failed an ``error`` rule of class ``integrity``: the record is broken.

        A reader leaves these out of headline rows and counts them in ``contract_failures``.
        """
        return self._failed("integrity")

    def zeroed_documents(self) -> frozenset[str]:
        """Documents that failed an ``error`` rule of class ``output``: a model's output is bad.

        A reader keeps these in headline rows and scores the affected fields 0, so a model
        failure is never rewarded by leaving the document out (design section 3.1).
        """
        return self._failed("output") - self._failed("integrity")

    def failure_summary(self) -> list[dict[str, Any]]:
        """Failures counted by kind: one row per (class, stage, reason, severity), largest first.

        This is what tells a broken import (``integrity``, ``absent``) from a model that
        misreads values (``output``, ``out_of_range``) at a glance, without reading examples.
        """
        counts: dict[tuple[str, str, str, str], int] = {}
        for r in self.results:
            for reason, n in r.reasons.items():
                key = (r.rule_class, r.stage, reason, r.severity)
                counts[key] = counts.get(key, 0) + n
        rows = [
            {"class": c, "stage": st, "reason": rs, "severity": sv, "failures": n}
            for (c, st, rs, sv), n in counts.items()
        ]
        return sorted(rows, key=lambda row: (-row["failures"], row["class"], row["stage"], row["reason"]))

    def to_dict(self) -> dict[str, Any]:
        return {
            "lineage": self.lineage,
            "version": self.version,
            "contract_hash": self.contract_hash,
            "checker_version": self.checker_version,
            "run_id": self.run_id,
            "documents": self.documents,
            "vocabularies": dict(self.vocabularies),
            "ok": self.ok,
            "run_errors": list(self.run_errors()),
            "excluded_documents": len(self.excluded_documents()),
            "zeroed_documents": len(self.zeroed_documents()),
            "failure_summary": self.failure_summary(),
            "rules": [
                {
                    "rule_id": r.rule_id,
                    "stage": r.stage,
                    "severity": r.severity,
                    "class": r.rule_class,
                    "scope": r.scope,
                    "checked": r.checked,
                    "failed": r.failed,
                    "reasons": dict(sorted(r.reasons.items())),
                    "run_failed": r.run_failed,
                    "examples": [{"doc_id": f.doc_id, "seq": f.seq, "reason": f.reason} for f in r.examples],
                }
                for r in self.results
            ],
        }


# --- paths into an event -----------------------------------------------------------


def _resolve(event: Mapping[str, Any], path: str) -> list[Any]:
    """Every value at a dotted path; ``name[]`` steps into each item of a list.

    A missing key yields the ``_MISSING`` marker, so callers can tell "absent" from
    ``None``. A step into a value that is neither an object nor (for ``[]``) a list yields
    ``_WRONG_TYPE``: a string, a number or a nested list where an object belongs is a
    defect, never read as "absent" (an ``optional`` rule would otherwise pass it).
    """
    values: list[Any] = [event]
    for step in path.split("."):
        each = step.endswith("[]")
        key = step[:-2] if each else step
        nxt: list[Any] = []
        for v in values:
            if v is _MISSING or v is _WRONG_TYPE:
                nxt.append(v)
                continue
            if v is None:  # a null parent: its children are absent
                nxt.append(_MISSING)
                continue
            if not isinstance(v, Mapping):
                nxt.append(_WRONG_TYPE)
                continue
            got = v.get(key, _MISSING)
            if each:
                if isinstance(got, list):
                    # a null inside a list is a defect, not an absent value
                    nxt.extend(_WRONG_TYPE if item is None else item for item in got)
                elif isinstance(got, Mapping):
                    nxt.append(got)  # a lone object where a list is allowed (``decision``)
                elif got is _MISSING or got is None:
                    nxt.append(_MISSING)
                else:
                    nxt.append(_WRONG_TYPE)
            else:
                nxt.append(got)
        values = nxt
    return values


# --- checks ------------------------------------------------------------------------


class _Params(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


@dataclass(frozen=True)
class Check:
    """A rule kind: its parameter model, its scope and its function.

    An ``event`` check returns the reason tokens for one event (empty when it passes). A
    ``document`` check is called once per document with every matching event's index in
    that document's events and returns one reason token, or ``None`` when it passes. A
    ``run`` check is called once per run with a :class:`RunView` and returns how many things
    it checked and its failures, each a ``(doc_id, seq, reason)`` with ``doc_id`` ``None``
    for a failure of the run itself.
    """

    params: type[_Params]
    scope: Scope
    fn: Callable[..., Any]
    uses_vocabulary: bool = False
    reads_run_events: bool = False
    """For a ``run`` check: true when it reads the run's own events, so a rule's
    ``match.kind`` and ``match.node`` filter them. A run check that reads none refuses them."""
    """When true, the rule's params name a vocabulary the caller supplies to check_run,
    and ``fn`` is called with ``members`` (that vocabulary's keys) as a keyword."""


CHECKS: Registry[Check] = Registry("stage_contract_check")


_PATH = r"^[a-z_]+(\[\])?(\.[a-z_]+(\[\])?)*$"


class _PathParams(_Params):
    path: str = Field(pattern=_PATH)
    allow_null: bool = False


def _required_field(p: _PathParams, event: Mapping[str, Any]) -> list[str]:
    reasons = []
    for v in _resolve(event, p.path):
        if v is _MISSING:
            reasons.append("missing")
        elif v is _WRONG_TYPE:
            reasons.append("wrong_type")
        elif v is None and not p.allow_null:
            reasons.append("null")
    return reasons


CHECKS.register("required_field", Check(_PathParams, "event", _required_field))


class _RangeParams(_PathParams):
    min: float
    max: float
    optional: bool = False

    @model_validator(mode="after")
    def _ordered(self) -> _RangeParams:
        if not self.min <= self.max:  # also refuses a NaN bound
            raise ValueError("min must not exceed max")
        return self


def _number_range(p: _RangeParams, event: Mapping[str, Any]) -> list[str]:
    reasons = []
    for v in _resolve(event, p.path):
        if v is _MISSING:
            if not p.optional:
                reasons.append("missing")
        elif v is _WRONG_TYPE:
            reasons.append("wrong_type")
        elif v is None:
            if not p.allow_null:
                reasons.append("null")
        elif isinstance(v, bool) or not isinstance(v, (int, float)):
            reasons.append("not_a_number")
        elif isinstance(v, float) and not math.isfinite(v):
            reasons.append("not_finite")
        elif not p.min <= v <= p.max:  # exact for any int, however large (no float conversion)
            reasons.append("out_of_range")
    return reasons


CHECKS.register("number_range", Check(_RangeParams, "event", _number_range))


class _OneOfParams(_PathParams):
    values: list[str | int] = Field(min_length=1)


def _one_of(p: _OneOfParams, event: Mapping[str, Any]) -> list[str]:
    reasons = []
    for v in _resolve(event, p.path):
        if v is _MISSING:
            reasons.append("missing")
        elif v is _WRONG_TYPE:
            reasons.append("wrong_type")
        elif v is None:
            if not p.allow_null:
                reasons.append("null")
        elif not any(type(v) is type(a) and v == a for a in p.values):  # True is not 1
            reasons.append("not_allowed")
    return reasons


CHECKS.register("one_of", Check(_OneOfParams, "event", _one_of))


class _WhenParams(_Params):
    when_path: str = Field(pattern=_PATH)
    when_equals: str | int | bool
    path: str = Field(pattern=_PATH)


def _nonempty_when(p: _WhenParams, event: Mapping[str, Any]) -> list[str]:
    if p.when_equals not in [
        v for v in _resolve(event, p.when_path) if v is not _MISSING and v is not _WRONG_TYPE
    ]:
        return []
    reasons = []
    for v in _resolve(event, p.path):
        if v is _WRONG_TYPE:
            reasons.append("wrong_type")
        elif v is _MISSING or v is None:
            reasons.append("missing")
        elif not isinstance(v, list):  # a string or an object is not a list of tokens
            reasons.append("wrong_type")
        elif len(v) == 0:
            reasons.append("empty")
    return reasons


CHECKS.register("nonempty_when", Check(_WhenParams, "event", _nonempty_when))


class _VocabParams(_Params):
    path: str = Field(pattern=_PATH)
    vocabulary: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    allow_patterns: list[str] = Field(default_factory=list)
    """Items matching one of these pass on their shape alone (composite tokens whose parts
    vary, such as a decision point's ``decision_point:<slot>:<cause>``)."""
    extra_values: list[str] = Field(default_factory=list)
    """Values this contract accepts beside the vocabulary's keys (a lineage's own tokens that
    the shared dictionary does not hold), each named in the contract file."""
    opaque_keys: list[str] = Field(default_factory=list)
    """An item that is a mapping with exactly these keys passes: a writer stored a digest in
    place of a value too long to keep (the record importer's ``{sha256, chars}``)."""

    @model_validator(mode="after")
    def _compiles(self) -> _VocabParams:
        for pattern in self.allow_patterns:
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ValueError("allow_patterns holds an invalid regular expression") from exc
        return self


def _in_vocabulary(p: _VocabParams, event: Mapping[str, Any], *, members: frozenset[str]) -> list[str]:
    reasons = []
    for v in _resolve(event, p.path):
        if v is _MISSING or v is None:
            continue  # absent: a nonempty rule says whether the list is required
        if v is _WRONG_TYPE:
            reasons.append("wrong_type")
        elif p.opaque_keys and isinstance(v, Mapping) and set(v) == set(p.opaque_keys):
            continue
        elif not (
            isinstance(v, str)
            and (
                v in members
                or v in p.extra_values
                or any(re.fullmatch(pattern, v) for pattern in p.allow_patterns)
            )
        ):
            reasons.append("unknown_token")
    return reasons


CHECKS.register("in_vocabulary", Check(_VocabParams, "event", _in_vocabulary, uses_vocabulary=True))


class _EventParams(_Params):
    output_role: str | None = None


def _required_event(p: _EventParams, matched: list[Mapping[str, Any]]) -> str | None:
    if not matched:
        return "absent"
    if p.output_role is None:
        return None
    for e in matched:
        outputs = e.get("outputs") or []
        if not isinstance(outputs, list):
            continue  # not a list of blob references: no output role can be named
        if any(isinstance(o, Mapping) and o.get("role") == p.output_role for o in outputs):
            return None
    return "output_role_absent"


CHECKS.register("required_event", Check(_EventParams, "document", _required_event))


# --- run-scope checks --------------------------------------------------------------


@dataclass(frozen=True)
class RunView:
    """What a ``run`` check sees: the header, the run's own events and its document ids.

    ``events`` are the run-level events (those whose ``doc_id`` is one of the contract's
    ``run_doc_ids``) that match the rule's ``match``; ``listed`` are the documents the header
    names, ``seen`` those that have at least one event.
    """

    header: Mapping[str, Any]
    events: tuple[Mapping[str, Any], ...]
    listed: frozenset[str]
    seen: frozenset[str]


RunFailure = tuple[str | None, int | None, str]


def _seq(event: Mapping[str, Any]) -> int | None:
    seq = event.get("seq")
    return seq if isinstance(seq, int) and not isinstance(seq, bool) else None


class _MinDocsParams(_Params):
    min: int = Field(ge=1)
    """Required: the contract names its own floor (tuning is configuration, not a code default)."""


def _min_documents(p: _MinDocsParams, view: RunView) -> tuple[int, list[RunFailure]]:
    """The run holds at least ``min`` documents, listed in its header or seen in its events."""
    return 1, ([] if len(view.listed | view.seen) >= p.min else [(None, None, "too_few")])


CHECKS.register("min_documents", Check(_MinDocsParams, "run", _min_documents))


def _documents_listed(p: _Params, view: RunView) -> tuple[int, list[RunFailure]]:
    """Every document with events is one the run header lists (``document_ids``)."""
    return len(view.seen), [(d, None, "unlisted") for d in sorted(view.seen - view.listed)]


CHECKS.register("documents_listed", Check(_Params, "run", _documents_listed))


class _HeaderParams(_Params):
    path: str = Field(pattern=r"^[a-z_]+(\.[a-z_]+)*$")
    """A dotted path into the header; no ``[]`` step, so a path always names one value."""
    placeholders: list[str] = Field(default_factory=list)
    """Values a writer puts in place of one it did not have (the importer's ``unknown``)."""


def _header_field(p: _HeaderParams, view: RunView) -> tuple[int, list[RunFailure]]:
    """A run-header field is present, not null, not empty and not a placeholder."""
    reasons = []
    for v in _resolve(view.header, p.path):
        if v is _MISSING:
            reasons.append("missing")
        elif v is _WRONG_TYPE:
            reasons.append("wrong_type")
        elif v is None:
            reasons.append("null")
        elif isinstance(v, (str, list, Mapping)) and len(v) == 0:
            reasons.append("empty")
        elif isinstance(v, str) and v in p.placeholders:
            reasons.append("placeholder")
    return 1, [(None, None, r) for r in dict.fromkeys(reasons)]


CHECKS.register("header_field", Check(_HeaderParams, "run", _header_field))


class _RunEventEmptyParams(_Params):
    path: str = Field(pattern=_PATH)


def _run_event_empty(p: _RunEventEmptyParams, view: RunView) -> tuple[int, list[RunFailure]]:
    """No matching run-level event holds a non-empty value at ``path``.

    For a run-level event that records what went wrong, such as the importer's
    ``skipped_torn_lines``: the run is checked once, and it fails when any such event names
    something. A missing, null or empty value passes.
    """
    failures: list[RunFailure] = []
    for event in view.events:
        for v in _resolve(event, p.path):
            if v is _MISSING or v is None:
                continue
            if v is _WRONG_TYPE:
                failures.append((None, _seq(event), "wrong_type"))
            elif not (isinstance(v, (str, list, Mapping)) and len(v) == 0):
                failures.append((None, _seq(event), "not_empty"))
    return 1, failures


CHECKS.register(
    "run_event_empty", Check(_RunEventEmptyParams, "run", _run_event_empty, reads_run_events=True)
)


# --- loading and checking ----------------------------------------------------------


def _bind(contract: StageContract) -> list[tuple[Rule, Check, _Params]]:
    bound = []
    ids: set[str] = set()
    for rule in contract.rules:
        if rule.id in ids:
            raise ContractError("duplicate rule id", rule=rule.id)
        ids.add(rule.id)
        if not rule.id.startswith(rule.stage + "."):
            raise ContractError("rule id must start with its stage", rule=rule.id, stage=rule.stage)
        if rule.check not in CHECKS.names():
            raise ContractError("unknown check kind", rule=rule.id, check=rule.check, known=CHECKS.names())
        check = CHECKS.get(rule.check)
        if check.scope == "run" and not check.reads_run_events and (rule.match.kind or rule.match.node):
            # it reads no event, so the filter would silently do nothing
            raise ContractError(
                "this run check reads no events: match.kind and match.node do not apply", rule=rule.id
            )
        try:
            params = check.params.model_validate(rule.params)
        except ValidationError as exc:
            raise ContractError("invalid rule params", rule=rule.id, errors=exc.error_count()) from None
        bound.append((rule, check, params))
    return bound


def load_contract(path: Path) -> StageContract:
    """Load and validate a contract file, including every rule's parameters."""
    contract = load_config(path, StageContract)
    _bind(contract)
    return contract


def _vocabulary_hash(members: frozenset[str]) -> str:
    """sha256 of the sorted keys as a JSON list: the same keys give the same hash."""
    return hashlib.sha256(json.dumps(sorted(members)).encode()).hexdigest()


def _vocabulary_members(rule_id: str, name: str, keys: Any) -> frozenset[str]:
    """A supplied vocabulary's keys, refused unless it is a collection of non-empty strings."""
    if isinstance(keys, (str, bytes, Mapping)) or not isinstance(keys, Iterable):
        raise ContractError("a vocabulary must be a collection of keys", rule=rule_id, vocabulary=name)
    members = list(keys)
    if not all(isinstance(m, str) and m and m.isprintable() and m.isascii() for m in members):
        raise ContractError(
            "a vocabulary key must be a printable ASCII string", rule=rule_id, vocabulary=name
        )
    return frozenset(members)


def check_run(
    contract: StageContract,
    run: Mapping[str, Any],
    events: Iterable[Mapping[str, Any]],
    *,
    vocabularies: Mapping[str, Iterable[str]] | None = None,
) -> ContractReport:
    """Check one run's events against a contract and return a report.

    ``run`` is the run header (``run_id`` and ``origin`` are read); ``events`` are the
    run's events in any order. ``vocabularies`` maps a vocabulary name to its keys, for
    rules that check values against one (``in_vocabulary``); this module reads no
    dictionary itself, so the caller loads them (the command loads the shipped ones).
    Raises :class:`ContractError` when the run's origin is not one the contract covers, or
    when a rule's vocabulary is not supplied.
    """
    origin = run.get("origin")
    if origin not in contract.origins:
        raise ContractError(
            "contract does not cover this run's origin", origin=origin, covers=contract.origins
        )
    run_id = str(run.get("run_id"))
    bound = _bind(contract)
    run_docs = set(contract.run_doc_ids)
    if vocabularies is not None and not isinstance(vocabularies, Mapping):
        raise ContractError("vocabularies must map a name to its keys")
    supplied = vocabularies or {}
    used: dict[str, frozenset[str]] = {}
    fns: list[Callable[..., Any]] = []
    for rule, check, params in bound:
        if not check.uses_vocabulary:
            fns.append(check.fn)
            continue
        if not isinstance(params, _VocabParams):  # every vocabulary check takes these params
            raise ContractError("a vocabulary check has no vocabulary param", rule=rule.id)
        name = params.vocabulary
        if name not in supplied:
            raise ContractError("vocabulary not supplied", rule=rule.id, vocabulary=name)
        if name not in used:
            used[name] = _vocabulary_members(rule.id, name, supplied[name])
        members = used[name]
        fns.append(functools.partial(check.fn, members=members))

    checked = [0] * len(bound)
    failures: list[list[Failure]] = [[] for _ in bound]
    doc_matches: list[dict[str, list[Mapping[str, Any]]]] = [{} for _ in bound]
    # A document the run header lists counts even when none of its events arrived, so a
    # document-scope rule (such as a required intake event) reports it as absent.
    header_ids = run.get("document_ids")
    listed: set[str] = {
        d
        for d in (header_ids if isinstance(header_ids, list) else [])
        if isinstance(d, str) and d not in run_docs
    }
    seen: set[str] = set()
    run_events: list[Mapping[str, Any]] = []
    active = [rule.match.matches_run(run) for rule, _, _ in bound]

    for event in events:
        if not isinstance(event, Mapping):
            raise ContractError("an event is not a mapping", type=type(event).__name__)
        doc_id = str(event.get("doc_id"))
        if doc_id in run_docs:
            run_events.append(event)  # run-level events: only run-scope rules read them
            continue
        seen.add(doc_id)
        for i, (rule, check, params) in enumerate(bound):
            if check.scope == "run" or not active[i] or not rule.match.matches(event):
                continue
            if check.scope == "document":
                doc_matches[i].setdefault(doc_id, []).append(event)
                continue
            checked[i] += 1
            for reason in dict.fromkeys(fns[i](params, event)):
                failures[i].append(Failure(doc_id, _seq(event), reason))

    documents = listed | seen

    results = []
    for i, (rule, check, params) in enumerate(bound):
        if check.scope == "document" and active[i]:
            for doc_id in sorted(documents):
                checked[i] += 1
                reason = fns[i](params, doc_matches[i].get(doc_id, []))
                if reason is not None:
                    failures[i].append(Failure(doc_id, None, reason))
        elif check.scope == "run" and active[i]:
            view = RunView(
                header=run,
                events=tuple(e for e in run_events if rule.match.matches(e)),
                listed=frozenset(listed),
                seen=frozenset(seen),
            )
            checked[i], found = fns[i](params, view)
            failures[i].extend(Failure(d, s, r) for d, s, r in found)
        fails = sorted(
            failures[i],
            key=lambda f: (f.doc_id is not None, f.doc_id or "", -1 if f.seq is None else f.seq, f.reason),
        )
        results.append(
            RuleResult(
                rule_id=rule.id,
                stage=rule.stage,
                severity=rule.severity,
                rule_class=rule.rule_class,
                scope=check.scope,
                checked=checked[i],
                failed=len(fails),
                examples=tuple(fails[: contract.max_examples]),
                failed_documents=frozenset(f.doc_id for f in fails if f.doc_id is not None),
                reasons=dict(Counter(f.reason for f in fails)),
                run_failed=any(f.doc_id is None for f in fails),
            )
        )
    return ContractReport(
        lineage=contract.lineage,
        version=contract.version,
        contract_hash=config_hash(contract),
        checker_version=CHECKER_VERSION,
        run_id=run_id,
        documents=len(documents),
        results=tuple(results),
        vocabularies={name: _vocabulary_hash(m) for name, m in sorted(used.items())},
    )
