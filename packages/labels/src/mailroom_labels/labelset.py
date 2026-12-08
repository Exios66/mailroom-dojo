"""A label set: the snapshots a run scores against, verified, checked and resolved.

``load_label_set(directories, profile)`` is what the Dojo codes against. It loads every
snapshot (manifest verification first), runs the quality gate, refuses the set when the
gate finds an error (``QualityGateFailed``, which carries the report), and resolves every
document once. What holds against change, and no more: the ``LabelSet`` dataclass is
frozen, each document's ``fields`` and ``untrusted`` are read-only views, and every list or
dict label value that ``documents()`` and ``document()`` hand out is a fresh copy, so a
caller that changes a value it was given never changes the labels. The frozen models are
not defended against a deliberate write through ``__dict__`` or ``object.__setattr__`` (a
document with no list or dict value is handed out as the stored object itself), and
``profile`` is a plain object, not deep-frozen. Each snapshot manifest stores ``source``
and ``known_warnings`` deep read-only (``stored_source``, ``stored_known_warnings``) and
hands out fresh copies of them. A ``DocumentLabels`` copies (``copy.copy``, ``copy.deepcopy``)
and pickles; the ``LabelSet`` itself neither pickles nor deep-copies (its id index is a
read-only view). Its surface:

- ``snapshot_id``: the member snapshot ids, sorted and joined with ``+`` (deterministic,
  readable, and different for any other membership);
- ``manifest_hash``: ``hash_obj`` of the sorted ``[snapshot_id, manifest_hash]`` pairs, so
  it changes when any member's manifest changes;
- ``documents()``: the resolved ``DocumentLabels``, sorted by document id;
- ``snapshot_refs()``: what a run records about each member (id, kind, manifest hash);
- ``label_snapshot_ids()``: the same as the strings ``mailroom_record.models.Run`` stores in
  ``label_snapshot_ids`` (``<snapshot_id>@<manifest_hash>``);
- ``report``: the quality report (warnings stay visible; known ones are marked).

Named sets: a client's ``label-sets.yaml`` (``config/clients/<client>/``) names which committed
snapshots are read together (for example ``current``). ``load_label_set_names(path)`` reads and
checks it; ``label_set_directories(path, name, labels_root)`` gives a set's snapshot directories
under ``labels_root`` and refuses a set that holds two snapshots of a layer that may appear once
(``SINGLE_SNAPSHOT_KINDS``: two would label the same document field twice).

``load_label_set`` is strict by default: it also refuses a set with a warning that the
snapshot raising it does not accept, the same rule as ``mailroom-labels verify --strict``,
so a scorer never runs on an unreviewed warning (a Hub import without the text check only
warns ``text_unchecked``). ``strict=False`` loads such a set for inspection only.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

import yaml

from mailroom_labels.document_roles import NO_DOCUMENT_ROLES, DocumentRoles
from mailroom_labels.errors import ConfigError, LabelsError, ManifestMismatch
from mailroom_labels.findings import finding
from mailroom_labels.layers import corpus_index, read_layers
from mailroom_labels.models import SNAPSHOT_ID_PATTERN, DocumentLabels, FieldLabel, LayerFact
from mailroom_labels.profile import ClientProfile, load_unique_yaml
from mailroom_labels.quality import QualityReport, check_dirs, verify
from mailroom_labels.resolve import resolve
from mailroom_labels.snapshot import LabelSnapshot, label_snapshot_ids, snapshot_refs
from mailroom_record.hashing import hash_obj

__all__ = [
    "LABEL_SETS_SCHEMA",
    "SINGLE_SNAPSHOT_KINDS",
    "LabelSet",
    "QualityGateFailed",
    "label_set_directories",
    "load_label_set",
    "load_label_set_names",
]

LABEL_SETS_SCHEMA = "mailroom-labels/label-sets/v1"
#: Layers a named set may hold at most one snapshot of: two overlay imports of one layer would
#: label the same (document, field) twice at the same rank. Two ``transformed`` snapshots would
#: be two transform versions of one Hub snapshot (ADR-0017).
SINGLE_SNAPSHOT_KINDS: tuple[str, ...] = ("hub", "interim", "near_gold", "transformed", "subclass_correction")


class QualityGateFailed(LabelsError):
    """The quality gate failed: at least one error, or (strict) a warning its snapshot does
    not accept. ``report`` holds every finding."""

    def __init__(self, report: QualityReport, *, strict: bool = False) -> None:
        self.report = report
        failing = (*report.errors, *(report.unknown_warnings if strict else ()))
        kinds = sorted({f.kind for f in failing})
        super().__init__(
            f"{len(report.errors)} quality error(s)"
            + (f", {len(report.unknown_warnings)} unknown warning(s)" if strict else "")
            + f": {', '.join(kinds)}"
        )


def _thawed(value: Any) -> Any:
    """A deep copy of a JSON value's lists and dicts (scalars are immutable and shared)."""
    if isinstance(value, list):
        return [_thawed(v) for v in value]
    if isinstance(value, dict):
        return {k: _thawed(v) for k, v in value.items()}
    return value


