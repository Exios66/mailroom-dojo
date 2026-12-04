"""Split assignments: which experiment set (for example ``pool``, ``calibration``, ``dev``,
``heldout``) each document of the corpus belongs to, as committed data with provenance.

A split directory (``config/clients/<client>/splits/<split_id>/``) holds:

- ``assignments.jsonl``: a byte copy of the source file, one JSON object per document with at
  least ``id`` (the document id), ``set`` and ``doc_class``; other keys are kept as given;
- ``<set>-retired.ids`` for each set with retired members: a byte copy of the source's list
  of spent members (one id per line, ``#`` comments allowed). A retired document keeps its
  assignment (the split still rebuilds from its seed) but leaves its set's draw: a tuning
  decision already read it (the sandbox retired 10 exposed held-out documents this way);
- ``manifest.json``: the file's sha256, rows and bytes; the set names and their sizes; the
  seed and row schema the source declares; ``retired`` (per set: the list's file name, sha256
  and count; ``{}`` when none); where the files came from (repository, commit, path, the
  source file's and the source manifest's sha256); both dataset revisions (the one the split
  was drawn on, and the corpus index it was checked against); the result of that check; and
  ``manifest_hash`` (``hash_obj`` of every other key).

``load_splits(directory, index)`` verifies the manifest first, as snapshots do (a missing,
extra or changed file is refused), then parses every row and, given the corpus index, checks
that every indexed document has exactly one set. Every problem is collected and raised in one
``ConfigError`` naming the document it is about: a duplicate id, an unknown set name, an id
outside the index, a class that disagrees with the index, an indexed document with no set.
``build_splits`` (the ``mailroom-labels import-splits`` command) copies the source file once,
refusing it (``ImportRefused``) when its sha256 is not the one its source manifest lists, a
set's row count is not the size the source manifest states, or the index check fails; and
copies each retired list the source manifest counts (``retired: {set: n}``), refusing one
whose sha256 is not listed, whose count differs, or that names a document of another set.

No set name, class or field is fixed here: the set names come from the source manifest.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType
from typing import Any

from mailroom_labels.errors import ConfigError
from mailroom_labels.importers.common import ImportRefused, builder_name, loads_source
from mailroom_labels.models import CorpusEntry
from mailroom_record.hashing import hash_obj

__all__ = [
    "ASSIGNMENTS_FILE",
    "MANIFEST_FILE",
    "RETIRED_SUFFIX",
    "SPLITS_MANIFEST_SCHEMA",
    "SplitAssignments",
    "build_splits",
    "check_against_index",
    "load_splits",
    "parse_assignments",
]

SPLITS_MANIFEST_SCHEMA = "mailroom-labels/splits/v2"
#: The file name suffix of a set's retired list (the sandbox's ``<set>-retired.ids``), and of
#: the bucket the field evidence report counts retired members under.
RETIRED_SUFFIX = "-retired"
ASSIGNMENTS_FILE = "assignments.jsonl"
MANIFEST_FILE = "manifest.json"
_HEX40 = re.compile(r"^[0-9a-f]{40}\Z")
#: A set name becomes part of a file name (``<set>-retired.ids``), so it is a plain word.
_SET_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]*\Z")
_HEX64 = re.compile(r"^[0-9a-f]{64}\Z")


@dataclass(frozen=True)
class SplitAssignments:
    """A verified split: ``set_of(document_id)``, ``counts()``, ``document_ids(set_name)``,
    ``is_retired(document_id)`` and ``retired()``."""

    split_id: str
    manifest_hash: str
    sets: tuple[str, ...]
    _by_id: Mapping[str, str] = field(repr=False)
    #: ``{document_id: set}`` of the retired members (still in ``_by_id`` under that set).
    _retired: Mapping[str, str] = field(default_factory=dict, repr=False)

    def is_retired(self, document_id: str) -> bool:
        """True when the document is a retired member of its set (see the module docstring)."""
        return document_id in self._retired

    def retired(self) -> dict[str, tuple[str, ...]]:
        """``{set: sorted retired ids}`` for each set with retired members."""
        out: dict[str, list[str]] = {}
        for doc, set_name in sorted(self._retired.items()):
            out.setdefault(set_name, []).append(doc)
        return {name: tuple(ids) for name, ids in sorted(out.items())}

    def set_of(self, document_id: str) -> str | None:
        """The set of a document, or None when the split does not name it."""
        return self._by_id.get(document_id)

    def assignments(self) -> dict[str, str]:
        """A copy of ``{document_id: set}``, sorted by id."""
        return dict(sorted(self._by_id.items()))

    def counts(self) -> dict[str, int]:
        """Documents per set, every set named (sorted by set name)."""
        counted = Counter(self._by_id.values())
        return {name: counted.get(name, 0) for name in sorted(self.sets)}

    def document_ids(self, set_name: str) -> tuple[str, ...]:
        """The sorted ids of one set."""
        return tuple(sorted(d for d, s in self._by_id.items() if s == set_name))

    # A read-only view does not pickle: ``__getstate__`` hands out plain dicts and
    # ``__setstate__`` wraps them in read-only views again (as ``DocumentLabels`` does), so a
    # split copies, deep-copies and pickles.
    def __getstate__(self) -> dict[str, Any]:
        state = dict(self.__dict__)
        for name in _SPLIT_READ_ONLY:
            state[name] = dict(state[name])
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        for name, value in state.items():
            frozen = MappingProxyType(dict(value)) if name in _SPLIT_READ_ONLY else value
            object.__setattr__(self, name, frozen)


_SPLIT_READ_ONLY = ("_by_id", "_retired")


@dataclass(frozen=True)
class _Row:
    set: str
    doc_class: str
    subclass: str | None


def parse_assignments(
    data: bytes, sets: tuple[str, ...] | frozenset[str]
) -> tuple[dict[str, _Row], list[str]]:
    """Every row of an assignments file, and every problem: a line that is not a strict JSON
    object, an ``id``, ``set`` or ``doc_class`` that is missing or not text, a set not in
    ``sets``, an id given twice. Each problem names its line and, when known, the document."""
    rows: dict[str, _Row] = {}
    problems: list[str] = []
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        return {}, [f"not UTF-8: {exc}"]
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            problems.append(f"line {number}: blank line")
            continue
        try:
            row = loads_source(line)
        except (ValueError, RecursionError) as exc:
            problems.append(f"line {number}: not a JSON object ({exc.__class__.__name__})")
            continue
        if not isinstance(row, dict):
            problems.append(f"line {number}: not a JSON object")
            continue
        doc, name, cls = row.get("id"), row.get("set"), row.get("doc_class")
        if not isinstance(doc, str) or not doc:
            problems.append(f"line {number}: no document id")
            continue
        if not isinstance(name, str) or not isinstance(cls, str):
            problems.append(f"{doc} (line {number}): set and doc_class must be text")
            continue
        if name not in sets:
            problems.append(f"{doc} (line {number}): unknown set {name!r} (sets: {', '.join(sorted(sets))})")
        if doc in rows:
            problems.append(f"{doc} (line {number}): assigned twice")
            continue
        sub = row.get("subclass")
        rows[doc] = _Row(set=name, doc_class=cls, subclass=sub if isinstance(sub, str) else None)
    return rows, problems


def parse_id_list(data: bytes) -> tuple[list[str], list[str]]:
    """The ids of a ``.ids`` file (one per line; ``#`` starts a comment; blank lines skipped)
    and its problems (not UTF-8, an id given twice)."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        return [], [f"not UTF-8: {exc}"]
    ids: list[str] = []
    for line in text.splitlines():
        doc = line.split("#", 1)[0].strip()
        if doc:
            ids.append(doc)
    dupes = sorted({d for d in ids if ids.count(d) > 1})
    return ids, [f"{d}: listed twice" for d in dupes]


def _retired_problems(
    name: str, ids: list[str], set_name: str, rows: Mapping[str, _Row], count: int, whose: str
) -> list[str]:
    """A retired list checked against the rows: its count, and every id a member of its set."""
    problems = []
    if len(ids) != count:
        problems.append(f"{name}: {len(ids)} ids, {whose} says {count}")
    for doc in ids:
        if doc not in rows:
            problems.append(f"{doc}: retired from {set_name!r} but not in the split")
        elif rows[doc].set != set_name:
            problems.append(f"{doc}: retired from {set_name!r} but assigned to {rows[doc].set!r}")
    return problems


def check_against_index(
    rows: Mapping[str, _Row], index: Mapping[str, CorpusEntry]
) -> tuple[list[str], dict[str, int]]:
    """Problems of a split against the corpus index (an id outside it, a class that disagrees,
    an indexed document with no set), each naming its document, and the counts recorded in the
    manifest. A subclass that differs from the index is counted, not refused: subclasses are
    revised by review, and the split keeps the one it was drawn with."""
    problems: list[str] = []
    outside = sorted(set(rows) - set(index))
    missing = sorted(set(index) - set(rows))
    problems += [f"{doc}: not in the corpus index" for doc in outside]
    problems += [f"{doc}: in the corpus index but has no set" for doc in missing]
    class_off = subclass_off = 0
    for doc in sorted(set(rows) & set(index)):
        if rows[doc].doc_class != index[doc].doc_class:
            class_off += 1
            problems.append(
                f"{doc}: class {rows[doc].doc_class!r} disagrees with the index ({index[doc].doc_class!r})"
            )
        elif rows[doc].subclass != index[doc].subclass:
            subclass_off += 1
    counts = {
        "index_documents": len(index),
        "assigned_in_index": len(set(rows) & set(index)),
        "outside_index": len(outside),
        "missing_from_split": len(missing),
        "class_disagreements": class_off,
        "subclass_disagreements": subclass_off,
    }
    return problems, counts


def _manifest_hash(manifest: Mapping[str, Any]) -> str:
    return hash_obj({k: v for k, v in manifest.items() if k != "manifest_hash"})


def load_splits(directory: Path | str, index: Mapping[str, CorpusEntry] | None = None) -> SplitAssignments:
    """Load and verify a split directory (see the module docstring); raise ``ConfigError``
    listing every problem. With ``index`` every indexed document must have exactly one set."""
    directory = Path(directory)
    man_path = directory / MANIFEST_FILE
    try:
        manifest = loads_source(man_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise ConfigError(man_path, [f"no readable manifest: {exc.__class__.__name__}: {exc}"]) from exc
    problems = _manifest_problems(manifest)
    if problems:
        raise ConfigError(man_path, problems)
    on_disk = sorted(p.name for p in directory.iterdir()) if directory.is_dir() else []
    retired_files = {spec["path"] for spec in manifest["retired"].values()}
    extra = sorted(set(on_disk) - {MANIFEST_FILE, ASSIGNMENTS_FILE} - retired_files)
    if extra:
        raise ConfigError(directory, [f"file not in the manifest: {name}" for name in extra])
    path = directory / ASSIGNMENTS_FILE
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ConfigError(path, [f"missing or unreadable: {exc.__class__.__name__}"]) from exc
    listed = manifest["file"]
    actual = {"bytes": len(data), "sha256": sha256(data).hexdigest(), "rows": len(data.splitlines())}
    changed = [
        f"{k} is {actual[k]}, the manifest says {listed[k]}"
        for k in ("bytes", "sha256", "rows")
        if actual[k] != listed[k]
    ]
    if changed:
        raise ConfigError(path, changed)
    sets = tuple(manifest["sets"])
    rows, problems = parse_assignments(data, frozenset(sets))
    counted = Counter(r.set for r in rows.values())
    for name, size in manifest["sets"].items():
        if counted.get(name, 0) != size:
            problems.append(f"set {name!r} holds {counted.get(name, 0)} documents, the manifest says {size}")
    retired: dict[str, str] = {}
    for set_name, spec in sorted(manifest["retired"].items()):
        ids_path = directory / spec["path"]
        try:
            ids_data = ids_path.read_bytes()
        except OSError as exc:
            problems.append(f"{spec['path']}: missing or unreadable ({exc.__class__.__name__})")
            continue
        ids_digest = sha256(ids_data).hexdigest()
        if ids_digest != spec["sha256"]:
            problems.append(f"{spec['path']}: sha256 is {ids_digest}, the manifest says {spec['sha256']}")
            continue
        ids, id_problems = parse_id_list(ids_data)
        problems += [f"{spec['path']}: {p}" for p in id_problems]
        problems += _retired_problems(spec["path"], ids, set_name, rows, spec["count"], "the manifest")
        retired.update(dict.fromkeys(ids, set_name))
    if index is not None:
        problems += check_against_index(rows, index)[0]
    if problems:
        raise ConfigError(path, problems)
    return SplitAssignments(
        split_id=manifest["split_id"],
        manifest_hash=manifest["manifest_hash"],
        sets=tuple(sorted(sets)),
        _by_id=MappingProxyType({doc: rows[doc].set for doc in sorted(rows)}),
        _retired=MappingProxyType(dict(sorted(retired.items()))),
    )


_MANIFEST_KEYS = {
    "manifest_schema",
    "split_id",
    "file",
    "row_schema",
    "seed",
    "sets",
    "source",
    "dataset_revisions",
    "index_check",
    "builder",
    "manifest_hash",
    "retired",
}


def _manifest_problems(manifest: Any) -> list[str]:
    if not isinstance(manifest, dict):
        return ["the manifest is not a JSON object"]
    problems = [f"unknown key {k!r}" for k in sorted(set(manifest) - _MANIFEST_KEYS)]
    problems += [f"missing key {k!r}" for k in sorted(_MANIFEST_KEYS - set(manifest))]
    if problems:
        return problems
    if manifest["manifest_schema"] != SPLITS_MANIFEST_SCHEMA:
        problems.append(f"manifest_schema must be {SPLITS_MANIFEST_SCHEMA!r}")
    listed = manifest["file"]
    if not (
        isinstance(listed, dict)
        and listed.get("path") == ASSIGNMENTS_FILE
        and isinstance(listed.get("sha256"), str)
        and isinstance(listed.get("rows"), int)
        and isinstance(listed.get("bytes"), int)
    ):
        problems.append(f"file must be {{path: {ASSIGNMENTS_FILE}, sha256, rows, bytes}}")
    sets = manifest["sets"]
    if not (isinstance(sets, dict) and sets and all(isinstance(v, int) and v >= 0 for v in sets.values())):
        problems.append("sets must map each set name to its size")
    elif unsafe := sorted(repr(n) for n in sets if not _SET_NAME.match(n)):
        problems.append(f"sets names {', '.join(unsafe)}: not a set name")
    retired = manifest["retired"]
    if not (
        isinstance(retired, dict)
        and all(
            isinstance(sets, dict)
            and name in sets
            and isinstance(spec, dict)
            and set(spec) == {"path", "sha256", "count"}
            and spec["path"] == f"{name}{RETIRED_SUFFIX}.ids"
            and isinstance(spec["sha256"], str)
            and isinstance(spec["count"], int)
            and not isinstance(spec["count"], bool)
            for name, spec in retired.items()
        )
    ):
        problems.append(f"retired must map a set to {{path: <set>{RETIRED_SUFFIX}.ids, sha256, count}}")
    if manifest["manifest_hash"] != _manifest_hash(manifest):
        problems.append("manifest_hash does not match the manifest")
    return problems


def build_splits(
    out_dir: Path | str,
    *,
    source_file: Path | str,
    source_manifest: Path | str,
    source_path: str,
    repository: str,
    commit: str,
    index: Mapping[str, CorpusEntry],
    index_ref: Mapping[str, str],
    split_id: str | None = None,
) -> dict[str, Any]:
    """Copy a source assignments file into ``out_dir`` with its manifest (see the module
    docstring). ``source_path`` is the source directory's path inside ``repository`` at
    ``commit`` (never a local path); ``index_ref`` names the corpus index checked against
    (``snapshot_id``, ``manifest_hash``, ``revision``). Refuses (``ImportRefused``, nothing
    written) a source that fails any check. Returns the manifest written."""
    out_dir = Path(out_dir)
    if not _HEX40.match(commit):
        raise ValueError("commit must be the full 40-hex commit")
    data = Path(source_file).read_bytes()
    man_bytes = Path(source_manifest).read_bytes()
    try:
        source = loads_source(man_bytes.decode("utf-8"))
    except (ValueError, RecursionError) as exc:
        raise ImportRefused(f"source manifest is not JSON: {exc}") from exc
    if not isinstance(source, dict):
        raise ImportRefused("source manifest is not a JSON object")
    digest = sha256(data).hexdigest()
    listed = (
        (source.get("files") or {}).get(ASSIGNMENTS_FILE) if isinstance(source.get("files"), dict) else None
    )
    if listed != digest:
        raise ImportRefused(
            f"{ASSIGNMENTS_FILE}: sha256 {digest} is not the one the source manifest lists ({listed})"
        )
    sizes = source.get("sizes")
    if not (isinstance(sizes, dict) and sizes and all(isinstance(v, int) for v in sizes.values())):
        raise ImportRefused("the source manifest states no set sizes")
    unsafe = sorted(repr(n) for n in sizes if not (isinstance(n, str) and _SET_NAME.match(n)))
    if unsafe:
        raise ImportRefused(f"the source manifest names {', '.join(unsafe)}: not a set name")
    drawn_on = (
        (source.get("dataset") or {}).get("revision") if isinstance(source.get("dataset"), dict) else None
    )
    if not (isinstance(drawn_on, str) and _HEX40.match(drawn_on)):
        raise ImportRefused("the source manifest names no 40-hex dataset revision")
    rows, problems = parse_assignments(data, frozenset(sizes))
    counted = Counter(r.set for r in rows.values())
    problems += [
        f"set {name!r} holds {counted.get(name, 0)} documents, the source manifest says {size}"
        for name, size in sorted(sizes.items())
        if counted.get(name, 0) != size
    ]
    index_problems, index_counts = check_against_index(rows, index)
    problems += index_problems
    retired_counts = source.get("retired", {})
    if not (isinstance(retired_counts, dict) and all(isinstance(v, int) for v in retired_counts.values())):
        raise ImportRefused("the source manifest's retired must map a set to a count")
    retired_files: dict[str, bytes] = {}
    retired_specs: dict[str, dict[str, Any]] = {}
    for set_name, count in sorted(retired_counts.items()):
        name = f"{set_name}{RETIRED_SUFFIX}.ids"
        if set_name not in sizes:
            raise ImportRefused(f"{name}: {set_name!r} is not a set of the split")
        ids_path = Path(source_file).parent / name
        try:
            ids_data = ids_path.read_bytes()
        except OSError as exc:
            raise ImportRefused(f"{name}: missing beside the source file ({exc.__class__.__name__})") from exc
        ids_digest = sha256(ids_data).hexdigest()
        if (source.get("files") or {}).get(name) != ids_digest:
            raise ImportRefused(f"{name}: sha256 {ids_digest} is not the one the source manifest lists")
        ids, id_problems = parse_id_list(ids_data)
        problems += [f"{name}: {p}" for p in id_problems]
        problems += _retired_problems(name, ids, set_name, rows, count, "the source manifest")
        retired_files[name] = ids_data
        retired_specs[set_name] = {"path": name, "sha256": ids_digest, "count": len(ids)}
    if problems:
        shown = problems[:20]
        more = f" (and {len(problems) - len(shown)} more)" if len(problems) > len(shown) else ""
        raise ImportRefused("; ".join(shown) + more)
    if not all(isinstance(index_ref.get(k), str) for k in ("snapshot_id", "manifest_hash", "revision")):
        raise ValueError("index_ref needs snapshot_id, manifest_hash and revision")
    if not _HEX64.match(index_ref["manifest_hash"]):
        raise ValueError("index_ref manifest_hash must be 64 hex digits")
    manifest: dict[str, Any] = {
        "manifest_schema": SPLITS_MANIFEST_SCHEMA,
        "split_id": split_id or out_dir.name,
        "file": {
            "path": ASSIGNMENTS_FILE,
            "sha256": digest,
            "rows": len(data.splitlines()),
            "bytes": len(data),
        },
        "row_schema": source.get("schema"),
        "seed": source.get("seed"),
        "sets": dict(sorted(sizes.items())),
        "retired": retired_specs,
        "source": {
            "repository": repository,
            "commit": commit,
            "path": source_path,
            "file": {"path": f"{source_path}/{ASSIGNMENTS_FILE}", "sha256": digest},
            "manifest": {"path": f"{source_path}/{MANIFEST_FILE}", "sha256": sha256(man_bytes).hexdigest()},
        },
        "dataset_revisions": {
            "drawn_on": drawn_on,
            "index": {k: index_ref[k] for k in ("snapshot_id", "manifest_hash", "revision")},
        },
        "index_check": {**index_counts, "result": "pass"},
        "builder": builder_name("import-splits"),
    }
    manifest["manifest_hash"] = _manifest_hash(manifest)
    _write_dir(out_dir, {ASSIGNMENTS_FILE: data, **retired_files, MANIFEST_FILE: _manifest_bytes(manifest)})
    return manifest


def _manifest_bytes(manifest: Mapping[str, Any]) -> bytes:
    return (json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def _write_dir(out_dir: Path, files: Mapping[str, bytes]) -> None:
    """Write ``files`` into ``out_dir``, replacing an earlier build (no other file may be
    there). Each file is written beside its target and renamed over it, data before manifest,
    so an interrupted write leaves a directory whose manifest does not verify, never a silently
    wrong split."""
    if out_dir.exists():
        stray = sorted(p.name for p in out_dir.iterdir() if p.name not in files)
        if stray:
            raise ValueError(f"{out_dir} holds files that are not a split: {', '.join(stray)}")
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        fd, tmp = tempfile.mkstemp(prefix=f".{name}.", dir=out_dir)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            os.replace(tmp, out_dir / name)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
