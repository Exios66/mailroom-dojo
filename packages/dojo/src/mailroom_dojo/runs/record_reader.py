"""Read one sealed run from the record, read only: the one module of the Dojo that imports it.

:func:`open_sealed_run` verifies the run with ``mailroom_record.verify_run`` and refuses it
unless it is closed (an experiment run with a seal), not pruned and free of every failing
problem. It returns a :class:`StoredSealedRun` (a :class:`SealedRun`): the run header, the
sha256 of the stored ``run.json``, the last verified seal, and the run's events **up to that
seal only** (per document, every event with ``seq`` up to the head hash the seal commits). An
event written after the seal is committed by no seal, so it is never scored: appending to a
sealed run does not change its score. Non-failing notes (a torn tail, events past the seal)
are kept as counts on :attr:`StoredSealedRun.notes`, outside the scorecard.

**The window between verification and the read.** ``verify_run`` and the reads below are
separate passes over the files, so bytes changed in between would be read unverified. The
reader closes that window for what it scores by checking what it reads, from the same bytes:

- ``run.json`` is read once; the header is parsed from those bytes and ``run_hash`` is their
  sha256 (a header that no longer parses, or names another run, is ``corrupt_run_header``), and
  the closed rule is applied to that header again (a ``service_period`` run is never closed, so
  it is refused as unsealed);
- the sealed documents' events are read as stored lines (``EventLog.iter_stored``), and each
  line's hash is recomputed (``mailroom_record.models.event_hash``) and compared with its
  stored ``hash`` (``bad_hash``) before it is validated (``invalid_event``); each document's
  chain is walked from ``seq`` 0, every ``prev_hash`` must be the previous event's hash
  (``broken_link``), no ``seq`` may be missing (``seq_gap``) or stored twice
  (``forked_chain``), and the walk must reach the seal's head (``truncated_after_seal``);
- a line that is no JSON object is ``corrupt_line``.

Each refusal is a :class:`~.errors.RunDamagedError` naming the record's own problem kind, so
together with the seal's head hash the prefix scored is the prefix the seal commits. The seal
verify checked last is read once, from its own file: it must hash to its stored hash
(``seal_mismatch``) and parse as seal ``n`` of this run (``seal_corrupt``, also when the file
cannot be read; a missing file is ``seal_missing``). What stays open: a seal file replaced in
that window by another seal whose hash is recomputed is trusted; closing that needs
``verify_run`` to return the seal it verified, a change to the record's API. A blob is checked
against its hash by ``BlobStore.get`` when it is read.

Read only: this module calls ``verify_run``, ``EventLog.iter_stored``, ``EventLog.run_dir``,
``Event.from_stored``, ``Run.from_stored``, ``Seal.from_stored``, ``event_hash``, ``seal_hash`` and
``BlobStore.get``. It never touches the index (its SQLite file is written on open), a writer,
``seal_run``, ``create_run``, the maintenance lock or any pack, prune or import path;
``packages/dojo/tests/test_boundaries.py`` checks the Dojo source names none of them.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from mailroom_record import GENESIS, BlobRef, BlobStore, Event, EventLog, Run, verify_run
from mailroom_record.blobs import BlobCorrupt, BlobMissing, BlobTombstoned
from mailroom_record.log import CorruptLine
from mailroom_record.models import Seal, event_hash, seal_hash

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
    run_bytes = (Path(log.run_dir(run_id)) / "run.json").read_bytes()
    header = _parse_header(run_id, run_bytes)
    if header.kind == "service_period":
        # verify's ``closed`` came from its own read of the header; the rule is applied again to the
        # header scored, so a run.json rewritten as a service period run is not scored as closed.
        raise UnsealedRunError(
            f"run {run_id!r} is not closed (its header names a service period run); "
            "only a sealed run is scored"
        )
    # The seal verify checked last: a seal written after verification is not read.
    seal = _verified_seal(log, run_id, report.seals_checked - 1)
    return StoredSealedRun(
        header=header,
        run_hash=hashlib.sha256(run_bytes).hexdigest(),
        seal_n=seal.n,
        seal_hash=seal.hash,
        sealed_events=_sealed_prefix(log, run_id, seal.doc_heads),
        notes=notes,
        blobs=blobs,
    )


def _read_seal(log: EventLog, run_id: str, n: int) -> dict[str, Any]:
    """Seal ``n``'s stored dict, read once; refused unless it hashes to its own stored hash."""
    path = Path(log.run_dir(run_id)) / "seals" / f"{n}.json"
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        raise RunDamagedError(run_id, ["seal_missing"]) from None
    except OSError:  # a folder, no permission: the file verify read is not readable now
        raise RunDamagedError(run_id, ["seal_corrupt"]) from None
    try:
        raw = json.loads(data)
    except (ValueError, RecursionError):
        raise RunDamagedError(run_id, ["seal_corrupt"]) from None
    if not isinstance(raw, dict):
        raise RunDamagedError(run_id, ["seal_corrupt"])
    try:
        true_hash = seal_hash(raw)
    except (ValueError, TypeError, RecursionError):
        true_hash = None
    if true_hash is None or raw.get("hash") != true_hash:
        raise RunDamagedError(run_id, ["seal_mismatch"])
    return raw


