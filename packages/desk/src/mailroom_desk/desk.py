"""The desk over one record root: enqueue documents, act on their cases, read the queue.

``Desk(root)`` opens the record at ``root`` (``runs/`` and ``blobs/``, as
``mailroom_record`` lays them out) and, optionally, its derived ``Index``, which it
applies its events to and never reads to answer, and the reviewer registry that
identifies whoever acts (``registry=``; case actions raise ``NoRegistry`` without one).
It keeps no state of its own: every answer is folded from the log (``fold.py``), and every
action is one event appended under the run's desk lock (``lock.py``): a ``kind="review"``
event, or the resolution (the next non-review event).

Enqueue
-------
``enqueue(request, policy)``:

1. Refuses the run-level chain ``_run`` (``RunChainNotReviewable``: it holds run events,
   not a document), an outage cause (``OutageNotReviewable``) and a cause the policy's
   catalog does not list (``UnknownCause``), an unknown run (``UnknownRun``), a closed run
   (``RunClosed``), a pruned run (``RunArchived``) and a shown blob that is not in the store
   (``BlobNotPresent``), before touching the record.
2. Decides the sample: ``policy.sample.selects(doc_id)``. A request with no causes enters
   only if sampled, with the cause ``spot_check``; otherwise ``enqueue`` returns ``None``
   and appends nothing. A request with causes enters with them, and ``sampled`` records
   whether the document is also in the sample (membership depends on the document only,
   so the sample stays an unbiased draw).
3. Routes the causes through the rules (first match wins).
4. Under the desk lock, and for an experiment run also under the record's seal lock (so
   ``seal_run`` cannot seal between the check and the append): checks again that the run
   exists and is not closed (an experiment run with a seal file, the rule ``verify``
   uses), re-reads the document's events and refuses if its head is already a ``review``
   event (``AlreadyInReview``), then opens the writer ``desk``, appends one event (node
   ``human_review``, kind ``review``, ``cause`` = the first cause, ``inputs`` = the blobs
   shown, the ``EnqueuePayload``), and closes the writer (flush and fsync) before the
   locks are released. With an index, the event is applied to it under the lock too,
   after the flush (write order: blob, event, index).

Case actions
------------
``assign``, ``claim``, ``release``, ``escalate``, ``defer``, ``reopen`` and ``resolve``
act on one document's case. Each one:

1. Identifies the reviewer through the registry (``ReviewerRegistry.identify``:
   ``UnknownReviewer``, ``TokenRejected``, ``RoleNotHeld``) and validates its own
   arguments, before taking any lock. The event records ``{id, role, identity}``
   (``authenticated`` or ``asserted``): as ``actor`` in a review payload, as ``reviewer``
   in a resolution payload.
2. Under the same locks as ``enqueue``: checks the run again, re-reads the document's
   events and folds the case at the desk clock's now, then refuses ``NoCase`` (never in
   review), ``AlreadyResolved`` (not in review any more; only ``reopen`` acts on it) and
   ``StaleCase`` (the caller passed ``version``, the case's ``head_seq`` it decided on,
   and the case has moved since: optimistic concurrency, optional for every action and
   required for ``resolve``). Then the action's own rule: another reviewer holding a live
   claim or the assignment is ``AssignedToOther`` (for ``claim``, ``release``,
   ``escalate``, ``defer``, ``resolve`` and a ``reopen`` of a case in review; ``assign`` is
   refused only by a live claim of someone other than the assignee, so a supervisor can
   hand an assigned case on); ``claim`` and ``resolve`` act in the case's
   ``required_role`` (``RoleNotHeld``).
3. Appends one event and closes the writer, then applies it to the index, as ``enqueue``.

A lease is never a lock: it is judged when read, so a lapsed claim frees the case for
anyone without an event (``claim`` takes ``policy.lease`` minutes by default). An
assignment does not lapse; ``assign`` (to someone else) or ``release`` (by the assignee)
ends it, so no case is held for good.

Resolve
-------
``resolve(run_id, doc_id, resolution, correction, profile, reviewer=..., version=...)``
checks the ``Correction`` against the resolution and the client profile
(``corrections.py``: ``InvalidCorrection``), stores the ``human_correction`` blob
(``mailroom-desk/correction/v1``) under the lock, and appends the resolution: a
``kind="output"`` event for ``approve_as_is``, ``correct`` and ``reclassify``, a
``kind="decision"`` event with ``cause=<reject reason>`` for ``reject``; both with
``decision={resolution, route}``, ``outputs=[the blob]`` and a ``ResolutionPayload``
(reviewer, resolution, route, ``client_ref``, profile hash, case version, how many fields
were accepted and corrected). Free text (notes, values, evidence) is only in the blob. The
blob and event depend only on the inputs, the case and the clock, so a gateway passing a
``client_ref`` and a direct call with the same inputs write the same bytes.

A record the desk cannot read safely (a corrupt line, a forked chain, an unreadable
header) raises ``RecordDamaged`` and nothing is appended; ``case`` and ``queue`` raise it
too, rather than fold a forked chain (``iter_events`` yields both sides of a fork). A torn
tail is not damage: it is skipped (it was never an event) and the writer continues in a
new segment. Another writer of this process holding the document raises ``RecordBusy``. A
write or fsync that fails (a full disk) raises ``RecordWriteFailed`` with the ``OSError``
as its cause: the record may then hold the event (or a torn line), so read the case again
before retrying. Once the flush has succeeded ``enqueue`` returns the event and never
raises: an index that refuses the apply does not undo the durable event (the result's
``index_error`` says why, and a ``reindex`` repairs the index), and the case is folded
from events already validated, with an SLA due time past 9999-12-31 saturated, not
overflowing.

The desk lock serializes desk actions, not other record writers. The record does not
enforce one owner per document across processes (``mailroom_record.log``, "One owner per
document"); the engine flushes and closes its writer for a document before handing it to
the desk, never writes to a document in review, and opens a fresh writer when processing
resumes (a writer kept open across the review caches a stale head). In this process a
live writer holding the document gives ``RecordBusy``; across processes a broken contract
forks the chain, which every later ``enqueue``, ``case`` and ``queue`` refuses as
``RecordDamaged``. One window is still open: ``reopen`` of a resolved document hands it back
to the desk while the engine may already be processing it again after the resolution, and
nothing here can tell. D4's node contract must close it (a reviewer reopens only after the
engine has released the document); until then a reopen racing the engine can fork the chain.

The closed-run rule and the seal lock are read from the record's documented layout
(``runs/<run_id>/seals/<n>.json`` and ``seals/.lock``): the record has no public "is this
run closed" call or closing lock yet (plan follow-up 2). A test pins both.

Reading
-------
The log is the truth, and reading never needs the index. ``case(run_id, doc_id)`` folds
one document from its events in the log. ``queue(run_id=None)`` folds every document in
review, of one run or of all, ordered by ``CaseState.sort_key`` (priority, SLA due,
opened, ids): one ordered scan of each run's log, grouped by document and folded per
document, so the work grows with the run, never with the number of cases. A pruned run
(``mailroom_record.pack.prune_run``) keeps its header but its events are in its archive:
``queue()`` over every run skips it, and ``queue(run_id)``, ``case`` and ``enqueue``
naming it raise ``RunArchived`` (unpack it first). The index is only a target the desk
applies its events to (for other readers of the record); a stale, locked or broken index
changes no answer and slows nothing down. ``index_drift()`` is a diagnostic: it compares
the index's document heads with the log's and returns the problems it finds, never
raising. Leases, deferrals and SLA breach are judged against ``now``, which defaults to
the desk's clock (injectable).
"""

