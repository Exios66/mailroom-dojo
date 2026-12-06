"""Read one sealed run from the record, read only: the one module of the Dojo that imports it.

:func:`open_sealed_run` verifies the run with ``mailroom_record.verify_run`` and refuses it
unless it is closed (an experiment run with a seal), not pruned and free of every failing
problem. It returns a :class:`SealedRun`: the run header, the sha256 of the stored
``run.json``, the last verified seal, and the run's events **up to that seal only** (per
document, every event with ``seq`` up to the head hash the seal commits). An event written
after the seal is committed by no seal, so it is never scored: appending to a sealed run does
not change its score. Non-failing notes (a torn tail, events past the seal) are kept as
counts on :attr:`SealedRun.notes`, outside the scorecard.

Read only: this module calls ``verify_run``, ``EventLog.read_run``, ``EventLog.iter_events``,
``list_seals`` and ``BlobStore.get``. It never touches the index (its SQLite file is
written on open), a writer, ``seal_run``, ``create_run``, the maintenance lock or any pack,
prune or import path; ``packages/dojo/tests/test_boundaries.py`` checks the Dojo source
names none of them.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from mailroom_record import BlobRef, BlobStore, Event, EventLog, Run, verify_run
from mailroom_record.blobs import BlobCorrupt, BlobMissing, BlobTombstoned
from mailroom_record.seal import list_seals

from .errors import RunDamagedError, RunPrunedError, UnsealedRunError

__all__ = ["BlobRef", "BlobUnavailable", "Event", "Run", "SealedRun", "StoredSealedRun", "open_sealed_run"]


class BlobUnavailable(LookupError):
    """A blob an event names cannot be read: missing, tombstoned (a lawful deletion) or corrupt.
    ``state`` is ``missing``, ``tombstoned`` or ``corrupt``; the message names the hash only."""

    def __init__(self, sha256: str, state: str) -> None:
        """Name the blob by hash and say which state it is in."""
        super().__init__(f"blob {sha256} is {state}")
        self.sha256 = sha256
        self.state = state


class SealedRun(Protocol):
    """One verified, sealed run as ``score_run`` reads it."""

    @property
    def header(self) -> Run:
        """The run header (``run.json``)."""

    @property
    def run_hash(self) -> str:
        """The sha256 of the stored ``run.json`` bytes."""

    @property
    def seal_n(self) -> int:
        """The number of the seal whose prefix is read."""

    @property
    def seal_hash(self) -> str:
        """That seal's hash."""

    def events(self) -> Iterator[Event]:
        """The sealed prefix: per document (by doc id), events in ``seq`` order up to the seal's head."""

    def read_blob(self, ref: BlobRef) -> bytes:
        """The blob's bytes; :class:`BlobUnavailable` when it cannot be read."""


@dataclass(frozen=True)
class StoredSealedRun:
    """A :class:`SealedRun` read from a store by :func:`open_sealed_run`."""

    header: Run
    run_hash: str
    seal_n: int
    seal_hash: str
    sealed_events: tuple[Event, ...]
    notes: Mapping[str, int]
    blobs: BlobStore

    def events(self) -> Iterator[Event]:
        """The sealed prefix (see :class:`SealedRun`)."""
        return iter(self.sealed_events)

    def read_blob(self, ref: BlobRef) -> bytes:
        """The blob's bytes, checked against its hash by the store."""
        try:
            return self.blobs.get(ref.sha256)
        except BlobTombstoned:
            raise BlobUnavailable(ref.sha256, "tombstoned") from None
        except BlobMissing:
            raise BlobUnavailable(ref.sha256, "missing") from None
        except BlobCorrupt:
            raise BlobUnavailable(ref.sha256, "corrupt") from None


def open_sealed_run(log: EventLog, blobs: BlobStore, run_id: str) -> StoredSealedRun:
    """Verify ``run_id`` and return its sealed prefix (see the module doc).

    Raises :class:`~.errors.RunPrunedError` for a pruned run, :class:`~.errors.UnsealedRunError`
    for a run that is not closed, and :class:`~.errors.RunDamagedError` (listing the failing
    problem kinds) for any failing problem. ``FileNotFoundError`` for an unknown run.
    """
    report = verify_run(log, blobs, run_id)
    if report.pruned_archive is not None:
        raise RunPrunedError(f"run {run_id!r} is pruned in this store; unpack its archive to score it")
    if not report.closed:
        raise UnsealedRunError(
            f"run {run_id!r} is not closed (no seal, or a service period run); only a sealed run is scored"
        )
    failing = [problem.kind for problem in report.problems if problem.fails]
    if failing:
        raise RunDamagedError(run_id, failing)
    notes = dict(sorted(Counter(problem.kind for problem in report.problems if not problem.fails).items()))
    header = log.read_run(run_id)
    run_hash = hashlib.sha256((Path(log.run_dir(run_id)) / "run.json").read_bytes()).hexdigest()
    seals = list_seals(log, run_id)
    # The seal verify checked last: a seal written after verification is not read.
    verified = [seal for seal in seals if seal.n == report.seals_checked - 1]
    if not verified:
        raise RunDamagedError(run_id, ["seal_missing"])
    seal = verified[0]
    events = tuple(_sealed_prefix(log, run_id, seal.doc_heads))
    return StoredSealedRun(
        header=header,
        run_hash=run_hash,
        seal_n=seal.n,
        seal_hash=seal.hash,
        sealed_events=events,
        notes=notes,
        blobs=blobs,
    )


def _sealed_prefix(log: EventLog, run_id: str, heads: Mapping[str, str]) -> Iterator[Event]:
    """Each sealed document's events up to and including its sealed head; nothing after it."""
    done: set[str] = set()
    for event in log.iter_events(run_id):
        head = heads.get(event.doc_id)
        if head is None or event.doc_id in done:
            continue
        yield event
        if event.hash == head:
            done.add(event.doc_id)
    missing = sorted(set(heads) - done)
    if missing:  # verify reports this as truncated_after_seal; a run changed since verification
        raise RunDamagedError(run_id, ["truncated_after_seal"])
