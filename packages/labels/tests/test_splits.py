"""Split assignments (core extraction schema plan, step 0.2): the import, the loader's manifest
checks, each refusal naming its document, row-order independence, and the committed split."""

from __future__ import annotations

import json
import shutil
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from typer.testing import CliRunner

from mailroom_labels.cli import app
from mailroom_labels.errors import ConfigError
from mailroom_labels.importers.common import ImportRefused
from mailroom_labels.layers import corpus_index, read_layers
from mailroom_labels.models import CorpusEntry
from mailroom_labels.snapshot import load_snapshot
from mailroom_labels.splits import build_splits, load_splits

ROOT = Path(__file__).resolve().parents[3]
COMMITTED = ROOT / "config/clients/mailroom-dataset/splits/runbook-v2"
HUB = ROOT / "labels/hub-ccd040f6"
COMMIT = "1" * 40
INDEX_REF = {"snapshot_id": "hub-x", "manifest_hash": "a" * 64, "revision": "b" * 40}

#: A synthetic corpus: four letters and two filings.
DOCS = {"D1": "letter", "D2": "letter", "D3": "letter", "D4": "letter", "F1": "filing", "F2": "filing"}
SETS = {"D1": "dev", "D2": "dev", "D3": "heldout", "D4": "pool", "F1": "dev", "F2": "heldout"}


def _index(docs: dict[str, str] = DOCS) -> dict[str, CorpusEntry]:
    return {d: CorpusEntry(document_id=d, doc_class=c, subclass="s") for d, c in docs.items()}


def _line(doc: str, set_name: str, cls: str, **extra: Any) -> str:
    return json.dumps(
        {"id": doc, "set": set_name, "doc_class": cls, "subclass": "s", **extra}, sort_keys=True
    )


def _lines(sets: dict[str, str] = SETS, docs: dict[str, str] = DOCS) -> list[str]:
    return [_line(d, s, docs.get(d, "letter")) for d, s in sets.items()]