from __future__ import annotations

import contextlib
import itertools
import math
import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mailroom_desk._yaml import show
from mailroom_desk.corrections import check_correction, correction_blob, profile_hash
from mailroom_desk.errors import (
    AlreadyInReview,
    AlreadyResolved,
    AssignedToOther,
    BlobNotPresent,
    InvalidCorrection,
    NoCase,
    NoRegistry,
    OutageNotReviewable,
    RecordBusy,
    RecordDamaged,
    RecordWriteFailed,
    RoleNotHeld,
    RunArchived,
    RunChainNotReviewable,
    RunClosed,
    StaleCase,
    UnknownCause,
    UnknownReviewer,
    UnknownRun,
)
from mailroom_desk.export import LabelExport, NotExported, decision_rows, write_export
from mailroom_desk.fold import fold_case
from mailroom_desk.lock import DEFAULT_LOCK_TIMEOUT, check_timeout, desk_lock, seal_guard
from mailroom_desk.models import (
    NODE,
    RESOLUTIONS,
    ROUTE_OF,
    RUN_CHAIN,
    AssignPayload,
    CaseState,
    ClaimPayload,
    Correction,
    DeferPayload,
    EnqueuePayload,
    EscalatePayload,
    ReleasePayload,
    ReopenPayload,
    ResolutionPayload,
    ReviewerRef,
    ReviewRequest,
    due,
    format_ts,
    is_ref,
    is_token,
)
from mailroom_desk.policy import SPOT_CHECK, Policy, Route, is_outage
from mailroom_desk.reviewers import ReviewerRegistry
from mailroom_desk.view import CaseView, PrefillLookup, build_view, shown_refs
from mailroom_labels.profile import ClientProfile
from mailroom_record.blobs import BlobStore, BlobTombstoned
from mailroom_record.hashing import sha256_hex
from mailroom_record.index import Index
from mailroom_record.log import (
    BlobNotStored,
    CorruptLine,
    DocumentInUse,
    EventLog,
    ForkedChain,
    RunPruned,
    WriterInUse,
    pruned_archive,
)
from mailroom_record.models import BlobRef, Event, Run

__all__ = ["WRITER_ID", "Acted", "Desk", "Enqueued"]

#: The writer id of every desk append (one segment family, ``segments/desk*.jsonl``).
WRITER_ID = "desk"

_RUN_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}")
_SEAL_NAME_RE = re.compile(r"(0|[1-9][0-9]*)\.json")


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Enqueued:
    """What ``enqueue`` did: the stored event, the case right after it, and why the index
    refused the event if it did (``None`` when there is no index or the apply succeeded)."""

    event: Event
    case: CaseState
    index_error: str | None = None


@dataclass(frozen=True)
class Acted:
    """What a case action did: the stored event, the case right after it, the correction
    blob a resolution wrote (``None`` for other actions), and why the index refused the
    event if it did."""

    event: Event
    case: CaseState
    correction: BlobRef | None = None
    index_error: str | None = None


@dataclass(frozen=True)
class _Write:
    """One event an action decided to append (under the lock)."""

    payload: dict[str, Any]
    kind: str = "review"
    cause: str | None = None
    decision: dict[str, Any] | None = None
    inputs: tuple[BlobRef, ...] = field(default=())
    outputs: tuple[BlobRef, ...] = field(default=())


