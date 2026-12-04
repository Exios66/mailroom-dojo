"""Desk case actions on real record roots: assign, claim (leases), release, escalate, defer,
reopen and resolve, their events, every refusal, and the correction blob."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, tzinfo
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from desk_testkit import (
    T0,
    TOKEN_A,
    accept,
    correction,
    doc_events,
    engine_append,
    fix,
    log_of,
    make_run,
    open_registry,
    profile,
    request,
    seal_within,
    segment_files,
    strict_registry,
)
from mailroom_desk import (
    Acted,
    AlreadyResolved,
    AssignedToOther,
    BlobNotPresent,
    Desk,
    InvalidCorrection,
    NoCase,
    NoRegistry,
    OutageNotReviewable,
    RecordWriteFailed,
    RoleNotHeld,
    RunChainNotReviewable,
    RunClosed,
    StaleCase,
    TokenRejected,
    UnknownCause,
    UnknownReviewer,
    UnknownRun,
    parse_payload,
    parse_resolution,
)
from mailroom_desk.corrections import profile_hash
from mailroom_desk.models import CORRECTION_SCHEMA, NODE, Correction, FieldEntry, FieldVerdict, format_ts
from mailroom_record.blobs import BlobTombstoned
from mailroom_record.index import Index
from mailroom_record.verify import verify_run

US = timedelta(microseconds=1)
LEASE = timedelta(minutes=30)  # the synthetic policy's default lease (Lease's default)


def verify_ok(env: SimpleNamespace, run_id: str = "r1") -> None:
    report = verify_run(env.log, env.blobs, run_id)
    failing = [p for p in report.problems if p.fails]
    assert report.ok and failing == [], failing


def opened(env: SimpleNamespace, doc_id: str = "d1", *causes: str) -> int:
    """Enqueue ``doc_id`` at the clock's now; return the case's head seq."""
    done = env.desk.enqueue(request(doc_id, *(causes or ("flag_low",))), env.policy)
    assert done is not None
    return done.case.head_seq


def blob_count(root: Path) -> int:
    return sum(1 for p in (root / "blobs").rglob("*") if p.is_file()) if (root / "blobs").exists() else 0


def resolve(env: SimpleNamespace, doc_id: str = "d1", resolution: str = "approve_as_is", **kw: Any) -> Acted:
    kw.setdefault("reviewer", "rv-a")
    corr = kw.pop("corr", None) or correction("kind_a", "accept", accept("f_name", "Synthetic Name"))
    version = kw.pop("version", None)
    if version is None:
        version = env.desk.case("r1", doc_id).head_seq
    return env.desk.resolve(
        "r1", doc_id, resolution, corr, kw.pop("prof", None) or profile(), version=version, **kw
    )


# --- the events -----------------------------------------------------------------------


def test_claim_appends_a_review_event_with_the_lease_and_identity(env: SimpleNamespace) -> None:
    opened(env)
    done = env.desk.claim("r1", "d1", env.policy, reviewer="rv-a")
    e = done.event
    assert (e.kind, e.node, e.seq, e.ts, e.cause, e.outputs) == ("review", NODE, 1, format_ts(T0), None, [])
    p = parse_payload(e.payload)
    assert p.action == "claim" and p.lease_expires_at == format_ts(T0 + LEASE)
    assert p.actor.model_dump() == {"id": "rv-a", "role": "reviewer", "identity": "asserted"}
    assert (done.case.status, done.case.claimed_by, done.case.lease_expires_at) == (
        "claimed",
        "rv-a",
        T0 + LEASE,
    )
    assert done.correction is None and done.index_error is None
    verify_ok(env)


def test_a_token_makes_the_identity_authenticated(env: SimpleNamespace) -> None:
    env.desk.registry = strict_registry()
    opened(env)
    done = env.desk.claim("r1", "d1", env.policy, reviewer="rv-a", token=TOKEN_A)
    assert done.event.payload["actor"] == {"id": "rv-a", "role": "reviewer", "identity": "authenticated"}
    with pytest.raises(TokenRejected):
        env.desk.release("r1", "d1", reviewer="rv-a", token="wrong")
    with pytest.raises(UnknownReviewer):
        env.desk.release("r1", "d1", reviewer="rv-z")
    assert len(doc_events(env.root, "r1", "d1")) == 2


def test_lease_expiry_frees_the_case_exactly_at_the_lease(env: SimpleNamespace) -> None:
    """Nothing is locked for good: at the lease's end the claim lapses without an event."""
    opened(env)
    env.desk.claim("r1", "d1", env.policy, reviewer="rv-a")
    env.clock.moment = T0 + LEASE - US
    assert env.desk.queue("r1")[0].status == "claimed"
    before = segment_files(env.root)
    with pytest.raises(AssignedToOther) as info:
        env.desk.claim("r1", "d1", env.policy, reviewer="rv-b")
    assert (info.value.holder, info.value.how) == ("rv-a", "claimed")
    assert segment_files(env.root) == before
    env.clock.advance(microseconds=1)
    assert env.desk.queue("r1")[0].status == "open"
    taken = env.desk.claim("r1", "d1", env.policy, reviewer="rv-b")
    assert (taken.case.claimed_by, taken.case.lease_expires_at) == ("rv-b", T0 + 2 * LEASE)


