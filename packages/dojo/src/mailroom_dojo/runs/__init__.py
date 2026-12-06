"""Score a whole run from the record: ``score_run`` and its ``Scorecard`` (issue #48).

The Dojo reads a run, never writes it. :func:`open_sealed_run` (``record_reader.py``, the only
module here that imports ``mailroom_record``) verifies one sealed run and exposes its events up
to the last seal; :func:`score_run` (``score.py``) passes them through the stage-contract gate
(``contracts_gate.py``), reads each document's final outcome (``outcomes.py``), scores it on its
effective schema with label tiers, and returns a frozen :class:`Scorecard` (``scorecard.py``)
whose rows are keyed by label slice (ADR-0026). Refusals are named in ``errors.py``.

Usage::

    run = open_sealed_run(log, blobs, run_id)
    card = score_run(run, labels, profile, lineages, load_metric_table(),
                     pins=RunPins(snapshot_id=labels.snapshot_id))
    card.headline(table)      # trusted slice only
    card.to_json()            # canonical bytes; card.scorecard_hash, card.inputs_hash

Run-scope stage-contract rules (#96) are not on this branch; when #96 is merged in, a failed
run-scope error rule refuses the run (``contracts_gate.py`` says how).
"""

from .contracts_gate import CONTRACT_POLICIES, ContractFailureRow
from .errors import (
    ContractRunRefused,
    EvidenceCheckUnavailable,
    PinMismatchError,
    RunDamagedError,
    RunPrunedError,
    ScoreRunRefused,
    UnsealedRunError,
)
from .outcomes import LEGACY_SELECTORS, OUTCOME_STATES, Outcome, OutcomeSelectors, read_outcome
from .record_reader import BlobUnavailable, SealedRun, StoredSealedRun, open_sealed_run
from .score import RunPins, SchemaProvider, score_run
from .scorecard import (
    DOCUMENT_BUCKETS,
    SCORECARD_FORMAT,
    DocumentCounts,
    DocumentResult,
    Scorecard,
    ScorecardProvenance,
    ScoreRow,
)

__all__ = [
    "CONTRACT_POLICIES",
    "DOCUMENT_BUCKETS",
    "LEGACY_SELECTORS",
    "OUTCOME_STATES",
    "SCORECARD_FORMAT",
    "BlobUnavailable",
    "ContractFailureRow",
    "ContractRunRefused",
    "DocumentCounts",
    "DocumentResult",
    "EvidenceCheckUnavailable",
    "Outcome",
    "OutcomeSelectors",
    "PinMismatchError",
    "RunDamagedError",
    "RunPins",
    "RunPrunedError",
    "SchemaProvider",
    "ScoreRow",
    "ScoreRunRefused",
    "Scorecard",
    "ScorecardProvenance",
    "SealedRun",
    "StoredSealedRun",
    "UnsealedRunError",
    "open_sealed_run",
    "read_outcome",
    "score_run",
]
