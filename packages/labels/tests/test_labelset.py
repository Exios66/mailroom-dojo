"""``load_label_set``: the set-level surface the Dojo codes against."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from pydantic import ValidationError

from labels_testkit import hub_row, interim_row, make_snapshot, near_gold_row, profile, standard_set
from mailroom_labels import LabelSet, QualityGateFailed, corpus_index, load_label_set, read_layers, resolve
from mailroom_labels.models import DocumentLabels
from mailroom_labels.quality import QualityReport
from mailroom_labels.snapshot import load_snapshot, load_snapshot_set
from mailroom_record.hashing import hash_obj
from mailroom_record.models import Run


def test_label_set_resolves_documents_and_names_its_members(tmp_path: Path) -> None:
    dirs = standard_set(tmp_path)
    ls = load_label_set(dirs, profile())
    assert isinstance(ls, LabelSet)
    docs = list(ls.documents())
    assert [d.document_id for d in docs] == ["D1", "D2", "D3", "D4"]
    assert all(isinstance(d, DocumentLabels) for d in docs)
    assert ls.document("D1").fields["sent_on"].status == "gold"
    assert ls.document("NOPE") is None
    assert ls.snapshot_id == "hub-test+interim-test+near_gold-test+review-test"
    members = sorted((load_snapshot(d) for d in dirs), key=lambda s: s.snapshot_id)
    assert ls.manifest_hash == hash_obj([[s.snapshot_id, s.manifest_hash] for s in members])
    assert [r["snapshot_id"] for r in ls.snapshot_refs()] == [s.snapshot_id for s in members]
    assert ls.report.ok


def test_label_set_is_deterministic_and_order_free(tmp_path: Path) -> None:
    dirs = standard_set(tmp_path)
    a, b = load_label_set(dirs, profile()), load_label_set(list(reversed(dirs)), profile())
    assert (a.snapshot_id, a.manifest_hash, list(a.documents())) == (
        b.snapshot_id,
        b.manifest_hash,
        list(b.documents()),
    )


def test_manifest_hash_changes_with_any_member(tmp_path: Path) -> None:
    dirs = standard_set(tmp_path)
    before = load_label_set(dirs, profile()).manifest_hash
    shutil.rmtree(dirs[2])
    make_snapshot(  # the standard near_gold rows with one value changed: still strict-clean
        tmp_path,
        "near_gold",
        [
            near_gold_row("D1", {"sent_on": "2020-01-02", "sender": "Ann C."}),
            near_gold_row("D2", {"action_items": ["call back"], "sender": "Cyrus"}),
            near_gold_row("D4", {"sender": "Dee!"}),
        ],
    )
    assert load_label_set(dirs, profile()).manifest_hash != before


def test_label_set_refuses_a_set_with_an_error(tmp_path: Path) -> None:
    dirs = standard_set(tmp_path)
    bad = make_snapshot(
        tmp_path, "near_gold", [near_gold_row("D4", {"urgency": "panic"})], snapshot_id="ng-x"
    )
    with pytest.raises(QualityGateFailed) as info:
        load_label_set([*dirs, bad], profile())
    assert [f.kind for f in info.value.report.errors] == ["vocabulary_violation"]
    (dirs[0] / "rows.jsonl").unlink()
    with pytest.raises(QualityGateFailed):
        load_label_set(dirs, profile())


def test_label_snapshot_ids_fit_the_run_header(tmp_path: Path) -> None:
    ls = load_label_set(standard_set(tmp_path), profile())
    ids = ls.label_snapshot_ids()
    assert ids == sorted(ids) and all("@" in i for i in ids)
    assert ids[0] == f"hub-test@{load_snapshot(tmp_path / 'hub-test').manifest_hash}"
    assert Run.model_fields["label_snapshot_ids"].annotation == list[str]


def test_strict_label_set_refuses_a_warning_its_snapshot_does_not_accept(tmp_path: Path) -> None:
    from labels_testkit import review_row

    stray = make_snapshot(tmp_path, "review", [review_row("D3", "filing_id", "F1")], snapshot_id="rv-extra")
    dirs = [*standard_set(tmp_path), stray]
    # lenient only when asked: loads, the warning stays visible
    assert load_label_set(dirs, profile(), strict=False).report.unknown_warnings
    for kwargs in ({}, {"strict": True}):  # strict is the default
        with pytest.raises(QualityGateFailed, match="1 unknown warning") as info:
            load_label_set(dirs, profile(), **kwargs)
        assert [f.kind for f in info.value.report.unknown_warnings] == ["orphan_decision"]
    accepted = ({"kind": "orphan_decision", "doc": "D3", "field": "filing_id", "reason": "added by review"},)
    ok = make_snapshot(
        tmp_path / "ok",
        "review",
        [review_row("D3", "filing_id", "F1")],
        snapshot_id="rv-extra",
        known_warnings=accepted,
    )
    assert (
        load_label_set([*standard_set(tmp_path / "ok"), ok], profile(), strict=True).report.unknown_warnings
        == ()
    )


def test_a_file_changed_after_the_gate_raises_the_documented_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import mailroom_labels.labelset as labelset_module
    from mailroom_labels.errors import ManifestMismatch
    from mailroom_labels.quality import check_dirs as real_check_dirs

    dirs = standard_set(tmp_path)

    def gate_then_tamper(directories, prof, *rest):
        result = real_check_dirs(directories, prof, *rest)
        target = tmp_path / "near_gold-test" / "rows.jsonl"
        target.write_bytes(target.read_bytes().replace(b"near_gold", b"near_g0ld", 1))
        return result

    monkeypatch.setattr(labelset_module, "check_dirs", gate_then_tamper)
    with pytest.raises(QualityGateFailed) as info:
        load_label_set(dirs, profile())
    assert isinstance(info.value.__cause__, ManifestMismatch)
    assert info.value.report.errors[0].kind == "manifest_mismatch"


def test_resolved_labels_cannot_be_changed_after_the_gate(tmp_path: Path) -> None:
    doc = load_label_set(standard_set(tmp_path), profile()).document("D1")
    with pytest.raises(TypeError):
        doc.fields["sender"] = doc.fields["urgency"]  # type: ignore[index]
    with pytest.raises(TypeError):
        del doc.fields["sender"]  # type: ignore[attr-defined]
    with pytest.raises(TypeError):
        doc.untrusted["x"] = ()  # type: ignore[index]
    with pytest.raises(ValidationError):  # frozen model
        doc.fields["sender"].value = "Mallory"  # type: ignore[misc]
    assert isinstance(doc.model_dump()["fields"], dict) and doc == doc.model_copy()
    assert DocumentLabels.model_validate_json(doc.model_dump_json()) == doc


def test_the_default_refuses_a_hub_snapshot_whose_text_was_not_checked(tmp_path: Path) -> None:
    # A Hub import without --default-dir only warns text_unchecked; the Dojo's loader must
    # not score against it unless that warning is accepted in the snapshot's manifest.
    from labels_testkit import hub_row

    dirs = standard_set(tmp_path)
    shutil.rmtree(dirs[0])
    rows = [hub_row("D1", fields={"sender": "Ann", "recipient": None, "urgency": "routine"})]
    make_snapshot(tmp_path, "hub", rows, source={"repository": "synthetic", "text_check": {"run": False}})
    with pytest.raises(QualityGateFailed, match="text_unchecked"):
        load_label_set([dirs[0]], profile())
    assert load_label_set([dirs[0]], profile(), strict=False).report.unknown_warnings


def test_a_manifest_replaced_after_the_gate_raises_the_documented_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import mailroom_labels.labelset as labelset_module
    from labels_testkit import rehash_manifest
    from mailroom_labels.quality import check_dirs as real_check_dirs

    dirs = standard_set(tmp_path)
    target = tmp_path / "near_gold-test"

    def gate_then_replace_manifest(directories, prof, *rest):
        result = real_check_dirs(directories, prof, *rest)
        rehash_manifest(target, lambda m: m["source"].update(note="swapped after the gate"))
        return result

    monkeypatch.setattr(labelset_module, "check_dirs", gate_then_replace_manifest)
    with pytest.raises(QualityGateFailed) as info:
        load_label_set(dirs, profile())
    assert info.value.report.errors[0].kind == "manifest_mismatch"
    assert "near_gold-test" in (info.value.report.errors[0].location or "")


def _scribble(value: object) -> None:
    """Change a JSON container in place, at every depth."""
    if isinstance(value, list):
        for item in value:
            _scribble(item)
        value.append("MALLORY")
        value.reverse()
    elif isinstance(value, dict):
        for item in value.values():
            _scribble(item)
        value["mallory"] = True
        value.pop(next(iter(value)))


def _every_value(doc: DocumentLabels) -> list[object]:
    facts = [f for fl in doc.fields.values() for f in fl.layers_seen]
    facts += [f for seen in doc.untrusted.values() for f in seen]
    return [fl.value for fl in doc.fields.values()] + [f.value for f in facts]


def test_nested_values_handed_out_cannot_change_the_stored_labels(tmp_path: Path) -> None:
    """A caller that mutates a list or dict it was given changes its own copy, never the
    label set: ``documents()`` and ``document()`` hand out the same values every time."""
    gated = load_label_set(standard_set(tmp_path / "std"), profile())  # D3.signers is a list
    # A dict value cannot pass the gate (no field type holds one), so build that set from
    # resolve() directly: a nested dict, a dict in a list, and an untrusted dict.
    root = tmp_path / "dicts"
    hub = make_snapshot(
        root, "hub", [hub_row("D1", fields={"amount": {"currency": "XTS", "parts": [1, {"n": 2}]}})]
    )
    interim = make_snapshot(root, "interim", [interim_row("D1", {"sent_on": ("disputed", {"a": [1]})})])
    read = read_layers(load_snapshot_set([hub, interim]))
    built = LabelSet(
        snapshots=(),
        profile=profile(),
        report=QualityReport(()),
        _documents=resolve(read.records, profile(), corpus_index(read.corpus)),
    )
    for ls, doc_id in ((gated, "D3"), (built, "D1")):
        before = [d.model_dump(mode="json") for d in ls.documents()]
        values = [v for d in ls.documents() for v in _every_value(d)]
        assert any(isinstance(v, list) for v in values) or ls is built
        assert any(isinstance(v, dict) for v in values) or ls is gated
        for v in values:
            _scribble(v)
        one = ls.document(doc_id)
        assert one is not None
        for v in _every_value(one):
            _scribble(v)
        assert [d.model_dump(mode="json") for d in ls.documents()] == before
        assert ls.document(doc_id).model_dump(mode="json") in before


def test_a_label_set_built_directly_with_a_repeated_id_answers_with_the_first() -> None:
    """``resolve`` never yields one id twice, but ``LabelSet`` must not depend on it:
    ``document()`` answers with the first document of an id, as ``documents()`` lists it."""
    first = DocumentLabels(
        document_id="D1", doc_class="letter", verified=True, fields={}, scorable_fields=frozenset()
    )
    second = first.model_copy(update={"doc_class": "filing"})
    labels = LabelSet(snapshots=(), profile=profile(), report=QualityReport(()), _documents=(first, second))
    assert labels.document("D1") == first and labels.document("D1") != second
    listed = next(d for d in labels.documents() if d.document_id == "D1")
    assert labels.document("D1") == listed


def test_resolved_documents_deepcopy_and_pickle_and_stay_read_only(tmp_path: Path) -> None:
    """A ``DocumentLabels`` copies (``copy.copy``, ``copy.deepcopy``) and pickles: the copy
    equals the original, its mappings are read-only views again, and a deep copy's list
    value is its own."""
    import copy
    import pickle
    from types import MappingProxyType

    doc = load_label_set(standard_set(tmp_path), profile()).document("D2")
    assert doc is not None and isinstance(doc.fields["action_items"].value, list)
    for twin in (copy.copy(doc), copy.deepcopy(doc), pickle.loads(pickle.dumps(doc))):
        assert twin == doc and twin.model_dump() == doc.model_dump()
        assert isinstance(twin.fields, MappingProxyType) and isinstance(twin.untrusted, MappingProxyType)
        with pytest.raises(TypeError):
            twin.fields["x"] = doc.fields["sender"]  # type: ignore[index]
    deep = copy.deepcopy(doc)
    deep.fields["action_items"].value.append("X")  # type: ignore[union-attr]
    assert "X" not in doc.fields["action_items"].value  # type: ignore[operator]


_DUMP_BOTH = """
import sys
from mailroom_labels import load_profile
from mailroom_labels.models import DocumentLabels
names = frozenset(f"field_{i:02d}" for i in range(24))
doc = DocumentLabels(document_id="D1", doc_class="letter", verified=True, fields={}, scorable_fields=names)
print(doc.model_dump_json())
print(load_profile(sys.argv[1]).model_dump_json())
"""


def test_frozenset_fields_dump_in_sorted_order_whatever_the_hash_seed(tmp_path: Path) -> None:
    """``DocumentLabels.scorable_fields`` and ``ClientProfile.scorable_statuses`` are sets:
    their dump is sorted, so it is the same bytes in every process (string hashing, and so a
    set's iteration order, changes with ``PYTHONHASHSEED``)."""
    import json
    import os
    import subprocess
    import sys

    from labels_testkit import PROFILE_PATH

    dumps = set()
    for seed in ("0", "1", "2", "3", "4", "5", "6", "7"):
        out = subprocess.run(
            [sys.executable, "-c", _DUMP_BOTH, str(PROFILE_PATH)],
            env={**os.environ, "PYTHONHASHSEED": seed},
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        dumps.add(out)
    assert len(dumps) == 1, f"{len(dumps)} different dumps over 8 hash seeds"
    doc_line, profile_line = dumps.pop().splitlines()
    assert json.loads(doc_line)["scorable_fields"] == [f"field_{i:02d}" for i in range(24)]
    assert json.loads(profile_line)["scorable_statuses"] == [
        "gold",
        "hub",
        "interim",
        "near_gold",
        "staged",
        "transformed_exact",
        "transformed_heuristic",
    ]


def test_label_set_routes_a_claim_file_by_role_and_refuses_a_package_beside_it(tmp_path: Path) -> None:
    """With the client's roles, a claim file of a form and its attachment loads as one matter;
    the same set with the matter's package in it fails the gate (packages are their own
    revision, ADR-0027)."""
    from mailroom_labels.document_roles import parse_document_roles
    from mailroom_labels.layers import CURRENT_LAYER_SCHEMA

    roles = parse_document_roles(
        {
            "schema": "mailroom-labels/document-roles/v1",
            "classes": {
                "letter": {"claim_level": ["form"], "attachment": ["enclosure"], "package": ["bundle"]}
            },
        }
    )

    def routed(sid: str, members: list[tuple[str, str]]) -> Path:
        rows = [
            {
                **hub_row(doc, fields={}),
                "source_corpus": "example/generator",
                "group_role": role,
                "matter_id": "M-7",
            }
            for doc, role in members
        ]
        return make_snapshot(tmp_path, "hub", rows, snapshot_id=sid, layer_schema=CURRENT_LAYER_SCHEMA["hub"])

    claim_file = routed("hub-claim", [("D7", "form"), ("D8", "enclosure")])
    loaded = load_label_set([*standard_set(tmp_path), claim_file], profile(), roles=roles)
    assert loaded.document("D7") is not None and loaded.document("D8") is not None
    package = routed("hub-package", [("D9", "bundle")])
    with pytest.raises(QualityGateFailed) as caught:
        load_label_set([*standard_set(tmp_path), claim_file, package], profile(), roles=roles)
    assert [f.kind for f in caught.value.report.findings] == ["package_beside_its_documents"]
