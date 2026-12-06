"""The data-quality gate: every check of plan decision 5, reported as typed findings.

``check`` and ``check_dirs`` never raise on bad data. Each problem becomes a ``Finding``
(``findings.SEVERITY`` gives its severity) and the valid records around it are still read
and checked, so one run lists every problem at once. ``verify`` turns a report into an
exit code: non-zero when any error is found. A warning accepted by the ``known_warnings``
of the snapshot that raised it (``known_entry``) is marked ``known``; it changes the exit
code only under ``strict``, which fails on any warning that is not known.

Checks against the corpus index (the Hub snapshot): unknown document, class and subclass
disagreement, stale content hash, Hub text not verified, a document indexed twice. Within
and across layers: duplicate (document, field) in one layer (review decisions per rank),
a status the layer does not allow, a truth flag that contradicts the status, a review
decision aimed at a label no layer has, two signed gate decisions that disagree, a decision
made outside a gate round that contradicts a person's decision also made outside one.
Staged snapshots that name different subclasses for one document
(``staged_subclass_conflict``). Against the client profile's ``legacy_gold_reviews``: a
pinned snapshot id that loads with another manifest hash or layer schema
(``legacy_pin_mismatch``; the pinned pre-gate review snapshot is frozen, and a rebuilt one
would silently lose its legacy gold).
Against the client profile: unknown class, subclass or field, a value that does not have
its field type, a closed-label value outside its vocabulary.
Against the client's document roles (``document_roles``, ADR-0027): a ``group_role`` the roles
do not list for the document's class (``unknown_group_role``; with no roles given, every role
is unknown), and a package that shares its matter with another document of the label set
(``package_beside_its_documents``). A document with no role is standalone: never a finding.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mailroom_labels.document_roles import NO_DOCUMENT_ROLES, DocumentRoles
from mailroom_labels.errors import (
    DuplicateSnapshot,
    ManifestMismatch,
    ManifestMissing,
    UnknownSnapshotSchema,
)
from mailroom_labels.findings import finding
from mailroom_labels.layers import (
    REVIEW_V1_SCHEMA,
    LayerRead,
    corpus_index,
    corrected_subclasses,
    hash_matches,
    is_legacy_gold,
    read_layer,
    supports,
)
from mailroom_labels.models import DROPPED_SOURCE_KEYS, CorpusEntry, Finding, LayerRecord
from mailroom_labels.profile import ClientProfile
from mailroom_labels.snapshot import LabelSnapshot, load_snapshot
from mailroom_record.hashing import canonical_json

__all__ = [
    "QualityReport",
    "check",
    "check_dirs",
    "check_read",
    "known_entry",
    "value_matches_type",
    "verify",
]

_STRING_TYPES = ("name", "label", "date", "id", "free_text", "containment", "cms_doc_ref")


@dataclass(frozen=True)
class QualityReport:
    """Findings sorted errors first, then by kind, document, field, layer and location."""

    findings: tuple[Finding, ...]

    @property
    def errors(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.severity == "error")

    @property
    def warnings(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.severity == "warning")

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def unknown_warnings(self) -> tuple[Finding, ...]:
        """Warnings no snapshot accepted (``verify --strict`` fails on them)."""
        return tuple(f for f in self.warnings if not f.known)

    def kinds(self) -> Counter:
        return Counter(f.kind for f in self.findings)


def _owner(f: Finding, snapshots: Sequence[LabelSnapshot]) -> tuple[set[str], str | None]:
    """The snapshot(s) a finding comes from and, for a record finding, the file. A record
    finding's location is ``<snapshot_id>/<file>:<line>`` (snapshot ids hold no ``/``); a
    finding about the corpus index has no location and belongs to the snapshots of its layer."""
    ids = {s.snapshot_id for s in snapshots}
    if f.location:
        head, sep, rest = f.location.partition("/")
        if sep and head in ids:
            return {head}, rest.rpartition(":")[0] or rest
        if f.location in ids:
            return {f.location}, None
    return {s.snapshot_id for s in snapshots if s.kind == f.layer}, None


def known_entry(f: Finding, snapshots: Sequence[LabelSnapshot]) -> Any:
    """The ``known_warnings`` entry that accepts warning ``f``, or ``None``. An entry
    accepts only warnings raised by its own snapshot, matching kind, document and field,
    and the file when the entry names one."""
    if f.severity != "warning":
        return None
    owners, file = _owner(f, snapshots)
    for snap in snapshots:
        if snap.snapshot_id not in owners:
            continue
        for w in snap.manifest.known_warnings:
            if (w.get("kind"), w.get("doc"), w.get("field")) == (f.kind, f.doc, f.field) and (
                w.get("file") is None or w.get("file") == file
            ):
                return w
    return None


def _sort_key(f: Finding) -> tuple:
    return (
        f.severity != "error",
        f.kind,
        f.doc or "",
        f.field or "",
        f.layer or "",
        f.location or "",
        f.detail,
    )


def value_matches_type(field_type: str, value: Any) -> bool:
    """True when ``value`` has the JSON shape a field of ``field_type`` holds (null is an
    absence and always fits). Formats (date syntax, money parsing) are the Dojo's job."""
    if value is None:
        return True
    if field_type in _STRING_TYPES:
        return isinstance(value, str)
    if field_type == "money":
        if isinstance(value, bool):
            return False
        if isinstance(value, int):
            return True  # shape only; never convert a huge integer to float
        if isinstance(value, float):
            return math.isfinite(value)
        return isinstance(value, str)
    if field_type == "entity_list" or field_type.startswith("entity_list:"):
        return isinstance(value, list) and all(isinstance(item, str) for item in value)
    return False


