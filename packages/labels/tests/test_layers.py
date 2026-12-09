"""Layer readers: each native shape becomes the right normalised records; bad rows become
findings, never exceptions; old layer schemas upgrade at read time (ADR-0005)."""

from __future__ import annotations

from pathlib import Path

import pytest

from labels_testkit import (
    OMIT,
    hub_row,
    interim_row,
    make_snapshot,
    near_gold_row,
    profile,
    rehash_manifest,
    review_row,
    review_row_v2,
    staged_row,
    text_hash,
    transformed_row,
)
from mailroom_labels import layers
from mailroom_labels.errors import UnknownSnapshotSchema
from mailroom_labels.layers import (
    CURRENT_LAYER_SCHEMA,
    HUB_ROUTING_KEYS,
    REVIEW_V1_SCHEMA,
    UPGRADES,
    corpus_index,
    hash_matches,
    read_layer,
    read_layers,
)
from mailroom_labels.resolve import resolve
from mailroom_labels.snapshot import load_snapshot, load_snapshot_set


def read(tmp_path: Path, kind: str, rows: list[dict], **kw):
    return read_layer(load_snapshot(make_snapshot(tmp_path, kind, rows, **kw)))


def test_hub_rows_become_corpus_entries_and_labels(tmp_path: Path) -> None:
    out = read(
        tmp_path,
        "hub",
        [
            hub_row(
                "D1",
                fields={
                    "sender": "Ann",
                    "recipient": None,
                    "amount": (None, "not_applicable"),
                    "urgency": ("", "unlabeled"),
                },
            ),
        ],
        source={"text_unverified_documents": ["D1"]},
    )
    assert out.findings == []
    (entry,) = out.corpus
    assert (entry.document_id, entry.doc_class, entry.subclass, entry.text_verified) == (
        "D1",
        "letter",
        "email",
        False,
    )
    got = {(r.field, r.presence, r.rank, r.value) for r in out.records}
    assert got == {
        ("sender", "populated", "hub", "Ann"),
        ("recipient", "schema_documented_absence", "hub:absent", None),
        ("amount", "not_applicable", "hub:absent", None),
    }
    assert all(r.content_sha256 == text_hash("D1") and r.source == "hub:hub-test" for r in out.records)


def test_interim_statuses_map_to_ranks_and_disputed_is_kept(tmp_path: Path) -> None:
    out = read(
        tmp_path,
        "interim",
        [
            interim_row(
                "D1",
                {
                    "sender": ("gap_fill", "Ann"),
                    "recipient": ("correction", "Bob"),
                    "urgency": ("derived", "routine"),
                    "sent_on": ("disputed", "2020-01-01"),
                    "amount": ("gap_fill", None),
                },
            )
        ],
    )
    assert out.findings == []
    by_field = {r.field: r for r in out.records}
    assert {f: r.rank for f, r in by_field.items()} == {
        "sender": "interim:gap_fill",
        "recipient": "interim:correction",
        "urgency": "interim:derived",
        "sent_on": "interim:disputed",
        "amount": "interim:gap_fill",
    }
    assert by_field["amount"].presence == "schema_documented_absence"
    assert by_field["sender"].source == "interim:gate-synthetic"
    assert by_field["sender"].content_sha256 == text_hash("D1")[:16]


def test_near_gold_labels_are_near_gold_whatever_the_native_status(tmp_path: Path) -> None:
    out = read(
        tmp_path,
        "near_gold",
        [near_gold_row("D1", {"sender": "Ann", "sent_on": None}, basis="near_gold:opus_reviewed_correct")],
    )
    assert out.findings == []
    assert {(r.field, r.rank, r.native_status, r.presence, r.source) for r in out.records} == {
        ("sender", "near_gold", "gap_fill", "populated", "near_gold:opus_reviewed_correct"),
        ("sent_on", "near_gold", "gap_fill", "schema_documented_absence", "near_gold:opus_reviewed_correct"),
    }


def test_review_v1_human_and_claude_are_near_gold_outside_a_pinned_snapshot(tmp_path: Path) -> None:
    out = read(
        tmp_path,
        "review",
        [
            review_row("D1", "sender", "Ann", human=True),
            review_row("D1", "action_items", [], absent="nothing asked"),
            review_row("D2", "sent_on", None, verdict="accept"),
        ],
    )
    assert out.findings == []
    got = {(r.document_id, r.field): r for r in out.records}
    human = got[("D1", "sender")]
    assert (human.rank, human.reviewer, human.source) == (
        "review:near_gold",
        "human:desk",
        "review:human-desk",
    )
    audit = got[("D1", "action_items")]
    assert (audit.rank, audit.presence, audit.source) == (
        "review:near_gold",
        "schema_documented_absence",
        "review:synthetic-auditor-audit",
    )
    assert got[("D2", "sent_on")].presence == "schema_documented_absence"
    assert all(r.content_sha256 is None and r.doc_class is None for r in out.records)