def test_the_claimant_renews_and_may_ask_for_another_length(env: SimpleNamespace) -> None:
    opened(env)
    env.desk.claim("r1", "d1", env.policy, reviewer="rv-a")
    env.clock.advance(minutes=10)
    renewed = env.desk.claim("r1", "d1", env.policy, reviewer="rv-a", minutes=120)
    assert renewed.case.lease_expires_at == T0 + timedelta(minutes=130)


@pytest.mark.parametrize(
    "minutes",
    [
        0,
        -1,
        481,
        float("nan"),
        float("inf"),
        True,
        "30",
        pytest.param(10**400, id="huge"),
        pytest.param(-(10**400), id="-huge"),
    ],
)
def test_a_lease_outside_the_policy_is_refused(env: SimpleNamespace, minutes: Any) -> None:
    opened(env)
    before = segment_files(env.root)
    with pytest.raises(ValueError, match="lease"):
        env.desk.claim("r1", "d1", env.policy, reviewer="rv-a", minutes=minutes)
    assert segment_files(env.root) == before


def test_the_lease_comes_from_the_policy(env: SimpleNamespace) -> None:
    from desk_testkit import policy

    opened(env)
    pol = policy(sample={"rate": 0.0, "seed": ""}, lease={"minutes": 5, "max_minutes": 10})
    done = env.desk.claim("r1", "d1", pol, reviewer="rv-a")
    assert done.case.lease_expires_at == T0 + timedelta(minutes=5)
    with pytest.raises(ValueError):
        env.desk.claim("r1", "d1", pol, reviewer="rv-a", minutes=11)


class _FallBack(tzinfo):
    """A local zone whose offset follows ``fold`` alone (-07:00, or -08:00 in the repeated
    hour), as on a DST fall-back day: comparison and arithmetic within one zone ignore
    ``fold``, conversion to UTC does not."""

    def utcoffset(self, dt: datetime | None) -> timedelta:
        return timedelta(hours=-8 if dt is not None and dt.fold else -7)

    def dst(self, dt: datetime | None) -> timedelta:
        return timedelta(0)


_ZONE = _FallBack()
EARLY = datetime(2026, 11, 20, 1, 45, tzinfo=_ZONE)  # 08:45Z, the first 01:45
LATE = datetime(2026, 11, 20, 1, 15, fold=1, tzinfo=_ZONE)  # 09:15Z, the repeated 01:15


def test_a_lease_on_a_local_clock_in_a_dst_fold_lasts_its_length(env: SimpleNamespace) -> None:
    """Regression (PR 18 review): a claim at the repeated 01:15 (fold 1) got a lease ending
    at 01:45 fold 0, 30 minutes before the claim, so the case was open again at once."""
    opened(env)
    local = Desk(env.root, clock=lambda: LATE, registry=open_registry())
    done = local.claim("r1", "d1", env.policy, reviewer="rv-a")
    assert done.case.lease_expires_at == LATE.astimezone(UTC) + LEASE
    assert (done.case.status, done.case.claimed_by) == ("claimed", "rv-a")


def test_defer_compares_local_times_as_instants(env: SimpleNamespace) -> None:
    """Regression (PR 18 review): ``until`` was compared with the clock's now within one
    zone, which ignores ``fold``: a past deadline passed and a future one was refused."""
    opened(env)
    before = segment_files(env.root)
    with pytest.raises(ValueError, match="after"):
        Desk(env.root, clock=lambda: LATE, registry=open_registry()).defer("r1", "d1", EARLY, reviewer="rv-a")
    assert segment_files(env.root) == before
    local = Desk(env.root, clock=lambda: EARLY, registry=open_registry())
    done = local.defer("r1", "d1", LATE, reviewer="rv-a")
    assert (done.case.status, done.case.deferred_until) == ("deferred", LATE.astimezone(UTC))


def test_assign_then_only_the_assignee_may_claim(env: SimpleNamespace) -> None:
    opened(env)
    done = env.desk.assign("r1", "d1", "rv-b", reviewer="rv-a")
    assert parse_payload(done.event.payload).assignee == "rv-b"
    assert (done.case.status, done.case.assignee) == ("assigned", "rv-b")
    with pytest.raises(AssignedToOther) as info:
        env.desk.claim("r1", "d1", env.policy, reviewer="rv-c")
    assert (info.value.holder, info.value.how) == ("rv-b", "assigned")
    claimed = env.desk.claim("r1", "d1", env.policy, reviewer="rv-b")
    assert (claimed.case.status, claimed.case.assignee) == ("claimed", "rv-b")
    # A live claim by someone else blocks handing the case on.
    with pytest.raises(AssignedToOther):
        env.desk.assign("r1", "d1", "rv-c", reviewer="rv-a")
    # The claim lapses with no event written: the assignment survives it (PR 18 review) ...
    env.clock.advance(hours=2)
    lapsed = env.desk.case("r1", "d1")
    assert (lapsed.status, lapsed.assignee, lapsed.claimed_by) == ("assigned", "rv-b", None)
    # ... and a supervisor can hand it on once no claim is live.
    moved = env.desk.assign("r1", "d1", "rv-c", reviewer="rv-a")
    assert moved.case.assignee == "rv-c"
    # Assigning a case to its live claimant is fine (another case).
    opened(env, "d2")
    env.desk.claim("r1", "d2", env.policy, reviewer="rv-b")
    kept = env.desk.assign("r1", "d2", "rv-b", reviewer="rv-a")
    assert (kept.case.status, kept.case.assignee) == ("assigned", "rv-b")


