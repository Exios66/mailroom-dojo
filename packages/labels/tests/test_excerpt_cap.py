"""Evidence excerpt cap of the overlay importer (owner ruling on the near-gold re-import): an
evidence excerpt longer than the configured cap is cut at a word boundary with a marker, a
label value never is, and the manifest records the cap and counts only."""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

from mailroom_labels.errors import ConfigError
from mailroom_labels.importers import build_near_gold
from mailroom_labels.importers.overlay import ExcerptPolicy, load_excerpt_policy, shorten_excerpt
from mailroom_labels.snapshot import load_snapshot

ROOT = Path(__file__).resolve().parents[3]
COMMITTED_POLICY = ROOT / "config/clients/mailroom-dataset/overlay-import.yaml"
MARK = "…"


def test_text_at_the_cap_is_unchanged() -> None:
    text = "word " * 47 + "abcd"  # 239 characters
    text += "e"  # exactly 240
    assert len(text) == 240
    assert shorten_excerpt(text, 240, MARK) == text


def test_one_over_the_cap_is_cut_at_a_word_boundary_with_the_marker() -> None:
    text = "alpha beta gamma delta"  # 22
    out = shorten_excerpt(text, 21, MARK)
    assert out == "alpha beta gamma" + MARK
    assert len(out) <= 21


def test_a_word_longer_than_the_cap_is_cut_inside_it() -> None:
    out = shorten_excerpt("x" * 50, 10, MARK)
    assert out == "x" * 9 + MARK and len(out) == 10


def test_a_multibyte_character_at_the_cut_stays_whole() -> None:
    text = "ééééé ééééé ééééé"  # two-byte characters around every cut
    out = shorten_excerpt(text, 12, MARK)
    assert out == "ééééé ééééé" + MARK
    out.encode("utf-8")  # whole characters only
    emoji = "a" * 8 + "\U0001f600" * 4  # four-byte characters at the cut
    cut = shorten_excerpt(emoji, 10, MARK)
    assert cut == "a" * 8 + "\U0001f600" + MARK and len(cut) == 10


@settings(max_examples=200, deadline=None)
@given(text=st.text(max_size=400), cap=st.integers(min_value=2, max_value=300))
def test_the_cut_is_deterministic_bounded_and_a_prefix(text: str, cap: int) -> None:
    out = shorten_excerpt(text, cap, MARK)
    assert out == shorten_excerpt(text, cap, MARK)
    assert len(out) <= cap or out == text
    if len(text) <= cap:
        assert out == text
    else:
        assert out.endswith(MARK) and text.startswith(out[: -len(MARK)])


@pytest.mark.parametrize(
    ("raw", "problem"),
    [
        ({"schema": "x", "evidence_excerpt_max_chars": 240, "ellipsis": MARK}, "schema"),
        (
            {
                "schema": "mailroom-labels/overlay-import/v1",
                "evidence_excerpt_max_chars": 1,
                "ellipsis": MARK,
            },
            "max",
        ),
        (
            {
                "schema": "mailroom-labels/overlay-import/v1",
                "evidence_excerpt_max_chars": True,
                "ellipsis": MARK,
            },
            "max",
        ),
        (
            {
                "schema": "mailroom-labels/overlay-import/v1",
                "evidence_excerpt_max_chars": 240,
                "ellipsis": "",
            },
            "ellipsis",
        ),
        ({"schema": "mailroom-labels/overlay-import/v1", "evidence_excerpt_max_chars": 240}, "keys"),
    ],
)
def test_the_policy_loader_refuses_a_bad_file(tmp_path: Path, raw: dict[str, Any], problem: str) -> None:
    path = tmp_path / "overlay-import.yaml"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ConfigError, match=problem):
        load_excerpt_policy(path)


def test_the_committed_policy_caps_at_240() -> None:
    policy = load_excerpt_policy(COMMITTED_POLICY)
    assert (policy.max_chars, policy.marker) == (240, MARK)
    assert policy.sha256 == sha256(COMMITTED_POLICY.read_bytes()).hexdigest()


def _overlay(tmp_path: Path, rows: list[dict[str, Any]]) -> Path:
    src = tmp_path / "src"
    src.mkdir()
    data = "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows).encode()
    (src / "letter.jsonl").write_bytes(data)
    (src / "MANIFEST.json").write_text(
        json.dumps(
            {"schema": "mailroom-interim-labels/v1", "files": {"letter.jsonl": sha256(data).hexdigest()}}
        )
    )
    return src


def _row(doc: str, value: Any, excerpts: list[str]) -> dict[str, Any]:
    return {
        "doc_class": "letter",
        "doc_id": doc,
        "doc_sha256": "a" * 16,
        "doc_subclass": "email",
        "labels": {
            "sender": {
                "basis": "near_gold:two_pass_agree",
                "evidence": [{"start": 0, "end": len(e), "text": e} for e in excerpts],
                "presence": "populated",
                "status": "gap_fill",
                "use_as_truth": False,
                "value": value,
            }
        },
    }