def _source(
    tmp_path: Path,
    lines: list[str],
    sizes: dict[str, int] | None = None,
    retired: dict[str, list[str]] | None = None,
    retired_count: dict[str, int] | None = None,
) -> tuple[Path, Path]:
    """A source split; ``retired`` writes ``<set>-retired.ids`` files (with a comment header)
    listed in the source manifest's ``files`` and ``retired`` counts (``retired_count`` overrides
    a count)."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    data = ("\n".join(lines) + "\n").encode("utf-8")
    src = tmp_path / "assignments.jsonl"
    src.write_bytes(data)
    if sizes is None:
        sizes = {}
        for line in lines:
            try:
                name = json.loads(line)["set"]
            except (ValueError, KeyError, TypeError):
                continue
            sizes[name] = sizes.get(name, 0) + 1
    manifest: dict[str, Any] = {
        "dataset": {"revision": "c" * 40, "rows": len(lines)},
        "files": {"assignments.jsonl": sha256(data).hexdigest()},
        "schema": "example.split/v1",
        "seed": 7,
        "sizes": sizes,
    }
    if retired:
        manifest["retired"] = {}
        for set_name, ids in retired.items():
            ids_data = ("# spent by a tuning decision\n" + "".join(f"{d}\n" for d in ids)).encode()
            (tmp_path / f"{set_name}-retired.ids").write_bytes(ids_data)
            manifest["files"][f"{set_name}-retired.ids"] = sha256(ids_data).hexdigest()
            manifest["retired"][set_name] = (retired_count or {}).get(set_name, len(ids))
    man = tmp_path / "manifest.json"
    man.write_text(json.dumps(manifest), encoding="utf-8")
    return src, man


def _build(tmp_path: Path, lines: list[str], index: dict[str, CorpusEntry] | None = None, **kw: Any) -> Path:
    src, man = _source(
        tmp_path / "src", lines, kw.pop("sizes", None), kw.pop("retired", None), kw.pop("retired_count", None)
    )
    out = tmp_path / "splits" / "example-v1"
    build_splits(
        out,
        source_file=src,
        source_manifest=man,
        source_path="config/splits/example",
        repository="example/sandbox",
        commit=COMMIT,
        index=_index() if index is None else index,
        index_ref=INDEX_REF,
    )
    return out


# --- the import and a clean load --------------------------------------------------------------


def test_a_clean_split_loads_and_records_its_provenance(tmp_path: Path) -> None:
    out = _build(tmp_path, _lines())
    split = load_splits(out, _index())
    assert split.counts() == {"dev": 3, "heldout": 2, "pool": 1}
    assert split.set_of("F2") == "heldout" and split.set_of("nope") is None
    assert split.document_ids("dev") == ("D1", "D2", "F1")
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["source"]["commit"] == COMMIT and manifest["seed"] == 7
    assert manifest["dataset_revisions"] == {"drawn_on": "c" * 40, "index": INDEX_REF}
    assert manifest["index_check"]["result"] == "pass" and manifest["index_check"]["class_disagreements"] == 0
    assert (out / "assignments.jsonl").read_bytes() == (tmp_path / "src/assignments.jsonl").read_bytes()
    assert sorted(p.name for p in out.iterdir()) == ["assignments.jsonl", "manifest.json"]


def test_a_rebuild_is_byte_identical(tmp_path: Path) -> None:
    first = _build(tmp_path / "a", _lines())
    second = _build(tmp_path / "b", _lines())
    for name in ("assignments.jsonl", "manifest.json"):
        assert (first / name).read_bytes() == (second / name).read_bytes()


# --- refusals at import time, each naming its document ------------------------------------------


_KNOWN_SIZES = {"dev": 3, "heldout": 1, "pool": 1}


@pytest.mark.parametrize(
    ("lines", "sizes", "message"),
    [
        (_lines() + [_line("D1", "dev", "letter")], None, "D1 (line 7): assigned twice"),
        ([*_lines()[:-1], _line("F2", "train", "filing")], _KNOWN_SIZES, "F2 (line 6): unknown set 'train'"),
        (_lines() + [_line("X9", "dev", "letter")], None, "X9: not in the corpus index"),
        (
            [*_lines()[:-1], _line("F2", "heldout", "letter")],
            None,
            "F2: class 'letter' disagrees with the index",
        ),
        (_lines()[:-1], None, "F2: in the corpus index but has no set"),
        ([*_lines(), "not json"], None, "line 7: not a JSON object"),
        ([*_lines(), json.dumps({"set": "dev", "doc_class": "letter"})], None, "line 7: no document id"),
    ],
    ids=[
        "duplicate",
        "unknown_set",
        "outside_index",
        "class_disagrees",
        "index_doc_missing",
        "bad_line",
        "no_id",
    ],
)
def test_the_import_refuses_naming_the_document(
    tmp_path: Path, lines: list[str], sizes: dict[str, int] | None, message: str
) -> None:
    with pytest.raises(ImportRefused) as info:
        _build(tmp_path, lines, sizes=sizes)
    assert message in str(info.value)
    assert not (tmp_path / "splits" / "example-v1").exists()


def test_the_import_refuses_a_file_that_is_not_the_one_its_manifest_lists(tmp_path: Path) -> None:
    src, man = _source(tmp_path / "src", _lines())
    src.write_bytes(src.read_bytes() + b"\n")
    with pytest.raises(ImportRefused, match="is not the one the source manifest lists"):
        build_splits(
            tmp_path / "out",
            source_file=src,
            source_manifest=man,
            source_path="p",
            repository="r",
            commit=COMMIT,
            index=_index(),
            index_ref=INDEX_REF,
        )


def test_the_import_refuses_set_sizes_that_differ_from_the_source_manifest(tmp_path: Path) -> None:
    with pytest.raises(ImportRefused, match="set 'dev' holds 3 documents, the source manifest says 4"):
        _build(tmp_path, _lines(), sizes={"dev": 4, "heldout": 2, "pool": 1})


@pytest.mark.parametrize("bad", ["../evil", "a/b", ".hidden", "a\\b", ""])
def test_the_import_refuses_a_set_name_that_is_not_a_safe_file_name(tmp_path: Path, bad: str) -> None:
    sizes = {"dev": 3, "heldout": 2, "pool": 1, bad: 0}
    with pytest.raises(ImportRefused, match="not a set name"):
        _build(tmp_path, _lines(), sizes=sizes)
    assert not (tmp_path / "splits").exists()


# --- refusals at load time: the manifest, as for snapshots ---------------------------------------


def _loaded_copy(tmp_path: Path) -> Path:
    return _build(tmp_path, _lines())


def test_load_refuses_a_changed_file(tmp_path: Path) -> None:
    out = _loaded_copy(tmp_path)
    path = out / "assignments.jsonl"
    path.write_bytes(path.read_bytes().replace(b'"dev"', b'"pool"', 1))
    with pytest.raises(ConfigError, match="sha256 is"):
        load_splits(out)


def test_load_refuses_a_missing_file(tmp_path: Path) -> None:
    out = _loaded_copy(tmp_path)
    (out / "assignments.jsonl").unlink()
    with pytest.raises(ConfigError, match="missing or unreadable"):
        load_splits(out)


def test_load_refuses_an_extra_file(tmp_path: Path) -> None:
    out = _loaded_copy(tmp_path)
    (out / "dev.ids").write_text("D1\n")
    with pytest.raises(ConfigError, match="file not in the manifest: dev.ids"):
        load_splits(out)


def test_load_refuses_an_edited_manifest(tmp_path: Path) -> None:
    out = _loaded_copy(tmp_path)
    manifest = json.loads((out / "manifest.json").read_text())
    manifest["seed"] = 8
    (out / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ConfigError, match="manifest_hash does not match"):
        load_splits(out)


def test_load_against_an_index_refuses_a_document_with_no_set(tmp_path: Path) -> None:
    out = _loaded_copy(tmp_path)
    load_splits(out, _index())
    with pytest.raises(ConfigError) as info:
        load_splits(out, _index({**DOCS, "N1": "letter"}))
    assert info.value.problems == ["N1: in the corpus index but has no set"]


def test_load_refuses_a_retired_list_outside_the_split_folder(tmp_path: Path) -> None:
    """A re-hashed manifest whose set name climbs out of the folder is refused before any read."""
    out = _loaded_copy(tmp_path)
    outside = tmp_path / "splits" / "evil-retired.ids"
    outside.write_text("D1\n")
    manifest = json.loads((out / "manifest.json").read_text())
    manifest["sets"]["../evil"] = 0
    manifest["retired"]["../evil"] = {
        "path": "../evil-retired.ids",
        "sha256": sha256(outside.read_bytes()).hexdigest(),
        "count": 1,
    }
    from mailroom_labels.splits import _manifest_hash

    manifest["manifest_hash"] = _manifest_hash(manifest)
    (out / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ConfigError, match="not a set name"):
        load_splits(out)


def test_load_refuses_a_duplicate_even_when_the_manifest_matches(tmp_path: Path) -> None:
    """A split written by hand with a valid manifest is still checked row by row."""
    out = _loaded_copy(tmp_path)
    data = (out / "assignments.jsonl").read_bytes() + (_line("D1", "pool", "letter") + "\n").encode()
    manifest = json.loads((out / "manifest.json").read_text())
    manifest["file"].update(sha256=sha256(data).hexdigest(), rows=7, bytes=len(data))
    manifest["sets"]["pool"] = 2
    from mailroom_labels.splits import _manifest_hash

    manifest["manifest_hash"] = _manifest_hash(manifest)
    (out / "assignments.jsonl").write_bytes(data)
    (out / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ConfigError) as info:
        load_splits(out)
    assert any(p.startswith("D1 (line 7): assigned twice") for p in info.value.problems)


# --- property: the mapping does not depend on row order ------------------------------------------


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(order=st.permutations(list(SETS)))
def test_the_loaded_mapping_does_not_depend_on_row_order(tmp_path: Path, order: list[str]) -> None:
    where = tmp_path / "-".join(order)
    shutil.rmtree(where, ignore_errors=True)
    out = _build(where, [_line(d, SETS[d], DOCS[d]) for d in order])
    assert load_splits(out, _index()).assignments() == dict(sorted(SETS.items()))


# --- the CLI and the committed split ---------------------------------------------------------------


def test_the_cli_writes_and_checks(tmp_path: Path) -> None:
    hub = read_layers([load_snapshot(HUB)])
    docs = {e.document_id: e.doc_class for e in hub.corpus}
    first = sorted(docs)[:3]
    index_lines = [_line(d, "dev", docs[d]) for d in sorted(docs)]
    src, man = _source(tmp_path / "src", index_lines)
    out = tmp_path / "splits" / "example-v1"
    args = [
        "import-splits",
        "--out",
        str(out),
        "--source-file",
        str(src),
        "--source-manifest",
        str(man),
        "--source-path",
        "config/splits/example",
        "--repository",
        "example/sandbox",
        "--commit",
        COMMIT,
        "--index",
        str(HUB),
    ]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    assert load_splits(out, corpus_index(hub.corpus)).document_ids("dev")[:3] == tuple(first)
    assert CliRunner().invoke(app, [*args, "--check"]).exit_code == 0
    (out / "manifest.json").write_text("{}")
    assert CliRunner().invoke(app, [*args, "--check"]).exit_code == 1


def test_the_committed_split_covers_the_index_once() -> None:
    hub = read_layers([load_snapshot(HUB)])
    split = load_splits(COMMITTED, corpus_index(hub.corpus))
    assert split.counts() == {"calibration": 1000, "dev": 900, "heldout": 1000, "pool": 402}
    manifest = json.loads((COMMITTED / "manifest.json").read_text())
    assert manifest["source"]["commit"] == "df4dfd1abdf40df875454a04371a83ac3d35a831"
    assert manifest["source"]["file"]["sha256"] == (
        "9fa6fa5b4c573656f09974b60b751450100c73c671ba5d69c8debaf67c7e6d9b"
    )
    assert manifest["dataset_revisions"]["drawn_on"] == "ff4ca546d4346991628c2616ae014afc15e9fe04"
    assert manifest["dataset_revisions"]["index"]["revision"] == "ccd040f6a1b6b414bdefd161cdc622b68f6dacf8"
    assert manifest["seed"] == 20261118 and manifest["index_check"]["result"] == "pass"
    assert split.manifest_hash == "4c48481a551f728e1dbe1ad60e401ac1c96a4f3184e73abc342d045dafa80f13"


# --- retired members (the sandbox's <set>-retired.ids) ------------------------------------------


def test_retired_members_keep_their_set_and_are_marked(tmp_path: Path) -> None:
    out = _build(tmp_path, _lines(), retired={"heldout": ["F2"]})
    split = load_splits(out, _index())
    assert split.set_of("F2") == "heldout" and split.counts()["heldout"] == 2
    assert split.is_retired("F2") and not split.is_retired("D3") and not split.is_retired("nope")
    assert split.retired() == {"heldout": ("F2",)}
    manifest = json.loads((out / "manifest.json").read_text())
    data = (tmp_path / "src/heldout-retired.ids").read_bytes()
    assert manifest["retired"] == {
        "heldout": {"path": "heldout-retired.ids", "sha256": sha256(data).hexdigest(), "count": 1}
    }
    assert (out / "heldout-retired.ids").read_bytes() == data  # a byte copy, header kept


def test_a_split_without_retired_members_says_so(tmp_path: Path) -> None:
    split = load_splits(_build(tmp_path, _lines()))
    assert split.retired() == {} and not split.is_retired("F2")
    assert json.loads((tmp_path / "splits/example-v1/manifest.json").read_text())["retired"] == {}


@pytest.mark.parametrize(
    ("retired", "count", "message"),
    [
        ({"heldout": ["D1"]}, None, "D1: retired from 'heldout' but assigned to 'dev'"),
        ({"heldout": ["F2"]}, {"heldout": 2}, "heldout-retired.ids: 1 ids, the source manifest says 2"),
    ],
    ids=["outside_its_set", "count"],
)
def test_the_import_refuses_a_bad_retired_list(
    tmp_path: Path, retired: dict[str, list[str]], count: dict[str, int] | None, message: str
) -> None:
    with pytest.raises(ImportRefused, match=message):
        _build(tmp_path, _lines(), retired=retired, retired_count=count)


def test_the_import_refuses_a_retired_file_its_manifest_does_not_list(tmp_path: Path) -> None:
    src, man = _source(tmp_path / "src", _lines(), retired={"heldout": ["F2"]})
    (tmp_path / "src/heldout-retired.ids").write_text("F2\nD3\n")
    with pytest.raises(ImportRefused, match="heldout-retired.ids: sha256"):
        build_splits(
            tmp_path / "out",
            source_file=src,
            source_manifest=man,
            source_path="config/splits/example",
            repository="example/sandbox",
            commit=COMMIT,
            index=_index(),
            index_ref=INDEX_REF,
        )


def test_load_refuses_a_changed_retired_list(tmp_path: Path) -> None:
    out = _build(tmp_path, _lines(), retired={"heldout": ["F2"]})
    (out / "heldout-retired.ids").write_text("F2\nD3\n")
    with pytest.raises(ConfigError, match="heldout-retired.ids"):
        load_splits(out)


def test_load_refuses_a_missing_retired_list(tmp_path: Path) -> None:
    out = _build(tmp_path, _lines(), retired={"heldout": ["F2"]})
    (out / "heldout-retired.ids").unlink()
    with pytest.raises(ConfigError, match="heldout-retired.ids"):
        load_splits(out)


def test_the_committed_split_carries_the_ten_retired_heldout_documents() -> None:
    split = load_splits(COMMITTED)
    retired = split.retired()
    assert list(retired) == ["heldout"] and len(retired["heldout"]) == 10
    assert all(split.set_of(d) == "heldout" and split.is_retired(d) for d in retired["heldout"])
    assert json.loads((COMMITTED / "manifest.json").read_text())["source"]["commit"].startswith("df4dfd1")
