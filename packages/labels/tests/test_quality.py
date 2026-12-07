"""The quality gate: one failure-state test per finding kind.

Each case adds one bad thing to the clean synthetic set and asserts that exactly the
expected findings appear (kind, document, field), that the valid snapshots around it still
load, and that their labels still resolve."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from labels_testkit import (
    PROFILE_PATH,
    hub_row,
    interim_row,
    make_snapshot,
    near_gold_row,
    profile,
    rehash_manifest,
    review_row,
    review_row_v2,
    staged_row,
    standard_set,
)
from mailroom_labels.document_roles import parse_document_roles
from mailroom_labels.findings import SEVERITY
from mailroom_labels.layers import CURRENT_LAYER_SCHEMA, corpus_index, read_layers
from mailroom_labels.quality import check, check_dirs, value_matches_type, verify
from mailroom_labels.resolve import resolve
from mailroom_labels.snapshot import load_snapshot, load_snapshot_set

BASE_IDS = {"hub-test", "interim-test", "near_gold-test", "review-test"}


def ng(root: Path, rows, sid: str = "ng-extra") -> Path:
    return make_snapshot(root, "near_gold", rows, snapshot_id=sid)


def no_manifest(root: Path) -> list[Path]:
    d = root / "bare"
    d.mkdir()
    (d / "rows.jsonl").write_text("{}\n")
    return [d]


def tampered(root: Path) -> list[Path]:
    d = ng(root, [near_gold_row("D4", {"recipient": "Eve"})])
    (d / "rows.jsonl").write_bytes((d / "rows.jsonl").read_bytes().replace(b"Eve", b"Evy"))
    return [d]


def newer_manifest(root: Path) -> list[Path]:
    d = ng(root, [near_gold_row("D4", {"recipient": "Eve"})])
    rehash_manifest(d, lambda m: m.update(manifest_schema="mailroom-labels/manifest/v9"))
    return [d]


def newer_layer(root: Path) -> list[Path]:
    d = ng(root, [near_gold_row("D4", {"recipient": "Eve"})])
    rehash_manifest(d, lambda m: m.update(layer_schema="mailroom-interim-labels/v9"))
    return [d]


def duplicate_snapshot(root: Path) -> list[Path]:
    copy = root / "copy-of-interim"
    shutil.copytree(root / "interim-test", copy)
    return [copy]


def corrupt(root: Path) -> list[Path]:
    d = make_snapshot(root, "review", [review_row("D1", "sender", "Ann")], snapshot_id="rv-extra")
    with (d / "rows.jsonl").open("ab") as fh:
        fh.write(b'{"doc_id": "D1", \n')
    rehash_manifest(d)
    return [d]


def text_unverified(root: Path) -> list[Path]:
    return [
        make_snapshot(
            root,
            "hub",
            [hub_row("D5", fields={"sender": "Fay"})],
            snapshot_id="hub-extra",
            source={"text_unverified_documents": ["D5"]},
        )
    ]


def truth_flag(root: Path) -> list[Path]:
    row = interim_row("D4", {"recipient": ("gap_fill", "Eve")})
    row["labels"]["recipient"]["use_as_truth"] = False
    return [make_snapshot(root, "interim", [row], snapshot_id="in-extra")]


Case = tuple[str, Callable[[Path], list[Path]], set[tuple]]

#: The document roles every case is checked with: a role of each group for the ``letter`` class.
#: The clean set has no roles (standalone documents), so these find nothing there.
TEST_ROLES = parse_document_roles(
    {
        "schema": "mailroom-labels/document-roles/v1",
        "classes": {"letter": {"claim_level": ["form"], "attachment": ["enclosure"], "package": ["bundle"]}},
    }
)


def routed(root: Path, rows: list[tuple[str, ...]]) -> list[Path]:
    """A hub/v2 snapshot of new letters, each ``(document_id, group_role, matter_id)``, with
    an optional fourth item for the source corpus (``example/generator`` when left out)."""
    hub_rows = [
        {
            **hub_row(row[0], fields={}),
            "source_corpus": row[3] if len(row) > 3 else "example/generator",
            "group_role": row[1],
            "matter_id": row[2],
        }
        for row in rows
    ]
    return [
        make_snapshot(
            root, "hub", hub_rows, snapshot_id="hub-routed", layer_schema=CURRENT_LAYER_SCHEMA["hub"]
        )
    ]


def _correction(doc: str, subclass: str = "memo", hub_subclass: str = "email") -> dict[str, object]:
    """A reviewed subclass correction row (``subclass_correction`` snapshot)."""
    return {
        "document_id": doc,
        "doc_class": "letter",
        "hub_subclass": hub_subclass,
        "subclass": subclass,
        "verdict": "correct",
        "reviewed_at": None,
        "reviewer": "synthetic reviewer",
    }


CASES: list[Case] = [
    ("manifest_missing", no_manifest, {("manifest_missing", None, None)}),
    ("manifest_mismatch", tampered, {("manifest_mismatch", None, None)}),
    ("unknown_schema_manifest", newer_manifest, {("unknown_schema", None, None)}),
    ("unknown_schema_layer", newer_layer, {("unknown_schema", None, None)}),
    ("duplicate_snapshot", duplicate_snapshot, {("duplicate_snapshot", None, None)}),
    ("corrupt_line", corrupt, {("corrupt_line", None, None)}),
    (
        "malformed_record",
        lambda r: [
            make_snapshot(
                r,
                "review",
                [{**review_row("D1", "sender", "Ann"), "reviewer": "someone"}],
                snapshot_id="rv-extra",
            )
        ],
        {("malformed_record", "D1", "sender")},
    ),
    (
        "unknown_document",
        lambda r: [ng(r, [near_gold_row("GHOST", {"sender": "Boo"})])],
        {("unknown_document", "GHOST", None)},
    ),
    (
        "duplicate_document",
        lambda r: [make_snapshot(r, "hub", [hub_row("D1")], snapshot_id="hub-extra")],
        {("duplicate_document", "D1", None)},
    ),
    (
        "class_mismatch",
        lambda r: [ng(r, [near_gold_row("D4", {"sender": "X"}, "filing", None)])],
        {("class_mismatch", "D4", None), ("duplicate_label", "D4", "sender")},
    ),
    (
        "subclass_mismatch",
        lambda r: [ng(r, [near_gold_row("D4", {"recipient": "X"}, "letter", "memo")])],
        {("subclass_mismatch", "D4", None)},
    ),
    (
        "stale_content_hash",
        lambda r: [ng(r, [near_gold_row("D4", {"recipient": "X"}, sha="0" * 16)])],
        {("stale_content_hash", "D4", None)},
    ),
    ("text_unverified", text_unverified, {("text_unverified", "D5", None)}),
    (
        "duplicate_label",
        lambda r: [ng(r, [near_gold_row("D1", {"sent_on": "2020-01-02"})])],
        {("duplicate_label", "D1", "sent_on")},
    ),
    (
        "status_not_allowed",
        lambda r: [
            make_snapshot(
                r, "interim", [interim_row("D4", {"recipient": ("guess", "X")})], snapshot_id="in-x"
            )
        ],
        {("status_not_allowed", "D4", "recipient")},
    ),
    ("inconsistent_truth_flag", truth_flag, {("inconsistent_truth_flag", "D4", "recipient")}),
    (
        "orphan_decision",
        lambda r: [
            make_snapshot(r, "review", [review_row("D4", "recipient", "Eve")], snapshot_id="rv-extra")
        ],
        {("orphan_decision", "D4", "recipient")},
    ),
    (
        # a person's decision outside a gate round against the model's (a gate decision would
        # supersede both, so it is never one side of this conflict)
        "conflicting_decision",
        lambda r: [
            make_snapshot(
                r, "review", [review_row("D2", "action_items", ["call"], human=True)], snapshot_id="rv-extra"
            )
        ],
        {("conflicting_decision", "D2", "action_items"), ("duplicate_label", "D2", "action_items")},
    ),
    (
        "gate_decision_supersedes_a_model_decision",
        lambda r: [
            make_snapshot(r, "review", [review_row("D1", "sent_on", "1999-01-01")], snapshot_id="rv-extra")
        ],
        set(),
    ),
    (
        "conflicting_human_decisions",
        lambda r: [
            make_snapshot(
                r,
                "review",
                [review_row_v2("D1", "sent_on", "1999-01-01")],
                snapshot_id="rv-extra",
                layer_schema=CURRENT_LAYER_SCHEMA["review"],
            )
        ],
        {("conflicting_decision", "D1", "sent_on"), ("duplicate_label", "D1", "sent_on")},
    ),
    (
        "staged_subclass_conflict",
        lambda r: [
            make_snapshot(
                r, "staged", [staged_row("D4", {"recipient": "X"}, subclass="memo")], snapshot_id="st-a"
            ),
            make_snapshot(
                r, "staged", [staged_row("D4", {"sender": "Y"}, subclass="email")], snapshot_id="st-b"
            ),
        ],
        {("staged_subclass_conflict", "D4", None)},
    ),
    (
        "subclass_correction_mismatch",
        lambda r: [make_snapshot(r, "subclass_correction", [_correction("D4", hub_subclass="memo")])],
        {("subclass_correction_mismatch", "D4", None)},
    ),
    (
        "subclass_correction_conflict",
        lambda r: [
            make_snapshot(r, "subclass_correction", [_correction("D4", "memo"), _correction("D4", "email")])
        ],
        {("subclass_correction_conflict", "D4", None)},
    ),
    (
        "unknown_class",
        lambda r: [
            make_snapshot(r, "hub", [hub_row("D5", "invoice", None, {"total": 1})], snapshot_id="hub-extra")
        ],
        {("unknown_class", "D5", None)},
    ),
    (
        "unknown_subclass",
        lambda r: [make_snapshot(r, "hub", [hub_row("D5", "letter", "fax")], snapshot_id="hub-extra")],
        {("unknown_subclass", "D5", None)},
    ),
    (
        "unknown_field",
        lambda r: [ng(r, [near_gold_row("D4", {"colour": "red"})])],
        {("unknown_field", "D4", "colour")},
    ),
    (
        "type_mismatch_date",
        lambda r: [ng(r, [near_gold_row("D4", {"sent_on": 20200101})])],
        {("type_mismatch", "D4", "sent_on")},
    ),
    (
        "type_mismatch_list",
        lambda r: [ng(r, [near_gold_row("D4", {"action_items": "call"})])],
        {("type_mismatch", "D4", "action_items")},
    ),
    (
        "type_mismatch_money",
        lambda r: [ng(r, [near_gold_row("D4", {"amount": True})])],
        {("type_mismatch", "D4", "amount")},
    ),
    (
        "vocabulary_violation",
        lambda r: [ng(r, [near_gold_row("D4", {"urgency": "panic"})])],
        {("vocabulary_violation", "D4", "urgency")},
    ),
    (
        "vocabulary_violation_hub",
        lambda r: [
            make_snapshot(r, "hub", [hub_row("D5", fields={"urgency": "panic"})], snapshot_id="hub-extra")
        ],
        {("vocabulary_violation", "D5", "urgency")},
    ),
    (
        "unknown_document_interim",
        lambda r: [
            make_snapshot(
                r, "interim", [interim_row("GHOST", {"sender": ("gap_fill", "Boo")})], snapshot_id="in-extra"
            )
        ],
        {("unknown_document", "GHOST", None)},
    ),
    (
        "text_unchecked",
        lambda r: [
            make_snapshot(
                r,
                "hub",
                [hub_row("D5", fields={"sender": "Fay"})],
                snapshot_id="hub-extra",
                source={"text_check": {"run": False}},
            )
        ],
        {("text_unchecked", None, None)},
    ),
    (
        "dropped_source_data",
        lambda r: [
            make_snapshot(
                r,
                "near_gold",
                [near_gold_row("D4", {"recipient": "Eve"})],
                snapshot_id="ng-extra",
                source={"rejected_lines": [{"file": "x.jsonl", "line": 2, "reason": "not JSON"}]},
            )
        ],
        {("dropped_source_data", None, None)},
    ),
    (
        "duplicate_label_across_interim_ranks",
        lambda r: [
            make_snapshot(
                r,
                "interim",
                [
                    interim_row("D4", {"recipient": ("gap_fill", "A")}),
                    interim_row("D4", {"recipient": ("correction", "B")}),
                ],
                snapshot_id="in-extra",
            )
        ],
        {("duplicate_label", "D4", "recipient")},
    ),
    (
        "unknown_group_role",
        lambda r: routed(r, [("D7", "mystery", "M-7"), ("D8", "form", "M-7")]),
        {("unknown_group_role", "D7", None)},
    ),
    (
        "package_beside_its_documents",
        lambda r: routed(r, [("D7", "bundle", "M-7"), ("D8", "enclosure", "M-7"), ("D9", "bundle", "M-9")]),
        {("package_beside_its_documents", "D7", None)},
    ),
]


def test_clean_set_has_no_findings(tmp_path: Path) -> None:
    report, loaded = check_dirs(standard_set(tmp_path), profile())
    assert report.findings == ()
    assert verify(report) == 0
    assert {s.snapshot_id for s in loaded} == BASE_IDS


#: The gate's verdict per finding kind, written out here rather than read from SEVERITY, so
#: a kind quietly turned from error to warning (or back) fails these tests.
EXPECTED_SEVERITY = {
    "manifest_missing": "error",
    "manifest_mismatch": "error",
    "unknown_schema": "error",
    "duplicate_snapshot": "error",
    "corrupt_line": "error",
    "malformed_record": "error",
    "missing_hub": "error",
    "dropped_source_data": "error",
    "unknown_document": "error",
    "duplicate_document": "error",
    "class_mismatch": "error",
    "subclass_mismatch": "warning",
    "stale_content_hash": "warning",
    "text_unverified": "warning",
    "text_unchecked": "warning",
    "duplicate_label": "error",
    "status_not_allowed": "error",
    "inconsistent_truth_flag": "error",
    "orphan_decision": "warning",
    "conflicting_decision": "error",
    "legacy_pin_mismatch": "error",
    "staged_subclass_conflict": "error",
    "subclass_correction_mismatch": "warning",
    "subclass_correction_conflict": "error",
    "unknown_class": "error",
    "unknown_subclass": "error",
    "unknown_field": "error",
    "type_mismatch": "error",
    "vocabulary_violation": "error",
    "unknown_group_role": "error",
    "package_beside_its_documents": "error",
}


def test_a_matter_belongs_to_its_source_corpus(tmp_path: Path) -> None:
    """Two corpora may reuse a matter id: a package beside a document of another corpus with the
    same id is not beside its own documents (review of S2)."""
    rows = [("D7", "bundle", "M-7", "example/generator"), ("D8", "form", "M-7", "example/hub")]
    report, _ = check_dirs([*standard_set(tmp_path), *routed(tmp_path, rows)], profile(), TEST_ROLES)
    assert report.findings == ()


def test_severity_table_matches_the_gate_contract() -> None:
    assert SEVERITY == EXPECTED_SEVERITY


@pytest.mark.parametrize(("name", "build", "expected"), CASES, ids=[c[0] for c in CASES])
def test_failure_state_is_reported_and_neighbours_still_load(tmp_path: Path, name, build, expected) -> None:
    prof = profile()
    base = standard_set(tmp_path)
    report, loaded = check_dirs([*base, *build(tmp_path)], prof, TEST_ROLES)
    assert {(f.kind, f.doc, f.field) for f in report.findings} == expected
    assert all(f.severity == EXPECTED_SEVERITY[f.kind] for f in report.findings)
    assert all(f.detail or f.location for f in report.findings)
    has_error = any(EXPECTED_SEVERITY[k] == "error" for k, _, _ in expected)
    assert verify(report) == (1 if has_error else 0)
    # the valid neighbours were loaded and still resolve
    assert {s.snapshot_id for s in loaded} >= BASE_IDS
    read = read_layers(loaded)
    docs = {d.document_id: d for d in resolve(read.records, prof, corpus_index(read.corpus))}
    assert docs["D3"].fields["entity"].value == "Acme"
    assert docs["D2"].fields["sender"].value == "Cy"


def test_every_finding_kind_has_a_failure_state_test() -> None:
    # missing_hub and legacy_pin_mismatch (it needs a pinned profile) have their own tests
    covered = {k for _, _, expected in CASES for k, _, _ in expected} | {"missing_hub", "legacy_pin_mismatch"}
    assert covered == set(SEVERITY)


def test_missing_hub_is_an_error(tmp_path: Path) -> None:
    base = standard_set(tmp_path)
    report, loaded = check_dirs([d for d in base if d.name != "hub-test"], profile())
    assert [f.kind for f in report.findings] == ["missing_hub"]
    assert verify(report) == 1
    assert len(loaded) == 3


def test_corrupt_line_location_names_file_and_line(tmp_path: Path) -> None:
    report, _ = check_dirs([*standard_set(tmp_path), *corrupt(tmp_path)], profile())
    (f,) = report.findings
    assert f.location == "rv-extra/rows.jsonl:2"


def test_many_problems_are_all_reported_in_one_run(tmp_path: Path) -> None:
    extra = ng(
        tmp_path,
        [
            near_gold_row("D4", {"urgency": "panic", "colour": "red", "sent_on": 5}),
            near_gold_row("GHOST", {"sender": "Boo"}),
        ],
    )
    report, _ = check_dirs([*standard_set(tmp_path), extra], profile())
    assert report.kinds() == {
        "vocabulary_violation": 1,
        "unknown_field": 1,
        "type_mismatch": 1,
        "unknown_document": 1,
    }
    assert [f.severity for f in report.findings] == ["error"] * 4


def test_known_warnings_are_marked_and_never_change_the_verdict(tmp_path: Path) -> None:
    known = ({"kind": "orphan_decision", "doc": "D4", "field": "recipient"},)
    extra = make_snapshot(
        tmp_path,
        "review",
        [review_row("D4", "recipient", "Eve"), review_row("D3", "filing_id", "F1")],
        snapshot_id="rv-extra",
        known_warnings=known,
    )
    report, _ = check_dirs([*standard_set(tmp_path), extra], profile())
    assert sorted((f.doc, f.known) for f in report.findings) == [("D3", False), ("D4", True)]
    assert verify(report) == 0


def test_errors_sort_before_warnings(tmp_path: Path) -> None:
    extra = ng(tmp_path, [near_gold_row("D4", {"recipient": "X", "urgency": "panic"}, sha="0" * 16)])
    report, _ = check_dirs([*standard_set(tmp_path), extra], profile())
    assert [f.severity for f in report.findings] == ["error", "warning"]
    assert json.loads(report.findings[0].model_dump_json())["kind"] == "vocabulary_violation"


@pytest.mark.parametrize(
    ("ftype", "value", "ok"),
    [
        ("name", "Ann", True),
        ("name", 3, False),
        ("name", None, True),
        ("label", ["a"], False),
        ("date", "2020-01-01", True),
        ("date", 20200101, False),
        ("money", 12.5, True),
        ("money", 3, True),
        ("money", "$3", True),
        ("money", True, False),
        ("money", float("nan"), False),
        ("money", float("inf"), False),
        ("money", [1], False),
        ("entity_list", ["a", "b"], True),
        ("entity_list:name", [], True),
        ("entity_list:name", ["a", 1], False),
        ("entity_list:free_text", "a", False),
        ("cms_doc_ref", "NPI 1", True),
        ("containment", {"a": 1}, False),
        ("no_such_type", "x", False),
    ],
)
def test_value_matches_type(ftype: str, value: object, ok: bool) -> None:
    assert value_matches_type(ftype, value) is ok


def test_a_file_changed_after_load_is_reported_not_raised(tmp_path: Path) -> None:
    dirs = standard_set(tmp_path)
    loaded = load_snapshot_set(dirs)
    path = dirs[2] / "rows.jsonl"
    path.write_bytes(path.read_bytes().replace(b"Cyrus", b"Cyril"))
    report = check(loaded, profile())
    assert ("manifest_mismatch", "near_gold") in {(f.kind, f.layer) for f in report.findings}
    assert verify(report) == 1


def test_nan_and_deep_nesting_are_reported_not_raised(tmp_path: Path) -> None:
    base = standard_set(tmp_path)
    d = make_snapshot(tmp_path, "near_gold", [near_gold_row("D4", {"recipient": "X"})], snapshot_id="ng-nan")
    with (d / "rows.jsonl").open("ab") as fh:
        fh.write(b'{"doc_id": "D4", "value": NaN}\n')
        fh.write(b'{"doc_id": ' + b"[" * 100000 + b"]" * 100000 + b"}\n")
    rehash_manifest(d)
    report, loaded = check_dirs([*base, d], profile())
    assert [f.kind for f in report.findings].count("corrupt_line") == 2
    read = read_layers(loaded)
    docs = {x.document_id: x for x in resolve(read.records, profile(), corpus_index(read.corpus))}
    assert docs["D4"].fields["recipient"].value == "X"  # the valid neighbour line still resolves


# --- known warnings belong to the snapshot that raised them ---------------------------------


def _stale(doc: str, field: str) -> dict:
    return interim_row(doc, {field: ("gap_fill", "X")}, subclass="memo")  # the Hub says email


def test_a_known_warning_covers_only_its_own_snapshot(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from mailroom_labels.cli import app

    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Ann", "recipient": "Bo"})])
    accepted = ({"kind": "subclass_mismatch", "doc": "D1", "field": None, "reason": "re-filed"},)
    a = make_snapshot(
        tmp_path, "interim", [_stale("D1", "sender")], snapshot_id="interim-a", known_warnings=accepted
    )
    b = make_snapshot(tmp_path, "interim", [_stale("D1", "recipient")], snapshot_id="interim-b")
    report, _ = check_dirs([hub, a, b], profile())
    got = sorted((f.kind, f.location.split("/")[0], f.known) for f in report.findings)
    assert got == [("subclass_mismatch", "interim-a", True), ("subclass_mismatch", "interim-b", False)]
    assert verify(report) == 0 and verify(report, strict=True) == 1
    runner = CliRunner()
    args = ["verify", "--profile", str(PROFILE_PATH), str(hub), str(a), str(b)]
    assert runner.invoke(app, args).exit_code == 0
    assert runner.invoke(app, [*args, "--strict"]).exit_code == 1
    assert (
        runner.invoke(app, ["verify", "--strict", "--profile", str(PROFILE_PATH), str(hub), str(a)]).exit_code
        == 0
    )


def test_a_known_warning_matches_kind_document_field_and_file(tmp_path: Path) -> None:
    accepted = (
        {"kind": "orphan_decision", "doc": "D4", "field": "sender", "reason": "other field"},
        {
            "kind": "orphan_decision",
            "doc": "D4",
            "field": "recipient",
            "reason": "other file",
            "file": "other.jsonl",
        },
    )
    extra = make_snapshot(
        tmp_path,
        "review",
        [review_row("D4", "recipient", "Eve")],
        snapshot_id="rv-extra",
        known_warnings=accepted,
    )
    report, _ = check_dirs([*standard_set(tmp_path), extra], profile())
    (f,) = report.findings
    assert (f.kind, f.doc, f.field, f.known) == ("orphan_decision", "D4", "recipient", False)
    in_file = (
        {"kind": "orphan_decision", "doc": "D4", "field": "recipient", "reason": "r", "file": "rows.jsonl"},
    )
    fixed = make_snapshot(
        tmp_path / "again",
        "review",
        [review_row("D4", "recipient", "Eve")],
        snapshot_id="rv-extra",
        known_warnings=in_file,
    )
    report, _ = check_dirs([*standard_set(tmp_path / "again"), fixed], profile())
    assert [f.known for f in report.findings] == [True]


def test_huge_integer_money_value_is_shape_checked_not_converted_to_float() -> None:
    assert value_matches_type("money", 10**400) is True  # float(10**400) would raise OverflowError
    assert value_matches_type("money", True) is False
    assert value_matches_type("money", float("inf")) is False
    assert value_matches_type("money", float("nan")) is False
    assert value_matches_type("money", 12.5) is True


def test_stale_warnings_of_two_files_stay_separate_so_a_file_scoped_acceptance_is_exact(
    tmp_path: Path,
) -> None:
    from mailroom_labels.layers import CURRENT_LAYER_SCHEMA
    from mailroom_labels.snapshot import write_snapshot

    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Ann", "recipient": "Bo"})])
    accepted = (
        {"kind": "subclass_mismatch", "doc": "D1", "field": None, "reason": "re-filed", "file": "a.jsonl"},
    )
    both = tmp_path / "interim-two"
    write_snapshot(
        both,
        {"a.jsonl": [_stale("D1", "sender")], "b.jsonl": [_stale("D1", "recipient")]},
        snapshot_id="interim-two",
        kind="interim",
        layer_schema=CURRENT_LAYER_SCHEMA["interim"],
        source={"repository": "synthetic"},
        builder="labels_testkit",
        known_warnings=accepted,
    )
    report, _ = check_dirs([hub, both], profile())
    got = sorted((f.kind, f.location.split(":")[0].split("/")[1], f.known) for f in report.findings)
    assert got == [("subclass_mismatch", "a.jsonl", True), ("subclass_mismatch", "b.jsonl", False)]
    assert verify(report) == 0 and verify(report, strict=True) == 1


def test_a_text_unverified_warning_is_accepted_only_by_the_hub_snapshot_that_holds_it(
    tmp_path: Path,
) -> None:
    accept = ({"kind": "text_unverified", "doc": "D9", "field": None, "reason": "checked by hand"},)
    a = make_snapshot(
        tmp_path,
        "hub",
        [hub_row("D9", fields={"sender": "Ann"})],
        snapshot_id="hub-a",
        source={"text_unverified_documents": ["D9"]},
    )
    b = make_snapshot(
        tmp_path, "hub", [hub_row("D8", fields={"sender": "Bo"})], snapshot_id="hub-b", known_warnings=accept
    )
    report, _ = check_dirs([a, b], profile())
    got = [(f.kind, f.location, f.known) for f in report.findings if f.kind == "text_unverified"]
    assert got == [("text_unverified", "hub-a", False)]  # hub-b does not hold D9, so cannot accept it
    assert verify(report, strict=True) == 1
    a2 = make_snapshot(
        tmp_path / "2",
        "hub",
        [hub_row("D9", fields={"sender": "Ann"})],
        snapshot_id="hub-a",
        source={"text_unverified_documents": ["D9"]},
        known_warnings=accept,
    )
    report, _ = check_dirs([a2, b], profile())
    got = [(f.location, f.known) for f in report.findings if f.kind == "text_unverified"]
    assert got == [("hub-a", True)]
    assert verify(report, strict=True) == 0


# --- G1 second review: a pinned legacy review snapshot must keep its manifest hash --------------------------


def test_a_pinned_legacy_review_snapshot_with_another_manifest_hash_is_an_error(tmp_path: Path) -> None:
    """A rebuilt pre-gate review snapshot (new manifest hash) would silently turn its legacy
    gold decisions into near_gold: the quality gate names the snapshot instead."""
    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Ann"})])
    review = make_snapshot(tmp_path, "review", [review_row("D1", "sender", "Ann", human=True)])
    base, snap = [hub, review], load_snapshot(review)
    for pin, kinds in (
        (snap.manifest_hash, []),
        ("0" * 64, ["legacy_pin_mismatch"]),
    ):
        prof = profile().model_copy(update={"legacy_gold_reviews": {"review-test": pin}})
        report, _ = check_dirs(base, prof)
        read = read_layers(load_snapshot_set(base), legacy_gold_reviews=prof.legacy_gold_reviews)
        assert [r.rank for r in read.records if r.layer == "review"] == (
            ["review:gold"] if not kinds else ["review:near_gold"]
        )
        assert [f.kind for f in report.findings] == kinds
    (f,) = report.findings
    assert (f.severity, f.location) == ("error", "review-test")
    assert snap.manifest_hash in f.detail and "0" * 64 in f.detail
    assert verify(report) == 1


def test_a_pinned_id_rebuilt_as_review_v2_is_an_error(tmp_path: Path) -> None:
    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Hub"})])
    v2 = make_snapshot(
        tmp_path,
        "review",
        [review_row_v2("D1", "sender", "Hub", gate=None)],
        layer_schema=CURRENT_LAYER_SCHEMA["review"],
    )
    pin = load_snapshot(v2).manifest_hash  # even with its own hash pinned: legacy gold is v1 only
    prof = profile().model_copy(update={"legacy_gold_reviews": {"review-test": pin}})
    report, _ = check_dirs([hub, v2], prof)
    assert [(f.kind, f.severity) for f in report.findings] == [("legacy_pin_mismatch", "error")]
    assert CURRENT_LAYER_SCHEMA["review"] in report.findings[0].detail


# --- G1 second review: a signed gate decision supersedes non-gate decisions ------------------


_V2 = CURRENT_LAYER_SCHEMA["review"]


def _decisions(tmp_path: Path, *rows: tuple[str, dict]) -> list[str]:
    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Hub"})])
    dirs = [hub] + [
        make_snapshot(tmp_path, "review", [row], layer_schema=_V2, snapshot_id=sid) for sid, row in rows
    ]
    report, _ = check_dirs(dirs, profile())
    return [f.kind for f in report.findings]


def test_a_signed_gate_row_that_corrects_a_silver_person_decision_is_no_conflict(tmp_path: Path) -> None:
    """Probe P2: a person's desk decision outside a round is silver; the gate round decides the
    cell and supersedes it, so the two are not a conflicting decision."""
    desk = review_row_v2("D1", "sender", "Desk", gate=None)
    gate = review_row_v2("D1", "sender", "Gate")
    assert _decisions(tmp_path, ("rv-desk", desk), ("rv-gate", gate)) == []


def test_a_signed_gate_row_that_corrects_a_model_decision_is_no_conflict(tmp_path: Path) -> None:
    model = review_row_v2("D1", "sender", "Model", human=False, gate=None)
    gate = review_row_v2("D1", "sender", "Gate")
    assert _decisions(tmp_path, ("rv-model", model), ("rv-gate", gate)) == []


def test_two_non_gate_decisions_that_disagree_still_conflict(tmp_path: Path) -> None:
    desk = review_row_v2("D1", "sender", "Desk", gate=None)
    model = review_row_v2("D1", "sender", "Model", human=False, gate=None)
    assert "conflicting_decision" in _decisions(tmp_path, ("rv-desk", desk), ("rv-model", model))


def test_two_signed_gate_decisions_that_disagree_still_conflict(tmp_path: Path) -> None:
    """Two signed rounds on one cell stay a conflict until G9 makes the later round win."""
    r1 = review_row_v2(
        "D1", "sender", "One", gate={"round_id": "r1", "basis": "human_decision", "signed_by": "AB"}
    )
    r2 = review_row_v2(
        "D1", "sender", "Two", gate={"round_id": "r2", "basis": "human_decision", "signed_by": "AB"}
    )
    kinds = _decisions(tmp_path, ("rv-1", r1), ("rv-2", r2))
    assert "conflicting_decision" in kinds


# --- G1 second review: staged snapshots that disagree on a subclass ---------------------------


def test_a_staged_subclass_conflict_names_the_document_and_both_snapshots(tmp_path: Path) -> None:
    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Hub"})])
    a = make_snapshot(
        tmp_path, "staged", [staged_row("D1", {"sender": "A"}, subclass="memo")], snapshot_id="st-a"
    )
    b = make_snapshot(
        tmp_path, "staged", [staged_row("D1", {"recipient": "B"}, subclass="email")], snapshot_id="st-b"
    )
    report, _ = check_dirs([hub, a, b], profile())
    (f,) = report.findings
    assert (f.kind, f.severity, f.doc) == ("staged_subclass_conflict", "error", "D1")
    assert "st-a" in f.detail and "st-b" in f.detail and "'memo'" in f.detail and "'email'" in f.detail


def test_staged_snapshots_that_agree_on_the_subclass_are_no_conflict(tmp_path: Path) -> None:
    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Hub"})])
    a = make_snapshot(
        tmp_path, "staged", [staged_row("D1", {"sender": "A"}, subclass="memo")], snapshot_id="st-a"
    )
    b = make_snapshot(
        tmp_path, "staged", [staged_row("D1", {"recipient": "B"}, subclass="memo")], snapshot_id="st-b"
    )
    report, _ = check_dirs([hub, a, b], profile())
    assert report.findings == ()


def test_a_staged_row_with_no_fields_is_a_malformed_record(tmp_path: Path) -> None:
    """Probe P4. Ruling: a staged row carries rc.19's value and presence for the fields of the
    document's effective schema (design section 4), and its subclass travels on those labels;
    a row with none would drop its reviewed subclass silently, so it is rejected."""
    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Hub"})])
    staged = make_snapshot(tmp_path, "staged", [staged_row("D1", {}, subclass="memo")])
    report, _ = check_dirs([hub, staged], profile())
    assert [(f.kind, f.doc, f.severity) for f in report.findings] == [("malformed_record", "D1", "error")]
    assert "at least one field" in report.findings[0].detail
    assert verify(report) == 1