def _bad_rows():
    good = hub_row("OK")
    missing_key = hub_row("X1")
    del missing_key["split"]
    bad_sha = hub_row("X2", sha="ABC")
    bad_presence = hub_row("X3", fields={"sender": ("Ann", "maybe")})
    bad_field = hub_row("X4")
    bad_field["fields"] = {"sender": {"value": "Ann"}}
    return [good, missing_key, bad_sha, bad_presence, bad_field]


def test_malformed_hub_rows_are_findings_and_neighbours_still_read(tmp_path: Path) -> None:
    out = read(tmp_path, "hub", _bad_rows())
    kinds = sorted((f.kind, f.doc) for f in out.findings)
    assert kinds == [
        ("malformed_record", "X1"),
        ("malformed_record", "X2"),
        ("malformed_record", "X3"),
        ("malformed_record", "X4"),
    ]
    assert sorted(e.document_id for e in out.corpus) == ["OK", "X3", "X4"]


@pytest.mark.parametrize(
    ("kind", "row", "expected"),
    [
        ("interim", interim_row("D1", {"sender": ("guess", "Ann")}), "status_not_allowed"),
        ("interim", {**interim_row("D1", {}), "doc_sha256": "xyz"}, "malformed_record"),
        ("interim", {**interim_row("D1", {}), "labels": []}, "malformed_record"),
        ("near_gold", near_gold_row("D1", {"sender": "Ann"}, basis="candidate"), "status_not_allowed"),
        ("review", review_row("D1", "sender", "Ann", verdict="reject"), "status_not_allowed"),
        ("review", {**review_row("D1", "sender", "Ann"), "reviewer": {"model": "human"}}, "malformed_record"),
        ("review", {**review_row("D1", "sender", "Ann"), "entry": {"evidence": []}}, "malformed_record"),
        ("review", {**review_row("D1", "sender", "Ann"), "extra": 1}, "malformed_record"),
    ],
)
def test_bad_native_rows_are_typed_findings(tmp_path: Path, kind: str, row: dict, expected: str) -> None:
    good = {
        "interim": interim_row("D9", {"sender": ("gap_fill", "Zed")}),
        "near_gold": near_gold_row("D9", {"sender": "Zed"}),
        "review": review_row("D9", "sender", "Zed"),
    }[kind]
    out = read(tmp_path, kind, [row, good])
    assert [f.kind for f in out.findings] == [expected]
    assert [r.document_id for r in out.records] == ["D9"]


def test_truth_flag_must_follow_the_status(tmp_path: Path) -> None:
    row = interim_row("D1", {"sender": ("disputed", "Ann")})
    row["labels"]["sender"]["use_as_truth"] = True
    out = read(tmp_path, "interim", [row])
    assert [f.kind for f in out.findings] == ["inconsistent_truth_flag"]
    assert out.records[0].rank == "interim:flag_mismatch"  # the flag never promotes a dispute


def test_a_truth_status_with_a_false_flag_is_not_truth(tmp_path: Path) -> None:
    """A gap_fill that says use_as_truth=false contradicts itself: reported, never applied."""
    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": ("", "unlabeled")})])
    row = interim_row("D1", {"sender": ("gap_fill", "Ann")})
    row["labels"]["sender"]["use_as_truth"] = False
    interim = make_snapshot(tmp_path, "interim", [row])
    read_ = read_layers(load_snapshot_set([hub, interim]))
    assert [f.kind for f in read_.findings] == ["inconsistent_truth_flag"]
    (doc,) = resolve(read_.records, profile(), corpus_index(read_.corpus))
    assert "sender" not in doc.fields and [f.rank for f in doc.untrusted["sender"]] == [
        "interim:flag_mismatch"
    ]


def test_uppercase_or_short_label_hash_is_malformed_and_never_matches(tmp_path: Path) -> None:
    full = text_hash("D1")
    out = read(
        tmp_path,
        "interim",
        [
            interim_row("D1", {"sender": ("gap_fill", "A")}, sha=full[:16].upper()),
            interim_row("D2", {"sender": ("gap_fill", "B")}, sha=full[:8]),
        ],
    )
    assert sorted((f.kind, f.doc) for f in out.findings) == [
        ("malformed_record", "D1"),
        ("malformed_record", "D2"),
    ]
    assert out.records == []
    assert not hash_matches(full[:16].upper(), full.upper())
    assert not hash_matches("", full)
    assert not hash_matches(full[:8], full)


