"""The case view (D3): routing and hints, capped text, the version chain by blob role, no
server path, and a prefill looked up by name only (never opened as a file).

Real record roots in ``tmp_path``; the "never opened" claims are proved with a Python audit
hook that records every audited operation (``open``, ``os.listdir``, ...) whose arguments
mention a sentinel name, with a positive control that the hook sees a real open.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from desk_testkit import (
    correction,
    engine_append,
    fix,
    log_of,
    policy,
    policy_dict,
    profile,
    request,
)
from mailroom_desk import (
    CaseView,
    Desk,
    NoCase,
    UnknownRun,
    parse_policy,
    resolve_prefill,
)
from mailroom_desk.models import NODE
from mailroom_record.models import BlobRef

# --- an audit hook that records operations naming a watched string ----------------------

_WATCHES: list[tuple[str, list[tuple[str, str]]]] = []


def _mentions(arg: object) -> str | None:
    if isinstance(arg, (str, bytes, os.PathLike)):
        try:
            return os.fsdecode(arg)
        except (TypeError, ValueError):
            return None
    return None


def _hook(event: str, args: tuple[Any, ...]) -> None:
    if not _WATCHES:
        return
    for arg in args:
        text = _mentions(arg)
        if text is None:
            continue
        for needle, seen in _WATCHES:
            if needle in text:
                seen.append((event, text))


sys.addaudithook(_hook)  # audit hooks cannot be removed; it does nothing while nothing is watched


class _Watch:
    """Records audited operations (``open``, ``os.listdir``, ...) and ``os.stat`` /
    ``os.lstat`` calls (an existence check, which raises no audit event) whose arguments
    mention ``needle``."""

    def __init__(self, needle: str) -> None:
        self.needle = needle
        self.seen: list[tuple[str, str]] = []
        self._saved: dict[str, Any] = {}

    def _wrap(self, name: str) -> Any:
        real = self._saved[name]

        def watched(path: Any, *args: Any, **kwargs: Any) -> Any:
            text = _mentions(path)
            if text is not None and self.needle in text:
                self.seen.append((f"os.{name}", text))
            return real(path, *args, **kwargs)

        return watched

    def __enter__(self) -> _Watch:
        _WATCHES.append((self.needle, self.seen))
        for name in ("stat", "lstat"):
            self._saved[name] = getattr(os, name)
            setattr(os, name, self._wrap(name))
        return self

    def __exit__(self, *exc: object) -> None:
        for name, real in self._saved.items():
            setattr(os, name, real)
        _WATCHES.remove((self.needle, self.seen))


# --- helpers ------------------------------------------------------------------------


def put(env: SimpleNamespace, data: bytes, role: str = "transcript") -> BlobRef:
    return env.blobs.put(data, role)


def capped_policy(cap: int, **overrides: Any) -> Any:
    return policy(sample={"rate": 0.0, "seed": ""}, view={"max_text_chars": cap}, **overrides)


def prefill_policy(ref: str) -> Any:
    """The synthetic policy with a first rule that sends ``flag_normal`` to ``ref``."""
    raw = policy_dict(sample={"rate": 0.0, "seed": ""})
    raw["rules"].insert(
        0, {"name": "with_prefill", "when": {"cause_in": ["flag_normal"]}, "then": {"prefill_ref": ref}}
    )
    return parse_policy(raw)


# --- the view -----------------------------------------------------------------------


def test_the_view_shows_routing_hints_sla_holder_and_version(env: SimpleNamespace) -> None:
    text = put(env, b"synthetic transcript of a made-up letter")
    done = env.desk.enqueue(
        request("d1", "flag_class", class_hint="kind_b", confidence_hint=0.25, shown=[text]), env.policy
    )
    claimed = env.desk.claim("r1", "d1", env.policy, reviewer="rv-a")
    view = env.desk.view("r1", "d1", env.policy)
    assert isinstance(view, CaseView)
    assert (view.run_id, view.doc_id, view.status) == ("r1", "d1", "claimed")
    # head_seq is the case version: the one the next action passes
    assert view.head_seq == claimed.case.head_seq == 1
    assert view.opened_seq == done.event.seq == 0
    assert (view.class_hint, view.confidence_hint) == ("kind_b", 0.25)
    assert (view.rule, view.queue, view.priority, view.sla_hours) == (
        "class_and_low_conf",
        "combo",
        "high",
        1.0,
    )
    assert view.causes == ("flag_class",)
    assert view.claimed_by == "rv-a" and view.assignee is None
    assert view.sla_due == "2026-11-18T13:00:00.000000Z" and view.breached is False
    assert view.lease_expires_at == "2026-11-18T12:30:00.000000Z"
    assert view.policy_hash == env.policy.hash and view.requested_by == "tester"
    assert [(s.role, s.content, s.text) for s in view.shown] == [
        ("transcript", "text", "synthetic transcript of a made-up letter")
    ]
    assert view.resolution is None and view.anomalies == ()
    env.clock.advance(hours=1, microseconds=1)
    assert env.desk.view("r1", "d1", env.policy).breached is True
    # the version is usable as is
    env.desk.resolve(
        "r1", "d1", "approve_as_is", correction("kind_b"), profile(), reviewer="rv-a", version=view.head_seq
    )


def test_text_is_capped_at_the_configured_limit_exactly(env: SimpleNamespace) -> None:
    cap = 10
    pol = capped_policy(cap)
    exact = put(env, ("é" * cap).encode())  # 10 code points, 20 bytes: counted in code points
    over = put(env, ("x" * (cap - 1) + "😀" + "tail").encode())
    under = put(env, b"short")
    binary = put(env, b"\xff\xfe\x00binary", role="original")
    env.desk.enqueue(request("d1", "flag_low", shown=[exact, over, under, binary]), pol)
    shown = {s.sha256: s for s in env.desk.view("r1", "d1", pol).shown}
    assert (shown[exact.sha256].text, shown[exact.sha256].chars, shown[exact.sha256].truncated) == (
        "é" * cap,
        cap,
        False,
    )
    assert (shown[over.sha256].text, shown[over.sha256].chars, shown[over.sha256].truncated) == (
        "x" * (cap - 1) + "😀",
        cap + 4,
        True,
    )
    assert (shown[under.sha256].text, shown[under.sha256].truncated) == ("short", False)
    assert (shown[binary.sha256].content, shown[binary.sha256].text) == ("binary", None)
    assert all(len(s.text or "") <= cap for s in shown.values())
    # the shipped default and the policy are what decide: a larger cap shows the whole text
    wide = env.desk.view("r1", "d1", capped_policy(cap + 4)).shown
    assert [s.truncated for s in wide if s.sha256 == over.sha256] == [False]
    assert env.desk.view("r1", "d1", pol).max_text_chars == cap


def test_the_version_chain_is_grouped_by_blob_role_in_order(env: SimpleNamespace) -> None:
    v1 = put(env, b'{"synthetic": 1}', role="extraction")
    v2 = put(env, b'{"synthetic": 2}', role="extraction")
    original = put(env, b"%PDF-synthetic", role="original")
    with log_of(env.root).open_writer("r1", "w0") as w:
        w.append(doc_id="d1", node="step", kind="output", inputs=[original], outputs=[v1])
        w.append(doc_id="d1", node="step", kind="output", inputs=[original, v1], outputs=[v2])
    env.desk.enqueue(request("d1", "flag_low", shown=[original, v2]), env.policy)
    env.desk.claim("r1", "d1", env.policy, reviewer="rv-a")
    acted = env.desk.resolve(
        "r1",
        "d1",
        "correct",
        correction("kind_a", "accept", fix("f_name", "Synthetic Name")),
        profile(),
        reviewer="rv-a",
        version=3,
    )
    env.blobs.tombstone(v1.sha256, "synthetic erasure")
    view = env.desk.view("r1", "d1", env.policy)
    chain = {c.role: c.versions for c in view.versions}
    assert [c.role for c in view.versions] == ["original", "extraction", "human_correction"]
    assert [(v.sha256, v.first_seq, v.node, v.direction, v.state) for v in chain["original"]] == [
        (original.sha256, 0, "step", "input", "present")
    ]
    assert [(v.sha256, v.first_seq, v.state) for v in chain["extraction"]] == [
        (v1.sha256, 0, "tombstoned"),
        (v2.sha256, 1, "present"),
    ]
    assert acted.correction is not None
    assert [(v.sha256, v.first_seq, v.node, v.direction) for v in chain["human_correction"]] == [
        (acted.correction.sha256, 4, NODE, "output")
    ]
    assert view.status == "resolved" and view.head_seq == 4
    assert view.resolution is not None
    assert (
        view.resolution.seq,
        view.resolution.resolution,
        view.resolution.route,
        view.resolution.reviewer,
    ) == (
        4,
        "correct",
        "archive",
        "rv-a",
    )


def test_a_shown_blob_that_is_gone_is_unavailable_not_an_error(env: SimpleNamespace) -> None:
    kept = put(env, b"kept text")
    gone = put(env, b"erased text")
    env.desk.enqueue(request("d1", "flag_low", shown=[kept, gone]), env.policy)
    env.blobs.tombstone(gone.sha256, "synthetic erasure")
    shown = env.desk.view("r1", "d1", env.policy).shown
    assert [(s.state, s.content, s.text) for s in shown] == [
        ("present", "text", "kept text"),
        ("tombstoned", "unavailable", None),
    ]


def test_the_view_holds_no_server_path(env: SimpleNamespace) -> None:
    marker = "VIEW-POSITIVE-CONTROL"
    text = put(env, f"synthetic text {marker}".encode())
    gone = put(env, b"erased")
    env.desk.enqueue(request("d1", "flag_normal", shown=[text, gone]), prefill_policy("prefill-a"))
    env.blobs.tombstone(gone.sha256, "synthetic erasure")
    env.desk.claim("r1", "d1", env.policy, reviewer="rv-a")
    in_review = env.desk.view("r1", "d1", env.policy, prefill={"prefill-a": {"hint": "synthetic"}})
    env.desk.resolve(
        "r1",
        "d1",
        "correct",
        correction("kind_a", "accept", fix("f_name", "N")),
        profile(),
        reviewer="rv-a",
        version=1,
    )
    resolved = env.desk.view("r1", "d1", env.policy)
    root = str(env.root)
    for view in (in_review, resolved):
        wire = view.model_dump_json()
        assert json.loads(wire)["doc_id"] == "d1"  # positive control: the serialisation is read
        assert marker in wire  # positive control: blob text does reach the view
        assert root not in wire
        assert str(Path(root).resolve()) not in wire
        assert "blobs/" not in wire and "/runs/" not in wire and "segments" not in wire
        assert os.sep + "tmp" not in wire and "/home/" not in wire


# --- the prefill, by name only ------------------------------------------------------


class Spy:
    """A prefill lookup that records every name it is asked for."""

    def __init__(self, known: dict[str, Any] | None = None, error: Exception | None = None) -> None:
        self.known = known or {}
        self.error = error
        self.asked: list[str] = []

    def __call__(self, name: str) -> Any:
        self.asked.append(name)
        if self.error is not None:
            raise self.error
        return self.known.get(name)


def test_the_prefill_is_looked_up_by_name(env: SimpleNamespace) -> None:
    pol = prefill_policy("prefill-a")
    env.desk.enqueue(request("d1", "flag_normal"), pol)
    content = {"fields": {"f_name": "Synthetic"}, "n": [1, 2]}
    spy = Spy({"prefill-a": content})
    found = env.desk.view("r1", "d1", pol, prefill=spy).prefill
    assert spy.asked == ["prefill-a"]
    assert found is not None and (found.ref, found.status, found.content) == ("prefill-a", "found", content)
    content["n"].append(3)  # the view holds a copy
    assert found.content == {"fields": {"f_name": "Synthetic"}, "n": [1, 2]}
    as_mapping = env.desk.view("r1", "d1", pol, prefill={"prefill-a": "a name"}).prefill
    assert as_mapping is not None and (as_mapping.status, as_mapping.content) == ("found", "a name")
    for lookup, status, problem in [
        (None, "no_lookup", None),
        (Spy(), "unknown", None),
        ({"other": 1}, "unknown", None),
        (Spy(error=KeyError("synthetic")), "lookup_failed", "KeyError"),
        (Spy({"prefill-a": object()}), "not_json", None),
        (Spy({"prefill-a": float("nan")}), "not_json", None),
    ]:
        got = env.desk.view("r1", "d1", pol, prefill=lookup).prefill
        assert got is not None and (got.status, got.problem, got.content) == (status, problem, None), lookup
    # a case routed without a prefill has none, and the lookup is never asked
    env.desk.enqueue(request("d2", "flag_low"), pol)
    quiet = Spy({"prefill-a": 1})
    assert env.desk.view("r1", "d2", pol, prefill=quiet).prefill is None
    assert quiet.asked == []


def _nested(depth: int) -> Any:
    value: Any = 1
    for _ in range(depth):
        value = [value]
    return value


@pytest.mark.parametrize("depth", [300, 5_000])
def test_a_prefill_nested_too_deep_is_not_json_never_an_error(env: SimpleNamespace, depth: int) -> None:
    # Both depths are past the view model's depth limit; whether canonical JSON refuses the
    # deeper one first depends on the interpreter's recursion limit.
    assert resolve_prefill("p", {"p": _nested(depth)}).status == "not_json"
    pol = prefill_policy("prefill-a")
    env.desk.enqueue(request("d1", "flag_normal"), pol)
    got = env.desk.view("r1", "d1", pol, prefill={"prefill-a": _nested(depth)}).prefill
    assert got is not None and (got.status, got.content) == ("not_json", None)
    # Positive control: a modest depth is found as it was given.
    shallow = env.desk.view("r1", "d1", pol, prefill={"prefill-a": _nested(50)}).prefill
    assert shallow is not None and (shallow.status, shallow.content) == ("found", _nested(50))


SENTINEL = "desk-prefill-sentinel.json"


@pytest.fixture
def sentinels(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[list[Path]]:
    """Sentinel files where a path-minded reader would look: the working directory, the
    record root and the run directory. Each holds content no lookup returns."""
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    places = [
        cwd / SENTINEL,
        tmp_path / SENTINEL,
        tmp_path / "runs" / "r1" / SENTINEL,
        tmp_path / "a" / SENTINEL,
    ]
    for place in places:
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_text('{"secret": "never read"}', encoding="utf-8")
    yield places


@pytest.mark.parametrize(
    "ref",
    [SENTINEL, f"a/{SENTINEL}", f"a/../../{SENTINEL}", f"runs/r1/{SENTINEL}", f"a/../{SENTINEL}"],
)
def test_a_path_like_prefill_ref_is_never_opened(
    env: SimpleNamespace, sentinels: list[Path], ref: str
) -> None:
    """A reference may look like a path (the reference rule cannot stop that): the desk
    still hands it to the lookup as a name and never touches the file system with it."""
    pol = prefill_policy(ref)
    env.desk.enqueue(request("d1", "flag_normal"), pol)
    spy = Spy()
    with _Watch(SENTINEL) as watch:
        view = env.desk.view("r1", "d1", pol, prefill=spy)
        none = env.desk.view("r1", "d1", pol)
    assert spy.asked == [ref]  # exactly the stored string, as a name
    assert view.prefill is not None and (view.prefill.ref, view.prefill.status) == (ref, "unknown")
    assert none.prefill is not None and none.prefill.status == "no_lookup"
    assert watch.seen == []
    assert "never read" not in view.model_dump_json()
    # positive controls: the watch sees an open and an existence check of a sentinel
    with _Watch(SENTINEL) as control:
        sentinels[0].read_bytes()
        Path(ref).exists()
    events = {event for event, _ in control.seen}
    assert "open" in events and "os.stat" in events


@pytest.mark.parametrize("ref", ["../x", "/etc/passwd", f"../{SENTINEL}", "", "a\x00b", f"/{SENTINEL}"])
def test_hostile_refs_reaching_the_lookup_are_names_only(sentinels: list[Path], ref: str) -> None:
    """Values the reference rule refuses never reach a payload, but ``resolve_prefill`` (a
    gateway may call it) treats any string the same way: passed to the lookup, never opened."""
    spy = Spy()
    with _Watch(SENTINEL) as watch, _Watch("passwd") as passwd:
        got = resolve_prefill(ref, spy)
        mapped = resolve_prefill(ref, {str(sentinels[0]): "a value keyed by a path"})
    assert spy.asked == [ref]
    assert (got.status, mapped.status) == ("unknown", "unknown")
    assert watch.seen == [] and passwd.seen == []


def test_a_foreign_review_event_with_a_path_in_prefill_is_an_anomaly(
    env: SimpleNamespace, sentinels: list[Path]
) -> None:
    """Another writer's review event whose prefill_ref breaks the reference rule does not
    validate: the case shows the anomaly, has no prefill, and nothing is opened."""
    good = env.desk.enqueue(request("d1", "flag_low"), env.policy).event.payload
    env.desk.enqueue(request("d2", "flag_low"), env.policy)
    bad = {**good, "prefill_ref": f"../{SENTINEL}"}
    engine_append(env.root, "r1", "d3", "review", payload=bad, node="other")
    spy = Spy()
    with _Watch(SENTINEL) as watch:
        view = env.desk.view("r1", "d3", env.policy, prefill=spy)
    assert view.prefill is None and spy.asked == []
    assert len(view.anomalies) == 1 and "prefill_ref" in view.anomalies[0]
    assert watch.seen == []


# --- refusals -----------------------------------------------------------------------


def test_view_refusals(env: SimpleNamespace) -> None:
    with pytest.raises(UnknownRun):
        env.desk.view("nope", "d1", env.policy)
    with pytest.raises(NoCase):
        env.desk.view("r1", "d1", env.policy)
    engine_append(env.root, "r1", "d1")
    with pytest.raises(NoCase):
        env.desk.view("r1", "d1", env.policy)
    with pytest.raises(TypeError):
        env.desk.view("r1", "d1", {"view": {}})  # type: ignore[arg-type]


def test_the_view_reads_at_the_given_moment(env: SimpleNamespace) -> None:
    env.desk.enqueue(request("d1", "flag_high"), env.policy)
    env.desk.claim("r1", "d1", env.policy, reviewer="rv-b", role="senior")
    later = env.clock.moment + timedelta(minutes=30)
    view = env.desk.view("r1", "d1", env.policy, now=later)
    assert (view.status, view.claimed_by, view.as_of) == ("open", None, "2026-11-18T12:30:00.000000Z")


def test_a_desk_without_a_registry_can_view(env: SimpleNamespace) -> None:
    env.desk.enqueue(request("d1", "flag_low"), env.policy)
    reader = Desk(env.root, clock=env.clock)
    assert reader.view("r1", "d1", env.policy).status == "open"


def test_a_corrupt_shown_blob_is_unavailable_with_its_error_type(
    env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    from mailroom_record.blobs import BlobCorrupt

    text = put(env, b"synthetic text")
    env.desk.enqueue(request("d1", "flag_low", shown=[text]), env.policy)

    def corrupt(sha256: str) -> bytes:
        raise BlobCorrupt(f"{sha256}: synthetic damage at {env.root}")

    monkeypatch.setattr(env.desk.blobs, "get", corrupt)
    view = env.desk.view("r1", "d1", env.policy)
    assert [(s.state, s.content, s.problem, s.text) for s in view.shown] == [
        ("present", "unavailable", "BlobCorrupt", None)
    ]
    assert str(env.root) not in view.model_dump_json()  # the error's message never reaches the view


def test_a_case_resolved_by_another_node_has_a_plain_resolution(env: SimpleNamespace) -> None:
    env.desk.enqueue(request("d1", "flag_low"), env.policy)
    engine_append(env.root, "r1", "d1", "output", node="step")
    resolution = env.desk.view("r1", "d1", env.policy).resolution
    assert resolution is not None
    assert (resolution.seq, resolution.kind, resolution.node, resolution.resolution, resolution.reviewer) == (
        1,
        "output",
        "step",
        None,
        None,
    )


# --- a reopened case shows the document again ------------------------------------------


def test_a_reopened_case_shows_the_documents_of_the_episode_it_reopens(env: SimpleNamespace) -> None:
    text = put(env, b"synthetic transcript")
    original = put(env, b"%PDF-synthetic", role="original")
    env.desk.enqueue(request("d1", "flag_low", shown=[text, original]), env.policy)
    first = env.desk.resolve(
        "r1", "d1", "approve_as_is", correction("kind_a"), profile(), reviewer="rv-a", version=0
    )
    env.clock.advance(hours=1)
    reopened = env.desk.reopen("r1", "d1", ["flag_class"], env.policy, reviewer="rv-a")
    # the reopen event carries the shown blobs of the episode it reopens, in order
    assert reopened.event.inputs == [text, original]
    view = env.desk.view("r1", "d1", env.policy)
    assert [(s.sha256, s.role, s.content) for s in view.shown] == [
        (text.sha256, "transcript", "text"),
        (original.sha256, "original", "text"),
    ]
    assert view.shown[0].text == "synthetic transcript"
    # the second resolution's correction blob lists the versions shown in the new episode
    second = env.desk.resolve(
        "r1", "d1", "approve_as_is", correction("kind_a"), profile(), reviewer="rv-a", version=2
    )
    assert first.correction is not None and second.correction is not None
    for acted in (first, second):
        blob = json.loads(env.blobs.get(acted.correction.sha256))  # type: ignore[union-attr]
        assert blob["shown"] == [
            {"sha256": text.sha256, "role": "transcript"},
            {"sha256": original.sha256, "role": "original"},
        ]
    # a reopen of a case still in review keeps its episode, so it carries nothing again
    env.desk.reopen("r1", "d1", ["flag_class"], env.policy, reviewer="rv-a")
    again = env.desk.reopen("r1", "d1", ["flag_high"], env.policy, reviewer="rv-a")
    assert again.event.inputs == []
    assert [s.sha256 for s in env.desk.view("r1", "d1", env.policy).shown] == [text.sha256, original.sha256]


def test_a_reopen_carries_only_the_shown_blobs_still_present(env: SimpleNamespace) -> None:
    kept = put(env, b"kept text")
    gone = put(env, b"erased text")
    env.desk.enqueue(request("d1", "flag_low", shown=[kept, gone]), env.policy)
    env.desk.resolve("r1", "d1", "approve_as_is", correction("kind_a"), profile(), reviewer="rv-a", version=0)
    env.blobs.tombstone(gone.sha256, "synthetic erasure")
    reopened = env.desk.reopen("r1", "d1", ["flag_low"], env.policy, reviewer="rv-a")
    assert reopened.event.inputs == [kept]
    view = env.desk.view("r1", "d1", env.policy)
    assert [(s.sha256, s.content) for s in view.shown] == [(kept.sha256, "text")]
    # the erased blob is still in the version chain, with its state
    states = {v.sha256: v.state for c in view.versions for v in c.versions}
    assert states[gone.sha256] == "tombstoned"


def test_a_storage_error_checking_one_shown_blob_marks_only_that_blob_unavailable(
    env: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    kept = put(env, b"kept text")
    broken = put(env, b"text behind a broken shard")
    env.desk.enqueue(request("d1", "flag_low", shown=[kept, broken]), env.policy)
    real = env.desk.blobs.exists

    def exists(sha256: str) -> Any:
        if sha256 == broken.sha256:
            raise PermissionError(13, f"synthetic denial at {env.root}")
        return real(sha256)

    monkeypatch.setattr(env.desk.blobs, "exists", exists)
    view = env.desk.view("r1", "d1", env.policy)
    assert [(s.sha256, s.state, s.content, s.problem, s.text) for s in view.shown] == [
        (kept.sha256, "present", "text", None, "kept text"),
        (broken.sha256, "missing", "unavailable", "PermissionError", None),
    ]
    # the version chain still renders, and the case fields with it
    states = {v.sha256: v.state for c in view.versions for v in c.versions}
    assert states == {kept.sha256: "present", broken.sha256: "missing"}
    assert (view.status, view.causes) == ("open", ("flag_low",))
    assert str(env.root) not in view.model_dump_json()  # the error's message never reaches the view