class _Once:
    """Collects findings, keeping one per key (an unknown document is reported once per
    layer, not once per field)."""

    def __init__(self) -> None:
        self.items: list[Finding] = []
        self._seen: set[tuple] = set()

    def add(self, item: Finding, key: tuple | None = None) -> None:
        if key is not None:
            if key in self._seen:
                return
            self._seen.add(key)
        self.items.append(item)


def _where(r: LayerRecord) -> str:
    return f"{r.snapshot_id}/{r.file}:{r.line}"


def _check_record(r: LayerRecord, index: dict, profile: ClientProfile, have_hub: bool, out: _Once) -> None:
    entry = index.get(r.document_id)
    if have_hub and entry is None:
        out.add(
            finding(
                "unknown_document",
                doc=r.document_id,
                layer=r.layer,
                location=_where(r),
                detail="not in the Hub corpus index",
            ),
            ("unknown_document", r.document_id, r.snapshot_id, r.file),
        )
    if entry is not None:
        if r.doc_class is not None and r.doc_class != entry.doc_class:
            out.add(
                finding(
                    "class_mismatch",
                    doc=r.document_id,
                    layer=r.layer,
                    location=_where(r),
                    detail=f"layer says {r.doc_class!r}, index says {entry.doc_class!r}",
                ),
                ("class_mismatch", r.document_id, r.snapshot_id, r.file),
            )
        # a staged subclass is the sandbox's reviewed correction, not a disagreement
        if r.subclass is not None and r.subclass != entry.subclass and r.layer != "staged":
            out.add(
                finding(
                    "subclass_mismatch",
                    doc=r.document_id,
                    layer=r.layer,
                    location=_where(r),
                    detail=f"layer says {r.subclass!r}, index says {entry.subclass!r}",
                ),
                ("subclass_mismatch", r.document_id, r.snapshot_id, r.file),
            )
        if not hash_matches(r.content_sha256, entry.content_sha256):
            out.add(
                finding(
                    "stale_content_hash",
                    doc=r.document_id,
                    layer=r.layer,
                    location=_where(r),
                    detail=f"label hash {r.content_sha256} does not name index hash {entry.content_sha256}",
                ),
                ("stale_content_hash", r.document_id, r.snapshot_id, r.file),
            )
    doc_class = entry.doc_class if entry is not None else r.doc_class
    subclass = entry.subclass if entry is not None and r.layer != "staged" else r.subclass
    spec = profile.classes.get(doc_class) if doc_class is not None else None
    if spec is None:
        if doc_class is not None:
            out.add(
                finding(
                    "unknown_class",
                    doc=r.document_id,
                    layer=r.layer,
                    location=_where(r),
                    detail=f"class {doc_class!r} is not in profile {profile.client!r}",
                ),
                ("unknown_class", r.document_id),
            )
        return
    if subclass is not None and subclass not in spec.subclasses:
        out.add(
            finding(
                "unknown_subclass",
                doc=r.document_id,
                layer=r.layer,
                location=_where(r),
                detail=f"subclass {subclass!r} is not a subclass of {doc_class!r}",
            ),
            ("unknown_subclass", r.document_id),
        )
    fspec = spec.fields.get(r.field)
    if fspec is None:
        out.add(
            finding(
                "unknown_field",
                doc=r.document_id,
                field=r.field,
                layer=r.layer,
                location=_where(r),
                detail=f"{doc_class!r} has no field {r.field!r}",
            ),
        )
        return
    if not value_matches_type(fspec.type, r.value):
        out.add(
            finding(
                "type_mismatch",
                doc=r.document_id,
                field=r.field,
                layer=r.layer,
                location=_where(r),
                detail=f"{type(r.value).__name__} value for a {fspec.type} field",
            ),
        )
        return
    if fspec.vocabulary is not None and r.value is not None:
        allowed = profile.vocabularies[fspec.vocabulary]
        if r.value not in allowed:
            out.add(
                finding(
                    "vocabulary_violation",
                    doc=r.document_id,
                    field=r.field,
                    layer=r.layer,
                    location=_where(r),
                    detail=f"{type(r.value).__name__} value is not in vocabulary {fspec.vocabulary!r}",
                ),
            )


