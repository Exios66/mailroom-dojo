"""The case view: what a reviewer needs to decide one case, as one plain, serialisable model.

``Desk.view(run_id, doc_id, policy, prefill=...)`` folds the case (``fold.py``) and adds
what the queue does not carry:

- the routing the case was opened with, its class and confidence hints, the SLA and
  whether it is breached at the view's ``as_of``;
- ``shown``: each blob the episode's review events showed the reviewer, in order, by
  reference (hash, role, size, state) with its text cut to the policy's
  ``view.max_text_chars`` code points (``truncated`` says whether it was cut, ``chars``
  how long the whole text is). A blob that is not UTF-8 text is ``content="binary"``; one
  that is tombstoned, missing or unreadable is ``content="unavailable"`` (its state, and
  for an unreadable one the error's type, never its message). A store error while checking
  a blob's state (a permission or I/O error) marks that blob ``missing`` with the error's
  type, here and in ``versions``, and the rest of the view renders;
- ``versions``: the document's version chain by blob role: every blob any event of the
  document read or wrote, grouped by role in order of first appearance, each distinct
  hash once with the ``seq``, node and direction where it first appeared, and its state;
- ``prefill``: the case's ``prefill_ref`` looked up **by name only** through the lookup
  the caller passes (a mapping, or a callable taking the name). The desk hands the stored
  string to the lookup and nothing else: it never joins it to a path, never opens it and
  never checks a file system for it. A name the lookup does not know is
  ``status="unknown"``; no lookup is ``no_lookup``; a lookup that raises is
  ``lookup_failed`` (the error's type only); a value that is not JSON, or nested deeper
  than the view model's JSON depth limit, is ``not_json``. None of these is fatal;
- ``resolution``: for a resolved case, the event that resolved it (and, for a desk
  resolution, its resolution, route and reviewer).

``head_seq`` is the case version: pass it as ``version`` to the next action.

Every field is a string, number, boolean, ``None``, tuple or nested view model, except
``prefill.content``, which is the found prefill as JSON (it may be a dict or a list, so a
view is not hashable); times are record timestamps (``...Z``), so
``model_dump(mode="json")`` is the wire shape a gateway serialises. The view holds no file
system path: blobs are named by hash and role, and the record root appears nowhere (a test
scans the serialised view for it).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, JsonValue, ValidationError

from mailroom_desk.models import (
    NODE,
    OPENING_ACTIONS,
    CaseState,
    EnqueuePayload,
    ReopenPayload,
    format_ts,
    parse_payload,
    parse_resolution,
)
from mailroom_desk.policy import Policy
from mailroom_record.blobs import BlobStore
from mailroom_record.hashing import canonical_json
from mailroom_record.models import BlobRef, Event

__all__ = [
    "PREFILL_STATUSES",
    "BlobVersion",
    "CaseView",
    "Prefill",
    "PrefillLookup",
    "ResolutionSummary",
    "RoleChain",
    "ShownBlob",
    "build_view",
    "cap_text",
    "resolve_prefill",
    "shown_refs",
]

#: A prefill lookup: a mapping from name to content, or a callable taking the name and
#: returning the content (``None`` when it does not know the name).
PrefillLookup = Mapping[str, Any] | Callable[[str], Any]

PREFILL_STATUSES: tuple[str, ...] = ("found", "unknown", "no_lookup", "lookup_failed", "not_json")

BlobState = Literal["present", "tombstoned", "missing"]


class _View(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class BlobVersion(_View):
    """One distinct blob of a role in the document's chain, where it first appeared."""

    sha256: str
    size: int
    state: BlobState
    first_seq: int
    node: str
    direction: Literal["input", "output"]


class RoleChain(_View):
    """The versions of one blob role along the document's chain, in order."""

    role: str
    versions: tuple[BlobVersion, ...]


class ShownBlob(_View):
    """A blob the reviewer is shown, by reference, with its text cut to the policy's cap."""

    sha256: str
    role: str
    size: int
    state: BlobState
    content: Literal["text", "binary", "unavailable"]
    text: str | None = None
    chars: int | None = None
    truncated: bool = False
    problem: str | None = None