def _fact_copy(fact: LayerFact) -> LayerFact:
    if not isinstance(fact.value, (list, dict)):
        return fact
    return fact.model_copy(update={"value": _thawed(fact.value)})


def _label_copy(label: FieldLabel) -> FieldLabel:
    seen = tuple(_fact_copy(f) for f in label.layers_seen)
    if not isinstance(label.value, (list, dict)) and all(
        a is b for a, b in zip(seen, label.layers_seen, strict=True)
    ):
        return label
    return label.model_copy(update={"value": _thawed(label.value), "layers_seen": seen})


def _detached(doc: DocumentLabels) -> DocumentLabels:
    """``doc`` with every list or dict value copied, so the caller cannot reach the stored
    one. Frozen models and scalars are shared; only what could be mutated is copied."""
    fields = {name: _label_copy(label) for name, label in doc.fields.items()}
    untrusted = {name: tuple(_fact_copy(f) for f in facts) for name, facts in doc.untrusted.items()}
    if all(fields[n] is doc.fields[n] for n in fields) and all(
        a is b for n, facts in untrusted.items() for a, b in zip(facts, doc.untrusted[n], strict=True)
    ):
        return doc
    # model_copy does not re-run validators: keep the read-only views ourselves.
    return doc.model_copy(
        update={"fields": MappingProxyType(fields), "untrusted": MappingProxyType(untrusted)}
    )


@dataclass(frozen=True)
class LabelSet:
    """A verified, quality-checked and resolved set of snapshots (see the module doc)."""

    snapshots: tuple[LabelSnapshot, ...]
    profile: ClientProfile
    report: QualityReport
    _documents: tuple[DocumentLabels, ...]
    _by_id: Mapping[str, DocumentLabels] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        # Built once: ``document()`` is a lookup, not a scan. The first document with an id
        # wins, as the scan it replaces did.
        index: dict[str, DocumentLabels] = {}
        for doc in self._documents:
            index.setdefault(doc.document_id, doc)
        object.__setattr__(self, "_by_id", MappingProxyType(index))

    @property
    def snapshot_id(self) -> str:
        return "+".join(s.snapshot_id for s in self.snapshots)

    @property
    def manifest_hash(self) -> str:
        return hash_obj([[s.snapshot_id, s.manifest_hash] for s in self.snapshots])

    def documents(self) -> Iterator[DocumentLabels]:
        """Every resolved document, sorted by document id (list and dict values are copies)."""
        return (_detached(d) for d in self._documents)

    def document(self, document_id: str) -> DocumentLabels | None:
        """One resolved document, or None when no snapshot names it (list and dict values
        are copies)."""
        found = self._by_id.get(document_id)
        return None if found is None else _detached(found)

    def snapshot_refs(self) -> tuple[dict[str, str], ...]:
        """What a run records about the labels it was scored against."""
        return snapshot_refs(self.snapshots)

    def label_snapshot_ids(self) -> list[str]:
        """The run header's ``label_snapshot_ids`` value (``<id>@<manifest_hash>``, sorted)."""
        return label_snapshot_ids(self.snapshots)