def _check_duplicates(records: Sequence[LayerRecord], out: _Once) -> None:
    groups: dict[tuple, list[LayerRecord]] = defaultdict(list)
    for r in records:
        scope = r.rank if r.layer == "review" else r.layer
        groups[(scope, r.document_id, r.field)].append(r)
    for (scope, doc, fld), group in sorted(groups.items()):
        if len(group) > 1:
            first, *rest = sorted(group, key=lambda r: (r.snapshot_id, r.file, r.line))
            for r in rest:
                out.add(
                    finding(
                        "duplicate_label",
                        doc=doc,
                        field=fld,
                        layer=scope,
                        location=_where(r),
                        detail=f"also labelled at {_where(first)}",
                    ),
                )


def _check_decisions(records: Sequence[LayerRecord], out: _Once) -> None:
    """Orphan decisions, and decisions on one cell that contradict each other. A conflict is
    between two signed gate decisions (``review:gold``) or between two decisions made outside
    a gate round, one of them a person's. A gate decision supersedes every non-gate decision on
    its cell (a person's silver desk decision included), so those never conflict with it."""
    labelled = {(r.document_id, r.field) for r in records if r.layer != "review"}
    gate: dict[tuple, list[LayerRecord]] = defaultdict(list)
    human: dict[tuple, list[LayerRecord]] = defaultdict(list)
    others: dict[tuple, list[LayerRecord]] = defaultdict(list)
    for r in records:
        if r.layer != "review":
            continue
        key = (r.document_id, r.field)
        if key not in labelled:
            out.add(
                finding(
                    "orphan_decision",
                    doc=r.document_id,
                    field=r.field,
                    layer="review",
                    location=_where(r),
                    detail="no layer labels this field",
                ),
            )
        if r.rank == "review:gold":
            gate[key].append(r)
        elif (r.reviewer or "").startswith("human:"):
            human[key].append(r)
        else:
            others[key].append(r)

    def report(decided: list[LayerRecord], rest: list[LayerRecord], what: str) -> None:
        values = {canonical_json(d.value) for d in decided}
        for r in sorted(decided[1:] + rest, key=_where):
            if canonical_json(r.value) not in values or len(values) > 1:
                out.add(
                    finding(
                        "conflicting_decision",
                        doc=r.document_id,
                        field=r.field,
                        layer="review",
                        location=_where(r),
                        detail=f"{r.reviewer} disagrees with {what}",
                    ),
                )

    for _, decisions in sorted(gate.items()):
        report(decisions, [], "another signed gate decision")
    for key, decisions in sorted(human.items()):
        report(decisions, others.get(key, []), "a human decision made outside a gate round")