class Prefill(_View):
    """The case's ``prefill_ref`` looked up by name (see the module doc)."""

    ref: str
    status: Literal["found", "unknown", "no_lookup", "lookup_failed", "not_json"]
    content: JsonValue = None
    problem: str | None = None


class ResolutionSummary(_View):
    """The event that resolved the case; ``resolution``, ``route`` and ``reviewer`` (an id)
    are set when it is a desk resolution the desk can read."""

    seq: int
    ts: str
    kind: str
    node: str
    resolution: str | None = None
    route: str | None = None
    reviewer: str | None = None


class CaseView(_View):
    """One case as a reviewer sees it (see the module doc). ``head_seq`` is its version."""

    run_id: str
    doc_id: str
    head_seq: int
    opened_seq: int
    status: str
    as_of: str
    causes: tuple[str, ...]
    rule: str | None
    policy_name: str | None
    policy_hash: str | None
    priority: str | None
    sla_hours: float | None
    sla_due: str | None
    breached: bool
    queue: str | None
    required_role: str | None
    sampled: bool
    requested_by: str | None
    class_hint: str | None
    confidence_hint: float | None
    enqueued_at: str | None
    assignee: str | None
    claimed_by: str | None
    lease_expires_at: str | None
    deferred_until: str | None
    max_text_chars: int
    shown: tuple[ShownBlob, ...]
    versions: tuple[RoleChain, ...]
    prefill: Prefill | None
    resolution: ResolutionSummary | None
    anomalies: tuple[str, ...]


def shown_refs(case: CaseState) -> list[BlobRef]:
    """The blobs the episode's review events showed the reviewer, in order, each once."""
    out: list[BlobRef] = []
    for event in case.events:
        for ref in event.inputs:
            if ref not in out:
                out.append(ref)
    return out


def cap_text(data: bytes, max_chars: int) -> tuple[str | None, int | None, bool]:
    """``(text, chars, truncated)``: ``data`` decoded as UTF-8 and cut to ``max_chars`` code
    points, its whole length, and whether it was cut; ``(None, None, False)`` when it is not
    UTF-8."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None, None, False
    return text[:max_chars], len(text), len(text) > max_chars


def resolve_prefill(ref: str, lookup: PrefillLookup | None) -> Prefill:
    """Look ``ref`` up by name in ``lookup`` (see the module doc); never raises.

    The name is passed as stored; it is never joined to a path or opened. What the lookup
    returns is kept only if it is JSON (a deep copy, so a later change by the caller does
    not change the view).
    """
    if lookup is None:
        return Prefill(ref=ref, status="no_lookup")
    try:
        found = lookup.get(ref) if isinstance(lookup, Mapping) else lookup(ref)
    except Exception as exc:  # noqa: BLE001 - a prefill registry failing never fails the view
        return Prefill(ref=ref, status="lookup_failed", problem=type(exc).__name__)
    if found is None:
        return Prefill(ref=ref, status="unknown")
    try:
        content = json.loads(canonical_json({"content": found}))["content"]
        # Inside the guard: the model's JSON validation has its own depth limit (a list
        # nested about 255 deep is refused there even though canonical JSON took it).
        return Prefill(ref=ref, status="found", content=content)
    except (TypeError, ValueError, RecursionError):  # ValidationError is a ValueError
        return Prefill(ref=ref, status="not_json")


def _state(blobs: BlobStore, sha256: str) -> tuple[BlobState, str | None]:
    """The blob's state, and the error's type when the store could not tell: such a blob is
    ``missing`` (it cannot be shown to be present), never an error that fails the view."""
    try:
        state: BlobState = blobs.exists(sha256)
    except OSError as exc:  # a permission or I/O error on the store, not "not found"
        return "missing", type(exc).__name__
    return state, None


def _shown(blobs: BlobStore, ref: BlobRef, max_chars: int) -> ShownBlob:
    state, problem = _state(blobs, ref.sha256)
    base: dict[str, Any] = {"sha256": ref.sha256, "role": ref.role, "size": ref.size, "state": state}
    if state != "present":
        return ShownBlob(**base, content="unavailable", problem=problem)
    try:
        data = blobs.get(ref.sha256)
    except Exception as exc:  # noqa: BLE001 - tombstoned while read, missing, corrupt or unreadable
        return ShownBlob(**base, content="unavailable", problem=type(exc).__name__)
    text, chars, truncated = cap_text(data, max_chars)
    if text is None:
        return ShownBlob(**base, content="binary")
    return ShownBlob(**base, content="text", text=text, chars=chars, truncated=truncated)


def _versions(blobs: BlobStore, events: Sequence[Event]) -> tuple[RoleChain, ...]:
    chains: dict[str, dict[str, BlobVersion]] = {}
    for event in events:
        for direction, refs in (("input", event.inputs), ("output", event.outputs)):
            for ref in refs:
                chain = chains.setdefault(ref.role, {})
                if ref.sha256 not in chain:
                    chain[ref.sha256] = BlobVersion(
                        sha256=ref.sha256,
                        size=ref.size,
                        state=_state(blobs, ref.sha256)[0],
                        first_seq=event.seq,
                        node=event.node,
                        direction=direction,  # type: ignore[arg-type]
                    )
    return tuple(RoleChain(role=role, versions=tuple(chain.values())) for role, chain in chains.items())


def _hints(case: CaseState) -> tuple[str | None, float | None]:
    """The class and confidence hints of the episode's last opening event that reads."""
    for event in reversed(case.events):
        if not isinstance(event.payload, dict) or event.payload.get("action") not in OPENING_ACTIONS:
            continue
        try:
            payload = parse_payload(event.payload)
        except ValidationError:
            continue
        if isinstance(payload, (EnqueuePayload, ReopenPayload)):
            return payload.class_hint, payload.confidence_hint
    return None, None