def test_assign_in_a_strict_registry_checks_the_assignee(env: SimpleNamespace) -> None:
    env.desk.registry = strict_registry()
    opened(env, "d1", "flag_high")  # required_role senior
    before = segment_files(env.root)
    with pytest.raises(UnknownReviewer):
        env.desk.assign("r1", "d1", "rv-z", reviewer="rv-a")
    with pytest.raises(RoleNotHeld) as info:
        env.desk.assign("r1", "d1", "rv-a", reviewer="rv-b")
    assert (info.value.reviewer, info.value.role) == ("rv-a", "senior")
    assert segment_files(env.root) == before
    assert env.desk.assign("r1", "d1", "rv-c", reviewer="rv-a").case.assignee == "rv-c"


def test_claim_and_resolve_act_in_the_required_role(env: SimpleNamespace) -> None:
    env.desk.registry = strict_registry()
    opened(env, "d1", "flag_high")  # required_role senior
    before = segment_files(env.root)
    with pytest.raises(RoleNotHeld):
        env.desk.claim("r1", "d1", env.policy, reviewer="rv-a")  # holds reviewer only
    with pytest.raises(RoleNotHeld):
        env.desk.claim("r1", "d1", env.policy, reviewer="rv-b", role="reviewer")  # not the role asked
    with pytest.raises(RoleNotHeld):
        resolve(env, reviewer="rv-a")
    assert segment_files(env.root) == before
    done = env.desk.claim("r1", "d1", env.policy, reviewer="rv-b")
    assert done.event.payload["actor"]["role"] == "senior"
    assert resolve(env, reviewer="rv-b").event.payload["reviewer"]["role"] == "senior"


def test_a_reviewer_outside_the_required_role_cannot_reroute_the_case(env: SimpleNamespace) -> None:
    """Regression (PR 18 review): escalate, and a reopen of a case in review, rewrote
    ``required_role`` for anyone, so rv-a (reviewer only) could point a senior case at
    "reviewer" and then claim and resolve it. Both now act in the current required role;
    the role they set stays free (escalating upward to a role not held is allowed)."""
    env.desk.registry = strict_registry()
    opened(env, "d1", "flag_high")  # required_role senior
    before = segment_files(env.root)
    with pytest.raises(RoleNotHeld):
        env.desk.escalate("r1", "d1", priority="low", required_role="reviewer", reviewer="rv-a")
    with pytest.raises(RoleNotHeld):
        env.desk.reopen("r1", "d1", ["flag_low"], env.policy, reviewer="rv-a")
    assert segment_files(env.root) == before
    assert env.desk.case("r1", "d1").required_role == "senior"
    # A holder may still hand the case on, and a reviewer may escalate upward.
    down = env.desk.escalate("r1", "d1", priority="low", required_role="reviewer", reviewer="rv-c")
    assert (down.case.required_role, down.event.payload["actor"]["role"]) == ("reviewer", "senior")
    up = env.desk.escalate("r1", "d1", priority="high", required_role="senior", reviewer="rv-a")
    assert (up.case.required_role, up.event.payload["actor"]["role"]) == ("senior", "reviewer")


def test_release_by_the_holder_opens_the_case(env: SimpleNamespace) -> None:
    opened(env)
    env.desk.assign("r1", "d1", "rv-a", reviewer="rv-s")
    env.desk.claim("r1", "d1", env.policy, reviewer="rv-a")
    with pytest.raises(AssignedToOther):
        env.desk.release("r1", "d1", reviewer="rv-b")
    done = env.desk.release("r1", "d1", reviewer="rv-a", reason="needs_context")
    assert parse_payload(done.event.payload).reason == "needs_context"
    assert (done.case.status, done.case.assignee, done.case.claimed_by) == ("open", None, None)
    with pytest.raises(ValidationError):
        env.desk.release("r1", "d1", reviewer="rv-a", reason="Not A Token")


def test_escalate_sets_priority_sla_queue_and_role(env: SimpleNamespace) -> None:
    opened(env)
    env.desk.claim("r1", "d1", env.policy, reviewer="rv-a")
    with pytest.raises(AssignedToOther):
        env.desk.escalate("r1", "d1", priority="high", reviewer="rv-b")
    env.clock.advance(minutes=10)  # the 30-minute claim is still live: escalate drops it
    assert env.desk.case("r1", "d1").claimed_by == "rv-a"
    done = env.desk.escalate(
        "r1", "d1", priority="high", sla_hours=2, queue="senior", required_role="senior", reviewer="rv-a"
    )
    c = done.case
    assert (c.priority, c.queue, c.required_role, c.claimed_by, c.status) == (
        "high",
        "senior",
        "senior",
        None,
        "open",
    )
    assert c.sla_due == T0 + timedelta(hours=2, minutes=10)
    with pytest.raises(ValidationError):
        env.desk.escalate("r1", "d1", priority="urgent", reviewer="rv-a")