def _check_staged_subclasses(records: Sequence[LayerRecord], index: dict, out: _Once) -> None:
    """Staged snapshots that name different subclasses for one document: the resolver trusts
    none of them (the document is unverified), and the gate names the document and every
    snapshot on each side. A staged row whose hash or class disagrees with the index is
    already stale and is left out, as the resolver does."""
    named: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for r in records:
        if r.layer != "staged" or r.subclass is None:
            continue
        entry = index.get(r.document_id)
        if entry is not None and (
            not hash_matches(r.content_sha256, entry.content_sha256)
            or (r.doc_class is not None and r.doc_class != entry.doc_class)
        ):
            continue
        named[r.document_id][r.subclass].add(r.snapshot_id)
    for doc, by_subclass in sorted(named.items()):
        if len(by_subclass) > 1:
            sides = "; ".join(
                f"{sub!r} in {', '.join(sorted(ids))}" for sub, ids in sorted(by_subclass.items())
            )
            out.add(
                finding(
                    "staged_subclass_conflict",
                    doc=doc,
                    layer="staged",
                    detail=f"staged snapshots disagree on the subclass: {sides}",
                )
            )


def _check_subclass_corrections(read: LayerRead, index: dict, profile: ClientProfile, out: _Once) -> None:
    """Reviewed subclass corrections against the index and the profile: one that does not fit
    the index is a warning (the resolver ignores it), two that disagree are an error (neither
    applies), and a corrected subclass the profile does not know is an ``unknown_subclass``."""
    answer = corrected_subclasses(read.subclass_corrections, index)
    for c, why in answer.mismatched:
        out.add(
            finding(
                "subclass_correction_mismatch",
                doc=c.document_id,
                layer="subclass_correction",
                detail=f"reviewed subclass {c.subclass!r} not applied: {why}",
                location=c.location,
            )
        )
    for doc, subs in answer.conflicts.items():
        out.add(
            finding(
                "subclass_correction_conflict",
                doc=doc,
                layer="subclass_correction",
                detail=f"reviewed corrections name different subclasses: {', '.join(map(repr, subs))}",
            )
        )
    for doc, sub in answer.applied.items():
        spec = profile.classes.get(index[doc].doc_class)
        if spec is not None and sub not in spec.subclasses:
            out.add(
                finding(
                    "unknown_subclass",
                    doc=doc,
                    layer="subclass_correction",
                    detail=f"reviewed subclass {sub!r} is not a subclass of {index[doc].doc_class!r}",
                ),
                ("unknown_subclass", doc),
            )


def _text_unverified_owners(snapshots: Sequence[LabelSnapshot]) -> dict[str, str]:
    """Document id -> the first Hub snapshot (in the order given, as ``corpus_index`` keeps
    the first entry) whose manifest lists it under ``text_unverified_documents``."""
    owners: dict[str, str] = {}
    for snap in snapshots:
        listed = snap.manifest.source.get("text_unverified_documents") if snap.kind == "hub" else None
        for doc in listed if isinstance(listed, list) else ():
            if isinstance(doc, str):
                owners.setdefault(doc, snap.snapshot_id)
    return owners


def _check_document_roles(index: Mapping[str, CorpusEntry], roles: DocumentRoles, out: _Once) -> None:
    """Every role is one the client lists for its class; no package shares its matter with
    another document of the set (ADR-0027)."""
    # A matter id is only unique within its source corpus.
    by_matter: dict[tuple[str, str], list[tuple[CorpusEntry, str | None]]] = defaultdict(list)
    for entry in sorted(index.values(), key=lambda e: e.document_id):
        group = roles.group_of(entry.doc_class, entry.group_role)
        if group is None:
            out.add(
                finding(
                    "unknown_group_role",
                    doc=entry.document_id,
                    layer="hub",
                    detail=f"group role {entry.group_role!r} is not a document role of {entry.doc_class!r}",
                ),
                ("unknown_group_role", entry.document_id),
            )
        if entry.matter_id is not None:
            by_matter[(entry.source_corpus or "", entry.matter_id)].append((entry, group))
    for (_, matter), members in sorted(by_matter.items()):
        packages = [e for e, g in members if g == "package"]
        others = len(members) - len(packages)
        if not packages or not others:
            continue
        for entry in packages:
            out.add(
                finding(
                    "package_beside_its_documents",
                    doc=entry.document_id,
                    layer="hub",
                    detail=f"package {entry.group_role!r} shares matter {matter!r} with {others} other "
                    "document(s) of this label set: import packages as their own revision",
                ),
                ("package_beside_its_documents", entry.document_id),
            )


