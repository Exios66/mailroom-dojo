"""Label EDA data: the resolved labels of one label revision, held-out documents left out.

A **revision** is what a person points the EDA at: the name of a set in ``label-sets.yaml``
(``current``), the id of one committed snapshot under ``labels/`` (an overlay snapshot is read
on top of the committed Hub snapshot, which carries the corpus index), or a list of snapshot ids
(an ad hoc set, for example a planned new set before it is written). ``load_revision`` loads it
through ``mailroom_labels.labelset.load_label_set`` (strict by default, as scoring reads it), so
the silver overlays for correspondence and corporate records are in, exactly as the field
evidence report reads them.

**Held-out is never counted, shown or returned.** Its documents are loaded with the revision
(the label set is read whole) and dropped here, before any analysis; no caller filters them by
hand. The sets left out are the evidence rules' ``pooled_exclude_sets`` (``heldout`` and
``heldout-retired`` for the committed client), read from ``evidence-rules.yaml``, never written
here. A retired member of a set counts in the ``<set>-retired`` bucket, as in the field
evidence report. ``rows_from_documents``:

- raises ``ConfigError`` when ``exclude_sets`` is empty, so no caller can count held-out by
  leaving the exclusion out;
- raises ``HeldOutRefused`` when asked for an excluded set;
- leaves every document of an excluded set out of ``EdaData.rows`` and counts it only in
  ``excluded_documents``;
- ``EdaData.row(document_id)`` raises ``HeldOutRefused`` for a document of an excluded set.

A row holds the verified documents only (an unverified document is counted per class and never
used), each field label that is scorable and in a counted tier (the evidence rules'
``count_tiers``) as a ``Cell``: its presence, tier and value, and whether it is **valued**,
the same test as ``mailroom_labels.evidence`` (populated and not empty). Subclasses carry their
schema name (``subclass-names.yaml``). Rows are sorted by document id.

Values stay in memory for the analyses; nothing here prints them. Every output of the EDA
modules is counts, shares, field names, ids, hashes and value tokens.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType
from typing import Any

from mailroom_labels.errors import ConfigError, LabelsError
from mailroom_labels.evidence import ScoringField, is_empty_value, read_scoring_fields, scoring_fields_ref
from mailroom_labels.models import TIERS, DocumentLabels
from mailroom_labels.profile import ClientProfile
from mailroom_labels.splits import RETIRED_SUFFIX, SplitAssignments
from mailroom_labels.subclass_names import SubclassNames

__all__ = [
    "Cell",
    "ClientPaths",
    "EdaData",
    "EdaRow",
    "HeldOutRefused",
    "bucket_of",
    "client_paths",
    "file_ref",
    "find_root",
    "load_revision",
    "resolve_revision",
    "rows_from_documents",
    "schema_subclasses",
]

#: The client whose committed configuration the EDA reads by default.
DEFAULT_CLIENT = "mailroom-dataset"


class HeldOutRefused(LabelsError):
    """A request for a set, or a document of a set, that the evidence rules leave out of every
    count (``pooled_exclude_sets``)."""


@dataclass(frozen=True)
class Cell:
    """One counted field label of one document. ``value`` is never printed by the EDA."""

    presence: str
    tier: str
    value: Any
    valued: bool


@dataclass(frozen=True)
class EdaRow:
    document_id: str
    doc_class: str
    subclass: str | None
    set_name: str
    cells: Mapping[str, Cell]

    @property
    def valued(self) -> frozenset[str]:
        return frozenset(n for n, c in self.cells.items() if c.valued)

    @property
    def labelled(self) -> frozenset[str]:
        return frozenset(self.cells)


@dataclass(frozen=True)
class EdaData:
    """The counted rows of one revision and what was left out (see the module docstring)."""

    rows: tuple[EdaRow, ...]
    sets: tuple[str, ...]
    excluded_sets: tuple[str, ...]
    excluded_documents: int
    unverified: Mapping[str, int]
    #: ``{class: {field: (profile type, offered_by or None for every subclass)}}``.
    fields: Mapping[str, Mapping[str, tuple[str, tuple[str, ...] | None]]]
    header: Mapping[str, Any] = field(default_factory=dict)
    _excluded_ids: frozenset[str] = field(default=frozenset(), repr=False)

    @property
    def classes(self) -> tuple[str, ...]:
        return tuple(sorted(self.fields))

    def rows_of(self, doc_class: str) -> list[EdaRow]:
        return [r for r in self.rows if r.doc_class == doc_class]

    def row(self, document_id: str) -> EdaRow:
        """One counted row. ``HeldOutRefused`` for a document of an excluded set; ``KeyError``
        for a document the revision does not count."""
        if document_id in self._excluded_ids:
            raise HeldOutRefused(f"{document_id} is in an excluded set ({', '.join(self.excluded_sets)})")
        for r in self.rows:
            if r.document_id == document_id:
                return r
        raise KeyError(document_id)

    def offered(self, doc_class: str, name: str, subclass: str | None) -> bool:
        """Whether the scoring profile offers the field on a subclass (every subclass when the
        field is class-scoped or the scoring profile does not declare it)."""
        spec = self.fields.get(doc_class, {}).get(name)
        return spec is None or spec[1] is None or (subclass is not None and subclass in spec[1])


def bucket_of(splits: SplitAssignments, document_id: str) -> str | None:
    """The set a document counts in: its set, or ``<set>-retired`` for a retired member."""
    name = splits.set_of(document_id)
    if name is None:
        return None
    return name + RETIRED_SUFFIX if splits.is_retired(document_id) else name


def rows_from_documents(
    documents: Iterable[DocumentLabels],
    profile: ClientProfile,
    splits: SplitAssignments,
    *,
    exclude_sets: Sequence[str],
    counted_tiers: Sequence[str] = TIERS,
    sets: Sequence[str] | None = None,
    subclass_names: SubclassNames | None = None,
    scoring_fields: Mapping[str, Mapping[str, ScoringField]] | None = None,
    header: Mapping[str, Any] | None = None,
) -> EdaData:
    """The counted rows of resolved documents (see the module docstring). ``exclude_sets`` is
    the evidence rules' ``pooled_exclude_sets`` and must name at least one set; ``sets``
    narrows the counted sets further (default: every set of the split that is not excluded).
    Raises ``HeldOutRefused`` when ``sets`` names an excluded set and ``ConfigError`` for an
    empty ``exclude_sets``, a set the split does not have or a document with no set."""
    names = subclass_names or SubclassNames()
    if not exclude_sets:
        # An empty exclusion would count held-out documents: the caller passes the evidence
        # rules' pooled_exclude_sets, which always name at least one set.
        raise ConfigError(None, ["exclude_sets is empty: the EDA always leaves its excluded sets out"])
    known = {*splits.sets, *(f"{s}{RETIRED_SUFFIX}" for s in splits.sets)}
    bad = sorted(s for s in exclude_sets if s not in known)
    if bad:
        raise ConfigError(
            None, [f"excluded set {s!r} is not a set of split {splits.split_id!r}" for s in bad]
        )
    excluded = frozenset(exclude_sets)
    if sets is not None:
        refused = sorted(s for s in sets if s in excluded)
        if refused:
            raise HeldOutRefused(f"refused: {', '.join(refused)} is excluded from every EDA count")
        unknown = sorted(s for s in sets if s not in known)
        if unknown:
            raise ConfigError(None, [f"set {s!r} is not a set of split {splits.split_id!r}" for s in unknown])
    # Count a set's retired bucket only where the split retires members of it.
    existing = {*splits.sets, *(f"{s}{RETIRED_SUFFIX}" for s in splits.retired())}
    wanted = frozenset(sets) if sets is not None else frozenset(existing - excluded)
    tiers = frozenset(counted_tiers)
    if not tiers or not tiers <= set(TIERS):
        raise ValueError(f"counted_tiers must name tiers of {TIERS}, got {list(counted_tiers)}")
    rows: list[EdaRow] = []
    excluded_ids: set[str] = set()
    unverified: Counter[str] = Counter()
    missing: list[str] = []
    for doc in sorted(documents, key=lambda d: d.document_id):
        bucket = bucket_of(splits, doc.document_id)
        if bucket is None:
            missing.append(doc.document_id)
            continue
        if bucket in excluded:
            excluded_ids.add(doc.document_id)
            continue
        cls = doc.doc_class
        if bucket not in wanted or cls is None or cls not in profile.classes:
            continue
        if not doc.verified:
            unverified[cls] += 1
            continue
        cells = {}
        for name in sorted(doc.scorable_fields):
            label = doc.fields[name]
            if label.tier not in tiers:
                continue
            valued = label.presence == "populated" and not is_empty_value(label.value)
            cells[name] = Cell(presence=label.presence, tier=label.tier, value=label.value, valued=valued)
        rows.append(
            EdaRow(
                document_id=doc.document_id,
                doc_class=cls,
                subclass=names.schema_name(cls, doc.subclass),
                set_name=bucket,
                cells=MappingProxyType(cells),
            )
        )
    if missing:
        raise ConfigError(None, [f"{d}: has no set in split {splits.split_id!r}" for d in missing[:20]])
    declared = scoring_fields or {}
    fields: dict[str, dict[str, tuple[str, tuple[str, ...] | None]]] = {}
    for cls, spec in sorted(profile.classes.items()):
        fields[cls] = {}
        for name, fspec in sorted(spec.fields.items()):
            scoring = declared.get(cls, {}).get(name)
            offered = None
            if scoring is not None and scoring[1] is not None:
                offered = tuple(sorted({names.schema_name(cls, s) or s for s in scoring[1]}))
            fields[cls][name] = (fspec.type, offered)
    return EdaData(
        rows=tuple(rows),
        sets=tuple(sorted(wanted)),
        excluded_sets=tuple(sorted(excluded)),
        excluded_documents=len(excluded_ids),
        unverified=MappingProxyType(dict(sorted(unverified.items()))),
        fields=MappingProxyType({k: MappingProxyType(v) for k, v in fields.items()}),
        header=MappingProxyType(dict(header or {})),
        _excluded_ids=frozenset(excluded_ids),
    )


# --------------------------------------------------------------------------------------------
# Loading a revision from the committed configuration


@dataclass(frozen=True)
class ClientPaths:
    """Where the EDA reads a client's committed configuration and labels."""

    root: Path
    client: Path
    labels: Path

    @property
    def profile(self) -> Path:
        return self.client / "profile.yaml"

    @property
    def label_sets(self) -> Path:
        return self.client / "label-sets.yaml"

    @property
    def splits(self) -> Path:
        return self.client / "splits" / "runbook-v2"

    @property
    def scoring(self) -> Path:
        return self.client / "scoring.yaml"

    @property
    def schema_dir(self) -> Path:
        return self.client / "extraction-schema"

    @property
    def evidence_rules(self) -> Path:
        return self.schema_dir / "evidence-rules.yaml"

    @property
    def derivation_rules(self) -> Path:
        return self.schema_dir / "derivation-rules.yaml"

    @property
    def selection(self) -> Path:
        return self.schema_dir / "schema-selection.yaml"

    @property
    def subclass_names(self) -> Path:
        return self.schema_dir / "subclass-names.yaml"

    @property
    def eda_config(self) -> Path:
        return self.client / "label-eda.yaml"

    @property
    def reports(self) -> Path:
        return self.root / "docs" / "reports" / "labels"


