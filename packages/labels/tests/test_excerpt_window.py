"""Value-centred concise excerpts and their full-span pointers (owner ruling on the near-gold
re-import): a shortened excerpt still shows the label's value where the full excerpt did, its
pointer reproduces it from the full excerpt, only shortened excerpts carry one, and nothing that
resolves labels reads through it. Synthetic text only."""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from typer.testing import CliRunner

from labels_testkit import hub_row, make_snapshot, near_gold_row, profile
from mailroom_labels.cli import app
from mailroom_labels.importers import build_near_gold
from mailroom_labels.importers.excerpts import (
    check_full_spans,
    concise_text,
    locate,
    window_excerpt,
)
from mailroom_labels.importers.overlay import ExcerptPolicy
from mailroom_labels.labelset import load_label_set
from mailroom_labels.snapshot import load_snapshot

MARK = "…"
CAP = 40
FILLER = " ".join(f"w{i:02d}" for i in range(60))  # 239 characters of short words


def _with_value(position: str, value: str = "ACME HOLDINGS") -> str:
    words = FILLER.split()
    at = {"start": 0, "middle": len(words) // 2, "end": len(words)}[position]
    return " ".join([*words[:at], value, *words[at:]])


# --- the window -------------------------------------------------------------------------------


@pytest.mark.parametrize("position", ["start", "middle", "end"])
def test_the_window_holds_the_value_wherever_it_is(position: str) -> None:
    full = _with_value(position)
    w = window_excerpt(full, "ACME HOLDINGS", CAP, MARK)
    assert "ACME HOLDINGS" in w.text and len(w.text) <= CAP
    assert w.status == "inside"
    assert concise_text(full, w.start, w.end, MARK) == w.text
    assert w.text.startswith(MARK) == (position != "start")
    assert w.text.endswith(MARK) == (position != "end")


def test_a_middle_value_is_centred() -> None:
    full = _with_value("middle")
    w = window_excerpt(full, "ACME HOLDINGS", CAP, MARK)
    a = full.index("ACME")
    before, after = a - w.start, w.end - (a + len("ACME HOLDINGS"))
    assert abs(before - after) <= 4  # word boundaries move each end by at most a short word


def test_the_value_is_found_ignoring_case_and_whitespace_runs() -> None:
    full = _with_value("middle", "Acme\n\n  Holdings")
    w = window_excerpt(full, "ACME HOLDINGS", CAP, MARK)
    assert w.status == "inside" and "Acme\n\n  Holdings" in w.text
    assert locate("acme holdings", "x  ACME\tHoldings y") == (3, 16)


def test_a_multibyte_character_at_the_window_edge_stays_whole() -> None:
    full = "é" * 30 + " " + "ACME" + " " + "\U0001f600" * 300
    w = window_excerpt(full, "ACME", CAP, MARK)
    assert "ACME" in w.text and len(w.text) <= CAP
    assert w.text.encode("utf-8").decode("utf-8") == w.text
    assert concise_text(full, w.start, w.end, MARK) == w.text


def test_a_list_value_covers_as_many_elements_as_fit() -> None:
    full = " ".join([*FILLER.split()[:20], "Alpha Co", "w99", "Beta Co", *FILLER.split()[20:], "Gamma Co"])
    w = window_excerpt(full, ["Alpha Co", "Beta Co", "Gamma Co", "Missing Co"], CAP, MARK)
    assert (w.values_total, w.values_found, w.values_in_window) == (4, 3, 2)
    assert w.status == "partial" and "Alpha Co" in w.text and "Beta Co" in w.text


def test_a_list_whose_found_elements_all_fit_is_inside() -> None:
    full = _with_value("middle", "Alpha Co and Beta Co")
    w = window_excerpt(full, ["Alpha Co", "Beta Co", "Missing Co"], CAP, MARK)
    assert (w.status, w.values_found, w.values_in_window) == ("inside", 2, 2)


def test_a_value_longer_than_the_cap_starts_the_window() -> None:
    value = "Very Long Registered Entity Name Of Many Words Incorporated"
    full = _with_value("middle", value)
    w = window_excerpt(full, value, CAP, MARK)
    assert w.status == "exceeds_cap" and w.start == full.index("Very")
    assert w.text.startswith(MARK + "Very Long") and len(w.text) <= CAP
    assert concise_text(full, w.start, w.end, MARK) == w.text


def test_a_value_not_in_the_excerpt_keeps_the_head_cut() -> None:
    w = window_excerpt(FILLER, "ACME", CAP, MARK)
    assert w.status == "not_found" and w.start == 0 and w.text.startswith("w00")
    assert window_excerpt(FILLER, None, CAP, MARK).status == "no_value"


@settings(max_examples=300, deadline=None)
@given(
    words=st.lists(
        st.text(st.characters(blacklist_categories=("Cs",)), min_size=1, max_size=12), max_size=60
    ),
    pick=st.integers(min_value=0, max_value=59),
    cap=st.integers(min_value=8, max_value=120),
)
def test_the_window_is_deterministic_bounded_and_reproducible(words: list[str], pick: int, cap: int) -> None:
    full = " ".join(words)
    value = words[pick % len(words)] if words else None
    w = window_excerpt(full, value, cap, MARK)
    assert w == window_excerpt(full, value, cap, MARK)
    if len(full) <= cap:
        assert w.text == full
        return
    assert len(w.text) <= cap
    assert concise_text(full, w.start, w.end, MARK) == w.text
    if w.status == "inside" and value is not None and value.strip():
        span = locate(value, full)
        assert span is not None and w.start <= span[0] and span[1] <= w.end


# --- the import -------------------------------------------------------------------------------


def _source(tmp_path: Path, rows: list[dict[str, Any]]) -> Path:
    src = tmp_path / "sandbox" / "data" / "overlay"
    src.mkdir(parents=True)
    data = "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows).encode()
    (src / "letter.jsonl").write_bytes(data)
    (src / "MANIFEST.json").write_text(
        json.dumps(
            {"schema": "mailroom-interim-labels/v1", "files": {"letter.jsonl": sha256(data).hexdigest()}}
        )
    )
    return src


def _row(doc: str, value: Any, excerpts: list[str]) -> dict[str, Any]:
    row = near_gold_row(doc, {"sender": value})
    row["labels"]["sender"]["evidence"] = [{"start": 0, "end": len(e), "text": e} for e in excerpts]
    return row


def _import(tmp_path: Path, src: Path, out: str = "near-gold-x") -> Path:
    build_near_gold(
        tmp_path / out,
        source_dir=src,
        source_path="data/overlay",
        repository="example/sandbox",
        commit="1" * 40,
        excerpt_policy=ExcerptPolicy(max_chars=CAP, marker=MARK, sha256="0" * 64, name="overlay-import.yaml"),
        full_excerpts_also_at={"repository": "this repository", "commit": "2" * 40, "path": "labels/old/"},
    )
    return tmp_path / out


ROWS = [
    _row("D1", "ACME HOLDINGS", [_with_value("middle"), "short ACME HOLDINGS"]),
    _row("D2", "Plain", ["Plain"]),
    _row("D3", ["Alpha Co", "Beta Co"], [_with_value("end", "Alpha Co, Beta Co")]),
]


def _spans(snapshot: Path) -> list[dict[str, Any]]:
    rows = [json.loads(x) for x in (snapshot / "letter.jsonl").read_text(encoding="utf-8").splitlines()]
    return [s for r in rows for lab in r["labels"].values() for s in lab.get("evidence") or []]


def test_only_shortened_excerpts_carry_a_pointer_with_no_text(tmp_path: Path) -> None:
    src = _source(tmp_path, ROWS)
    spans = _spans(_import(tmp_path, src))
    with_pointer = [s for s in spans if "full_span" in s]
    assert [len(s["text"]) > CAP for s in spans] == [False] * len(spans)
    assert len(with_pointer) == 2  # D1's long excerpt and D3's; the short ones carry none
    full = _with_value("middle")
    d1 = with_pointer[0]["full_span"]
    assert set(d1) == {
        "repository", "commit", "path", "doc_id", "line", "field", "evidence_index",
        "sha256", "chars", "start", "end", "value",
    }  # fmt: skip
    assert (d1["path"], d1["doc_id"], d1["line"], d1["field"], d1["evidence_index"]) == (
        "data/overlay/letter.jsonl", "D1", 1, "sender", 0,
    )  # fmt: skip
    assert d1["sha256"] == sha256(full.encode()).hexdigest() and d1["chars"] == len(full)
    assert concise_text(full, d1["start"], d1["end"], MARK) == with_pointer[0]["text"]
    assert with_pointer[1]["full_span"]["values"] == {"total": 2, "found": 2, "in_window": 2}
    assert not any(isinstance(v, str) and len(v) > 64 for s in with_pointer for v in s["full_span"].values())


def test_the_manifest_states_authority_counts_and_the_second_place(tmp_path: Path) -> None:
    src = _source(tmp_path, ROWS)
    excerpts = load_snapshot(_import(tmp_path, src)).manifest.source["excerpts"]
    assert "evidence of record" in excerpts["authority"] and "never overrides" in excerpts["authority"]
    assert excerpts["full_excerpts_also_at"] == {
        "repository": "this repository", "commit": "2" * 40, "path": "labels/old/",
    }  # fmt: skip
    assert excerpts["shortened"] == 2 and excerpts["shortened_by_value"]["value_inside"] == 2


def test_the_import_is_deterministic(tmp_path: Path) -> None:
    src = _source(tmp_path, ROWS)
    a, b = _import(tmp_path, src, "near-gold-a"), _import(tmp_path, src, "near-gold-b")
    assert (a / "letter.jsonl").read_bytes() == (b / "letter.jsonl").read_bytes()


def test_a_value_longer_than_the_cap_is_flagged_on_the_row(tmp_path: Path) -> None:
    value = "Very Long Registered Entity Name Of Many Words Incorporated"
    src = _source(tmp_path, [_row("D1", value, [_with_value("middle", value)])])
    (span,) = _spans(_import(tmp_path, src))
    assert span["value_exceeds_cap"] is True and span["full_span"]["value"] == "exceeds_cap"


def test_resolution_does_not_read_through_the_pointer(tmp_path: Path) -> None:
    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Hub"})])
    plain = _row("D1", "ACME", ["short"])
    pointed = _row("D1", "ACME", ["short"])
    pointed["labels"]["sender"]["evidence"][0]["full_span"] = {"sha256": "f" * 64, "start": 0, "end": 1}
    docs = []
    for name, row in (("a", plain), ("b", pointed)):
        ng = make_snapshot(tmp_path / name, "near_gold", [row])
        doc = load_label_set([hub, ng], profile(), strict=False).document("D1")
        assert doc is not None
        docs.append({f: (v.value, v.tier) for f, v in doc.fields.items()})
    assert docs[0] == docs[1]


# --- the check --------------------------------------------------------------------------------


def test_the_check_rederives_every_concise_excerpt(tmp_path: Path) -> None:
    src = _source(tmp_path, ROWS)
    snap = _import(tmp_path, src)
    result = check_full_spans(snap, tmp_path / "sandbox")
    assert result == {"pointers": 2, "agree": 2, "problems": []}
    runner = CliRunner()
    ok = runner.invoke(
        app, ["check-full-spans", "--snapshot", str(snap), "--source-root", str(tmp_path / "sandbox")]
    )
    assert ok.exit_code == 0 and "agree 2" in ok.output


def test_the_check_refuses_a_source_at_another_commit(tmp_path: Path) -> None:
    src = _source(tmp_path, ROWS)
    snap = _import(tmp_path, src)
    (src / "letter.jsonl").write_bytes((src / "letter.jsonl").read_bytes() + b"\n")
    result = check_full_spans(snap, tmp_path / "sandbox")
    assert result["agree"] == 0 and {p["kind"] for p in result["problems"]} == {"source_file_not_pinned"}
    bad = CliRunner().invoke(
        app, ["check-full-spans", "--snapshot", str(snap), "--source-root", str(tmp_path / "sandbox")]
    )
    assert bad.exit_code == 1


@pytest.mark.parametrize(
    ("edit", "kind"),
    [
        ({"sha256": "f" * 64}, "sha256_differs"),
        ({"chars": 1}, "length_differs"),
        ({"start": 1}, "offsets_do_not_reproduce_text"),
        ({"line": 2}, "line_holds_another_document"),
        ({"doc_id": "D9"}, "pointer_names_another_document"),
        ({"evidence_index": 5}, "no_such_evidence_item"),
        ({"value": "partial"}, "window_not_rederived"),
    ],
)
def test_a_pointer_that_disagrees_is_named(tmp_path: Path, edit: dict[str, Any], kind: str) -> None:
    from mailroom_labels.importers.excerpts import _check_pointer

    full = _with_value("middle")
    src_rows = {1: _row("D1", "ACME HOLDINGS", [full]), 2: _row("D2", "x", ["x"])}
    w = window_excerpt(full, "ACME HOLDINGS", CAP, MARK)
    pointer = {
        "path": "p", "doc_id": "D1", "line": 1, "field": "sender", "evidence_index": 0,
        "sha256": sha256(full.encode()).hexdigest(), "chars": len(full),
        "start": w.start, "end": w.end, "value": w.status,
    }  # fmt: skip
    span, label, row = {"text": w.text}, {"value": "ACME HOLDINGS"}, {"doc_id": "D1"}
    assert _check_pointer(pointer, span, label, row, lambda _: src_rows, MARK, CAP) is None
    assert _check_pointer({**pointer, **edit}, span, label, row, lambda _: src_rows, MARK, CAP) == kind