def test_the_import_cuts_excerpts_never_values_and_records_counts(tmp_path: Path) -> None:
    long_value = "v " * 300  # a long free-text value stays whole
    long_excerpt = "e " * 200  # 400 characters
    src = _overlay(tmp_path, [_row("D1", long_value, [long_excerpt, "short"]), _row("D2", "x", ["ok"])])
    policy = ExcerptPolicy(max_chars=20, marker=MARK, sha256="0" * 64, name="overlay-import.yaml")

    def build(out: str) -> Path:
        build_near_gold(
            tmp_path / out,
            source_dir=src,
            source_path="data/x",
            repository="r",
            commit="1" * 40,
            excerpt_policy=policy,
        )
        return tmp_path / out

    first, second = build("near-gold-a"), build("near-gold-b")
    assert (first / "letter.jsonl").read_bytes() == (second / "letter.jsonl").read_bytes()
    rows = [json.loads(line) for line in (first / "letter.jsonl").read_text().splitlines()]
    d1 = rows[0]["labels"]["sender"]
    assert d1["value"] == long_value
    assert [e["text"] for e in d1["evidence"]] == ["e e e e e e e e e e" + MARK, "short"]
    assert [(e["start"], e["end"]) for e in d1["evidence"]][0] == (0, 400)  # offsets name the full span
    excerpts = load_snapshot(first).manifest.source["excerpts"]
    assert {k: excerpts[k] for k in excerpts if k not in ("authority", "window")} == {
        "policy": {"name": "overlay-import.yaml", "sha256": "0" * 64},
        "max_chars": 20,
        "marker": MARK,
        "excerpts": 3,
        "shortened": 1,
        "chars_before": 400 + 5 + 2,
        "chars_after": len("e e e e e e e e e e" + MARK) + 5 + 2,
        "shortened_by_value": {  # the value is not in the excerpt: the head cut, not centred
            "value_inside": 0,
            "value_partial": 0,
            "value_not_found": 1,
            "value_no_value": 0,
            "value_exceeds_cap": 0,
        },
    }
    assert "evidence of record" in excerpts["authority"]


def test_without_a_policy_the_import_copies_excerpts_unchanged(tmp_path: Path) -> None:
    src = _overlay(tmp_path, [_row("D1", "x", ["e " * 200])])
    build_near_gold(
        tmp_path / "near-gold-a", source_dir=src, source_path="data/x", repository="r", commit="1" * 40
    )
    row = json.loads((tmp_path / "near-gold-a/letter.jsonl").read_text())
    assert row["labels"]["sender"]["evidence"][0]["text"] == "e " * 200
    assert "excerpts" not in load_snapshot(tmp_path / "near-gold-a").manifest.source


def test_the_committed_near_gold_r3_excerpts_are_capped() -> None:
    snap = ROOT / "labels/near-gold-2026-11-30-r4"
    longest = 0
    for path in snap.glob("*.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            for label in json.loads(line)["labels"].values():
                for span in label.get("evidence") or []:
                    longest = max(longest, len(span["text"]))
    assert longest <= 240
    recorded = load_snapshot(snap).manifest.source["excerpts"]
    assert recorded["max_chars"] == 240 and recorded["chars_after"] < recorded["chars_before"]


def test_every_shortened_r3_excerpt_carries_a_pointer_and_the_counts_add_up() -> None:
    snap = ROOT / "labels/near-gold-2026-11-30-r4"
    statuses: dict[str, int] = {}
    unpointed_long = 0
    for path in snap.glob("*.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            for label in json.loads(line)["labels"].values():
                for span in label.get("evidence") or []:
                    pointer = span.get("full_span")
                    if pointer is None:
                        unpointed_long += len(span["text"]) >= 240 and span["text"].endswith(MARK)
                        continue
                    assert pointer["commit"] == "df4dfd1abdf40df875454a04371a83ac3d35a831"
                    assert bool(span.get("value_exceeds_cap")) == (pointer["value"] == "exceeds_cap")
                    statuses[pointer["value"]] = statuses.get(pointer["value"], 0) + 1
    recorded = load_snapshot(snap).manifest.source["excerpts"]
    assert unpointed_long == 0
    assert sum(statuses.values()) == recorded["shortened"] == 646
    assert {f"value_{k}": v for k, v in statuses.items()} == {
        k: v for k, v in recorded["shortened_by_value"].items() if v
    }
    # The sandbox at the source commit holds the full excerpts (each full_span names it); no
    # pointer into this repository's branch history, which a squash merge would drop.
    assert "full_excerpts_also_at" not in recorded