def find_root(start: Path | str = ".") -> Path:
    """The workspace root at or above ``start``: the first folder holding ``config/clients``
    and ``labels``. Raises ``ConfigError`` when there is none."""
    here = Path(start).resolve()
    for folder in (here, *here.parents):
        if (folder / "config" / "clients").is_dir() and (folder / "labels").is_dir():
            return folder
    raise ConfigError(
        None, ["no workspace root (a folder with config/clients and labels) above the start folder"]
    )


def client_paths(root: Path | str, client: str = DEFAULT_CLIENT) -> ClientPaths:
    root = Path(root)
    return ClientPaths(root=root, client=root / "config" / "clients" / client, labels=root / "labels")


def file_ref(path: Path) -> dict[str, str]:
    """A file as a report names it: its file name and sha256, never a local path."""
    return {"name": path.name, "sha256": sha256(path.read_bytes()).hexdigest()}


_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})")


def _manifest(directory: Path) -> dict[str, Any] | None:
    try:
        raw = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    return raw if isinstance(raw, dict) else None


def resolve_revision(paths: ClientPaths, revision: str | Sequence[str]) -> tuple[str, list[Path]]:
    """The kind (``label_set``, ``snapshot`` or ``snapshots``) and snapshot directories of a
    revision. A non-Hub snapshot is read on top of the one committed Hub snapshot (the corpus
    index). Raises ``ConfigError`` for a name that is neither, or a snapshot id with no
    directory."""
    from mailroom_labels.labelset import label_set_directories, load_label_set_names

    if not isinstance(revision, str):
        ids = list(revision)
        missing = [s for s in ids if _manifest(paths.labels / s) is None]
        if not ids or missing:
            raise ConfigError(
                None,
                [f"no committed snapshot {s!r} under labels/" for s in missing] or ["no snapshots named"],
            )
        return "snapshots", [paths.labels / s for s in ids]
    sets = load_label_set_names(paths.label_sets)
    if revision in sets:
        return "label_set", label_set_directories(paths.label_sets, revision, paths.labels)
    manifest = _manifest(paths.labels / revision)
    if manifest is None:
        raise ConfigError(
            None,
            [
                f"{revision!r} is neither a label set ({', '.join(sets)}) "
                "nor a committed snapshot under labels/"
            ],
        )
    if manifest.get("kind") == "hub":
        return "snapshot", [paths.labels / revision]
    hubs = sorted(
        d for d in paths.labels.iterdir() if d.is_dir() and (_manifest(d) or {}).get("kind") == "hub"
    )
    if len(hubs) != 1:
        raise ConfigError(
            None, [f"an overlay snapshot needs exactly one committed Hub snapshot, found {len(hubs)}"]
        )
    return "snapshot", [hubs[0], paths.labels / revision]