class Desk:
    """The review desk over the record at ``root`` (see the module doc)."""

    def __init__(
        self,
        root: Path | str,
        *,
        index: Index | None = None,
        clock: Callable[[], datetime] | None = None,
        lock_timeout: float = DEFAULT_LOCK_TIMEOUT,
        registry: ReviewerRegistry | None = None,
    ) -> None:
        self.root = Path(root)
        self.blobs = BlobStore(self.root)
        self.log = EventLog(self.root, self.blobs)
        self.index = index
        self.registry = registry
        self._clock = clock or _utc_now
        self.lock_timeout = check_timeout(lock_timeout)

    # --- time -----------------------------------------------------------------------

    def now(self) -> datetime:
        """The desk clock's current time (timezone-aware)."""
        moment = self._clock()
        if not isinstance(moment, datetime) or moment.tzinfo is None or moment.utcoffset() is None:
            raise ValueError("the desk clock must return a timezone-aware datetime")
        return moment

    # --- runs -----------------------------------------------------------------------

    def run(self, run_id: str) -> Run:
        """The run header. Raises ``UnknownRun`` or ``RecordDamaged``."""
        if not isinstance(run_id, str) or not _RUN_ID_RE.fullmatch(run_id):
            raise UnknownRun(run_id)
        try:
            return self.log.read_run(run_id)
        except FileNotFoundError:
            raise UnknownRun(run_id) from None
        except (OSError, ValueError, TypeError) as exc:
            raise RecordDamaged(run_id, exc) from exc

    def is_closed(self, run_id: str) -> bool:
        """True for a sealed experiment run: ``kind`` is not ``service_period`` and at least
        one seal file exists (the rule ``mailroom_record.verify`` uses)."""
        run = self.run(run_id)
        if run.kind == "service_period":
            return False
        seals = self.log.run_dir(run_id) / "seals"
        try:
            return seals.is_dir() and any(_SEAL_NAME_RE.fullmatch(p.name) for p in seals.iterdir())
        except OSError as exc:
            raise RecordDamaged(run_id, exc) from exc

    def run_ids(self) -> list[str]:
        """Every run under the root that has a header, sorted."""
        runs = self.root / "runs"
        if not runs.is_dir():
            return []
        return sorted(p.name for p in runs.iterdir() if (p / "run.json").is_file())

    # --- reading events -------------------------------------------------------------

    def _events(self, run_id: str, doc_id: str) -> list[Event]:
        """One document's events, from the log (one scan of the run)."""
        try:
            return _unforked(run_id, doc_id, list(self.log.iter_events(run_id, doc_id)))
        except RunPruned:
            raise RunArchived(run_id, pruned_archive(self.log, run_id)) from None
        except (CorruptLine, ValueError, TypeError, OSError) as exc:
            raise RecordDamaged(run_id, exc) from exc

    # --- enqueue --------------------------------------------------------------------

    def enqueue(self, request: ReviewRequest, policy: Policy) -> Enqueued | None:
        """Put ``request``'s document in review under ``policy`` (see the module doc).

        Returns ``None`` (and appends nothing) only for a request without causes whose
        document the sample does not select.
        """
        if not isinstance(request, ReviewRequest):
            raise TypeError(f"request must be a ReviewRequest, got {type(request).__name__}")
        if not isinstance(policy, Policy):
            raise TypeError(f"policy must be a Policy, got {type(policy).__name__}")
        if request.doc_id == RUN_CHAIN:
            raise RunChainNotReviewable(request.run_id, request.doc_id)
        for cause in request.causes:
            if is_outage(cause):
                raise OutageNotReviewable(cause)
        for cause in request.causes:
            if policy.cause_spec(cause) is None:
                raise UnknownCause(cause, policy.name)
        run_id, doc_id = request.run_id, request.doc_id
        # Refused whether or not the sample selects the document.
        self._check_open(run_id)
        self._check_shown(request.shown)
        sampled = policy.sample.selects(doc_id)
        causes: tuple[str, ...] = request.causes or ((SPOT_CHECK,) if sampled else ())
        if not causes:
            return None
        route = policy.route(causes, request.class_hint, request.confidence_hint)
        payload = EnqueuePayload(
            action="enqueue",
            causes=causes,
            rule=route.rule,
            priority=route.priority,
            sla_hours=route.sla_hours,
            queue=route.queue,
            required_role=route.required_role,
            prefill_ref=route.prefill_ref,
            sampled=sampled,
            policy_name=policy.name,
            policy_hash=policy.hash,
            requested_by=request.requested_by,
            class_hint=request.class_hint,
            confidence_hint=request.confidence_hint,
        )
        with self._locked(run_id):
            self._check_open(run_id)
            events = self._events(run_id, doc_id)
            if events and events[-1].kind == "review":
                raise AlreadyInReview(run_id, doc_id, events[-1].seq)
            now = self.now()
            event = self._append(
                run_id,
                doc_id,
                _Write(cause=causes[0], payload=payload.model_dump(mode="json")),
                inputs=request.shown,
                ts=format_ts(now),
            )
            index_error = self._apply(event)
        case = fold_case(run_id, doc_id, [*events, event], now)
        if case is None:  # pragma: no cover - the event just appended is a review event
            raise RuntimeError("the fold lost the event just appended")
        return Enqueued(event=event, case=case, index_error=index_error)

    def _check_open(self, run_id: str) -> Run:
        """The run header, unless the run is unknown (``UnknownRun``), pruned (``RunArchived``)
        or closed (``RunClosed``)."""
        run = self.run(run_id)
        archive = pruned_archive(self.log, run_id)
        if archive is not None:
            raise RunArchived(run_id, archive)
        if self.is_closed(run_id):
            raise RunClosed(run_id, run.kind)
        return run

    def _check_shown(self, shown: Sequence[BlobRef]) -> None:
        for ref in shown:
            state = self.blobs.exists(ref.sha256)
            if state != "present":
                raise BlobNotPresent(ref.sha256, ref.role, state)

    @contextlib.contextmanager
    def _locked(self, run_id: str) -> Iterator[None]:
        """The desk lock of ``run_id``, plus the record's seal lock for an experiment run
        (a service-period run is never closed, so its timer seals are not held up). The
        run header is immutable, so its kind may be read before the locks."""
        kind = self.run(run_id).kind
        with contextlib.ExitStack() as stack:
            stack.enter_context(desk_lock(self.root, run_id, self.lock_timeout))
            if kind != "service_period":
                try:
                    stack.enter_context(seal_guard(self.root, run_id, self.lock_timeout))
                except OSError as exc:
                    raise RecordDamaged(run_id, exc) from exc
            yield

    def _append(
        self, run_id: str, doc_id: str, write: _Write, *, inputs: Sequence[BlobRef] = (), ts: str
    ) -> Event:
        """Open the desk writer, append one event, flush and close (under the lock)."""
        try:
            writer = self.log.open_writer(run_id, WRITER_ID)
        except FileNotFoundError:
            raise UnknownRun(run_id) from None
        except WriterInUse as exc:
            raise RecordBusy(run_id, doc_id, exc) from exc
        except RunPruned:
            raise RunArchived(run_id, pruned_archive(self.log, run_id)) from None
        except (CorruptLine, OSError) as exc:
            raise RecordDamaged(run_id, exc) from exc
        try:
            try:  # buffers the event (nothing written yet) after reading the chain's head
                event = writer.append(
                    doc_id=doc_id,
                    node=NODE,
                    kind=write.kind,
                    cause=write.cause,
                    decision=write.decision,
                    inputs=inputs,
                    outputs=write.outputs,
                    payload=write.payload,
                    ts=ts,
                )
            except (CorruptLine, ForkedChain, OSError) as exc:
                raise RecordDamaged(run_id, exc) from exc
            except DocumentInUse as exc:
                raise RecordBusy(run_id, doc_id, exc) from exc
            except BlobNotStored as exc:  # tombstoned between the check and the append
                refs = [*inputs, *write.outputs]
                ref = next((r for r in refs if self.blobs.exists(r.sha256) != "present"), None)
                if ref is None:
                    raise
                raise BlobNotPresent(ref.sha256, ref.role, self.blobs.exists(ref.sha256)) from exc
            try:  # writes and fsyncs it
                writer.flush()
            except OSError as exc:
                raise RecordWriteFailed(run_id, doc_id, exc) from exc
        finally:
            with contextlib.suppress(OSError):  # after a good flush a close loses nothing
                writer.close()
        return event

    def _apply(self, event: Event) -> str | None:
        if self.index is None:
            return None
        try:
            self.index.apply(event)
        except Exception as exc:  # noqa: BLE001 - the event is durable; the index is derived
            return f"{type(exc).__name__}: {exc}"
        return None

    # --- case actions ---------------------------------------------------------------

    def _registry(self) -> ReviewerRegistry:
        if self.registry is None:
            raise NoRegistry()
        return self.registry

    def _who(
        self, reviewer: str, role: str | None, token: str | None, required_role: str | None = None
    ) -> ReviewerRef:
        """The ``ReviewerRef`` of whoever acts. With a ``required_role`` the reviewer acts in
        it: no role given means that role, another role is ``RoleNotHeld``."""
        registry = self._registry()
        if required_role is not None:
            if role is None:
                role = required_role
            elif role != required_role:
                raise RoleNotHeld(reviewer, required_role)
        return registry.identify(reviewer, role=role, token=token)

    def _act(
        self,
        run_id: str,
        doc_id: str,
        decide: Callable[[CaseState, datetime], _Write],
        *,
        version: int | None,
        reopening: bool = False,
    ) -> Acted:
        """Re-read the case under the locks, check it, let ``decide`` build the event, and
        append it (see "Case actions" in the module doc)."""
        if not isinstance(doc_id, str) or not doc_id:
            raise NoCase(run_id, doc_id)
        if doc_id == RUN_CHAIN:
            raise RunChainNotReviewable(run_id, doc_id)
        if version is not None and (not isinstance(version, int) or isinstance(version, bool) or version < 0):
            raise ValueError(f"version must be a case's head seq (an int >= 0), got {type(version).__name__}")
        self._check_open(run_id)
        with self._locked(run_id):
            self._check_open(run_id)
            events = self._events(run_id, doc_id)
            now = self.now()  # read between the re-read and the append (the race tests slow it)
            case = fold_case(run_id, doc_id, events, now)
            if case is None:
                raise NoCase(run_id, doc_id)
            if not reopening and not case.in_review:
                raise AlreadyResolved(run_id, doc_id, case.head_seq)
            if version is not None and version != case.head_seq:
                raise StaleCase(run_id, doc_id, version, case.head_seq)
            write = decide(case, now)
            event = self._append(run_id, doc_id, write, inputs=write.inputs, ts=format_ts(now))
            index_error = self._apply(event)
        after = fold_case(run_id, doc_id, [*events, event], now)
        if after is None:  # pragma: no cover - the case existed before the append
            raise RuntimeError("the fold lost the case just acted on")
        correction = write.outputs[0] if write.outputs else None
        return Acted(event=event, case=after, correction=correction, index_error=index_error)

    def assign(
        self,
        run_id: str,
        doc_id: str,
        assignee: str,
        *,
        reviewer: str,
        role: str | None = None,
        token: str | None = None,
        version: int | None = None,
    ) -> Acted:
        """Give the case to ``assignee`` (a ``claim`` by someone else is dropped only once it
        has lapsed: a live claim by another reviewer is ``AssignedToOther``).

        A strict registry must list the assignee (``UnknownReviewer``), and a case with a
        ``required_role`` needs an assignee who holds it (``RoleNotHeld``).
        """
        registry = self._registry()
        known = registry.get(assignee)
        if known is None and registry.mode == "strict":
            raise UnknownReviewer(assignee)
        draft = AssignPayload(action="assign", actor=self._who(reviewer, role, token), assignee=assignee)

        def decide(case: CaseState, now: datetime) -> _Write:
            actor = self._who(reviewer, role, token)
            if case.claimed_by is not None and case.claimed_by != assignee:
                raise AssignedToOther(run_id, doc_id, case.claimed_by, "claimed")
            if case.required_role is not None and known is not None and case.required_role not in known.roles:
                raise RoleNotHeld(assignee, case.required_role)
            return _Write(payload=draft.model_copy(update={"actor": actor}).model_dump(mode="json"))

        return self._act(run_id, doc_id, decide, version=version)

    def claim(
        self,
        run_id: str,
        doc_id: str,
        policy: Policy,
        *,
        reviewer: str,
        role: str | None = None,
        token: str | None = None,
        minutes: float | None = None,
        version: int | None = None,
    ) -> Acted:
        """Claim the case for a lease of ``minutes`` (default ``policy.lease.minutes``, at most
        ``policy.lease.max_minutes``), counted from the desk clock.

        Refused while another reviewer holds a live claim or the assignment
        (``AssignedToOther``). The claimant acts in the case's ``required_role``. A claim by
        the current claimant renews the lease. A lapsed lease frees the case: nothing holds
        it any more and anyone may claim it.
        """
        if not isinstance(policy, Policy):
            raise TypeError(f"policy must be a Policy, got {type(policy).__name__}")
        length = policy.lease.minutes if minutes is None else minutes
        # The range check comes first: it compares exactly, while isfinite converts to a
        # float and overflows on an integer too large for one (NaN fails the range too).
        if (
            not isinstance(length, (int, float))
            or isinstance(length, bool)
            or not 0 < length <= policy.lease.max_minutes
            or not math.isfinite(length)
        ):
            raise ValueError(f"a lease is more than 0 and at most {policy.lease.max_minutes:g} minutes")
        self._who(reviewer, role, token)

        def decide(case: CaseState, now: datetime) -> _Write:
            actor = self._who(reviewer, role, token, case.required_role)
            _not_held_by_other(case, actor.id)
            expires = due(now, length / 60)
            payload = ClaimPayload(action="claim", actor=actor, lease_expires_at=format_ts(expires))
            return _Write(payload=payload.model_dump(mode="json"))

        return self._act(run_id, doc_id, decide, version=version)

    def release(
        self,
        run_id: str,
        doc_id: str,
        *,
        reviewer: str,
        role: str | None = None,
        token: str | None = None,
        reason: str | None = None,
        version: int | None = None,
    ) -> Acted:
        """Drop the claim and the assignment: the case is open again. Refused while another
        reviewer holds it (``AssignedToOther``)."""
        draft = ReleasePayload(action="release", actor=self._who(reviewer, role, token), reason=reason)

        def decide(case: CaseState, now: datetime) -> _Write:
            actor = self._who(reviewer, role, token)
            _not_held_by_other(case, actor.id)
            return _Write(payload=draft.model_copy(update={"actor": actor}).model_dump(mode="json"))

        return self._act(run_id, doc_id, decide, version=version)

    def escalate(
        self,
        run_id: str,
        doc_id: str,
        *,
        priority: str,
        reviewer: str,
        role: str | None = None,
        token: str | None = None,
        sla_hours: float | None = None,
        queue: str | None = None,
        required_role: str | None = None,
        reason: str | None = None,
        version: int | None = None,
    ) -> Acted:
        """Set a new priority (and optionally an SLA counted from now, a queue and a required
        role); the assignment and any claim drop. Refused while another reviewer holds the
        case (``AssignedToOther``).

        The escalator acts in the case's current ``required_role``, as a claimant does
        (``RoleNotHeld`` otherwise), so nobody outside that role can point the case at a role
        they hold. The new ``required_role`` need not be one the escalator holds."""
        draft = EscalatePayload(
            action="escalate",
            actor=self._who(reviewer, role, token),
            priority=priority,  # type: ignore[arg-type]
            sla_hours=sla_hours,
            queue=queue,
            required_role=required_role,
            reason=reason,
        )

        def decide(case: CaseState, now: datetime) -> _Write:
            actor = self._who(reviewer, role, token, case.required_role)
            _not_held_by_other(case, actor.id)
            return _Write(payload=draft.model_copy(update={"actor": actor}).model_dump(mode="json"))

        return self._act(run_id, doc_id, decide, version=version)

    def defer(
        self,
        run_id: str,
        doc_id: str,
        until: datetime,
        *,
        reviewer: str,
        role: str | None = None,
        token: str | None = None,
        reason: str | None = None,
        version: int | None = None,
    ) -> Acted:
        """Set the case aside until ``until`` (timezone-aware, after the desk clock's now:
        ``ValueError`` otherwise); a claim drops. Refused while another reviewer holds the
        case (``AssignedToOther``). The deferral ends by itself at ``until``."""
        if not isinstance(until, datetime) or until.tzinfo is None or until.utcoffset() is None:
            raise ValueError("until must be a timezone-aware datetime")
        draft = DeferPayload(
            action="defer", actor=self._who(reviewer, role, token), until=format_ts(until), reason=reason
        )

        def decide(case: CaseState, now: datetime) -> _Write:
            actor = self._who(reviewer, role, token)
            _not_held_by_other(case, actor.id)
            if until.astimezone(UTC) <= now.astimezone(UTC):  # as instants: one zone ignores fold
                raise ValueError("until must be after the desk clock's now")
            return _Write(payload=draft.model_copy(update={"actor": actor}).model_dump(mode="json"))

        return self._act(run_id, doc_id, decide, version=version)

    def reopen(
        self,
        run_id: str,
        doc_id: str,
        causes: Sequence[str],
        policy: Policy,
        *,
        reviewer: str,
        role: str | None = None,
        token: str | None = None,
        reason: str | None = None,
        class_hint: str | None = None,
        confidence_hint: float | None = None,
        version: int | None = None,
    ) -> Acted:
        """Put the document back in review with fresh routing for ``causes`` under ``policy``
        (as ``enqueue`` routes them). On a resolved case it opens a new episode; on a case in
        review it resets the routing and clears assignment, claim and deferral (refused while
        another reviewer holds it); there the reopener acts in the case's current
        ``required_role`` (``RoleNotHeld`` otherwise), as for ``escalate``, so nobody outside
        it can reroute the case. A resolved case's new episode takes the policy's routing for
        ``causes`` whoever reopens it. A document never in review is ``NoCase``: use ``enqueue``.

        The new episode of a resolved case shows the reviewer what the episode it reopens
        showed: its reopen event's ``inputs`` are that episode's shown blobs, in order, each
        once, less any no longer present (the record refuses an event naming a tombstoned or
        missing blob; the version chain still lists it with its state). A reopen of a case in
        review stays in its episode and carries no inputs.
        """
        if not isinstance(policy, Policy):
            raise TypeError(f"policy must be a Policy, got {type(policy).__name__}")
        causes = tuple(causes)
        if not causes:
            raise ValueError("reopen needs at least one cause")
        for cause in causes:
            if not is_token(cause):
                raise UnknownCause(cause, policy.name)
            if is_outage(cause):
                raise OutageNotReviewable(cause)
        for cause in causes:
            if policy.cause_spec(cause) is None:
                raise UnknownCause(cause, policy.name)
        if class_hint is not None and not is_ref(class_hint):
            raise ValueError("class_hint must be a reference")
        route: Route = policy.route(causes, class_hint, confidence_hint)
        draft = ReopenPayload(
            action="reopen",
            actor=self._who(reviewer, role, token),
            reason=reason,
            causes=causes,
            rule=route.rule,
            priority=route.priority,
            sla_hours=route.sla_hours,
            queue=route.queue,
            required_role=route.required_role,
            prefill_ref=route.prefill_ref,
            sampled=policy.sample.selects(doc_id) if isinstance(doc_id, str) else False,
            policy_name=policy.name,
            policy_hash=policy.hash,
            class_hint=class_hint,
            confidence_hint=confidence_hint,
        )

        def decide(case: CaseState, now: datetime) -> _Write:
            if case.in_review:  # it rewrites the routing: act in the current required role
                actor = self._who(reviewer, role, token, case.required_role)
                _not_held_by_other(case, actor.id)
                carried: tuple[BlobRef, ...] = ()
            else:
                actor = self._who(reviewer, role, token)
                carried = tuple(r for r in shown_refs(case) if self.blobs.exists(r.sha256) == "present")
            return _Write(
                payload=draft.model_copy(update={"actor": actor}).model_dump(mode="json"),
                cause=causes[0],
                inputs=carried,
            )

        return self._act(run_id, doc_id, decide, version=version, reopening=True)

    def resolve(
        self,
        run_id: str,
        doc_id: str,
        resolution: str,
        correction: Correction,
        profile: ClientProfile,
        *,
        reviewer: str,
        version: int,
        role: str | None = None,
        token: str | None = None,
        reject_reason: str | None = None,
        client_ref: str | None = None,
    ) -> Acted:
        """Resolve the case (see "Resolve" in the module doc).

        ``version`` is the case's ``head_seq`` the reviewer decided on; a case that moved
        since is ``StaleCase``. ``correction`` is copied, and the copy is checked against
        ``resolution`` and the client ``profile`` before any lock (``InvalidCorrection``) and
        stored. ``client_ref`` names the
        client that passed the decision on (a reference, such as ``client:<name>``); a
        direct call with the same inputs writes the same event and blob.
        """
        if resolution not in RESOLUTIONS:
            raise ValueError(f"resolution must be one of {', '.join(RESOLUTIONS)}")
        if not isinstance(correction, Correction):
            raise TypeError(f"correction must be a Correction, got {type(correction).__name__}")
        if not isinstance(profile, ClientProfile):
            raise TypeError(f"profile must be a ClientProfile, got {type(profile).__name__}")
        if not isinstance(version, int) or isinstance(version, bool):
            raise ValueError("resolve needs the version (the case's head seq) the decision was made on")
        if client_ref is not None and not is_ref(client_ref):
            raise ValueError("client_ref must be a reference (ASCII letters, digits and _ . : - /)")
        # A detached copy: the check and the blob see the same values, whatever the caller
        # does to its own lists while this call waits for the lock.
        correction = correction.model_copy(deep=True)
        problems = check_correction(resolution, correction, profile, reject_reason)
        if problems:
            raise InvalidCorrection(problems)
        self._who(reviewer, role, token)
        route = ROUTE_OF[resolution]
        p_hash = profile_hash(profile)
        accepted = sum(1 for f in correction.fields if f.verdict == "accept")
        corrected = len(correction.fields) - accepted

        def decide(case: CaseState, now: datetime) -> _Write:
            actor = self._who(reviewer, role, token, case.required_role)
            _not_held_by_other(case, actor.id)
            blob = correction_blob(
                run_id=run_id,
                doc_id=doc_id,
                resolution=resolution,
                reviewer=actor,
                correction=correction,
                profile=profile,
                reject_reason=reject_reason,
                client_ref=client_ref,
                case_seq=case.head_seq,
                opened_seq=case.opened_seq,
                causes=case.causes,
                shown=shown_refs(case),
            )
            ref = self._put_correction(run_id, doc_id, blob)
            payload = ResolutionPayload(
                action="resolve",
                reviewer=actor,
                resolution=resolution,  # type: ignore[arg-type]
                route=route,
                client_ref=client_ref,
                profile_hash=p_hash,
                case_seq=case.head_seq,
                fields_accepted=accepted,
                fields_corrected=corrected,
            )
            return _Write(
                payload=payload.model_dump(mode="json"),
                kind="decision" if resolution == "reject" else "output",
                cause=reject_reason if resolution == "reject" else None,
                decision={"resolution": resolution, "route": route},
                outputs=(ref,),
            )

        return self._act(run_id, doc_id, decide, version=version)

    def _put_correction(self, run_id: str, doc_id: str, data: bytes) -> BlobRef:
        """Store the correction blob (blob before event)."""
        try:
            return self.blobs.put(data, "human_correction")
        except BlobTombstoned as exc:  # the same decision was written and its content deleted
            raise BlobNotPresent(sha256_hex(data), "human_correction", "tombstoned") from exc
        except OSError as exc:
            raise RecordWriteFailed(run_id, doc_id, exc) from exc

    # --- reading the queue ----------------------------------------------------------

    def case(self, run_id: str, doc_id: str, *, now: datetime | None = None) -> CaseState:
        """The document's case (its last episode), from the log. Raises ``NoCase`` if it was
        never in review."""
        self.run(run_id)
        state = fold_case(run_id, doc_id, self._events(run_id, doc_id), now or self.now())
        if state is None:
            raise NoCase(run_id, doc_id)
        return state

    def queue(
        self,
        run_id: str | None = None,
        *,
        now: datetime | None = None,
        queue: str | None = None,
        statuses: Iterable[str] | None = None,
    ) -> list[CaseState]:
        """Every case in review (of ``run_id``, or of every run), in queue order, from the
        log: one scan per run.

        ``queue`` keeps one named queue; ``statuses`` keeps those statuses only. Over every
        run, a pruned run is skipped (its events are in its archive); named, it raises
        ``RunArchived``.
        """
        moment = now or self.now()
        if run_id is not None:
            self.run(run_id)
        cases: list[CaseState] = []
        if run_id is not None:
            cases.extend(self._cases(run_id, moment))
        else:
            for rid in self.run_ids():
                try:
                    cases.extend(self._cases(rid, moment))
                except RunArchived:
                    continue
        keep = None if statuses is None else set(statuses)
        out = [
            c
            for c in cases
            if c.in_review and (queue is None or c.queue == queue) and (keep is None or c.status in keep)
        ]
        return sorted(out, key=CaseState.sort_key)

    def _cases(self, run_id: str, now: datetime) -> list[CaseState]:
        """Every case of the run (in review or resolved), from one ordered scan of its log
        (``iter_events`` yields each document's events together, in ``seq`` order)."""
        out: list[CaseState] = []
        try:
            stream = self.log.iter_events(run_id)
            for doc_id, group in itertools.groupby(stream, key=lambda e: e.doc_id):
                state = fold_case(run_id, doc_id, _unforked(run_id, doc_id, list(group)), now)
                if state is not None:
                    out.append(state)
        except RunPruned:
            raise RunArchived(run_id, pruned_archive(self.log, run_id)) from None
        except (CorruptLine, ValueError, TypeError, OSError) as exc:
            raise RecordDamaged(run_id, exc) from exc
        return out

    # --- the case view --------------------------------------------------------------

    def view(
        self,
        run_id: str,
        doc_id: str,
        policy: Policy,
        *,
        prefill: PrefillLookup | None = None,
        now: datetime | None = None,
    ) -> CaseView:
        """The case as a reviewer sees it (``view.py``): routing, hints, SLA, the blobs shown
        with their text cut to ``policy.view.max_text_chars``, the version chain by blob
        role, the prefill looked up by name in ``prefill`` (never as a path) and
        ``head_seq``, the case version. Read from the log only, like ``case``; raises
        ``UnknownRun``, ``RunArchived``, ``RecordDamaged`` or ``NoCase``."""
        if not isinstance(policy, Policy):
            raise TypeError(f"policy must be a Policy, got {type(policy).__name__}")
        self.run(run_id)
        events = self._events(run_id, doc_id)
        state = fold_case(run_id, doc_id, events, now or self.now())
        if state is None:
            raise NoCase(run_id, doc_id)
        return build_view(state, events, self.blobs, policy, prefill)

    # --- label export ---------------------------------------------------------------

    def export_labels(
        self,
        out_dir: Path | str,
        *,
        run_ids: Iterable[str] | None = None,
        snapshot_id: str | None = None,
    ) -> LabelExport:
        """Build a new ``review`` label snapshot at ``out_dir`` from the resolutions of
        ``run_ids`` (every run when ``None``), through ``build_review`` (``export.py``:
        which resolution counts, what is left out and why). ``out_dir`` must be missing or
        empty (``ExportTargetExists``); the snapshot id defaults to its name. A named run
        that is unknown, pruned or damaged raises ``UnknownRun``, ``RunArchived`` or
        ``RecordDamaged``; over every run a pruned run is listed in ``archived_runs``.
        ``run_ids`` given as one string (or bytes), or holding anything but strings, is a
        ``TypeError``: a bare string would be read as one run per character."""
        if run_ids is None:
            named, wanted = False, self.run_ids()
        else:
            if isinstance(run_ids, (str, bytes)):
                raise TypeError("run_ids must be an iterable of run ids, not one string")
            given = list(run_ids)
            if not all(isinstance(rid, str) for rid in given):
                raise TypeError("run_ids must hold run ids (strings) only")
            named, wanted = True, sorted(set(given))
            for rid in wanted:
                self.run(rid)
        per_run: dict[str, list[dict[str, Any]]] = {}
        left: list[NotExported] = []
        archived: list[str] = []
        read = 0
        for rid in wanted:
            try:
                rows, skipped, count = decision_rows(rid, self._documents(rid), self.blobs)
            except RunArchived:
                if named:
                    raise
                archived.append(rid)
                continue
            per_run[rid] = rows
            left.extend(skipped)
            read += count
        return write_export(
            Path(out_dir),
            snapshot_id=snapshot_id,
            per_run=per_run,
            not_exported=left,
            archived_runs=archived,
            resolutions=read,
        )

    def _documents(self, run_id: str) -> Iterator[tuple[str, list[Event]]]:
        """Each document of the run with its events, from one ordered scan of its log."""
        try:
            for doc_id, group in itertools.groupby(self.log.iter_events(run_id), key=lambda e: e.doc_id):
                yield doc_id, _unforked(run_id, doc_id, list(group))
        except RunPruned:
            raise RunArchived(run_id, pruned_archive(self.log, run_id)) from None
        except (CorruptLine, ValueError, TypeError, OSError) as exc:
            raise RecordDamaged(run_id, exc) from exc

    # --- index diagnostics ----------------------------------------------------------

    def index_drift(self, run_id: str | None = None) -> list[str]:
        """Problems with the index, as ``"<run_id>: <what>"`` lines, sorted; ``[]`` when its
        document heads equal the log's for ``run_id`` (or every run), or without an index.

        A diagnostic only: nothing the desk answers depends on it, and it never raises. It
        reports an unknown run, an index it cannot read (the error's type and message), a
        run whose document heads differ from the log's (how many documents) and a log it
        cannot read (the error's type). ``Index.reindex`` repairs the index.
        """
        if self.index is None:
            return []
        if run_id is not None:
            try:
                self.run(run_id)
            except UnknownRun:
                return [f"{_show_id(run_id)}: unknown run"]
            except RecordDamaged as exc:
                return [f"{run_id}: run header unreadable ({type(exc.cause).__name__})"]
            run_ids = [run_id]
        else:
            try:
                run_ids = self.run_ids()
            except OSError as exc:
                return [f"runs: unreadable ({type(exc).__name__})"]
        problems: list[str] = []
        for rid in run_ids:
            problem = self._drift(rid)
            if problem is not None:
                problems.append(f"{rid}: {problem}")
        return sorted(problems)

    def _drift(self, run_id: str) -> str | None:
        assert self.index is not None
        try:
            indexed = {r.doc_id: r.head_hash for r in self.index.documents(run_id)}
        except Exception as exc:  # noqa: BLE001 - a diagnostic reports, never raises
            return f"index unavailable ({type(exc).__name__}: {exc})"
        try:
            heads = self.log.doc_heads(run_id)
        except Exception as exc:  # noqa: BLE001 - a diagnostic reports, never raises
            return f"log unreadable ({type(exc).__name__})"
        differ = {d for d in indexed.keys() | heads.keys() if indexed.get(d) != heads.get(d)}
        if differ:
            return f"{len(differ)} document head(s) differ from the log"
        return None