def check_read(
    read: LayerRead,
    profile: ClientProfile,
    snapshots: Sequence[LabelSnapshot] = (),
    extra: Iterable[Finding] = (),
    roles: DocumentRoles = NO_DOCUMENT_ROLES,
) -> QualityReport:
    """Run every record-level check over what the layer readers produced. ``roles`` are the
    client's document roles (ADR-0027); without them every document with a role is unknown."""
    out = _Once()
    for f in (*extra, *read.findings):
        out.add(f)
    have_hub = any(s.kind == "hub" for s in snapshots) or bool(read.corpus)
    if not have_hub:
        out.add(finding("missing_hub", detail="no hub snapshot: nothing to check documents against"))
    counts = Counter(e.document_id for e in read.corpus)
    for doc, n in sorted(counts.items()):
        if n > 1:
            out.add(finding("duplicate_document", doc=doc, layer="hub", detail=f"indexed {n} times"))
    index = corpus_index(read.corpus)
    unverified_in = _text_unverified_owners(snapshots)
    for entry in sorted(index.values(), key=lambda e: e.document_id):
        if not entry.text_verified:
            out.add(
                finding(
                    "text_unverified",
                    doc=entry.document_id,
                    layer="hub",
                    detail="Hub text did not hash to content_sha256 at import",
                    # the Hub snapshot that lists it, so only that snapshot can accept it
                    location=unverified_in.get(entry.document_id),
                )
            )
        spec = profile.classes.get(entry.doc_class)
        if spec is None:
            out.add(
                finding(
                    "unknown_class",
                    doc=entry.document_id,
                    layer="hub",
                    detail=f"class {entry.doc_class!r} is not in profile {profile.client!r}",
                ),
                ("unknown_class", entry.document_id),
            )
        elif entry.subclass is not None and entry.subclass not in spec.subclasses:
            out.add(
                finding(
                    "unknown_subclass",
                    doc=entry.document_id,
                    layer="hub",
                    detail=f"subclass {entry.subclass!r} is not a subclass of {entry.doc_class!r}",
                ),
                ("unknown_subclass", entry.document_id),
            )
    for r in read.records:
        _check_record(r, index, profile, have_hub, out)
    _check_duplicates(read.records, out)
    _check_decisions(read.records, out)
    _check_staged_subclasses(read.records, index, out)
    _check_subclass_corrections(read, index, profile, out)
    _check_document_roles(index, roles, out)

    items = [
        f.model_copy(update={"known": True}) if known_entry(f, snapshots) is not None else f
        for f in out.items
    ]
    return QualityReport(tuple(sorted(items, key=_sort_key)))