def schema_subclasses(paths: ClientPaths) -> dict[str, tuple[str, ...]]:
    """Each profile class's schema subclass names (``subclass-names.yaml`` applied to the
    client profile): the names family hypotheses and schemas use."""
    from mailroom_labels.profile import load_profile
    from mailroom_labels.subclass_names import load_subclass_names

    profile = load_profile(paths.profile)
    names = load_subclass_names(paths.subclass_names, profile, required=True)
    return {cls: names.schema_subclasses(cls, spec.subclasses) for cls, spec in profile.classes.items()}


def load_revision(
    revision: str | Sequence[str],
    *,
    root: Path | str,
    client: str = DEFAULT_CLIENT,
    sets: Sequence[str] | None = None,
    strict: bool = True,
) -> EdaData:
    """Load a revision (see the module docstring) from the committed configuration under
    ``root``. The header names every input by id and hash: the revision's snapshots and their
    manifest hashes, the split, the profile, the scoring profile, the evidence rules, the subclass
    names, and the counted tiers, counted sets and excluded sets. The scoring profile is named by
    the same ``scoring_fields`` hash as the field evidence report
    (``mailroom_labels.evidence.scoring_fields_ref``: the field types and offering subclasses that
    report reads, never the file's sha256), so the two stay in step. ``strict=False`` loads a set
    with an unreviewed warning, for inspection only."""
    from mailroom_labels.evidence_rules import load_evidence_rules
    from mailroom_labels.labelset import load_label_set
    from mailroom_labels.profile import load_profile
    from mailroom_labels.splits import load_splits
    from mailroom_labels.subclass_names import load_subclass_names

    paths = client_paths(root, client)
    rules = load_evidence_rules(paths.evidence_rules)
    refused = sorted(s for s in (sets or ()) if s in rules.pooled_exclude_sets)
    if refused:  # before any label is read
        raise HeldOutRefused(f"refused: {', '.join(refused)} is excluded from every EDA count")
    profile = load_profile(paths.profile)
    kind, dirs = resolve_revision(paths, revision)
    loaded = load_label_set(dirs, profile, strict=strict)
    split = load_splits(paths.splits)
    names = load_subclass_names(paths.subclass_names, profile, required=True)
    scoring_fields = read_scoring_fields(paths.scoring)
    header = {
        "revision": {
            "kind": kind,
            "name": revision if isinstance(revision, str) else "+".join(revision),
            "manifest_hash": loaded.manifest_hash,
            "snapshots": [dict(r) for r in loaded.snapshot_refs()],
            "strict": strict,
        },
        "split": {"split_id": split.split_id, "manifest_hash": split.manifest_hash},
        "profile": file_ref(paths.profile),
        "scoring_fields": scoring_fields_ref(paths.scoring.name, scoring_fields, profile),
        "evidence_rules": rules.header() | {"pooled_exclude_sets": list(rules.pooled_exclude_sets)},
        "subclass_names": dict(names.ref),
        "counted_tiers": list(rules.count_tiers),
    }
    data = rows_from_documents(
        loaded.documents(),
        profile,
        split,
        exclude_sets=rules.pooled_exclude_sets,
        counted_tiers=rules.count_tiers,
        sets=sets,
        subclass_names=names,
        scoring_fields=scoring_fields,
        header=header,
    )
    full = dict(header) | {
        "counted_sets": list(data.sets),
        "excluded_sets": list(data.excluded_sets),
        "excluded_documents": data.excluded_documents,
    }
    return EdaData(
        rows=data.rows,
        sets=data.sets,
        excluded_sets=data.excluded_sets,
        excluded_documents=data.excluded_documents,
        unverified=data.unverified,
        fields=data.fields,
        header=MappingProxyType(full),
        _excluded_ids=data._excluded_ids,
    )


def snapshot_date(snapshot_id: str) -> str | None:
    """The date in a snapshot id (``near-gold-2026-11-30-r4``), or None (a Hub snapshot is
    pinned by its revision, not a date)."""
    m = _DATE.search(snapshot_id)
    return m.group(1) if m else None