def _not_held_by_other(case: CaseState, reviewer_id: str) -> None:
    """``AssignedToOther`` when another reviewer holds a live claim or the assignment."""
    if case.claimed_by is not None and case.claimed_by != reviewer_id:
        raise AssignedToOther(case.run_id, case.doc_id, case.claimed_by, "claimed")
    if case.assignee is not None and case.assignee != reviewer_id:
        raise AssignedToOther(case.run_id, case.doc_id, case.assignee, "assigned")


def _unforked(run_id: str, doc_id: str, events: list[Event]) -> list[Event]:
    """``events`` (one document's, ``seq``-ordered, as ``iter_events`` yields them), unless two
    share a ``seq``: ``iter_events`` returns both sides of a fork, and folding them would
    report a case for an ambiguous history. A fork raises ``RecordDamaged`` with the record's
    ``ForkedChain`` as its cause, the error a writer taking the document raises."""
    for before, after in itertools.pairwise(events):
        if before.seq == after.seq:
            raise RecordDamaged(run_id, ForkedChain(run_id, doc_id, after.seq))
    return events


def _show_id(value: object) -> str:
    """A run id for a problem line: the id itself, or a short bounded repr (``show``: never
    raises, so a huge integer or a hostile ``__repr__`` is named by its type)."""
    if isinstance(value, str) and _RUN_ID_RE.fullmatch(value):
        return value
    text = repr(value) if isinstance(value, str) else show(value)
    return text if len(text) <= 40 else text[:37] + "..."
