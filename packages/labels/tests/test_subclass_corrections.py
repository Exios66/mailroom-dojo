"""Reviewed subclass corrections (core schema review finding 1): a document whose Hub subclass a
review corrected takes the corrected subclass, and a layer row that carries the corrected
subclass is not stale, so its labels count. A correction that does not fit the index is inert
and visible; the importer copies the reviewed decision, never its evidence text or notes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from labels_testkit import hub_row, make_snapshot, near_gold_row, profile, staged_row
from mailroom_labels.cli import app
from mailroom_labels.importers import ImportRefused, build_subclass_corrections
from mailroom_labels.labelset import load_label_set
from mailroom_labels.layers import read_layers
from mailroom_labels.quality import check_dirs
from mailroom_labels.snapshot import load_snapshot

COMMIT = "2" * 40


def correction(
    doc: str,
    subclass: str = "memo",
    hub_subclass: str = "email",
    doc_class: str = "letter",
    verdict: str = "correct",
) -> dict[str, Any]:
    """A row of the committed ``subclass_correction`` snapshot."""
    return {
        "document_id": doc,
        "doc_class": doc_class,
        "hub_subclass": hub_subclass,
        "subclass": subclass,
        "verdict": verdict,
        "reviewed_at": "2026-01-01",
        "reviewer": "synthetic reviewer",
    }


def _set(tmp_path: Path, corrections: list[dict[str, Any]], *, ng_subclass: str = "memo") -> list[Path]:
    hub = make_snapshot(
        tmp_path, "hub", [hub_row("D1", fields={"sender": "Hub"}), hub_row("D2", fields={"sender": "H2"})]
    )
    ng = make_snapshot(
        tmp_path,
        "near_gold",
        [near_gold_row("D1", {"recipient": "R1"}, subclass=ng_subclass)],
        known_warnings=({"doc": "D1", "field": None, "kind": "subclass_mismatch", "reason": "test"},),
    )
    dirs = [hub, ng]
    if corrections:
        dirs.append(make_snapshot(tmp_path, "subclass_correction", corrections))
    return dirs


def _doc(dirs: list[Path], doc: str = "D1") -> Any:
    found = load_label_set(dirs, profile(), strict=False).document(doc)
    assert found is not None
    return found


# --- the resolver -----------------------------------------------------------------------------


def test_without_a_correction_a_row_on_another_subclass_is_stale(tmp_path: Path) -> None:
    d1 = _doc(_set(tmp_path, []))
    assert (d1.verified, d1.unverified_reasons, d1.subclass) == (False, ("stale_label",), "email")
    assert d1.scorable_fields == frozenset()


def test_a_row_on_the_reviewed_subclass_counts_and_the_document_takes_it(tmp_path: Path) -> None:
    d1 = _doc(_set(tmp_path, [correction("D1")]))
    assert (d1.verified, d1.unverified_reasons) == (True, ())
    assert (d1.subclass, d1.subclass_source) == ("memo", "correction")
    assert d1.scorable_fields == frozenset({"sender", "recipient"})
    assert d1.fields["recipient"].tier == "silver" and d1.fields["sender"].tier == "ground_truth"


def test_a_correction_moves_the_subclass_even_when_no_layer_carries_it(tmp_path: Path) -> None:
    d2 = _doc(_set(tmp_path, [correction("D2")]), "D2")
    assert (d2.verified, d2.subclass, d2.subclass_source) == (True, "memo", "correction")


def test_a_row_on_a_third_subclass_is_still_stale(tmp_path: Path) -> None:
    d1 = _doc(_set(tmp_path, [correction("D1", subclass="memo")], ng_subclass="fax"))
    assert (d1.verified, d1.unverified_reasons) == (False, ("stale_label",))


@pytest.mark.parametrize(
    "row",
    [
        correction("D1", verdict="rejected"),
        correction("D1", hub_subclass="memo"),  # written against another index revision
        correction("D1", doc_class="filing", hub_subclass="email", subclass="annual"),
    ],
    ids=["rejected", "hub_subclass_differs", "class_differs"],
)
def test_a_correction_that_does_not_fit_the_index_is_inert(tmp_path: Path, row: dict[str, Any]) -> None:
    d1 = _doc(_set(tmp_path, [row]))
    assert (d1.verified, d1.subclass, d1.subclass_source) == (False, "email", "hub")


def test_a_staged_subclass_wins_over_a_correction(tmp_path: Path) -> None:
    dirs = _set(tmp_path, [correction("D2", subclass="memo")])
    dirs.append(make_snapshot(tmp_path, "staged", [staged_row("D2", {"sender": "S"}, subclass="email")]))
    d2 = _doc(dirs, "D2")
    assert (d2.subclass, d2.subclass_source) == ("email", "staged")


# --- the quality gate -------------------------------------------------------------------------


def _kinds(dirs: list[Path]) -> list[tuple[str, str | None, str]]:
    report, _ = check_dirs(dirs, profile())
    return [(f.kind, f.doc, f.severity) for f in report.findings]


def test_a_fitting_correction_raises_nothing_new(tmp_path: Path) -> None:
    # the near-gold row still differs from the Hub index: that warning stays, accepted
    assert _kinds(_set(tmp_path, [correction("D1")])) == [("subclass_mismatch", "D1", "warning")]


def test_a_correction_that_does_not_fit_the_index_is_a_warning(tmp_path: Path) -> None:
    dirs = _set(tmp_path, [correction("D2", hub_subclass="memo"), correction("D9")])
    found = _kinds(dirs)
    assert ("subclass_correction_mismatch", "D2", "warning") in found
    assert ("subclass_correction_mismatch", "D9", "warning") in found


def test_two_corrections_that_disagree_are_an_error_and_both_inert(tmp_path: Path) -> None:
    dirs = _set(tmp_path, [correction("D2", subclass="memo"), correction("D2", subclass="email")])
    assert ("subclass_correction_conflict", "D2", "error") in _kinds(dirs)


def test_a_correction_to_a_subclass_the_profile_lacks_is_an_unknown_subclass(tmp_path: Path) -> None:
    assert ("unknown_subclass", "D2", "error") in _kinds(_set(tmp_path, [correction("D2", subclass="fax")]))


def test_a_malformed_correction_row_is_a_finding(tmp_path: Path) -> None:
    row = {**correction("D2"), "evidence": "quoted text"}
    assert ("malformed_record", "D2", "error") in _kinds(_set(tmp_path, [row]))


# --- the importer -----------------------------------------------------------------------------


def _source_row(doc: str, **kw: Any) -> dict[str, Any]:
    row = {
        "doc_class": "letter",
        "doc_id": doc,
        "evidence": ["SYNTHETIC QUOTED TEXT"],
        "hub_subclass": "email",
        "review": {
            "note": "SYNTHETIC NOTE TEXT",
            "reviewed_at": "2026-01-01",
            "reviewer": "synthetic reviewer",
            "source": "SYNTHETIC RUN TEXT",
        },
        "subclass": "memo",
        "verdict": "correct",
    }
    row.update(kw)
    return row


def _write_source(tmp_path: Path, rows: list[dict[str, Any]]) -> Path:
    src = tmp_path / "src" / "subclass_corrections.jsonl"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
    return src


def _import(tmp_path: Path, rows: list[dict[str, Any]], out: str = "subclass-corrections-x") -> Path:
    src = _write_source(tmp_path, rows)
    build_subclass_corrections(
        tmp_path / out,
        source_file=src,
        source_path="data/labels/review/subclass_corrections.jsonl",
        repository="example/sandbox",
        commit=COMMIT,
    )
    return tmp_path / out


def test_the_import_keeps_the_decision_and_drops_every_text(tmp_path: Path) -> None:
    out = _import(tmp_path, [_source_row("D1"), _source_row("D2", verdict="rejected")])
    data = b"".join(p.read_bytes() for p in out.glob("*.jsonl"))
    assert b"SYNTHETIC" not in data  # no evidence quote, note or run text is copied
    snap = load_snapshot(out)
    assert snap.kind == "subclass_correction"
    source = snap.manifest.stored_source
    assert source["commit"] == COMMIT and source["file"]["path"].endswith("subclass_corrections.jsonl")
    assert list(source["dropped_keys"]) == ["evidence", "review.note", "review.source"]
    read = read_layers([snap])
    assert [(c.document_id, c.subclass, c.verdict) for c in read.subclass_corrections] == [
        ("D1", "memo", "correct"),
        ("D2", "memo", "rejected"),
    ]
    assert read.findings == []


@pytest.mark.parametrize(
    ("row", "message"),
    [
        (_source_row("D1", verdict="maybe"), "verdict"),
        ({k: v for k, v in _source_row("D1").items() if k != "hub_subclass"}, "hub_subclass"),
        (_source_row("D1", extra=1), "unknown key"),
        (_source_row("D1", review={"reviewed_at": "2026-01-01"}), "reviewer"),
    ],
    ids=["verdict", "missing_key", "unknown_key", "no_reviewer"],
)
def test_the_import_refuses_a_row_it_cannot_read(tmp_path: Path, row: dict[str, Any], message: str) -> None:
    with pytest.raises(ImportRefused, match=message):
        _import(tmp_path, [row])
    assert not (tmp_path / "subclass-corrections-x").exists()


def test_the_import_refuses_a_document_corrected_twice(tmp_path: Path) -> None:
    with pytest.raises(ImportRefused, match="D1: corrected twice"):
        _import(tmp_path, [_source_row("D1"), _source_row("D1", subclass="email")])


def test_the_cli_imports_and_checks(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    src = _write_source(tmp_path, [_source_row("D1")])
    args = [
        "import-subclass-corrections",
        "--out",
        str(tmp_path / "subclass-corrections-x"),
        "--source-file",
        str(src),
        "--source-path",
        "data/labels/review/subclass_corrections.jsonl",
        "--repository",
        "example/sandbox",
        "--commit",
        COMMIT,
    ]
    runner = CliRunner()
    first = runner.invoke(app, args)
    assert first.exit_code == 0, first.output
    again = runner.invoke(app, [*args, "--check"])
    assert again.exit_code == 0, again.output
    src.write_text(json.dumps(_source_row("D1", subclass="email")) + "\n", encoding="utf-8")
    assert runner.invoke(app, [*args, "--check"]).exit_code == 1