def test_defer_sets_the_case_aside_until_a_time(env: SimpleNamespace) -> None:
    opened(env)
    until = T0 + timedelta(hours=5)
    for bad in (T0, T0 - US, datetime(2026, 11, 19)):
        with pytest.raises(ValueError):
            env.desk.defer("r1", "d1", bad, reviewer="rv-a")
    done = env.desk.defer("r1", "d1", until, reviewer="rv-a", reason="waiting_on_client")
    assert (done.case.status, done.case.deferred_until) == ("deferred", until)
    env.clock.moment = until
    assert env.desk.case("r1", "d1").status == "open"
    env.desk.claim("r1", "d1", env.policy, reviewer="rv-a")
    with pytest.raises(AssignedToOther):
        env.desk.defer("r1", "d1", until + timedelta(hours=1), reviewer="rv-b")


def test_reopen_opens_a_new_episode_after_a_resolution(env: SimpleNamespace) -> None:
    opened(env)
    resolve(env)
    env.clock.advance(hours=1)
    done = env.desk.reopen(
        "r1",
        "d1",
        ["flag_class"],
        env.policy,
        reviewer="rv-a",
        reason="second_look",
        class_hint="kind_b",
        confidence_hint=0.2,
    )
    p = parse_payload(done.event.payload)
    assert (p.action, p.rule, p.queue, p.class_hint, p.confidence_hint) == (
        "reopen",
        "class_and_low_conf",
        "combo",
        "kind_b",
        0.2,
    )
    assert done.event.cause == "flag_class"
    c = done.case
    assert (c.status, c.opened_seq, c.causes, c.requested_by, c.enqueued_at) == (
        "open",
        2,
        ("flag_class",),
        "rv-a",
        T0 + timedelta(hours=1),
    )
    assert [e.doc_id for e in env.desk.queue("r1")] == ["d1"]


def test_reopen_of_a_case_in_review_resets_it_unless_another_holds_it(env: SimpleNamespace) -> None:
    opened(env)
    env.desk.claim("r1", "d1", env.policy, reviewer="rv-a")
    with pytest.raises(AssignedToOther):
        env.desk.reopen("r1", "d1", ["flag_high"], env.policy, reviewer="rv-b")
    done = env.desk.reopen("r1", "d1", ["flag_high"], env.policy, reviewer="rv-a")
    assert (done.case.status, done.case.priority, done.case.claimed_by) == ("open", "high", None)


def test_reopen_refuses_bad_causes_and_documents_never_reviewed(env: SimpleNamespace) -> None:
    opened(env)
    before = segment_files(env.root)
    for causes, error in (
        (["provider_unavailable"], OutageNotReviewable),
        (["no_such_cause"], UnknownCause),
        (["Not A Token"], UnknownCause),
        ([], ValueError),
    ):
        with pytest.raises(error):
            env.desk.reopen("r1", "d1", causes, env.policy, reviewer="rv-a")
    with pytest.raises(NoCase):
        env.desk.reopen("r1", "d9", ["flag_low"], env.policy, reviewer="rv-a")
    assert segment_files(env.root) == before


# --- refusals every action shares -------------------------------------------------------

ACTIONS: dict[str, Callable[[SimpleNamespace, dict[str, Any]], Acted]] = {
    "assign": lambda env, kw: env.desk.assign(
        kw.pop("run", "r1"), kw.pop("doc", "d1"), "rv-a", reviewer="rv-a", **kw
    ),
    "claim": lambda env, kw: env.desk.claim(
        kw.pop("run", "r1"), kw.pop("doc", "d1"), env.policy, reviewer="rv-a", **kw
    ),
    "release": lambda env, kw: env.desk.release(
        kw.pop("run", "r1"), kw.pop("doc", "d1"), reviewer="rv-a", **kw
    ),
    "escalate": lambda env, kw: env.desk.escalate(
        kw.pop("run", "r1"), kw.pop("doc", "d1"), priority="high", reviewer="rv-a", **kw
    ),
    "defer": lambda env, kw: env.desk.defer(
        kw.pop("run", "r1"), kw.pop("doc", "d1"), env.clock.moment + timedelta(hours=1), reviewer="rv-a", **kw
    ),
    "resolve": lambda env, kw: env.desk.resolve(
        kw.pop("run", "r1"),
        kw.pop("doc", "d1"),
        "approve_as_is",
        correction(None),
        profile(),
        reviewer="rv-a",
        version=kw.pop("version", 0),
        **kw,
    ),
}


@pytest.mark.parametrize("action", sorted(ACTIONS))
def test_every_action_on_a_resolved_case_is_already_resolved(env: SimpleNamespace, action: str) -> None:
    opened(env)
    engine_append(env.root, "r1", "d1", "output")
    before = segment_files(env.root)
    with pytest.raises(AlreadyResolved) as info:
        ACTIONS[action](env, {"version": 1} if action == "resolve" else {})
    assert info.value.seq == 1
    assert segment_files(env.root) == before


@pytest.mark.parametrize("action", sorted(ACTIONS))
def test_every_action_on_a_document_never_reviewed_is_no_case(env: SimpleNamespace, action: str) -> None:
    engine_append(env.root, "r1", "d1", "decision")
    before = segment_files(env.root)
    with pytest.raises(NoCase):
        ACTIONS[action](env, {})
    with pytest.raises(NoCase):
        ACTIONS[action](env, {"doc": "never-seen"})
    assert segment_files(env.root) == before


