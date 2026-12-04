"""Label export (D3): resolutions become a ``review`` snapshot through the labels importer,
and ``mailroom_labels.resolve`` reads them back as silver (``near_gold``) with the reviewer:
a desk decision is a person's review outside a signed gold gate round (ADR-0011).

Real record roots and real snapshots in ``tmp_path``; the labels package reads the snapshot
with its own loader, layer reader and resolver (nothing of it is mocked).
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from desk_testkit import (
    FakeClock,
    accept,
    correction,
    engine_append,
    fix,
    log_of,
    make_run,
    open_registry,
    policy,
    profile,
    request,
)
from mailroom_desk import (
    EXPORT_SCHEMA,
    NOT_EXPORTED_REASONS,
    Desk,
    ExportTargetExists,
    LabelExport,
    RunArchived,
    UnknownRun,
)
from mailroom_desk.models import CORRECTION_SCHEMA, NODE, ReviewerRef
from mailroom_labels import load_snapshot, read_layer, resolve
from mailroom_labels.models import DocumentLabels
from mailroom_record.hashing import canonical_json

POL = policy(sample={"rate": 0.0, "seed": ""})


def decide(
    desk: Desk,
    doc_id: str,
    resolution: str,
    corr: Any,
    *,
    run_id: str = "r1",
    reviewer: str = "rv-a",
    reject_reason: str | None = None,
) -> Any:
    """Enqueue (a resolved document opens a new episode), claim and resolve ``doc_id``."""
    desk.enqueue(request(doc_id, "flag_low", run_id=run_id), POL)
    claimed = desk.claim(run_id, doc_id, POL, reviewer=reviewer)
    return desk.resolve(
        run_id,
        doc_id,
        resolution,
        corr,
        profile(),
        reviewer=reviewer,
        version=claimed.case.head_seq,
        reject_reason=reject_reason,
    )


def labels_of(snapshot_dir: Path) -> dict[str, DocumentLabels]:
    """The snapshot read and resolved by the labels package itself."""
    read = read_layer(load_snapshot(snapshot_dir))
    assert read.findings == []
    return {d.document_id: d for d in resolve(read.records, profile(), {})}


def rows_of(snapshot_dir: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (snapshot_dir / "decisions.jsonl").read_text("utf-8").splitlines()]


def tree(directory: Path) -> dict[str, bytes]:
    return {
        p.relative_to(directory).as_posix(): p.read_bytes()
        for p in sorted(directory.rglob("*"))
        if p.is_file()
    }


# --- the round trip -----------------------------------------------------------------


def test_round_trip_correct_is_silver_with_the_reviewer(env: SimpleNamespace, tmp_path: Path) -> None:
    acted = decide(
        env.desk,
        "d1",
        "correct",
        correction("kind_a", "accept", fix("f_name", "Synthetic Corrected"), accept("f_flag", "yes")),
    )
    out = tmp_path / "snapshots" / "desk-review-r1"
    result = env.desk.export_labels(out)
    assert isinstance(result, LabelExport)
    assert (result.snapshot_id, result.runs, result.resolutions, result.decisions, result.documents) == (
        "desk-review-r1",
        ("r1",),
        1,
        2,
        1,
    )
    assert result.snapshot_rows == 2
    assert load_snapshot(out).manifest_hash == result.manifest_hash
    doc = labels_of(out)["d1"]
    assert set(doc.fields) == {"f_name", "f_flag"}  # f_list and f_money were never listed
    name = doc.fields["f_name"]
    assert (name.value, name.status, name.rank, name.reviewer) == (
        "Synthetic Corrected",
        "near_gold",
        "review:near_gold",
        "human:desk:rv-a",
    )
    assert name.source == "review:human-desk:rv-a"
    flag = doc.fields["f_flag"]
    assert (flag.value, flag.status, flag.reviewer) == ("yes", "near_gold", "human:desk:rv-a")
    rows = rows_of(out)
    assert {r["field"]: r["verdict"] for r in rows} == {"f_name": "correct", "f_flag": "accept"}
    assert {r["reviewed_at"] for r in rows} == {acted.event.ts}
    assert {r["origin"][0].rsplit(":", 1)[0] for r in rows} == {"desk/r1/decisions.jsonl"}
    # the class decision is listed and counted, not exported
    assert [(n.reason, n.doc_id, n.seq, n.doc_class) for n in result.not_exported] == [
        ("class_decision", "d1", acted.event.seq, acted_class("kind_a"))
    ]
    assert result.counts == {"class_decision": 1}
    source = load_snapshot(out).manifest.source["desk_export"]
    assert source["schema"] == EXPORT_SCHEMA and source["not_exported_counts"] == {"class_decision": 1}


def acted_class(value: str) -> Any:
    from mailroom_desk import ClassDecision

    return ClassDecision(verdict="accept", value=value)


def test_approve_as_is_confirms_only_the_listed_fields(env: SimpleNamespace, tmp_path: Path) -> None:
    decide(env.desk, "d1", "approve_as_is", correction("kind_a", "accept", accept("f_name", "Shown Name")))
    decide(env.desk, "d2", "approve_as_is", correction(None))  # nothing listed, nothing confirmed
    out = tmp_path / "snap"
    result = env.desk.export_labels(out)
    labels = labels_of(out)
    assert set(labels) == {"d1"}
    assert set(labels["d1"].fields) == {"f_name"}
    assert (labels["d1"].fields["f_name"].value, labels["d1"].fields["f_name"].status) == (
        "Shown Name",
        "near_gold",
    )
    assert [r["verdict"] for r in rows_of(out)] == ["accept"]
    assert (result.resolutions, result.decisions) == (2, 1)


def test_a_reject_exports_nothing_and_is_listed(env: SimpleNamespace, tmp_path: Path) -> None:
    acted = decide(env.desk, "d1", "reject", correction("kind_a"), reject_reason="not_a_document")
    result = env.desk.export_labels(tmp_path / "snap")
    assert rows_of(tmp_path / "snap") == []
    assert [(n.reason, n.seq) for n in result.not_exported] == [("reject", acted.event.seq)]
    assert result.counts == {"reject": 1}


def test_a_reclassify_exports_its_fields_and_lists_the_class(env: SimpleNamespace, tmp_path: Path) -> None:
    decide(env.desk, "d1", "reclassify", correction("kind_b", "correct", fix("g_id", "ID-1")))
    result = env.desk.export_labels(tmp_path / "snap")
    assert [(r["field"], r["entry"]) for r in rows_of(tmp_path / "snap")] == [("g_id", {"value": "ID-1"})]
    assert [(n.reason, n.doc_class.verdict if n.doc_class else None) for n in result.not_exported] == [
        ("class_decision", "correct")
    ]


# --- which resolution counts ------------------------------------------------------------


def test_the_latest_resolution_of_a_document_counts(env: SimpleNamespace, tmp_path: Path) -> None:
    first = decide(
        env.desk,
        "d1",
        "correct",
        correction("kind_a", "accept", fix("f_name", "First"), fix("f_money", "5.00")),
    )
    env.clock.advance(minutes=5)
    second = decide(env.desk, "d1", "correct", correction("kind_a", "accept", fix("f_name", "Second")))
    result = env.desk.export_labels(tmp_path / "one")
    doc = labels_of(tmp_path / "one")["d1"]
    # f_money was listed only by the superseded decision: it is not a candidate any more
    assert {k: v.value for k, v in doc.fields.items()} == {"f_name": "Second"}
    reasons = [(n.reason, n.seq) for n in result.not_exported]
    assert ("superseded", first.event.seq) in reasons
    assert ("class_decision", second.event.seq) in reasons
    assert result.resolutions == 2

    # back in review: the last decision is in doubt until it is resolved again
    env.desk.reopen("r1", "d1", ["flag_low"], POL, reviewer="rv-a")
    held = env.desk.export_labels(tmp_path / "two")
    assert rows_of(tmp_path / "two") == []
    assert sorted(n.reason for n in held.not_exported) == ["back_in_review", "superseded"]

    # The reopened episode is then closed by a non-desk event (another node's output): the
    # doubted decision still does not count, and it is listed, never exported.
    engine_append(env.root, "r1", "d1", "output", node="step")
    closed = env.desk.export_labels(tmp_path / "three")
    assert rows_of(tmp_path / "three") == []
    assert ("returned_to_review", second.event.seq) in [(n.reason, n.seq) for n in closed.not_exported]
    assert sorted(n.reason for n in closed.not_exported) == ["returned_to_review", "superseded"]


def test_a_decision_followed_by_a_new_episode_closed_elsewhere_does_not_count(
    env: SimpleNamespace, tmp_path: Path
) -> None:
    # The same through enqueue: resolved, enqueued again, closed by another node's event.
    done = decide(env.desk, "d1", "correct", correction("kind_a", "accept", fix("f_name", "Doubted")))
    env.desk.enqueue(request("d1", "flag_low"), POL)
    engine_append(env.root, "r1", "d1", "decision", node="step")
    # Positive control: a document resolved once and left alone exports.
    decide(env.desk, "d2", "correct", correction("kind_a", "accept", fix("f_name", "Kept")))
    result = env.desk.export_labels(tmp_path / "snap")
    assert [(r["doc_id"], r["entry"]["value"]) for r in rows_of(tmp_path / "snap")] == [("d2", "Kept")]
    left = [(n.doc_id, n.reason, n.seq) for n in result.not_exported if n.reason != "class_decision"]
    assert left == [("d1", "returned_to_review", done.event.seq)]


def test_across_runs_the_latest_reviewed_at_wins(tmp_path: Path) -> None:
    root = tmp_path / "store"
    clock = FakeClock()
    for run_id in ("r1", "r2"):
        make_run(root, run_id)
    desk = Desk(root, clock=clock, lock_timeout=5, registry=open_registry())
    decide(desk, "d1", "correct", correction("kind_a", "accept", fix("f_name", "Older")), run_id="r2")
    clock.advance(hours=1)
    decide(desk, "d1", "correct", correction("kind_a", "accept", fix("f_name", "Newer")), run_id="r1")
    result = desk.export_labels(tmp_path / "snap")
    assert result.runs == ("r1", "r2") and result.decisions == 2
    assert [r["entry"]["value"] for r in rows_of(tmp_path / "snap")] == ["Newer"]
    assert labels_of(tmp_path / "snap")["d1"].fields["f_name"].value == "Newer"
    superseded = load_snapshot(tmp_path / "snap").manifest.source["superseded"]
    assert [s["value"] for s in superseded] == ["Older"]
    only_r2 = desk.export_labels(tmp_path / "r2-only", run_ids=["r2"])
    assert only_r2.runs == ("r2",)
    assert [r["entry"]["value"] for r in rows_of(tmp_path / "r2-only")] == ["Older"]


# --- skipped, never fatal -----------------------------------------------------------


def test_a_tombstoned_correction_is_skipped_and_reported(env: SimpleNamespace, tmp_path: Path) -> None:
    decide(env.desk, "d1", "correct", correction("kind_a", "accept", fix("f_name", "Earlier")))
    env.clock.advance(minutes=1)
    gone = decide(env.desk, "d1", "correct", correction("kind_a", "accept", fix("f_name", "Erased")))
    decide(env.desk, "d2", "correct", correction("kind_a", "accept", fix("f_name", "Kept")))
    assert gone.correction is not None
    env.blobs.tombstone(gone.correction.sha256, "synthetic erasure request")
    result = env.desk.export_labels(tmp_path / "snap")
    labels = labels_of(tmp_path / "snap")
    # d1's earlier decision is never brought back in place of the erased one
    assert set(labels) == {"d2"} and labels["d2"].fields["f_name"].value == "Kept"
    assert ("correction_tombstoned", "d1", gone.event.seq) in [
        (n.reason, n.doc_id, n.seq) for n in result.not_exported
    ]
    assert result.counts["correction_tombstoned"] == 1 and result.counts["superseded"] == 1


def _forged_resolution(env: SimpleNamespace, doc_id: str, blob: dict[str, Any] | None, payload: Any) -> None:
    """Another writer appends a resolution-shaped event (the desk would never write it)."""
    env.desk.enqueue(request(doc_id, "flag_low"), POL)
    outputs = [] if blob is None else [env.blobs.put(canonical_json(blob), "human_correction")]
    with log_of(env.root).open_writer("r1", "forger") as w:
        w.append(doc_id=doc_id, node=NODE, kind="output", outputs=outputs, payload=payload)


def test_unreadable_resolutions_are_reported(env: SimpleNamespace, tmp_path: Path) -> None:
    reviewer = ReviewerRef(id="rv-a", role="reviewer", identity="asserted").model_dump(mode="json")
    payload = {
        "action": "resolve",
        "reviewer": reviewer,
        "resolution": "correct",
        "route": "archive",
        "profile_hash": "a" * 64,
        "case_seq": 0,
        "fields_accepted": 0,
        "fields_corrected": 1,
    }
    good_blob = {
        "schema": CORRECTION_SCHEMA,
        "run_id": "r1",
        "doc_id": "d1",
        "resolution": "correct",
        "reviewer": reviewer,
        "fields": [{"field": "f_name", "verdict": "correct", "entry": {"value": "Forged"}}],
        "doc_class": None,
    }
    _forged_resolution(env, "d1", {**good_blob, "schema": "other/v1"}, payload)
    _forged_resolution(
        env, "d2", {**good_blob, "doc_id": "d2", "reviewer": {**reviewer, "id": "rv-z"}}, payload
    )
    _forged_resolution(env, "d3", None, payload)
    _forged_resolution(env, "d4", good_blob | {"doc_id": "d4"}, {"action": "resolve"})
    _forged_resolution(env, "d5", {**good_blob, "doc_id": "d5", "fields": [{"field": "f_name"}]}, payload)
    _forged_resolution(env, "d6", {**good_blob, "doc_id": "d6"}, payload)  # a well-formed one: exported
    result = env.desk.export_labels(tmp_path / "snap")
    problems = {n.doc_id: (n.reason, n.problem) for n in result.not_exported}
    assert problems == {
        "d1": ("unreadable", "the blob's schema differs from the event"),
        "d2": ("unreadable", "the blob's reviewer differs from the event"),
        "d3": ("unreadable", "the resolution does not have exactly one correction blob"),
        "d4": ("unreadable", "the resolution payload does not validate"),
        "d5": ("unreadable", "a field verdict or the class decision does not validate"),
    }
    assert [(r["doc_id"], r["entry"]["value"]) for r in rows_of(tmp_path / "snap")] == [("d6", "Forged")]
    assert set(result.counts) <= set(NOT_EXPORTED_REASONS)


def test_a_value_the_labels_reader_refuses_is_not_a_row(env: SimpleNamespace, tmp_path: Path) -> None:
    deep: Any = "x"
    for _ in range(80):
        deep = [deep]
    decide(
        env.desk, "d1", "correct", correction("kind_a", "accept", fix("f_list", deep), fix("f_name", "Ok"))
    )
    result = env.desk.export_labels(tmp_path / "snap")
    assert [r["field"] for r in rows_of(tmp_path / "snap")] == ["f_name"]
    assert ("not_a_label_row", "f_list") in [(n.reason, n.field) for n in result.not_exported]


@pytest.mark.parametrize("bad_doc", [" d2", "d2 ", "d2\n"])
def test_a_doc_id_the_review_reader_refuses_is_left_out_not_fatal(
    env: SimpleNamespace, tmp_path: Path, bad_doc: str
) -> None:
    """Regression (PR 18 review): the record and the desk accept any non-empty doc_id, but
    the labels review build refuses one with surrounding blanks, and that refusal aborted
    the whole export. Now that document's rows are listed as ``not_a_label_row`` and every
    other document is still exported."""
    decide(env.desk, "d1", "correct", correction("kind_a", "accept", fix("f_name", "Ok")))
    decide(
        env.desk,
        bad_doc,
        "correct",
        correction("kind_a", "accept", fix("f_name", "Bad"), fix("f_flag", "yes")),
    )
    result = env.desk.export_labels(tmp_path / "snap")
    assert [(r["doc_id"], r["field"]) for r in rows_of(tmp_path / "snap")] == [("d1", "f_name")]
    left = sorted((n.doc_id, n.reason, n.field) for n in result.not_exported if n.reason == "not_a_label_row")
    assert left == [(bad_doc, "not_a_label_row", "f_flag"), (bad_doc, "not_a_label_row", "f_name")]
    assert result.counts["not_a_label_row"] == 2


# --- derived and repeatable ---------------------------------------------------------


def test_the_export_is_deterministic(env: SimpleNamespace, tmp_path: Path) -> None:
    decide(
        env.desk, "d2", "correct", correction("kind_a", "accept", fix("f_name", "B"), accept("f_flag", "no"))
    )
    env.clock.advance(minutes=1)
    decide(
        env.desk, "d1", "approve_as_is", correction("kind_a", "accept", accept("f_name", "A", evidence="q"))
    )
    decide(env.desk, "d3", "reject", correction(None), reject_reason="duplicate")
    first = env.desk.export_labels(tmp_path / "a" / "desk-round")
    second = env.desk.export_labels(tmp_path / "b" / "desk-round")
    assert tree(tmp_path / "a" / "desk-round") == tree(tmp_path / "b" / "desk-round")
    assert set(tree(tmp_path / "a" / "desk-round")) == {"decisions.jsonl", "manifest.json"}
    assert first == second
    # rows are sorted by document and field, whatever order the cases were resolved in
    assert [(r["doc_id"], r["field"]) for r in rows_of(tmp_path / "a" / "desk-round")] == [
        ("d1", "f_name"),
        ("d2", "f_flag"),
        ("d2", "f_name"),
    ]
    # no scratch directory is left beside the target
    assert sorted(p.name for p in (tmp_path / "a").iterdir()) == ["desk-round"]
    # the snapshot id is part of the bytes: it defaults to the directory's name, so another
    # name gives another manifest, and the same explicit id gives the same files again
    other = tmp_path / "c" / "other-name"
    env.desk.export_labels(other)
    assert tree(other)["decisions.jsonl"] == tree(tmp_path / "a" / "desk-round")["decisions.jsonl"]
    assert tree(other)["manifest.json"] != tree(tmp_path / "a" / "desk-round")["manifest.json"]
    pinned = env.desk.export_labels(tmp_path / "d" / "other-name", snapshot_id="desk-round")
    assert tree(tmp_path / "d" / "other-name") == tree(tmp_path / "a" / "desk-round")
    assert pinned == first


def test_an_existing_snapshot_is_never_rebuilt_in_place(env: SimpleNamespace, tmp_path: Path) -> None:
    decide(env.desk, "d1", "correct", correction("kind_a", "accept", fix("f_name", "One")))
    out = tmp_path / "round-1"
    env.desk.export_labels(out)
    before = tree(out)
    decide(env.desk, "d2", "correct", correction("kind_a", "accept", fix("f_name", "Two")))
    with pytest.raises(ExportTargetExists) as info:
        env.desk.export_labels(out)
    assert info.value.path == out and str(tmp_path) not in str(info.value)
    assert tree(out) == before
    (tmp_path / "a-file").write_text("x", encoding="utf-8")
    with pytest.raises(ExportTargetExists):
        env.desk.export_labels(tmp_path / "a-file")
    # A symlink is refused even when it points at an empty directory: the snapshot would be
    # written through it, somewhere other than the named target.
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    with pytest.raises(ExportTargetExists):
        env.desk.export_labels(tmp_path / "link")
    assert list((tmp_path / "elsewhere").iterdir()) == []
    (tmp_path / "dangling").symlink_to(tmp_path / "nowhere")
    with pytest.raises(ExportTargetExists):
        env.desk.export_labels(tmp_path / "dangling")
    assert not (tmp_path / "nowhere").exists()
    (tmp_path / "empty").mkdir()
    assert env.desk.export_labels(tmp_path / "empty").decisions == 2  # an empty directory is fine
    second = env.desk.export_labels(tmp_path / "round-2")
    assert second.decisions == 2 and tree(out) == before
    with pytest.raises(ValueError, match="snapshot id"):
        env.desk.export_labels(tmp_path / "Bad Name")
    assert not (tmp_path / "Bad Name").exists()


def test_run_selection(tmp_path: Path) -> None:
    from mailroom_record.pack import pack_run, prune_run
    from mailroom_record.seal import seal_run

    root = tmp_path / "store"
    for run_id in ("gone", "live"):
        make_run(root, run_id)
    desk = Desk(root, lock_timeout=5, registry=open_registry(), clock=FakeClock())
    for run_id in ("gone", "live"):
        decide(desk, "d1", "correct", correction("kind_a", "accept", fix("f_name", run_id)), run_id=run_id)
    seal_run(log_of(root), "gone")
    pack_run(root, "gone", tmp_path / "gone.tar.zst")
    prune_run(root, "gone")
    every = desk.export_labels(tmp_path / "every")
    assert (every.runs, every.archived_runs) == (("live",), ("gone",))
    assert load_snapshot(tmp_path / "every").manifest.source["desk_export"]["archived_runs"] == ["gone"]
    with pytest.raises(RunArchived):
        desk.export_labels(tmp_path / "named", run_ids=["gone"])
    with pytest.raises(UnknownRun):
        desk.export_labels(tmp_path / "unknown", run_ids=["nope"])
    assert not (tmp_path / "named").exists() and not (tmp_path / "unknown").exists()
    assert desk.export_labels(tmp_path / "none", run_ids=[]).decisions == 0
    # A bare string is one run id, not a list of one-character ids: refused, as are
    # non-string ids, before any target is created.
    for bad in ("live", b"live", ["live", 1], [None]):
        with pytest.raises(TypeError, match="run_ids"):
            desk.export_labels(tmp_path / "bad", run_ids=bad)  # type: ignore[arg-type]
    assert not (tmp_path / "bad").exists()


# --- free text ------------------------------------------------------------------------


def test_notes_reach_only_the_row_the_labels_shape_gives_them(env: SimpleNamespace, tmp_path: Path) -> None:
    case_note = "CASE-NOTE-MARKER-7Q"
    field_note = "FIELD-NOTE-MARKER-3K"
    evidence = "EVIDENCE-MARKER-9Z"
    reject_note = "REJECT-NOTE-MARKER-5W"
    acted = decide(
        env.desk,
        "d1",
        "correct",
        correction(
            "kind_a",
            "accept",
            fix("f_name", "Synthetic", note=field_note, evidence=evidence),
            accept("f_flag", "yes"),
            note=case_note,
        ),
    )
    rejected = decide(env.desk, "d2", "reject", correction(None, note=reject_note), reject_reason="duplicate")
    assert acted.correction is not None and rejected.correction is not None
    # positive control: every marker is in a correction blob
    assert case_note.encode() in env.blobs.get(acted.correction.sha256)
    assert reject_note.encode() in env.blobs.get(rejected.correction.sha256)
    env.desk.export_labels(tmp_path / "snap")
    files = tree(tmp_path / "snap")
    everything = b"".join(files.values())
    assert case_note.encode() not in everything and reject_note.encode() not in everything
    assert (
        field_note.encode() not in files["manifest.json"] and evidence.encode() not in files["manifest.json"]
    )
    by_field = {r["field"]: r for r in rows_of(tmp_path / "snap")}
    assert by_field["f_name"]["note"] == field_note
    assert by_field["f_name"]["entry"] == {"value": "Synthetic", "evidence": evidence}
    assert "note" not in by_field["f_flag"]
    assert field_note not in json.dumps(by_field["f_flag"]) and evidence not in json.dumps(by_field["f_flag"])
    assert set(by_field["f_name"]) == {
        "doc_id",
        "field",
        "verdict",
        "reviewer",
        "entry",
        "note",
        "origin",
        "reviewed_at",
        "gate",
    }
    assert by_field["f_name"]["gate"] is None  # outside a gate round: silver (ADR-0011)


def test_a_corrupt_correction_blob_is_unreadable_not_fatal(
    env: SimpleNamespace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from mailroom_record.blobs import BlobCorrupt

    broken = decide(env.desk, "d1", "correct", correction("kind_a", "accept", fix("f_name", "Lost")))
    decide(env.desk, "d2", "correct", correction("kind_a", "accept", fix("f_name", "Kept")))
    assert broken.correction is not None
    real_get = env.desk.blobs.get

    def get(sha256: str) -> bytes:
        if sha256 == broken.correction.sha256:
            raise BlobCorrupt(f"{sha256}: synthetic damage")
        return real_get(sha256)

    monkeypatch.setattr(env.desk.blobs, "get", get)
    result = env.desk.export_labels(tmp_path / "snap")
    assert [r["doc_id"] for r in rows_of(tmp_path / "snap")] == ["d2"]
    assert ("unreadable", "d1", "BlobCorrupt") in [
        (n.reason, n.doc_id, n.problem) for n in result.not_exported
    ]


def test_a_correction_state_check_that_fails_is_unreadable_not_fatal(
    env: SimpleNamespace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression (PR 18 review): ``BlobStore.exists`` (a ``Path.exists`` that can raise
    ``PermissionError``) ran outside the export's ``OSError`` handling, so one unreadable
    shard aborted the whole export. It is now that document's ``unreadable``."""
    broken = decide(env.desk, "d1", "correct", correction("kind_a", "accept", fix("f_name", "Lost")))
    decide(env.desk, "d2", "correct", correction("kind_a", "accept", fix("f_name", "Kept")))
    assert broken.correction is not None
    real_exists = env.desk.blobs.exists

    def exists(sha256: str) -> str:
        if sha256 == broken.correction.sha256:
            raise PermissionError("synthetic: shard not readable")
        return real_exists(sha256)

    monkeypatch.setattr(env.desk.blobs, "exists", exists)
    result = env.desk.export_labels(tmp_path / "snap")
    assert [r["doc_id"] for r in rows_of(tmp_path / "snap")] == ["d2"]
    assert ("unreadable", "d1", "PermissionError") in [
        (n.reason, n.doc_id, n.problem) for n in result.not_exported
    ]