def test_corrupt_line_is_a_finding_with_location(tmp_path: Path) -> None:
    d = make_snapshot(
        tmp_path, "review", [review_row("D1", "sender", "Ann"), review_row("D2", "sender", "Bo")]
    )
    path = d / "rows.jsonl"
    lines = path.read_bytes().splitlines(keepends=True)
    path.write_bytes(lines[0] + b"{oops\n" + lines[1])
    rehash_manifest(d)
    out = read_layer(load_snapshot(d))
    assert [(f.kind, f.location) for f in out.findings] == [("corrupt_line", "review-test/rows.jsonl:2")]
    assert [r.document_id for r in out.records] == ["D1", "D2"]


def test_unknown_layer_schema_is_refused(tmp_path: Path) -> None:
    d = make_snapshot(tmp_path, "hub", [hub_row("D1")])
    rehash_manifest(d, lambda m: m.update(layer_schema="mailroom-labels/hub/v9"))
    with pytest.raises(UnknownSnapshotSchema):
        read_layer(load_snapshot(d))


def test_old_layer_schema_is_upgraded_at_read_time(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A v0 hub row called its id ``doc_id``; the upgrade renames it. The stored bytes are
    not rewritten (the manifest still verifies)."""

    def v0_to_v1(row: dict) -> dict:
        row = dict(row)
        row["document_id"] = row.pop("doc_id")
        return row

    monkeypatch.setitem(
        layers.UPGRADES, ("hub", "mailroom-labels/hub/v0"), ("mailroom-labels/hub/v1", v0_to_v1)
    )
    old = hub_row("D1", fields={"sender": "Ann"})
    old["doc_id"] = old.pop("document_id")
    d = make_snapshot(tmp_path, "hub", [old, {"broken": True}])
    rehash_manifest(d, lambda m: m.update(layer_schema="mailroom-labels/hub/v0"))
    before = (d / "rows.jsonl").read_bytes()
    out = read_layer(load_snapshot(d))
    assert [r.document_id for r in out.records] == ["D1"]
    assert [f.kind for f in out.findings] == ["malformed_record"]  # an upgrade failure is reported
    assert (d / "rows.jsonl").read_bytes() == before


ROUTING = {"source_corpus": "example/generator", "group_role": "police_report", "matter_id": "M-1"}


def test_hub_v2_routing_keys_reach_the_corpus_entry(tmp_path: Path) -> None:
    """ADR-0027: a v2 Hub row's source corpus, role in its claim file and matter are kept on the
    corpus entry, so results can be reported per source corpus and attachments told apart."""
    row = {**hub_row("D1", fields={"sender": "Ann"}), **ROUTING}
    out = read(tmp_path, "hub", [row], layer_schema=CURRENT_LAYER_SCHEMA["hub"])
    assert out.findings == []
    entry = corpus_index(out.corpus)["D1"]
    assert {key: getattr(entry, key) for key in HUB_ROUTING_KEYS} == ROUTING
    assert [r.document_id for r in out.records] == ["D1"]


def test_hub_v1_snapshot_reads_as_v2_with_no_routing(tmp_path: Path) -> None:
    """The committed Hub snapshot is v1: it upgrades at read time, every routing key null (a
    standalone document), and its bytes are not rewritten."""
    d = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Ann"})])
    before = (d / "rows.jsonl").read_bytes()
    out = read_layer(load_snapshot(d))
    entry = corpus_index(out.corpus)["D1"]
    assert out.findings == []
    assert {key: getattr(entry, key) for key in HUB_ROUTING_KEYS} == dict.fromkeys(HUB_ROUTING_KEYS)
    assert (d / "rows.jsonl").read_bytes() == before


@pytest.mark.parametrize(
    ("schema", "change"),
    [
        pytest.param("v1", {"group_role": "police_report"}, id="v1-row-claiming-a-routing-key"),
        pytest.param("v2", {"group_role": ""}, id="v2-empty-role"),
        pytest.param("v2", {"matter_id": " M-1"}, id="v2-padded-matter"),
        # a number is refused by the corpus entry model itself, not by the reader's own check
        pytest.param("v2", {"source_corpus": 7}, id="v2-number-corpus"),
        pytest.param("v2", {"drop": "matter_id"}, id="v2-missing-key"),
    ],
)
def test_hub_routing_keys_are_checked(tmp_path: Path, schema: str, change: dict) -> None:
    """A routing key a row's version lacks, or one that is not a name or null, makes the row
    malformed: it yields no corpus entry and no label, never a guessed role."""
    row = hub_row("D1", fields={"sender": "Ann"})
    if schema == "v2":
        row.update(ROUTING)
    change = dict(change)  # never mutate the shared parameter
    drop = change.pop("drop", None)
    row.update(change)
    if drop:
        del row[drop]
    layer_schema = CURRENT_LAYER_SCHEMA["hub"] if schema == "v2" else None
    out = read(tmp_path, "hub", [row], layer_schema=layer_schema)
    assert [f.kind for f in out.findings] == ["malformed_record"]
    assert out.corpus == [] and out.records == []


def test_hash_matches_prefix_rule() -> None:
    full = text_hash("D1")
    assert hash_matches(None, full)
    assert hash_matches(full, full)
    assert hash_matches(full[:16], full)
    assert not hash_matches(text_hash("D2")[:16], full)
    assert not hash_matches(full[:16], None)
    assert not hash_matches(full[8:24], full), "a substring that is not a prefix does not name the text"


def test_corpus_index_keeps_the_first_entry(tmp_path: Path) -> None:
    out = read(tmp_path, "hub", [hub_row("D1", "letter"), hub_row("D1", "filing", "annual")])
    assert corpus_index(out.corpus)["D1"].doc_class == "filing"  # rows are sorted by canonical JSON


def test_review_provenance_keys_are_read_and_checked(tmp_path: Path) -> None:
    """``origin`` and ``reviewed_at`` are provenance: accepted when well formed, a
    malformed_record when not, and they never change the decision."""
    good = {
        **review_row("D1", "sender", "Ann", human=True),
        "origin": ["desk.jsonl:3", "owner.jsonl:1"],
        "reviewed_at": "2026-11-17T18:13:52Z",
    }
    bad_origin = {**review_row("D2", "sender", "Bo"), "origin": "desk.jsonl:4"}
    bad_time = {**review_row("D3", "sender", "Cy"), "reviewed_at": 17}
    read = read_layer(load_snapshot(make_snapshot(tmp_path, "review", [good, bad_origin, bad_time])))
    assert [(r.document_id, r.rank, r.value) for r in read.records] == [("D1", "review:near_gold", "Ann")]
    assert sorted((f.kind, f.doc) for f in read.findings) == [
        ("malformed_record", "D2"),
        ("malformed_record", "D3"),
    ]


def test_hash_matches_compares_every_digit_of_a_longer_label_hash() -> None:
    full = text_hash("D1")
    for n in (17, 32, 63, 64):
        changed = full[: n - 1] + ("0" if full[n - 1] != "0" else "1")
        assert not hash_matches(changed, full), (
            f"a {n}-digit hash differing in its last digit names other text"
        )
        assert hash_matches(full[:n], full)


# --- review follow-ups --------------------------------------------------------------------------


def test_a_hash_with_a_trailing_newline_is_malformed_and_never_matches(tmp_path: Path) -> None:
    full = text_hash("D1")
    bent = full[:63] + "\n"  # 64 characters, and "$" would match before the newline
    snap = load_snapshot(make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Ann"}, sha=bent)]))
    out = read_layer(snap)
    assert [f.kind for f in out.findings] == ["malformed_record"] and out.corpus == []
    assert not hash_matches(full[:16] + "\n", full + "\n")
    ng = load_snapshot(
        make_snapshot(tmp_path, "near_gold", [near_gold_row("D1", {"sender": "Ann"}, sha=full[:16] + "\n")])
    )
    assert [f.kind for f in read_layer(ng).findings] == ["malformed_record"]
    assert hash_matches(full[:16], full)  # a valid prefix still matches


@pytest.mark.parametrize("kind", ["hub", "near_gold"])
def test_a_populated_label_with_a_null_value_is_malformed_not_truth(tmp_path: Path, kind: str) -> None:
    # A populated label must carry a value: a null one would rank as a populated label (hub
    # above interim:gap_fill) while saying nothing.
    if kind == "hub":
        row = hub_row("D1", fields={"sender": (None, "populated"), "recipient": "Bob"})
    else:
        row = near_gold_row("D1", {"sender": None, "recipient": "Bob"})
        row["labels"]["sender"]["presence"] = "populated"
    out = read_layer(load_snapshot(make_snapshot(tmp_path, kind, [row])))
    assert [(f.kind, f.severity, f.field) for f in out.findings] == [("malformed_record", "error", "sender")]
    assert [r.field for r in out.records] == ["recipient"]


def test_a_near_gold_label_marked_unlabeled_is_refused(tmp_path: Path) -> None:
    """``unlabeled`` is a Hub-only presence (it yields no label there). A near_gold label is
    always a label, so ``unlabeled`` is an unknown presence: a malformed record, never a
    silently dropped or absent label."""
    row = near_gold_row("D1", {"sender": "Ann"})
    row["labels"]["sender"]["presence"] = "unlabeled"
    out = read(tmp_path, "near_gold", [row, near_gold_row("D9", {"sender": "Zed"})])
    assert [(f.kind, f.severity, f.doc, f.field) for f in out.findings] == [
        ("malformed_record", "error", "D1", "sender")
    ]
    assert "unknown presence" in out.findings[0].detail
    assert "unlabeled" not in out.findings[0].detail  # a finding never repeats the supplied value
    assert [(r.document_id, r.field) for r in out.records] == [("D9", "sender")]


# --- G1: the staged layer and review rows v2 (gate-only gold) ---------------------------------

V2 = CURRENT_LAYER_SCHEMA["review"]


def read_v2(tmp_path: Path, rows: list[dict]):
    return read(tmp_path, "review", rows, layer_schema=V2)


def test_staged_rows_become_staged_labels(tmp_path: Path) -> None:
    out = read(
        tmp_path,
        "staged",
        [staged_row("D1", {"sender": "Ann", "recipient": None, "amount": (None, "not_applicable")})],
    )
    assert out.findings == [] and out.corpus == []
    got = {(r.field, r.rank, r.native_status, r.presence, r.value) for r in out.records}
    assert got == {
        ("sender", "staged", "staged", "populated", "Ann"),
        ("recipient", "staged", "staged", "schema_documented_absence", None),
        ("amount", "staged", "staged", "not_applicable", None),
    }
    assert {(r.content_sha256, r.doc_class, r.subclass) for r in out.records} == {
        (text_hash("D1"), "letter", "email")
    }


@pytest.mark.parametrize(
    "row",
    [
        {**staged_row("X1", {"sender": "Ann"}), "extra": 1},
        staged_row("X2", {"sender": "Ann"}, sha="ABC"),
        staged_row("X3", {"sender": ("Ann", "unlabeled")}),
        staged_row("X4", {"sender": (None, "populated")}),
        {**staged_row("X5", {}), "fields": {"sender": {"value": "Ann"}}},
    ],
)
def test_malformed_staged_rows_are_findings(tmp_path: Path, row: dict) -> None:
    out = read(tmp_path, "staged", [staged_row("OK", {"sender": "Ann"}), row])
    assert [f.kind for f in out.findings] == ["malformed_record"]
    assert {r.document_id for r in out.records} == {"OK"}


def test_review_v2_is_current_and_v1_upgrades_to_it() -> None:
    assert V2 == "mailroom-labels/review/v2"
    target, step = UPGRADES[("review", REVIEW_V1_SCHEMA)]
    assert target == V2
    human = step(review_row("D1", "sender", "Ann", human=True))
    assert human["reviewer"] == {"model": "human", "role": "desk", "id": None, "initials": None}
    assert human["gate"] == {"round_id": None, "basis": "legacy_human", "signed_by": None}
    assert step(review_row("D1", "sender", "Ann"))["gate"] is None


@pytest.mark.parametrize("gate", [OMIT, None])
def test_a_v2_human_row_with_no_gate_block_is_near_gold(tmp_path: Path, gate: object) -> None:
    out = read_v2(tmp_path, [review_row_v2("D1", "sender", "Ann", gate=gate)])
    assert out.findings == []
    (rec,) = out.records
    assert rec.rank == "review:near_gold"


@pytest.mark.parametrize("signed_by", [None])
@pytest.mark.parametrize("basis", ["human_decision", "human_audit", "legacy_human"])
def test_a_v2_row_with_an_empty_signature_is_never_gold(
    tmp_path: Path, signed_by: object, basis: str
) -> None:
    gate = {"round_id": "round-synthetic-1", "basis": basis, "signed_by": signed_by}
    out = read_v2(tmp_path, [review_row_v2("D1", "sender", "Ann", gate=gate)])
    assert out.findings == []
    assert [r.rank for r in out.records] == ["review:near_gold"]


def test_a_native_v2_legacy_human_claim_is_not_gold_even_when_signed(tmp_path: Path) -> None:
    gate = {"round_id": "round-synthetic-1", "basis": "legacy_human", "signed_by": "XY"}
    out = read_v2(tmp_path, [review_row_v2("D1", "sender", "Ann", gate=gate)])
    assert [r.rank for r in out.records] == ["review:near_gold"]


def test_a_v2_row_with_no_round_id_is_never_gold(tmp_path: Path) -> None:
    gate = {"round_id": None, "basis": "human_decision", "signed_by": "XY"}
    out = read_v2(tmp_path, [review_row_v2("D1", "sender", "Ann", gate=gate)])
    assert [r.rank for r in out.records] == ["review:near_gold"]


def test_signed_gate_rows_are_gold(tmp_path: Path) -> None:
    model_gate = {"round_id": "round-synthetic-1", "basis": "model_accept_in_passed_round", "signed_by": "XY"}
    out = read_v2(
        tmp_path,
        [
            review_row_v2("D1", "sender", "Ann"),
            review_row_v2(
                "D1",
                "recipient",
                "Bob",
                gate={"round_id": "round-synthetic-1", "basis": "human_audit", "signed_by": "XY"},
            ),
            review_row_v2("D1", "sent_on", "2020-01-02", human=False, gate=model_gate, verdict="accept"),
        ],
    )
    assert out.findings == []
    assert {r.field: r.rank for r in out.records} == {
        "sender": "review:gold",
        "recipient": "review:gold",
        "sent_on": "review:gold",
    }


@pytest.mark.parametrize(
    ("human", "gate"),
    [
        (True, {"round_id": "r1", "basis": "promoted", "signed_by": "XY"}),  # unknown basis
        (True, {"round_id": "r1", "basis": "human_decision"}),  # a key missing
        (True, {"round_id": "r1", "basis": "human_decision", "signed_by": "XY", "extra": 1}),
        (True, {"round_id": 7, "basis": "human_decision", "signed_by": "XY"}),
        (True, "signed"),
        (False, {"round_id": "r1", "basis": "human_decision", "signed_by": "XY"}),  # a model is not a person
        (True, {"round_id": "r1", "basis": "model_accept_in_passed_round", "signed_by": "XY"}),
    ],
)
def test_a_malformed_or_inconsistent_gate_block_is_a_finding(
    tmp_path: Path, human: bool, gate: object
) -> None:
    out = read_v2(tmp_path, [review_row_v2("D1", "sender", "Ann", human=human, gate=gate)])
    assert [f.kind for f in out.findings] == ["malformed_record"]
    assert out.records == []


@pytest.mark.parametrize(
    "reviewer",
    [
        {"model": "human", "role": "desk", "id": "", "initials": "XY"},
        {"model": "human", "role": "desk", "id": "r1", "initials": 3},
        {"model": "human", "role": "desk", "id": "r1", "initials": "XY", "email": "x"},
    ],
)
def test_a_v2_reviewer_must_have_named_or_null_id_and_initials(tmp_path: Path, reviewer: dict) -> None:
    row = review_row_v2("D1", "sender", "Ann")
    row["reviewer"] = reviewer
    out = read_v2(tmp_path, [row])
    assert [f.kind for f in out.findings] == ["malformed_record"]


def test_v1_shape_rows_with_a_gate_key_are_refused_in_a_v1_snapshot(tmp_path: Path) -> None:
    """A v1 snapshot cannot smuggle a gate block in: the upgrade sets the gate itself."""
    row = review_row("D1", "sender", "Ann")
    row["gate"] = {"round_id": "r1", "basis": "model_accept_in_passed_round", "signed_by": "XY"}
    out = read(tmp_path, "review", [row])
    assert out.records == [] and [f.kind for f in out.findings] == ["malformed_record"]


# --- G1 fix: legacy_human gold only for the pinned pre-gate review snapshots ----------------


def test_a_v1_human_row_outside_the_pinned_snapshots_is_near_gold(tmp_path: Path) -> None:
    out = read(tmp_path, "review", [review_row("D1", "sender", "Ann", human=True)])
    assert out.findings == []
    assert [r.rank for r in out.records] == ["review:near_gold"]


def test_a_v1_human_row_in_a_pinned_snapshot_is_gold_legacy_human(tmp_path: Path) -> None:
    snap = load_snapshot(make_snapshot(tmp_path, "review", [review_row("D1", "sender", "Ann", human=True)]))
    pinned = {snap.snapshot_id: snap.manifest_hash}
    assert [r.rank for r in read_layer(snap, legacy_gold_reviews=pinned).records] == ["review:gold"]
    wrong_hash = {snap.snapshot_id: "0" * 64}
    assert [r.rank for r in read_layer(snap, legacy_gold_reviews=wrong_hash).records] == ["review:near_gold"]
    # a model's v1 decision is never gold, pinned or not
    model = load_snapshot(
        make_snapshot(tmp_path, "review", [review_row("D2", "sender", "Bo")], snapshot_id="model-v1")
    )
    pins = {model.snapshot_id: model.manifest_hash}
    assert [r.rank for r in read_layer(model, legacy_gold_reviews=pins).records] == ["review:near_gold"]


# --- G1 fix: initials are 2 to 6 capital letters; a gold person row carries them ------------


@pytest.mark.parametrize("signed_by", ["", "xy", "X", "ABCDEFG", "X Y", "XY\n", 3])
def test_a_signature_that_is_not_initials_is_malformed(tmp_path: Path, signed_by: object) -> None:
    gate = {"round_id": "round-synthetic-1", "basis": "human_decision", "signed_by": signed_by}
    out = read_v2(tmp_path, [review_row_v2("D1", "sender", "Ann", gate=gate)])
    assert out.records == [] and [f.kind for f in out.findings] == ["malformed_record"]


@pytest.mark.parametrize("initials", ["", "xy", "X", "ABCDEFG", "Ann Smith"])
def test_reviewer_initials_that_are_not_initials_are_malformed(tmp_path: Path, initials: str) -> None:
    row = review_row_v2("D1", "sender", "Ann", gate=None)
    row["reviewer"] = {**row["reviewer"], "initials": initials}
    out = read_v2(tmp_path, [row])
    assert out.records == [] and [f.kind for f in out.findings] == ["malformed_record"]


@pytest.mark.parametrize("basis", ["human_decision", "human_audit"])
def test_a_gold_person_row_without_reviewer_initials_is_malformed(tmp_path: Path, basis: str) -> None:
    gate = {"round_id": "round-synthetic-1", "basis": basis, "signed_by": "XY"}
    row = review_row_v2("D1", "sender", "Ann", gate=gate)
    row["reviewer"] = {**row["reviewer"], "initials": None}
    out = read_v2(tmp_path, [row])
    assert out.records == [] and [f.kind for f in out.findings] == ["malformed_record"]


def test_initials_of_two_to_six_capital_letters_are_gold(tmp_path: Path) -> None:
    gate = {"round_id": "round-synthetic-1", "basis": "human_decision", "signed_by": "ABCDEF"}
    row = review_row_v2("D1", "sender", "Ann", gate=gate)
    row["reviewer"] = {**row["reviewer"], "initials": "AB"}
    out = read_v2(tmp_path, [row])
    assert out.findings == [] and [r.rank for r in out.records] == ["review:gold"]


@pytest.mark.parametrize(
    "extra", [{"id": "", "initials": 3}, {"id": "reviewer-01", "initials": "XY"}, {"initials": None}]
)
@pytest.mark.parametrize("pinned", [False, True])
def test_the_v1_upgrade_never_launders_reviewer_id_or_initials(
    tmp_path: Path, extra: dict, pinned: bool
) -> None:
    """A v1 row has no reviewer id or initials: one that carries either stays malformed, the
    upgrade never overwrites them with nulls (adversarial review finding 9)."""
    row = review_row("D1", "sender", "Ann", human=True)
    row["reviewer"] = {**row["reviewer"], **extra}
    snap = load_snapshot(make_snapshot(tmp_path, "review", [row]))
    pins = {snap.snapshot_id: snap.manifest_hash} if pinned else None
    out = read_layer(snap, legacy_gold_reviews=pins)
    assert out.records == [] and [f.kind for f in out.findings] == ["malformed_record"]


# --- the transformed layer (MAUD and CUAD plan, Task 1; ADR-0017) ---------------------------


def _resolved(dirs: list[Path]) -> dict:
    out = read_layers(load_snapshot_set(dirs))
    assert out.findings == []
    return {d.document_id: d for d in resolve(out.records, profile(), corpus_index(out.corpus))}


def test_transformed_rows_become_transformed_labels(tmp_path: Path) -> None:
    """One record per row: the rank follows the status word, the value and presence are as
    written, the content hash comes from the trace, and the row adds no corpus entry."""
    out = read(
        tmp_path,
        "transformed",
        [
            transformed_row("D1", "sender", "Ann"),
            transformed_row("D1", "recipient", None, status="transformed_heuristic"),
        ],
    )
    assert out.findings == [] and out.corpus == []
    got = {(r.field, r.layer, r.rank, r.native_status, r.presence, r.value) for r in out.records}
    assert got == {
        ("sender", "transformed", "transformed:exact", "transformed_exact", "populated", "Ann"),
        (
            "recipient",
            "transformed",
            "transformed:heuristic",
            "transformed_heuristic",
            "schema_documented_absence",
            None,
        ),
    }
    assert {(r.content_sha256, r.doc_class, r.subclass) for r in out.records} == {
        (text_hash("D1"), "letter", None)
    }


def test_reader_ranks(tmp_path: Path) -> None:
    """An exact transformed label wins over a staged value and loses to an interim correction; a
    heuristic one loses to near_gold and fills a cell no other layer labels (silver, scorable)."""
    dirs = [
        make_snapshot(tmp_path, "hub", [hub_row("D1"), hub_row("D2")]),
        make_snapshot(tmp_path, "staged", [staged_row("D1", {"sender": "Staged"})]),
        make_snapshot(tmp_path, "interim", [interim_row("D2", {"sender": ("correction", "Fixed")})]),
        make_snapshot(tmp_path, "near_gold", [near_gold_row("D1", {"recipient": "Near"})]),
        make_snapshot(
            tmp_path,
            "transformed",
            [
                transformed_row("D1", "sender", "Exact"),
                transformed_row("D1", "recipient", "Guess", status="transformed_heuristic"),
                transformed_row("D1", "amount", "$1", status="transformed_heuristic"),
                transformed_row("D2", "sender", "Exact"),
            ],
        ),
    ]
    docs = _resolved(dirs)
    got = {
        (doc, name): (label.value, label.rank, label.status, label.tier)
        for doc in ("D1", "D2")
        for name, label in docs[doc].fields.items()
    }
    assert got == {
        ("D1", "sender"): ("Exact", "transformed:exact", "transformed_exact", "ground_truth"),
        ("D1", "recipient"): ("Near", "near_gold", "near_gold", "silver"),
        ("D1", "amount"): ("$1", "transformed:heuristic", "transformed_heuristic", "silver"),
        ("D2", "sender"): ("Fixed", "interim:correction", "interim", "silver"),
    }
    assert docs["D1"].scorable_fields == {"sender", "recipient", "amount"}


def test_exact_absence_outranks_populated_silver(tmp_path: Path) -> None:
    """A CUAD absence is an exhaustive expert annotation: an exact transformed absence wins over
    populated staged, interim fill and near_gold values, unlike a Hub absence (``hub:absent``)."""
    dirs = [
        make_snapshot(tmp_path, "hub", [hub_row("D1")]),
        make_snapshot(tmp_path, "staged", [staged_row("D1", {"sender": "Staged"})]),
        make_snapshot(tmp_path, "interim", [interim_row("D1", {"sender": ("gap_fill", "Fill")})]),
        make_snapshot(tmp_path, "near_gold", [near_gold_row("D1", {"sender": "Near"})]),
        make_snapshot(tmp_path, "transformed", [transformed_row("D1", "sender", None)]),
    ]
    label = _resolved(dirs)["D1"].fields["sender"]
    assert (label.value, label.presence, label.rank, label.tier) == (
        None,
        "schema_documented_absence",
        "transformed:exact",
        "ground_truth",
    )
    assert [f.rank for f in label.layers_seen] == [
        "transformed:exact",
        "staged",
        "interim:gap_fill",
        "near_gold",
    ]


def test_transformed_kind_is_not_read_as_review(tmp_path: Path) -> None:
    """A ``transformed`` snapshot has its own reader: a review-shaped row in it is malformed and
    never becomes a review decision (an unknown kind used to fall through to the review reader)."""
    out = read(
        tmp_path, "transformed", [review_row("D1", "sender", "Ann"), transformed_row("D2", "sender", "Bo")]
    )
    assert [(f.kind, f.layer) for f in out.findings] == [("malformed_record", "transformed")]
    assert [(r.document_id, r.rank) for r in out.records] == [("D2", "transformed:exact")]


@pytest.mark.parametrize(
    "row",
    [
        {**transformed_row("X1", "sender", "Ann"), "tier": "ground_truth"},
        transformed_row("X2", "sender", "Ann", status="staged"),
        transformed_row("X3", "sender", "Ann", status="transformed_exact", grade="heuristic"),
        transformed_row("X4", "sender", "Ann", status="transformed_heuristic", grade="exact"),
        transformed_row("X5", "sender", "Ann", sha="ABC"),
        transformed_row("X6", "sender", "Ann", presence="unlabeled"),
        transformed_row("X7", "sender", None, presence="populated"),
        {**transformed_row("X8", "sender", "Ann"), "trace": "cuad.v1#sender"},
        transformed_row("", "sender", "Ann"),
        transformed_row("X9", "", "Ann"),
        {
            **transformed_row("X10", "sender", "Ann"),
            "trace": {
                k: v
                for k, v in transformed_row("X10", "sender", "Ann")["trace"].items()
                if k != "content_sha256"
            },
        },
        {**transformed_row("X11", "sender", "Ann"), "doc_class": None},
        transformed_row("X12", "sender", "Ann", presence="schema_documented_absence"),
    ],
    ids=[
        "tier_key",
        "other_status",
        "exact_status_heuristic_grade",
        "heuristic_status_exact_grade",
        "bad_hash",
        "unknown_presence",
        "populated_null",
        "trace_not_object",
        "no_document",
        "no_field",
        "trace_without_content_sha256",
        "doc_class_null",
        "absence_with_value",
    ],
)
def test_malformed_transformed_rows_are_findings(tmp_path: Path, row: dict) -> None:
    """A row of any other status, a grade that contradicts its status, a ``tier`` key (the tier
    comes from the profile) or a bad shape is a ``malformed_record``; its neighbours still read."""
    out = read(tmp_path, "transformed", [transformed_row("OK", "sender", "Ann"), row])
    assert [f.kind for f in out.findings] == ["malformed_record"]
    assert {r.document_id for r in out.records} == {"OK"}