@pytest.mark.parametrize("action", sorted(ACTIONS))
def test_every_action_refuses_a_stale_version(env: SimpleNamespace, action: str) -> None:
    """Optimistic concurrency: the case moved (an assign at seq 1) since version 0 was read."""
    opened(env)
    env.desk.assign("r1", "d1", "rv-a", reviewer="rv-s")
    before = segment_files(env.root)
    with pytest.raises(StaleCase) as info:
        ACTIONS[action](env, {"version": 0})
    assert (info.value.expected, info.value.actual) == (0, 1)
    assert segment_files(env.root) == before
    assert ACTIONS[action](env, {"version": 1}).event.seq == 2


@pytest.mark.parametrize("action", sorted(ACTIONS))
def test_every_action_refuses_closed_unknown_and_run_chain(env: SimpleNamespace, action: str) -> None:
    opened(env)
    with pytest.raises(RunChainNotReviewable):
        ACTIONS[action](env, {"doc": "_run"})
    make_run(env.root, "r2")
    env.desk.enqueue(request("d1", "flag_low", run_id="r2"), env.policy)
    seal_within(log_of(env.root), "r1")
    before = segment_files(env.root)
    with pytest.raises(RunClosed):
        ACTIONS[action](env, {})
    assert segment_files(env.root) == before
    with pytest.raises(UnknownRun):
        ACTIONS[action](env, {"run": "nope"})


@pytest.mark.parametrize("action", sorted(ACTIONS))
def test_every_action_needs_a_registry(env: SimpleNamespace, action: str) -> None:
    opened(env)
    env.desk.registry = None
    with pytest.raises(NoRegistry):
        ACTIONS[action](env, {})
    assert len(doc_events(env.root, "r1", "d1")) == 1


def test_a_version_that_is_not_a_seq_is_refused(env: SimpleNamespace) -> None:
    opened(env)
    for bad in (-1, True, "0", 1.0):
        with pytest.raises(ValueError):
            env.desk.claim("r1", "d1", env.policy, reviewer="rv-a", version=bad)
    with pytest.raises(ValueError):
        resolve(env, version="0")


# --- resolve ----------------------------------------------------------------------------


def _blob(env: SimpleNamespace, done: Acted) -> dict[str, Any]:
    assert done.correction is not None
    return json.loads(env.blobs.get(done.correction.sha256))


def test_approve_as_is_is_an_output_event_with_the_correction_blob(env: SimpleNamespace) -> None:
    shown = env.blobs.put(b"synthetic version shown", "transcript")
    env.desk.enqueue(request("d1", "flag_low", shown=[shown]), env.policy)
    idx = Index(env.root / "index.sqlite")
    idx.reindex(env.log)
    env.desk.index = idx
    corr = correction("kind_a", "accept", accept("f_name", "Synthetic Name"), accept("f_flag", "yes"))
    done = resolve(env, corr=corr, reviewer="rv-a", client_ref="client:claude-code")
    e = done.event
    assert (e.kind, e.node, e.seq, e.cause, e.inputs) == ("output", NODE, 1, None, [])
    assert e.decision == {"resolution": "approve_as_is", "route": "archive"}
    assert e.outputs == [done.correction] and done.correction.role == "human_correction"
    p = parse_resolution(e.payload)
    assert (p.resolution, p.route, p.client_ref, p.case_seq, p.fields_accepted, p.fields_corrected) == (
        "approve_as_is",
        "archive",
        "client:claude-code",
        0,
        2,
        0,
    )
    assert p.profile_hash == profile_hash(profile())
    assert p.reviewer.model_dump() == {"id": "rv-a", "role": "reviewer", "identity": "asserted"}
    blob = _blob(env, done)
    assert blob["schema"] == CORRECTION_SCHEMA
    assert blob["fields"] == [
        {"field": "f_name", "verdict": "accept", "entry": {"value": "Synthetic Name"}},
        {"field": "f_flag", "verdict": "accept", "entry": {"value": "yes"}},
    ]
    assert blob["doc_class"] == {"verdict": "accept", "value": "kind_a"}
    assert blob["reviewer"] == p.reviewer.model_dump(mode="json")
    assert blob["shown"] == [{"sha256": shown.sha256, "role": "transcript"}]
    assert blob["case"] == {"opened_seq": 0, "head_seq": 0, "causes": ["flag_low"]}
    assert blob["profile"] == {"client": "synthetic-desk-client", "hash": p.profile_hash}
    assert (blob["client_ref"], blob["reject_reason"], blob["route"]) == (
        "client:claude-code",
        None,
        "archive",
    )
    assert done.case.status == "resolved" and done.case.resolved_seq == 1
    assert env.desk.queue("r1") == [] and done.index_error is None
    assert idx.review_queue() == [] and idx.drift(env.log) == []
    verify_ok(env)


def test_correct_and_reclassify_routes(env: SimpleNamespace) -> None:
    opened(env, "d1")
    opened(env, "d2")
    corr = correction(
        "kind_a",
        "accept",
        fix("f_money", "12.00", note="the total", evidence="Total 12.00"),
        accept("f_name", "N"),
    )
    done = resolve(env, "d1", "correct", corr=corr)
    assert done.event.decision == {"resolution": "correct", "route": "archive"}
    assert (done.event.payload["fields_accepted"], done.event.payload["fields_corrected"]) == (1, 1)
    assert _blob(env, done)["fields"][0] == {
        "field": "f_money",
        "verdict": "correct",
        "entry": {"value": "12.00", "evidence": "Total 12.00"},
        "note": "the total",
    }
    moved = resolve(env, "d2", "reclassify", corr=correction("kind_b", "correct", fix("g_id", "X-1")))
    assert moved.event.kind == "output"
    assert moved.event.decision == {"resolution": "reclassify", "route": "reextract"}
    verify_ok(env)