def _resolution(case: CaseState, events: Sequence[Event]) -> ResolutionSummary | None:
    if case.resolved_seq is None:
        return None
    event = next((e for e in events if e.seq == case.resolved_seq), None)
    if event is None:  # pragma: no cover - the fold found it in these events
        return None
    summary = ResolutionSummary(seq=event.seq, ts=event.ts, kind=event.kind, node=event.node)
    if event.node != NODE:
        return summary
    try:
        payload = parse_resolution(event.payload)
    except ValidationError:
        return summary
    return summary.model_copy(
        update={"resolution": payload.resolution, "route": payload.route, "reviewer": payload.reviewer.id}
    )


def _ts(moment: datetime | None) -> str | None:
    return None if moment is None else format_ts(moment)


def build_view(
    case: CaseState,
    events: Sequence[Event],
    blobs: BlobStore,
    policy: Policy,
    prefill: PrefillLookup | None,
) -> CaseView:
    """The view of ``case`` (folded from ``events``, the document's whole chain)."""
    cap = policy.view.max_text_chars
    class_hint, confidence_hint = _hints(case)
    return CaseView(
        run_id=case.run_id,
        doc_id=case.doc_id,
        head_seq=case.head_seq,
        opened_seq=case.opened_seq,
        status=case.status,
        as_of=format_ts(case.as_of),
        causes=case.causes,
        rule=case.rule,
        policy_name=case.policy_name,
        policy_hash=case.policy_hash,
        priority=case.priority,
        sla_hours=case.sla_hours,
        sla_due=_ts(case.sla_due),
        breached=case.breached(case.as_of),
        queue=case.queue,
        required_role=case.required_role,
        sampled=case.sampled,
        requested_by=case.requested_by,
        class_hint=class_hint,
        confidence_hint=confidence_hint,
        enqueued_at=_ts(case.enqueued_at),
        assignee=case.assignee,
        claimed_by=case.claimed_by,
        lease_expires_at=_ts(case.lease_expires_at),
        deferred_until=_ts(case.deferred_until),
        max_text_chars=cap,
        shown=tuple(_shown(blobs, ref, cap) for ref in shown_refs(case)),
        versions=_versions(blobs, events),
        prefill=None if case.prefill_ref is None else resolve_prefill(case.prefill_ref, prefill),
        resolution=_resolution(case, events),
        anomalies=case.anomalies,
    )