def _verified_seal(log: EventLog, run_id: str, n: int) -> Seal:
    """Seal ``n`` from the bytes read here, re-checked (see the module doc): it must hash to its
    stored hash and be seal ``n`` of this run. Only its heads decide what is scored, so the earlier
    seals are not read again."""
    if n < 0:
        raise RunDamagedError(run_id, ["seal_missing"])
    raw = _read_seal(log, run_id, n)
    try:
        seal = Seal.from_stored(raw)
    except (ValueError, TypeError, RecursionError):
        raise RunDamagedError(run_id, ["seal_corrupt"]) from None
    if seal.n != n or seal.run_id != run_id:
        raise RunDamagedError(run_id, ["seal_corrupt"])
    return seal


def _parse_header(run_id: str, data: bytes) -> Run:
    """The run header parsed from the bytes ``run_hash`` is taken from (see the module doc)."""
    try:
        header = Run.from_stored(json.loads(data))
    except (ValueError, TypeError, RecursionError):
        raise RunDamagedError(run_id, ["corrupt_run_header"]) from None
    if header.run_id != run_id:
        raise RunDamagedError(run_id, ["corrupt_run_header"])
    return header


def _stored_events(log: EventLog, run_id: str, docs: Mapping[str, str]) -> dict[str, dict[int, Event]]:
    """Every stored event of the documents in ``docs``, hash-checked and validated, by doc and seq."""
    by_doc: dict[str, dict[int, Event]] = {}
    try:
        for stored in log.iter_stored(run_id):
            raw = stored.raw
            doc_id = raw.get("doc_id")
            if not isinstance(doc_id, str) or doc_id not in docs:
                continue
            try:
                true_hash = event_hash(raw)
            except (ValueError, TypeError, RecursionError):
                true_hash = None
            if true_hash is None or raw.get("hash") != true_hash:
                raise RunDamagedError(run_id, ["bad_hash"])
            try:
                event = Event.from_stored(raw)
            except (ValueError, TypeError):
                raise RunDamagedError(run_id, ["invalid_event"]) from None
            seqs = by_doc.setdefault(doc_id, {})
            if event.seq in seqs:
                raise RunDamagedError(run_id, ["forked_chain"])
            seqs[event.seq] = event
    except CorruptLine:
        raise RunDamagedError(run_id, ["corrupt_line"]) from None
    return by_doc


def _sealed_prefix(log: EventLog, run_id: str, heads: Mapping[str, str]) -> tuple[Event, ...]:
    """Each sealed document's chain from ``seq`` 0 up to and including its sealed head, by doc id;
    nothing after it (see the module doc for the checks)."""
    by_doc = _stored_events(log, run_id, heads)
    prefix: list[Event] = []
    for doc_id in sorted(heads):
        events = by_doc.get(doc_id, {})
        previous = GENESIS
        for seq in range(len(events)):
            event = events.get(seq)
            if event is None:
                raise RunDamagedError(run_id, ["seq_gap"])
            if event.prev_hash != previous:
                raise RunDamagedError(run_id, ["broken_link"])
            prefix.append(event)
            if event.hash == heads[doc_id]:
                break
            previous = event.hash
        else:  # verify reports this as truncated_after_seal; a run changed since verification
            raise RunDamagedError(run_id, ["truncated_after_seal"])
    return tuple(prefix)