def test_reject_is_a_decision_event_with_the_reason_as_cause(env: SimpleNamespace) -> None:
    opened(env)
    done = resolve(
        env, resolution="reject", corr=correction(None, note="unreadable scan"), reject_reason="illegible"
    )
    e = done.event
    assert (e.kind, e.cause, e.decision) == (
        "decision",
        "illegible",
        {"resolution": "reject", "route": "reject"},
    )
    assert e.outputs == [done.correction]
    assert _blob(env, done)["reject_reason"] == "illegible"
    assert done.case.status == "resolved"


def test_an_absent_value_is_recorded_in_the_labels_entry_shape(env: SimpleNamespace) -> None:
    opened(env)
    corr = correction("kind_a", "accept", fix("f_list", None, absent="not_in_document"))
    blob = _blob(env, resolve(env, "d1", "correct", corr=corr))
    assert blob["fields"] == [
        {"field": "f_list", "verdict": "correct", "entry": {"value": None, "absent": "not_in_document"}}
    ]


BAD_CORRECTIONS: list[tuple[str, str, Correction, str | None, str]] = [
    (
        "approve with a fix",
        "approve_as_is",
        correction("kind_a", "accept", fix("f_name", "x")),
        None,
        "approve_as_is accepts fields only",
    ),
    (
        "approve a new class",
        "approve_as_is",
        correction("kind_b", "correct"),
        None,
        "approve_as_is accepts the class",
    ),
    (
        "correct with nothing corrected",
        "correct",
        correction("kind_a", "accept", accept("f_name", "x")),
        None,
        "at least one field",
    ),
    (
        "correct a new class",
        "correct",
        correction("kind_b", "correct", fix("g_id", "x")),
        None,
        "correct keeps the class",
    ),
    ("reclassify without a class", "reclassify", correction(None), None, "reclassify needs a class decision"),
    (
        "reclassify accepting",
        "reclassify",
        correction("kind_a", "accept"),
        None,
        "reclassify needs a class decision",
    ),
    ("reject without a reason", "reject", correction(None), None, "reject needs a reject reason token"),
    (
        "reject with a bad reason",
        "reject",
        correction(None),
        "Not A Token",
        "reject needs a reject reason token",
    ),
    (
        "reject with fields",
        "reject",
        correction("kind_a", "accept", accept("f_name", "x")),
        "illegible",
        "reject lists no field verdicts",
    ),
    (
        "a reason without reject",
        "approve_as_is",
        correction(None),
        "illegible",
        "only reject takes a reject reason",
    ),
    (
        "fields without a class",
        "approve_as_is",
        correction(None, "accept", accept("f_name", "x")),
        None,
        "need a class decision",
    ),
    (
        "a class not in the profile",
        "reclassify",
        correction("kind_zz", "correct"),
        None,
        "doc_class: not a class of profile",
    ),
    (
        "a field not of the class",
        "approve_as_is",
        correction("kind_b", "accept", accept("f_name", "x")),
        None,
        "fields[0]: not a field of class 'kind_b'",
    ),
    (
        "a field twice",
        "approve_as_is",
        correction("kind_a", "accept", accept("f_name", "x"), accept("f_name", "y")),
        None,
        "fields[1]: the field is listed twice",
    ),
    (
        "a list type without a list",
        "correct",
        correction("kind_a", "accept", fix("f_list", "x")),
        None,
        "needs a list",
    ),
    (
        "a scalar type with a list",
        "correct",
        correction("kind_a", "accept", fix("f_name", ["x"])),
        None,
        "holds one value",
    ),
    (
        "a scalar type with an object",
        "correct",
        correction("kind_a", "accept", fix("f_money", {"a": 1})),
        None,
        "holds one value",
    ),
    (
        "a label outside its vocabulary",
        "correct",
        correction("kind_a", "accept", fix("f_flag", "maybe")),
        None,
        "not in vocabulary 'yes_no'",
    ),
    (
        "an absent reason with a value",
        "correct",
        correction("kind_a", "accept", fix("f_name", "x", absent="none")),
        None,
        "an absent reason goes with the value None",
    ),
    # Text that is not valid UTF-8 (a lone surrogate) cannot be stored as canonical JSON:
    # refused before the lock, by position, never by value.
    (
        "a case note that is not UTF-8",
        "approve_as_is",
        correction("kind_a", "accept", accept("f_name", "x"), note="\ud800"),
        None,
        "note: not UTF-8 text",
    ),
    (
        "a field note that is not UTF-8",
        "correct",
        correction("kind_a", "accept", fix("f_name", "x", note="\udfff")),
        None,
        "fields[0].note: not UTF-8 text",
    ),
    (
        "evidence that is not UTF-8",
        "approve_as_is",
        correction("kind_a", "accept", accept("f_name", "x", evidence="ok \udc00")),
        None,
        "fields[0].entry.evidence: not UTF-8 text",
    ),
    (
        "an absent reason that is not UTF-8",
        "approve_as_is",
        correction("kind_a", "accept", accept("f_name", None, absent="\ud800")),
        None,
        "fields[0].entry.absent: not UTF-8 text",
    ),
    (
        # FieldEntry refuses such a value when validated; a constructed one is still caught.
        "a value that is not UTF-8, built without validation",
        "correct",
        correction(
            "kind_a",
            "accept",
            FieldVerdict(
                field="f_list", verdict="correct", entry=FieldEntry.model_construct(value=[{"k": "\ud800"}])
            ),
        ),
        None,
        "fields[0].entry.value: not UTF-8 text",
    ),
]