def load_label_set(
    directories: Iterable[Path | str],
    profile: ClientProfile,
    *,
    strict: bool = True,
    roles: DocumentRoles = NO_DOCUMENT_ROLES,
) -> LabelSet:
    """Load, check and resolve snapshot directories; raise ``QualityGateFailed`` on any error.
    A snapshot that fails to load when the gate runs is a finding in ``exc.report`` (the
    exception has no chained cause); one whose files change between the gate and resolving
    raises ``QualityGateFailed`` with the ``ManifestMismatch`` as its ``__cause__``. With
    ``strict`` (the default, what ``mailroom-labels verify --strict`` checks) a warning that
    the snapshot raising it does not list in its ``known_warnings`` fails the gate too;
    ``strict=False`` is for inspection, never for scoring. ``roles`` are the client's document
    roles (ADR-0027); without them a set holding any document with a role fails the gate."""
    report, loaded = check_dirs(list(directories), profile, roles)
    if verify(report, strict=strict) != 0:
        raise QualityGateFailed(report, strict=strict)
    try:
        read = read_layers(loaded, legacy_gold_reviews=profile.legacy_gold_reviews)
        for snap in loaded:  # the manifest too: the set must not name one the directory lost
            snap.check_manifest()
    except ManifestMismatch as exc:  # a file or manifest changed after the gate read it
        changed = finding("manifest_mismatch", location=str(exc.path), detail=f"{exc.kind}: {exc.detail}")
        raise QualityGateFailed(QualityReport((changed, *report.findings))) from exc
    docs = resolve(read.records, profile, corpus_index(read.corpus), read.subclass_corrections)
    return LabelSet(snapshots=tuple(loaded), profile=profile, report=report, _documents=docs)


def load_label_set_names(path: Path | str) -> dict[str, tuple[str, ...]]:
    """The named snapshot sets of a ``label-sets.yaml``: ``{name: (snapshot_id, ...)}`` in file
    order. Raises ``ConfigError`` listing every problem: a wrong schema, an unknown key, a set
    with no snapshots, a snapshot id that is not one or is named twice in a set."""
    path = Path(path)
    try:
        raw = load_unique_yaml(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError, RecursionError) as exc:
        raise ConfigError(path, [f"cannot read: {exc}"]) from exc
    if not isinstance(raw, dict) or set(raw) != {"schema", "sets"}:
        raise ConfigError(path, ["top-level keys must be schema and sets"])
    problems: list[str] = []
    if raw["schema"] != LABEL_SETS_SCHEMA:
        problems.append(f"schema must be {LABEL_SETS_SCHEMA!r}")
    sets = raw["sets"]
    if not isinstance(sets, dict) or not sets:
        raise ConfigError(path, [*problems, "sets must be a non-empty mapping"])
    out: dict[str, tuple[str, ...]] = {}
    for name, spec in sets.items():
        if not isinstance(name, str) or not name.strip():
            problems.append(f"set name {name!r} is not a name")
            continue
        if (
            not isinstance(spec, dict)
            or not set(spec) <= {"description", "snapshots"}
            or "snapshots" not in spec
        ):
            problems.append(f"{name}: a set has snapshots and an optional description, nothing else")
            continue
        ids = spec["snapshots"]
        if not isinstance(ids, list) or not ids:
            problems.append(f"{name}: snapshots must be a non-empty list")
            continue
        for sid in ids:
            if not isinstance(sid, str) or not re.fullmatch(SNAPSHOT_ID_PATTERN, sid):
                problems.append(f"{name}: {sid!r} is not a snapshot id")
        if len(set(map(str, ids))) != len(ids):
            problems.append(f"{name}: a snapshot is named twice")
        out[name] = tuple(str(s) for s in ids)
    if problems:
        raise ConfigError(path, problems)
    return out


def label_set_directories(path: Path | str, name: str, labels_root: Path | str) -> list[Path]:
    """The snapshot directories of set ``name`` of ``label-sets.yaml``, under ``labels_root``.
    Raises ``ConfigError`` for an unknown set, a missing directory or manifest, and a set with
    two snapshots of one ``SINGLE_SNAPSHOT_KINDS`` layer (read from each manifest's ``kind``;
    the manifest itself is verified when the set is loaded)."""
    sets = load_label_set_names(path)
    if name not in sets:
        raise ConfigError(Path(path), [f"no set named {name!r} (sets: {', '.join(sets)})"])
    root = Path(labels_root)
    dirs = [root / sid for sid in sets[name]]
    problems: list[str] = []
    kinds: dict[str, list[str]] = {}
    for directory in dirs:
        try:
            kind = json.loads((directory / "manifest.json").read_text(encoding="utf-8")).get("kind")
        except (OSError, ValueError, AttributeError, RecursionError) as exc:
            problems.append(f"{name}: {directory.name}: no readable manifest ({exc.__class__.__name__})")
            continue
        kinds.setdefault(str(kind), []).append(directory.name)
    for kind in SINGLE_SNAPSHOT_KINDS:
        if len(kinds.get(kind, [])) > 1:
            problems.append(f"{name}: two {kind} snapshots ({', '.join(kinds[kind])}); a set holds one")
    if problems:
        raise ConfigError(Path(path), problems)
    return dirs