def test_an_overlapping_export_never_replaces_a_finished_snapshot(
    env: SimpleNamespace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two exports to one new directory with the same snapshot id overlap: the second one
    finishes during the first one's build. The first must then be refused, not swap the
    finished snapshot out (the labels writer accepts an earlier build of the same id)."""
    import mailroom_desk.export as export_module

    decide(env.desk, "d1", "correct", correction("kind_a", "accept", fix("f_name", "One")))
    out = tmp_path / "round-1"
    real = export_module.build_review
    finished: dict[str, bytes] = {}
    calls: list[str] = []

    def overlapped(*args: Any, **kwargs: Any) -> Any:
        calls.append("build")
        if len(calls) == 1:  # the overlapping export, with different content, finishes first
            assert env.desk.export_labels(out, run_ids=[]).decisions == 0
            finished.update(tree(out))
        return real(*args, **kwargs)

    monkeypatch.setattr(export_module, "build_review", overlapped)
    with pytest.raises(ExportTargetExists) as info:
        env.desk.export_labels(out)
    assert str(tmp_path) not in str(info.value)
    assert finished and tree(out) == finished  # the finished snapshot is untouched
    assert [p.name for p in tmp_path.iterdir() if "round-1" in p.name] == ["round-1"]  # no scratch left


def test_a_target_taken_by_a_file_or_symlink_during_the_build_is_refused(
    env: SimpleNamespace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import mailroom_desk.export as export_module

    decide(env.desk, "d1", "correct", correction("kind_a", "accept", fix("f_name", "One")))
    real = export_module.build_review
    (tmp_path / "elsewhere").mkdir()
    for name, take in (
        ("as-link", lambda p: p.symlink_to(tmp_path / "elsewhere", target_is_directory=True)),
        ("as-file", lambda p: p.write_text("x", encoding="utf-8")),
    ):
        out = tmp_path / name

        def taken(*args: Any, _out: Path = out, _take: Any = take, **kwargs: Any) -> Any:
            _take(_out)  # the check passed; the target is taken while the snapshot is built
            return real(*args, **kwargs)

        monkeypatch.setattr(export_module, "build_review", taken)
        with pytest.raises(ExportTargetExists):
            env.desk.export_labels(out)
        assert list((tmp_path / "elsewhere").iterdir()) == []  # nothing written through the link
        assert out.is_symlink() or out.read_text(encoding="utf-8") == "x"
        assert [p.name for p in tmp_path.iterdir() if name in p.name] == [name]  # no scratch left
