"""Import a sandbox label overlay (``mailroom-interim-labels/v1``) into a snapshot.

The interim overlay (``data/labels/interim/``) and the near-gold overlay
(``data/labels/gold-overlay/``) share one native shape: one JSON object per document per
line, in one file per class, with a ``MANIFEST.json`` that lists every file's sha256. The
importer:

1. reads ``MANIFEST.json`` and refuses (``ImportRefused``, nothing written) when its
   ``schema`` is not the overlay schema, a listed file is missing or has another sha256,
   or a ``.jsonl`` file sits in the directory without being listed;
2. copies every record **unchanged** (native keys, statuses, ``basis``, ``support``,
   ``label_id``, ``labeler``, ``evidence``: the history of who labelled what) into a file of
   the same name, sorted by document id;
3. lists every line that is not one JSON object under ``source.rejected_lines`` instead of
   writing it;
4. with an excerpt policy (``load_excerpt_policy``: a client's ``overlay-import.yaml``),
   replaces every evidence excerpt (``labels.<field>.evidence[].text``) longer than
   ``evidence_excerpt_max_chars`` characters by a concise excerpt: a window of it centred on the
   label's value, cut at word boundaries and marked with the policy's ``ellipsis``
   (``mailroom_labels.importers.excerpts``). The concise excerpt is the evidence of record; the
   span gains a ``full_span`` pointer (no text: source file, document, field, evidence index,
   the full excerpt's sha256 and length, the window's offsets in it, the value status) and,
   when the value is longer than the cap, ``value_exceeds_cap``. The span offsets (``start``,
   ``end``) still name the full span in the document. A label value is never shortened. The
   manifest records the policy (file name and sha256), the cap and marker, the authority
   statement, and counts only (``source.excerpts``). Without a policy the excerpts are copied
   unchanged (as the committed earlier imports were built).

Statuses are never rewritten here: an interim ``disputed`` label stays ``disputed`` with
``use_as_truth`` false, and the layer reader keeps it out of the truth.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

import yaml

from mailroom_labels.errors import ConfigError
from mailroom_labels.importers.common import (
    ImportRefused,
    builder_name,
    loads_source,
    parse_jsonl_lenient,
    read_source,
    refuse_dropped,
)
from mailroom_labels.importers.excerpts import (
    VALUE_STATUSES,
    full_span_pointer,
    shorten_excerpt,
    window_excerpt,
)
from mailroom_labels.layers import CURRENT_LAYER_SCHEMA
from mailroom_labels.models import SnapshotManifest
from mailroom_labels.profile import load_unique_yaml
from mailroom_labels.snapshot import write_snapshot

__all__ = [
    "EXCERPT_AUTHORITY",
    "EXCERPT_POLICY_SCHEMA",
    "OVERLAY_SCHEMA",
    "ExcerptPolicy",
    "build_overlay",
    "load_excerpt_policy",
    "shorten_excerpt",
]

EXCERPT_POLICY_SCHEMA = "mailroom-labels/overlay-import/v1"
#: What the snapshot manifest says about a shortened excerpt and its pointer.
EXCERPT_AUTHORITY = (
    "The concise excerpt is the evidence of record. full_span is a reference only: it names "
    "where the full excerpt is and never overrides the concise one; no check reads through it."
)
#: The per-status counts of shortened excerpts (``excerpts.VALUE_STATUSES``).
_STATUS_COUNTS = tuple(f"value_{s}" for s in VALUE_STATUSES)

OVERLAY_SCHEMA = "mailroom-interim-labels/v1"
_MANIFEST = "MANIFEST.json"
#: Keys of the source MANIFEST.json copied into the snapshot manifest's ``source``.
_KEPT_KEYS = (
    "schema",
    "status",
    "built_at",
    "rederived_at",
    "builder",
    "gate_run",
    "catalog_manifest_sha256",
    "rules",
    "sources",
    "superseded_by",
)


@dataclass(frozen=True)
class ExcerptPolicy:
    """How long an imported evidence excerpt may be (characters) and the marker a cut one
    ends with; ``name`` and ``sha256`` identify the configuration file it came from."""

    max_chars: int
    marker: str
    sha256: str
    name: str


def load_excerpt_policy(path: Path | str) -> ExcerptPolicy:
    """Read an ``overlay-import.yaml`` (``schema``, ``evidence_excerpt_max_chars``,
    ``ellipsis``); raises ``ConfigError`` naming every problem."""
    path = Path(path)
    try:
        data = path.read_bytes()
        raw = load_unique_yaml(data.decode("utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError, RecursionError) as exc:
        raise ConfigError(path, [f"cannot read: {exc}"]) from exc
    keys = {"schema", "evidence_excerpt_max_chars", "ellipsis"}
    if not isinstance(raw, dict) or set(raw) != keys:
        raise ConfigError(path, [f"keys must be {sorted(keys)}"])
    problems = []
    if raw["schema"] != EXCERPT_POLICY_SCHEMA:
        problems.append(f"schema must be {EXCERPT_POLICY_SCHEMA!r}")
    marker, cap = raw["ellipsis"], raw["evidence_excerpt_max_chars"]
    if not isinstance(marker, str) or not marker:
        problems.append("ellipsis must be a non-empty string")
        marker = ""
    if isinstance(cap, bool) or not isinstance(cap, int) or cap <= len(marker):
        problems.append("evidence_excerpt_max_chars must be an integer longer than the ellipsis")
    if problems:
        raise ConfigError(path, problems)
    return ExcerptPolicy(max_chars=cap, marker=marker, sha256=sha256(data).hexdigest(), name=path.name)


def _cap_excerpts(
    rows: list[tuple[int, dict[str, Any]]], policy: ExcerptPolicy, tally: Counter, origin: Mapping[str, str]
) -> list[dict[str, Any]]:
    """The rows with every evidence excerpt longer than the cap replaced by its value-centred
    concise excerpt and a ``full_span`` pointer (``mailroom_labels.importers.excerpts``); values
    and excerpts within the cap untouched. ``origin`` names the source file (``repository``,
    ``commit``, ``path``); each row comes with its source line number."""
    out = []
    for line, row in rows:
        labels = row.get("labels")
        if not isinstance(labels, dict):
            out.append(row)
            continue
        new_labels = {}
        for name, label in labels.items():
            evidence = label.get("evidence") if isinstance(label, dict) else None
            if not isinstance(evidence, list):
                new_labels[name] = label
                continue
            spans = []
            for index, span in enumerate(evidence):
                text = span.get("text") if isinstance(span, dict) else span
                if not isinstance(text, str):
                    spans.append(span)
                    continue
                tally["excerpts"] += 1
                tally["chars_before"] += len(text)
                if len(text) <= policy.max_chars:
                    tally["chars_after"] += len(text)
                    spans.append(span)
                    continue
                window = window_excerpt(text, label.get("value"), policy.max_chars, policy.marker)
                tally["shortened"] += 1
                tally["chars_after"] += len(window.text)
                tally[f"value_{window.status}"] += 1
                pointer = full_span_pointer(
                    **origin,
                    doc_id=str(row.get("doc_id")),
                    line=line,
                    field=name,
                    evidence_index=index,
                    full=text,
                    window=window,
                    is_list=isinstance(label.get("value"), list),
                )
                new_span = dict(span) if isinstance(span, dict) else {}
                new_span.update(text=window.text, full_span=pointer)
                if window.status == "exceeds_cap":
                    new_span["value_exceeds_cap"] = True
                spans.append(new_span)
            new_labels[name] = {**label, "evidence": spans}
        out.append({**row, "labels": new_labels})
    return out


def _status_key(label: Any) -> str:
    if not isinstance(label, dict):
        return "(not an object)"
    basis = label.get("basis")
    if isinstance(basis, str) and basis.startswith("near_gold:"):
        return basis
    return str(label.get("status"))


def build_overlay(
    out_dir: Path | str,
    *,
    kind: str,
    source_dir: Path | str,
    source_path: str,
    repository: str,
    commit: str,
    command: str,
    snapshot_id: str | None = None,
    known_warnings: Sequence[Mapping[str, str | None]] = (),
    allow_rejected: bool = False,
    excerpt_policy: ExcerptPolicy | None = None,
    full_excerpts_also_at: Mapping[str, str] | None = None,
) -> SnapshotManifest:
    """Write an ``interim`` or ``near_gold`` snapshot from a sandbox overlay directory.

    ``source_path`` is how the directory is named in the manifest (its path inside
    ``repository`` at ``commit``), never a local path. ``excerpt_policy`` caps evidence
    excerpts (step 4 of the module docstring); ``full_excerpts_also_at`` (``commit`` and
    ``path`` in this repository) names an earlier snapshot that also holds the full excerpts.
    """
    if kind not in ("interim", "near_gold"):
        raise ValueError(f"an overlay snapshot is interim or near_gold, not {kind!r}")
    out_dir, source_dir = Path(out_dir), Path(source_dir)
    man_path = source_dir / _MANIFEST
    if not man_path.is_file():
        raise ImportRefused(f"no {_MANIFEST} in {source_dir}")
    man_bytes, man_sha = read_source(man_path)
    try:
        man = loads_source(man_bytes.decode("utf-8-sig"))
    except (ValueError, RecursionError) as exc:  # bad UTF-8, JSONDecodeError, a repeated key, NaN
        raise ImportRefused(f"{_MANIFEST} is not JSON: {exc.__class__.__name__}: {exc}") from exc
    if not isinstance(man, dict) or man.get("schema") != OVERLAY_SCHEMA:
        raise ImportRefused(f"{_MANIFEST} schema is not {OVERLAY_SCHEMA!r}")
    listed = man.get("files")
    if not isinstance(listed, dict) or not listed:
        raise ImportRefused(f"{_MANIFEST} lists no files")
    # Any .jsonl the manifest does not list, whatever its case or depth, could be label data
    # the sandbox meant to ship: refuse rather than import a part of the overlay.
    unlisted = sorted(
        rel
        for p in source_dir.rglob("*")
        if p.is_file()
        and p.suffix.lower() == ".jsonl"
        and (rel := p.relative_to(source_dir).as_posix()) not in listed
    )
    if unlisted:
        raise ImportRefused(f"unlisted overlay file(s): {', '.join(unlisted)}")

    files: dict[str, list[dict[str, Any]]] = {}
    file_facts = []
    rejected: list[dict[str, Any]] = []
    counts: dict[str, Counter] = defaultdict(Counter)
    excerpt_tally: Counter = Counter()
    for name in sorted(listed):
        path = source_dir / name
        if not (isinstance(name, str) and name.endswith(".jsonl") and "/" not in name and path.is_file()):
            raise ImportRefused(f"listed file {name!r} is missing or not a .jsonl file")
        data, actual = read_source(path)
        if actual != listed[name]:
            raise ImportRefused(f"{name}: sha256 {actual} differs from {_MANIFEST} {listed[name]}")
        rows, bad = parse_jsonl_lenient(data, name)
        rejected.extend(bad)
        files[name] = [r.data for r in rows]
        if excerpt_policy is not None:
            origin = {"repository": repository, "commit": commit, "path": f"{source_path}/{name}"}
            numbered = [(r.line, r.data) for r in rows]
            files[name] = _cap_excerpts(numbered, excerpt_policy, excerpt_tally, origin)
        file_facts.append({"path": f"{source_path}/{name}", "sha256": actual, "rows": len(rows)})
        for r in rows:
            labels = r.data.get("labels")
            for label in labels.values() if isinstance(labels, dict) else ():
                counts[name[: -len(".jsonl")]][_status_key(label)] += 1

    refuse_dropped({"rejected_lines": rejected}, allow=allow_rejected)
    source = {
        "repository": repository,
        "commit": commit,
        "path": source_path,
        "source_manifest": {"path": f"{source_path}/{_MANIFEST}", "sha256": man_sha},
        "files": file_facts,
        "builder": {
            "name": f"mailroom_labels.importers.{kind}",
            "version": builder_name(command).split()[-1],
        },
        "native": {k: man[k] for k in _KEPT_KEYS if k in man},
        "label_counts": {k: dict(sorted(v.items())) for k, v in sorted(counts.items())},
        "rejected_lines": rejected,
    }
    if excerpt_policy is not None:
        source["excerpts"] = {
            "policy": {"name": excerpt_policy.name, "sha256": excerpt_policy.sha256},
            "max_chars": excerpt_policy.max_chars,
            "marker": excerpt_policy.marker,
            "authority": EXCERPT_AUTHORITY,
            "window": "centred on the label value (importers/excerpts.py); head cut when not found",
            **{k: excerpt_tally[k] for k in ("excerpts", "shortened", "chars_before", "chars_after")},
            "shortened_by_value": {k: excerpt_tally[k] for k in _STATUS_COUNTS},
        }
        if full_excerpts_also_at is not None:
            source["excerpts"]["full_excerpts_also_at"] = dict(full_excerpts_also_at)
    return write_snapshot(
        out_dir,
        files,
        sort_key=lambda r: (str(r.get("doc_id")), json.dumps(r, sort_keys=True)),
        snapshot_id=snapshot_id or out_dir.name,
        kind=kind,
        layer_schema=CURRENT_LAYER_SCHEMA[kind],
        source=source,
        known_warnings=known_warnings,
        builder=builder_name(command),
    )
