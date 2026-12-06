"""Why ``score_run`` refuses a run, by name.

Every refusal that belongs to scoring a whole run is a :class:`ScoreRunRefused` (a
``ValueError``) with a stable ``code``, so a caller (the launcher, the gateway's scoring
tool) can tell the cases apart without parsing messages. Refusals that already exist one
layer down are reused as they are, not wrapped: an unverified document under
``unverified="refuse"`` raises
:class:`~mailroom_dojo.labels_interface.UnverifiedDocumentError`, and a schema the profile
cannot score raises :class:`~mailroom_dojo.field_scoring.SchemaMismatchError` or its
:class:`~mailroom_dojo.field_scoring.PlaceholderSchemaError`.

Messages name run ids, hashes, rule ids, problem kinds and counts, never document text,
label values or extracted values.
"""

from __future__ import annotations

from collections.abc import Iterable

__all__ = [
    "ContractRunRefused",
    "EvidenceCheckUnavailable",
    "PinMismatchError",
    "RunDamagedError",
    "RunPrunedError",
    "ScoreRunRefused",
    "UnsealedRunError",
]


class ScoreRunRefused(ValueError):
    """``score_run`` refused the run; ``code`` names the case."""

    code = "score_run_refused"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        """Keep the message; ``code`` overrides the class's code for a finer case."""
        super().__init__(message)
        if code is not None:
            self.code = code


class UnsealedRunError(ScoreRunRefused):
    """The run is not closed: no seal yet, or a ``service_period`` run, which is never closed. Only a
    sealed run has a fixed set of events to score."""

    code = "run_unsealed"


class RunPrunedError(ScoreRunRefused):
    """The run is pruned in this store: its events are in the archive. Unpack it first."""

    code = "run_pruned"


class RunDamagedError(ScoreRunRefused):
    """``verify_run`` found damage that fails the run; ``kinds`` lists each failing problem kind once."""

    code = "run_damaged"

    def __init__(self, run_id: str, kinds: Iterable[str]) -> None:
        """Name the run and the failing problem kinds (sorted, each once)."""
        self.kinds = tuple(sorted(set(kinds)))
        super().__init__(f"run {run_id!r} fails verification: {', '.join(self.kinds) or 'unknown damage'}")


class PinMismatchError(ScoreRunRefused):
    """A label snapshot or stage contract differs from the one the caller pinned."""

    code = "pin_mismatch"


class ContractRunRefused(ScoreRunRefused):
    """The stage contract refused the run: under ``contract_policy="refuse"`` an ``error`` rule failed
    (code ``contract_failed``), a run-scope ``error`` rule failed on the run itself under either
    policy (code ``run_contract_failed``), or the contract cannot be applied to this run (code
    ``contract_error``: another origin, a vocabulary not supplied)."""

    code = "contract_failed"


class EvidenceCheckUnavailable(ScoreRunRefused):
    """``check_evidence=True`` was asked for, but no evidence-span check exists yet (ADR-0026: it runs
    only on request, and it is not built). Refused rather than reported as checked."""

    code = "evidence_check_unavailable"
