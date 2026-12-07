"""The stage-contract gate ``score_run`` passes a run through before any score (issue #48, item 3).

:func:`gate_run` calls the domain-free checker (``mailroom_common.contracts.check_run``) on the
JSON form of the run header and its **sealed** events, and applies the policy:

- ``exclude`` (the default): a document that failed an ``error`` rule of class ``integrity``
  (the record is broken) leaves every score row and is counted under that rule; a document
  that failed an ``error`` rule of class ``output`` (a model's output is bad) stays in and is
  scored with no prediction, so every requested field scores 0, as the checker's
  ``zeroed_documents`` says (a model failure is never rewarded by leaving it out); warnings
  are counted only.
- ``refuse``: any failed ``error`` rule refuses the whole run
  (:class:`~.errors.ContractRunRefused`). Owner question 4 on #44 picks between the two; the
  policy is an argument, so either answer is configuration.

With no contract, the scorecard says "contracts not checked".

A failed run-scope ``error`` rule (a failure on the run itself, ``ContractReport.run_errors``,
#96; for example an empty run in ``legacy`` v2) refuses the run under both policies, code
``run_contract_failed``: no document can be left out to keep the rest honest.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from mailroom_common.contracts import ContractError, ContractReport, StageContract, check_run

from .errors import ContractRunRefused
from .record_reader import Event, Run

__all__ = [
    "CONTRACT_POLICIES",
    "ContractFailureRow",
    "ContractGate",
    "ContractPolicy",
    "check_contract_policy",
    "gate_run",
]

#: The contract policies ``score_run`` and :func:`gate_run` take (the module doc says what each does).
ContractPolicy = Literal["exclude", "refuse"]
#: The same policies as a tuple, for checks and messages (a literal tuple: module state stays immutable;
#: ``test_score_run`` checks it equals ``get_args(ContractPolicy)``).
CONTRACT_POLICIES: tuple[str, ...] = ("exclude", "refuse")


def check_contract_policy(policy: str) -> None:
    """Refuse a policy that is not one of :data:`CONTRACT_POLICIES` (``ValueError``)."""
    if policy not in CONTRACT_POLICIES:
        raise ValueError(f"contract_policy must be one of {', '.join(CONTRACT_POLICIES)}, not {policy!r}")


@dataclass(frozen=True)
class ContractFailureRow:
    """One failed rule: its counts and what the failure did to the scores (``effect``).

    ``effect`` is ``excluded`` (integrity error: the documents left every score row),
    ``zeroed`` (output error: scored with no prediction) or ``reported`` (a warning). ``failed``
    counts failures (events or documents, by the rule's scope); ``documents`` counts the distinct
    documents. ``reasons`` counts reason tokens.
    """

    rule_id: str
    stage: str
    severity: str
    rule_class: str
    scope: str
    effect: str
    checked: int
    failed: int
    documents: int
    reasons: tuple[tuple[str, int], ...]

    def to_dict(self) -> dict[str, Any]:
        """A plain dict for JSON output."""
        return {
            "rule_id": self.rule_id,
            "stage": self.stage,
            "severity": self.severity,
            "class": self.rule_class,
            "scope": self.scope,
            "effect": self.effect,
            "checked": self.checked,
            "failed": self.failed,
            "documents": self.documents,
            "reasons": dict(self.reasons),
        }


@dataclass(frozen=True)
class ContractGate:
    """What the gate decided: which documents leave the rows, which score 0, each document's failed
    rule ids, the failure rows and the contract's provenance."""

    excluded: frozenset[str]
    zeroed: frozenset[str]
    rules_by_document: Mapping[str, tuple[str, ...]]
    failure_rows: tuple[ContractFailureRow, ...]
    provenance: Mapping[str, Any]


def _not_checked(policy: str) -> ContractGate:
    return ContractGate(
        excluded=frozenset(),
        zeroed=frozenset(),
        rules_by_document={},
        failure_rows=(),
        provenance={"checked": False, "reason": "contracts not checked", "policy": policy},
    )


def _effect(severity: str, rule_class: str) -> str:
    if severity != "error":
        return "reported"
    return "excluded" if rule_class == "integrity" else "zeroed"


def gate_run(
    contract: StageContract | None,
    header: Run,
    events: Iterable[Event],
    *,
    policy: ContractPolicy,
    vocabularies: Mapping[str, Iterable[str]] | None = None,
) -> ContractGate:
    """Check the sealed run against ``contract`` and apply ``policy`` (see the module doc)."""
    check_contract_policy(policy)
    if contract is None:
        return _not_checked(policy)
    try:
        report: ContractReport = check_run(
            contract,
            header.model_dump(mode="json"),
            (event.model_dump(mode="json") for event in events),
            vocabularies=vocabularies,
        )
    except ContractError as exc:
        raise ContractRunRefused(
            f"contract {contract.lineage} v{contract.version} cannot check run {header.run_id!r}: {exc}",
            code="contract_error",
        ) from None
    run_errors = report.run_errors()
    if run_errors:
        raise ContractRunRefused(
            f"run {header.run_id!r} fails run-scope rules of contract {report.lineage} v{report.version}: "
            f"{', '.join(sorted(run_errors))}",
            code="run_contract_failed",
        )
    if policy == "refuse" and not report.ok:
        failed = sorted(r.rule_id for r in report.results if r.severity == "error" and r.failed)
        raise ContractRunRefused(
            f"run {header.run_id!r} fails contract {report.lineage} v{report.version}: {', '.join(failed)}"
        )
    rules: dict[str, set[str]] = {}
    rows = []
    for result in report.results:
        for doc_id in result.failed_documents:
            rules.setdefault(doc_id, set()).add(result.rule_id)
        if result.failed:
            rows.append(
                ContractFailureRow(
                    rule_id=result.rule_id,
                    stage=result.stage,
                    severity=result.severity,
                    rule_class=result.rule_class,
                    scope=result.scope,
                    effect=_effect(result.severity, result.rule_class),
                    checked=result.checked,
                    failed=result.failed,
                    documents=len(result.failed_documents),
                    reasons=tuple(sorted(result.reasons.items())),
                )
            )
    return ContractGate(
        excluded=report.excluded_documents(),
        zeroed=report.zeroed_documents(),
        rules_by_document={doc: tuple(sorted(ids)) for doc, ids in sorted(rules.items())},
        failure_rows=tuple(sorted(rows, key=lambda row: row.rule_id)),
        provenance={
            "checked": True,
            "policy": policy,
            "lineage": report.lineage,
            "version": report.version,
            "contract_hash": report.contract_hash,
            "checker_version": report.checker_version,
            "vocabularies": dict(sorted(report.vocabularies.items())),
        },
    )