def check(
    snapshots: Sequence[LabelSnapshot], profile: ClientProfile, roles: DocumentRoles = NO_DOCUMENT_ROLES
) -> QualityReport:
    """Read and check already-loaded snapshots. A snapshot whose files changed after it was
    loaded is a ``manifest_mismatch`` finding (its rows are left out), never an exception."""
    read = LayerRead()
    extra = []
    for snap in snapshots:
        try:
            part = read_layer(snap, legacy_gold_reviews=profile.legacy_gold_reviews)
            snap.check_manifest()  # the manifest is read after the data: it may have been replaced
        except UnknownSnapshotSchema as exc:
            extra.append(finding("unknown_schema", layer=snap.kind, location=str(exc.path), detail=str(exc)))
            continue
        except ManifestMismatch as exc:
            extra.append(
                finding(
                    "manifest_mismatch",
                    layer=snap.kind,
                    location=str(exc.path),
                    detail=f"{exc.kind}: {exc.detail}",
                )
            )
            continue
        read.extend(part)
    for snap in snapshots:
        pin = profile.legacy_gold_reviews.get(snap.snapshot_id)
        if pin is not None and not is_legacy_gold(snap, profile.legacy_gold_reviews):
            # a rebuilt pre-gate snapshot would silently turn its legacy gold into near_gold
            extra.append(
                finding(
                    "legacy_pin_mismatch",
                    layer=snap.kind,
                    location=snap.snapshot_id,
                    detail=f"the profile pins {snap.snapshot_id!r} at manifest {pin} as a "
                    f"{REVIEW_V1_SCHEMA} review snapshot; it loaded as a {snap.kind} snapshot "
                    f"({snap.manifest.layer_schema}) with manifest {snap.manifest_hash}: "
                    "the pinned snapshot is frozen and never rebuilt",
                )
            )
        text_check = snap.manifest.source.get("text_check")
        if snap.kind == "hub" and not (isinstance(text_check, Mapping) and text_check.get("run") is True):
            extra.append(
                finding(
                    "text_unchecked",
                    layer="hub",
                    location=snap.snapshot_id,
                    detail="the import did not check document text against content_sha256 "
                    "(source.text_check.run is not true): verified means only 'not stale'",
                )
            )
        for key in DROPPED_SOURCE_KEYS:
            entries = snap.manifest.source.get(key)
            if entries:
                n = len(entries) if isinstance(entries, (list, dict)) else 1
                extra.append(
                    finding(
                        "dropped_source_data",
                        layer=snap.kind,
                        location=snap.snapshot_id,
                        detail=f"the importer left {n} source item(s) out (source.{key})",
                    )
                )
    return check_read(read, profile, snapshots, extra, roles)


def check_dirs(
    directories: Iterable[Path | str], profile: ClientProfile, roles: DocumentRoles = NO_DOCUMENT_ROLES
) -> tuple[QualityReport, tuple[LabelSnapshot, ...]]:
    """Load and check snapshot directories. A snapshot that fails to load (or whose layer
    schema this code cannot read) is a finding and is left out; the others are still
    checked. Returns the report and the snapshots that loaded, safe to ``read_layers``."""
    loaded: list[LabelSnapshot] = []
    extra: list[Finding] = []
    seen: set[str] = set()
    for directory in directories:
        try:
            snap = load_snapshot(directory)
        except ManifestMissing as exc:
            extra.append(finding("manifest_missing", location=str(exc.path), detail=str(exc)))
            continue
        except ManifestMismatch as exc:
            extra.append(
                finding("manifest_mismatch", location=str(exc.path), detail=f"{exc.kind}: {exc.detail}")
            )
            continue
        except UnknownSnapshotSchema as exc:
            extra.append(finding("unknown_schema", location=str(exc.path), detail=str(exc)))
            continue
        if not supports(snap.kind, snap.manifest.layer_schema):
            path = snap.directory / "manifest.json"
            extra.append(
                finding(
                    "unknown_schema",
                    location=str(path),
                    detail=str(UnknownSnapshotSchema(snap.manifest.layer_schema, path)),
                )
            )
            continue
        if snap.snapshot_id in seen:
            extra.append(
                finding(
                    "duplicate_snapshot",
                    location=str(directory),
                    detail=str(DuplicateSnapshot(snap.snapshot_id)),
                )
            )
            continue
        seen.add(snap.snapshot_id)
        loaded.append(snap)
    loaded.sort(key=lambda s: s.snapshot_id)
    report = check(loaded, profile, roles)
    if extra:
        report = QualityReport(tuple(sorted((*report.findings, *extra), key=_sort_key)))
    return report, tuple(loaded)


def verify(report: QualityReport, *, strict: bool = False) -> int:
    """Exit code for a report: 0 when it has no error, 1 otherwise. With ``strict``, a
    warning that its snapshot's ``known_warnings`` does not accept is also a failure."""
    return 0 if report.ok and not (strict and report.unknown_warnings) else 1