@pytest.mark.parametrize(
    ("resolution", "corr", "reason", "expect"),
    [c[1:] for c in BAD_CORRECTIONS],
    ids=[c[0] for c in BAD_CORRECTIONS],
)
def test_a_correction_that_does_not_fit_is_refused_before_anything_is_written(
    env: SimpleNamespace, resolution: str, corr: Correction, reason: str | None, expect: str
) -> None:
    opened(env)
    before, blobs = segment_files(env.root), blob_count(env.root)
    with pytest.raises(InvalidCorrection) as info:
        resolve(env, resolution=resolution, corr=corr, reject_reason=reason)
    assert any(expect in p for p in info.value.problems), info.value.problems
    assert not any(0xD800 <= ord(c) <= 0xDFFF for c in str(info.value))  # never echoes a value
    assert segment_files(env.root) == before and blob_count(env.root) == blobs


def test_resolve_stores_the_correction_it_checked(env: SimpleNamespace) -> None:
    """Regression (PR 18 review): resolve checked the caller's correction before the lock
    and built the blob from the same object under it, so a list value the caller changed in
    between was stored unchecked. The desk clock is read under the lock, so it changes it."""
    opened(env)
    corr = correction("kind_a", "accept", fix("f_list", ["Ann"]))
    value = corr.fields[0].entry.value
    assert isinstance(value, list)

    def clock() -> datetime:
        value.append("added after the check")
        return T0

    done = Desk(env.root, clock=clock, registry=open_registry()).resolve(
        "r1", "d1", "correct", corr, profile(), reviewer="rv-a", version=0
    )
    assert value == ["Ann", "added after the check"]  # the clock ran
    assert _blob(env, done)["fields"][0]["entry"]["value"] == ["Ann"]


def test_correction_models_refuse_bad_shapes() -> None:
    for bad in (
        lambda: FieldVerdict(field=" padded", verdict="accept", entry=FieldEntry(value=1)),
        lambda: FieldVerdict(field="", verdict="accept", entry=FieldEntry(value=1)),
        lambda: FieldVerdict(field="f", verdict="keep", entry=FieldEntry(value=1)),  # type: ignore[arg-type]
        lambda: FieldEntry(value=float("nan")),
        lambda: FieldEntry(value={"k": ["\ud800"]}),  # not UTF-8 text
        lambda: FieldEntry(value=1, extra=2),  # type: ignore[call-arg]
    ):
        with pytest.raises(ValidationError):
            bad()


def test_a_correction_model_error_never_echoes_its_input() -> None:
    """Regression (PR 18 review): pydantic prints the rejected input in a
    ``ValidationError``, so a malformed evidence quote or note reached the error text,
    bypassing the redacted ``InvalidCorrection`` path."""
    for bad in (
        lambda: FieldEntry(value=1, evidence=[MARKER]),  # type: ignore[arg-type]
        lambda: FieldEntry(value=1, absent=[MARKER]),  # type: ignore[arg-type]
        lambda: FieldVerdict(field="f", verdict="accept", entry=FieldEntry(value=1), note=[MARKER]),  # type: ignore[arg-type]
        lambda: Correction(note=[MARKER]),  # type: ignore[arg-type]
        lambda: Correction(
            fields=[{"field": "f", "verdict": "accept", "entry": {"value": 1, "evidence": [MARKER]}}]
        ),  # type: ignore[list-item]
    ):
        with pytest.raises(ValidationError) as info:
            bad()
        assert MARKER not in str(info.value) and MARKER not in repr(info.value)


def test_every_name_the_profile_accepts_can_be_decided(env: SimpleNamespace) -> None:
    """Regression (PR 18 review): the desk capped class and field names at 200 characters,
    which the profile parser does not, so a field with a longer name loaded but no verdict
    on it could be recorded. The profile bounds the names; the desk takes any it defines."""
    cls, field = "k" * 201, "f" * 201
    prof = profile(classes={cls: {"fields": {field: {"type": "name"}}}})
    opened(env)
    done = resolve(
        env, resolution="correct", corr=correction(cls, "accept", fix(field, "Synthetic")), prof=prof
    )
    blob = _blob(env, done)
    assert (blob["doc_class"]["value"], blob["fields"][0]["field"]) == (cls, field)


