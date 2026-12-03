"""Real OS processes racing case actions: two claims of one case, two resolves of one case.

Children are spawned (a fresh interpreter) and run targets from ``desk_testkit``. Each
action reads the desk clock under the lock, between re-reading the case and appending,
and the children's clock sleeps there, so the window a missing lock would expose (both
children deciding on the same case, then both trying to append) is wide on every run.

Both races run on an experiment run, where the record's seal lock is also taken, and on a
``service_period`` run, where it is not: there the desk lock alone serializes the actions.
Without it both children decide on the same case, and the loser no longer gets its typed
refusal (``AssignedToOther``, ``AlreadyResolved``): in this window it hits the record's
writer guard instead (``RecordBusy``).
"""

from __future__ import annotations

import contextlib
import multiprocessing as mp
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from desk_testkit import (
    claim_in_child,
    doc_events,
    log_of,
    make_run,
    open_registry,
    policy,
    request,
    resolve_in_child,
)
from mailroom_desk import Desk, parse_payload, parse_resolution
from mailroom_record.verify import verify_run

CTX = mp.get_context("spawn")
DOCS = ["c-1", "c-2", "c-3"]
# An experiment run (desk lock and seal lock) and a production run (desk lock only).
KINDS = pytest.mark.parametrize("kind", ["specialist_only", "service_period"])


@contextlib.contextmanager
def _reaped(proc: mp.process.BaseProcess) -> Iterator[None]:
    """Kill and join ``proc`` on the way out, whatever happened inside."""
    try:
        yield
    finally:
        if proc.is_alive():
            proc.kill()
        proc.join(30)


def _race(
    root: Path, target: Callable[..., None], extra: list[tuple[Any, ...]], pause: float
) -> list[tuple[str, str]]:
    """Start one child per ``extra`` tuple behind a barrier; each acts on every document of
    ``DOCS``; return every ``(doc_id, outcome)``."""
    barrier = CTX.Barrier(len(extra))
    results = CTX.Queue()
    procs = [
        CTX.Process(target=target, args=(str(root), "r1", DOCS, barrier, results, pause, *args))
        for args in extra
    ]
    with contextlib.ExitStack() as stack:
        for p in procs:
            p.start()
            stack.enter_context(_reaped(p))
        out = [results.get(timeout=120) for _ in range(len(DOCS) * len(procs))]
        for p in procs:
            p.join(60)
            assert p.exitcode == 0
    return out


def _setup(root: Path, kind: str) -> dict[str, int]:
    make_run(root, "r1", kind)
    desk = Desk(root, registry=open_registry())
    pol = policy(sample={"rate": 0.0, "seed": ""})
    versions = {}
    for doc in DOCS:
        done = desk.enqueue(request(doc, "flag_low"), pol)
        assert done is not None
        versions[doc] = done.case.head_seq
    return versions


def _verify_clean(root: Path) -> None:
    log = log_of(root)
    report = verify_run(log, log.blobs, "r1")
    assert report.ok and [p for p in report.problems if p.fails] == []
    for doc in DOCS:  # no forked chain: every seq once
        seqs = [e.seq for e in log.iter_events("r1", doc)]
        assert seqs == list(range(len(seqs))), (doc, seqs)


@KINDS
def test_two_processes_claiming_one_case_one_wins(tmp_path: Path, kind: str) -> None:
    _setup(tmp_path, kind)
    out = _race(tmp_path, claim_in_child, [("rv-a",), ("rv-b",)], pause=0.15)
    by_doc: dict[str, Counter[str]] = {d: Counter() for d in DOCS}
    for doc, outcome in out:
        by_doc[doc][outcome] += 1
    for doc in DOCS:
        assert by_doc[doc] == Counter({"claimed": 1, "other": 1}), (doc, by_doc[doc])
        claims = [e for e in doc_events(tmp_path, "r1", doc) if e.payload.get("action") == "claim"]
        assert len(claims) == 1
        case = Desk(tmp_path).case("r1", doc)
        assert case.status == "claimed" and case.claimed_by == parse_payload(claims[0].payload).actor.id
    _verify_clean(tmp_path)


@KINDS
def test_two_processes_resolving_one_case_one_wins(tmp_path: Path, kind: str) -> None:
    versions = _setup(tmp_path, kind)
    out = _race(tmp_path, resolve_in_child, [("rv-a", versions), ("rv-b", versions)], pause=0.15)
    by_doc: dict[str, Counter[str]] = {d: Counter() for d in DOCS}
    for doc, outcome in out:
        by_doc[doc][outcome] += 1
    for doc in DOCS:
        # The loser re-reads the case under the lock: it is resolved (checked before the version).
        assert by_doc[doc] == Counter({"resolved": 1, "already": 1}), (doc, by_doc[doc])
        events = doc_events(tmp_path, "r1", doc)
        assert [e.kind for e in events] == ["review", "output"]
        assert parse_resolution(events[1].payload).case_seq == versions[doc]
        assert Desk(tmp_path).case("r1", doc).status == "resolved"
    assert Desk(tmp_path).queue("r1") == []
    _verify_clean(tmp_path)