def test_resolve_argument_checks(env: SimpleNamespace) -> None:
    opened(env)
    before = segment_files(env.root)
    with pytest.raises(ValueError):
        resolve(env, resolution="archive")
    with pytest.raises(ValueError):
        resolve(env, client_ref="client with spaces")
    with pytest.raises(TypeError):
        env.desk.resolve("r1", "d1", "approve_as_is", {"fields": []}, profile(), reviewer="rv-a", version=0)
    with pytest.raises(TypeError):
        env.desk.resolve(
            "r1", "d1", "approve_as_is", correction(None), {"client": "x"}, reviewer="rv-a", version=0
        )
    assert segment_files(env.root) == before


MARKER = "Jane Roe 555-0100 synthetic marker"  # stands in for document text and notes


def test_free_text_is_only_in_the_blob_never_in_a_payload_or_an_error(env: SimpleNamespace) -> None:
    opened(env, "d1")
    opened(env, "d2")
    corr = correction(
        "kind_a",
        "accept",
        fix("f_name", MARKER, note=MARKER, evidence=MARKER),
        fix("f_list", [MARKER]),
        fix("f_money", None, absent=MARKER),
        note=MARKER,
    )
    done = resolve(env, "d1", "correct", corr=corr, reviewer="rv-a")
    rejected = resolve(env, "d2", "reject", corr=correction(None, note=MARKER), reject_reason="illegible")
    segments = b"".join(segment_files(env.root).values())
    assert MARKER.encode() not in segments
    # Positive controls: the events are there, and the blobs hold the text.
    assert done.correction is not None and done.correction.sha256.encode() in segments
    assert rejected.correction is not None and rejected.correction.sha256.encode() in segments
    assert MARKER in env.blobs.get(done.correction.sha256).decode()
    assert MARKER in env.blobs.get(rejected.correction.sha256).decode()
    # A refused correction never echoes a value either.
    opened(env, "d3")
    with pytest.raises(InvalidCorrection) as info:
        resolve(
            env, "d3", "correct", corr=correction("kind_a", "accept", fix("f_flag", MARKER), fix(MARKER, 1))
        )
    assert MARKER not in str(info.value)
    assert len(info.value.problems) == 2


def _history(root: Path, client_ref: str | None) -> Acted:
    make_run(root, "r1")
    from desk_testkit import FakeClock, policy

    clock = FakeClock()
    desk = Desk(root, clock=clock, registry=open_registry())
    pol = policy(sample={"rate": 0.0, "seed": ""})
    desk.enqueue(request("d1", "flag_low"), pol)
    clock.advance(minutes=3)
    desk.claim("r1", "d1", pol, reviewer="rv-a")
    clock.advance(minutes=4)
    corr = correction("kind_a", "accept", fix("f_money", "9.50", note="checked"))
    return desk.resolve(
        "r1", "d1", "correct", corr, profile(), reviewer="rv-a", version=1, client_ref=client_ref
    )


def test_a_gateway_resolve_and_a_direct_resolve_write_the_same_event(tmp_path: Path) -> None:
    """The same inputs (with the gateway's client reference) give byte-identical events and
    blobs; the client reference is the only thing a different caller changes."""
    via_gateway = _history(tmp_path / "a", "client:claude-code")
    direct = _history(tmp_path / "b", "client:claude-code")
    assert via_gateway.event.model_dump() == direct.event.model_dump()
    assert via_gateway.correction == direct.correction
    other = _history(tmp_path / "c", None)
    assert other.event.hash != direct.event.hash
    a, c = via_gateway.event.model_dump(), other.event.model_dump()
    assert a["payload"] | {"client_ref": None} == c["payload"]
    assert a["decision"] == c["decision"] and a["ts"] == c["ts"]


def test_a_tombstoned_or_unwritable_correction_blob_is_a_typed_refusal(
    env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened(env)
    before = segment_files(env.root)

    def tombstoned(data: bytes, role: str) -> Any:
        raise BlobTombstoned("0" * 64)

    monkeypatch.setattr(env.desk.blobs, "put", tombstoned)
    with pytest.raises(BlobNotPresent) as info:
        resolve(env)
    assert (info.value.role, info.value.state) == ("human_correction", "tombstoned")

    def full(data: bytes, role: str) -> Any:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(env.desk.blobs, "put", full)
    with pytest.raises(RecordWriteFailed):
        resolve(env)
    assert segment_files(env.root) == before
    monkeypatch.undo()
    assert resolve(env).event.seq == 1
    verify_ok(env)


def test_every_desk_event_carries_the_reviewer(env: SimpleNamespace) -> None:
    opened(env)
    env.desk.assign("r1", "d1", "rv-a", reviewer="rv-s")
    env.desk.claim("r1", "d1", env.policy, reviewer="rv-a")
    env.desk.escalate("r1", "d1", priority="normal", reviewer="rv-a")
    env.desk.defer("r1", "d1", T0 + timedelta(hours=1), reviewer="rv-a")
    env.desk.release("r1", "d1", reviewer="rv-a")
    resolve(env)
    env.desk.reopen("r1", "d1", ["flag_low"], env.policy, reviewer="rv-b")
    events = doc_events(env.root, "r1", "d1")
    assert [e.node for e in events] == [NODE] * 8
    actors = [e.payload.get("actor") or e.payload.get("reviewer") for e in events[1:]]
    assert all(set(a) == {"id", "role", "identity"} for a in actors)
    assert [a["id"] for a in actors] == ["rv-s", "rv-a", "rv-a", "rv-a", "rv-a", "rv-a", "rv-b"]
    verify_ok(env)
