"""Field evidence: for every field of the client profile, how much non-empty, varied truth the
label snapshots hold, per experiment set and per subclass (core extraction schema design,
section 1). The numbers decide whether a field can be measured; the evidence rules
(``evidence_rules.py``) read them.

**Two header shapes under one schema id.** A ``mailroom-labels/field-evidence/v1`` report names
the scoring profile by ``scoring_profile`` (the file name and its whole-file sha256) up to the
reports dated 2026-12-08, and by ``scoring_fields`` (``scoring_fields_ref``: the hash of the
field types and offering subclasses the report reads) from 2026-12-09 (owner ruling
2026-12-09). The id stays ``v1``: dated reports are never rewritten, and the derivation's input
check (``extraction_schema.check_inputs_agree``) reads neither key, so both shapes stay valid.

Counted over the **verified** documents of a resolved label set only. An unverified document
is counted and listed by id per class, never used. Every document of the set must have a set
in the split assignments: a missing one is an error (``ConfigError``), never a skip. A retired
member of a set (``SplitAssignments.is_retired``: the sandbox's spent held-out documents) is
counted under its own bucket ``<set>-retired`` (one of the report's ``sets``), never in its set.

**Pooled counts leave some sets out.** A document in a set named by ``pooled_exclude_sets`` (the
evidence rules' key of that name: ``heldout`` and ``heldout-retired`` for the committed client,
the owner's answer of 2026-12-04 that the evidence rules count only ``pool``, ``calibration``
and ``dev``) adds to the per-set columns (``*_by_set``, ``valued_by_set_by_tier``) and to the
document counts only. It never adds to the pooled ``labelled``, ``valued``,
``labelled_by_tier``, ``valued_by_tier``, the value counts behind ``dominant_share`` and
``within_subclass_dominant_share``: those are what the evidence rules and the schema derivation
read as "pooled". The document counts (``verified_documents``, ``documents``) keep every set,
beside their ``*_by_set`` split; the readers size their bars and the family member eligibility on
the pooled sets' documents by leaving the excluded sets' ``documents_by_set`` out
(``evidence_rules.pooled_documents``). The replication check on the held-out set
(``schema_families.heldout_failing``) reads that set's own columns, which stay. The report lists
the excluded sets (``pooled_exclude_sets``).

Per field (of each class the profile defines):

- ``type``: the client profile's type; ``scoring_type``: the scoring profile's type, or None
  when the scoring profile does not declare the field (a test checks they agree wherever both
  exist);
- ``scope``: ``class`` when the scoring profile offers the field on every subclass, else
  ``subclass``, with ``offered_by`` naming the subclasses that offer it;
- ``labelled``: verified documents outside the excluded sets whose resolved label of the field
  is scorable (populated or a documented absence) and in a counted tier; ``valued``: of those,
  the ones whose value is populated and non-empty; each also per set (``*_by_set``, every set,
  excluded ones included) and per tier (``*_by_tier``, every tier, counted or not, so a reader
  sees which tiers a count rests on; excluded sets left out, as for the pooled count), and
  ``valued`` per set and tier (``valued_by_set_by_tier``, every set and every tier);
- ``dominant_share``: the share of the most common value among the labelled documents (pooled:
  excluded sets left out), an empty value (absent, ``""``, ``[]``, ``{}``) being one value; no
  minimum count. The value
  itself is printed only as its token (type, size, short sha256), never as text;
- ``within_subclass_dominant_share`` (class-scoped fields): the document-weighted mean over
  subclasses of each subclass's dominant share, that is how far the subclass alone predicts
  the value;
- ``by_subclass``: ``documents`` (and ``documents_by_set``), ``labelled``, ``valued``,
  ``labelled_by_set``, ``valued_by_set``, the same three tier breakdowns as the field (``labelled_by_tier``,
  ``valued_by_tier``, ``valued_by_set_by_tier``) and ``dominant_share`` per subclass with a
  verified document; for a subclass-scoped field the rules read these. Subclasses are keyed by
  their schema name when the report is built with ``subclass_names``.

Which tiers count is a parameter (``counted_tiers``, by default every tier): the gold gate
design (section 2) lets field evidence count silver labels, and the report states which tiers
each count rests on. Values are compared as canonical JSON, a list as the multiset of its
items. Output is plain JSON with sorted keys and shares rounded to six places, so the same
input gives the same bytes whatever the input order.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from hashlib import sha256
from pathlib import Path
from typing import Any

import yaml

from mailroom_labels.errors import ConfigError
from mailroom_labels.evidence_rules import pooled_documents
from mailroom_labels.models import TIERS, DocumentLabels
from mailroom_labels.profile import ClientProfile, load_unique_yaml
from mailroom_labels.splits import RETIRED_SUFFIX, SplitAssignments, load_splits
from mailroom_labels.subclass_names import SubclassNames, load_subclass_names
from mailroom_record.hashing import canonical_json

__all__ = [
    "EVIDENCE_REPORT_SCHEMA",
    "ScoringField",
    "evidence_from_files",
    "field_evidence",
    "is_empty_value",
    "read_scoring_fields",
    "render_evidence_markdown",
    "report_json",
    "scoring_fields_ref",
    "value_token",
]

EVIDENCE_REPORT_SCHEMA = "mailroom-labels/field-evidence/v1"
#: The canonical form ``scoring_fields_ref`` hashes (its docstring); a change to what it hashes
#: is a new form id.
SCORING_FIELDS_FORM = "mailroom-labels/scoring-fields/v1"
_EMPTY_KEY = "\x00empty"
_NO_SUBCLASS = "(none)"
_PLACES = 6

#: ``(type, offered_by)`` of one scoring-profile field; ``offered_by`` is None when every
#: subclass of the class offers it.
ScoringField = tuple[str, tuple[str, ...] | None]


def read_scoring_fields(path: Path | str) -> dict[str, dict[str, ScoringField]]:
    """The declared fields of every class of a Dojo scoring profile (``scoring.yaml``), read as
    plain configuration (the labels package never imports the Dojo): ``{class: {field: (type,
    offered_by)}}``. A field written as ``name: <type>`` is offered on every subclass; one
    written as a mapping may name ``subclasses``. Raises ``ConfigError`` on a shape it cannot
    read."""
    path = Path(path)
    try:
        raw = load_unique_yaml(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError, RecursionError) as exc:
        raise ConfigError(path, [f"cannot read: {exc}"]) from exc
    classes = raw.get("classes") if isinstance(raw, dict) else None
    if not isinstance(classes, list):
        raise ConfigError(path, ["classes must be a list"])
    out: dict[str, dict[str, ScoringField]] = {}
    problems: list[str] = []
    for spec in classes:
        key = spec.get("key") if isinstance(spec, dict) else None
        fields = spec.get("fields", {}) if isinstance(spec, dict) else None
        if not isinstance(key, str) or not isinstance(fields, dict):
            problems.append(f"a class entry has no key or no fields mapping: {key!r}")
            continue
        declared: dict[str, ScoringField] = {}
        for name, value in fields.items():
            if isinstance(value, str):
                declared[name] = (value, None)
            elif isinstance(value, dict) and isinstance(value.get("type"), str):
                subs = value.get("subclasses")
                if subs is not None and not (
                    isinstance(subs, list) and all(isinstance(s, str) and s.strip() for s in subs)
                ):
                    problems.append(f"{key}.{name}: subclasses must be a list of subclass names")
                    continue
                declared[name] = (value["type"], tuple(subs) if subs else None)
            else:
                problems.append(f"{key}.{name}: no type")
        out[key] = declared
    if problems:
        raise ConfigError(path, problems)
    return out


def scoring_fields_ref(
    name: str, scoring_fields: Mapping[str, Mapping[str, ScoringField]], profile: ClientProfile
) -> dict[str, str]:
    """The scoring profile as the field evidence report and the label EDA digest name it: its file
    name and the sha256 of only what the field evidence report reads from it (owner ruling
    2026-12-09), never the whole file's; the digest records the same hash, so the two stay in
    step, and an edit to a threshold, an audit or a vocabulary leaves both reports alone.

    Hashed (form ``SCORING_FIELDS_FORM``): the canonical JSON (``mailroom_record.hashing``: keys
    sorted, no whitespace, UTF-8) of ``{class: {field: {"type": <type>, "subclasses": <sorted,
    unique subclass names, or null when every subclass offers it>}}}`` over the fields of the
    client profile's classes that the scoring profile declares (``read_scoring_fields``). A field
    the client profile lacks is never read and is left out; a profile field the scoring profile
    does not declare is absent from its class. The key is ``fields_sha256``, never ``sha256``,
    so a reader cannot take it for a file hash: reports written before the ruling carry the
    whole-file hash under ``scoring_profile`` instead, and stay as written."""
    form: dict[str, dict[str, dict[str, Any]]] = {}
    for cls, spec in profile.classes.items():
        declared = scoring_fields.get(cls, {})
        form[cls] = {
            field: {
                "type": declared[field][0],
                "subclasses": None if declared[field][1] is None else sorted(set(declared[field][1])),
            }
            for field in spec.fields
            if field in declared
        }
    return {
        "name": name,
        "canonical_form": SCORING_FIELDS_FORM,
        "fields_sha256": sha256(canonical_json(form)).hexdigest(),
    }


def is_empty_value(value: Any) -> bool:
    """True for an absent value: None, blank text, an empty list or object."""
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def _value_key(value: Any) -> str:
    """One key per distinct truth value: every empty value is one key; a list is the multiset
    of its items (order does not matter); anything else is its canonical JSON."""
    if is_empty_value(value):
        return _EMPTY_KEY
    if isinstance(value, list):
        return json.dumps(sorted(canonical_json(v).decode("utf-8") for v in value))
    return canonical_json(value).decode("utf-8")


def value_token(value: Any) -> str:
    """A label value as our own token: its JSON type, size and the first 12 hex digits of the
    sha256 of its canonical JSON, never its text (the labels reports' rule). ``null``,
    ``true`` and ``false`` are printed as they are."""
    if value is None or isinstance(value, bool):
        return json.dumps(value)
    digest = sha256(canonical_json(value)).hexdigest()[:12]
    if isinstance(value, str):
        return f"string of {len(value)} chars, sha256:{digest}"
    if isinstance(value, list):
        return f"list of {len(value)}, sha256:{digest}"
    if isinstance(value, dict):
        return f"object of {len(value)} keys, sha256:{digest}"
    return f"number, sha256:{digest}"


def _share(part: int, whole: int) -> float | None:
    return None if whole == 0 else round(part / whole, _PLACES)


class _Tally:
    """Counts for one (field) or one (field, subclass) cell."""

    def __init__(self, sets: Sequence[str]) -> None:
        self.labelled = 0
        self.valued = 0
        self.labelled_by_set = dict.fromkeys(sets, 0)
        self.valued_by_set = dict.fromkeys(sets, 0)
        self.labelled_by_tier = dict.fromkeys(TIERS, 0)
        self.valued_by_tier = dict.fromkeys(TIERS, 0)
        self.valued_by_set_by_tier = {s: dict.fromkeys(TIERS, 0) for s in sets}
        self.values: Counter[str] = Counter()
        self.example: dict[str, Any] = {}

    def add(self, set_name: str, tier: str, value: Any, valued: bool, counted: bool, pooled: bool) -> None:
        """Count one label. ``counted``: its tier is counted; ``pooled``: its set is not one of
        the excluded sets, so it adds to the pooled and per-tier counts as well as its set's."""
        self.valued_by_set_by_tier[set_name][tier] += valued
        if counted:
            self.labelled_by_set[set_name] += 1
            self.valued_by_set[set_name] += valued
        if not pooled:
            return
        self.labelled_by_tier[tier] += 1
        self.valued_by_tier[tier] += valued
        if not counted:
            return
        self.labelled += 1
        self.valued += valued
        key = _value_key(value)
        self.values[key] += 1
        self.example.setdefault(key, None if key == _EMPTY_KEY else value)

    def top(self) -> tuple[str | None, int]:
        if not self.values:
            return None, 0
        key, count = min(self.values.items(), key=lambda kv: (-kv[1], kv[0]))
        return key, count


def field_evidence(
    documents: Iterable[DocumentLabels],
    profile: ClientProfile,
    splits: SplitAssignments,
    scoring_fields: Mapping[str, Mapping[str, ScoringField]],
    *,
    pooled_exclude_sets: Sequence[str],
    counted_tiers: Sequence[str] = TIERS,
    header: Mapping[str, Any] | None = None,
    subclass_names: SubclassNames | None = None,
) -> dict[str, Any]:
    """The field evidence report as a JSON-safe dict (see the module docstring). ``header`` is
    copied into the report as given (the label set's and the split's identities and hashes).
    With ``subclass_names``, documents are counted under their subclass's schema name
    (``mailroom_labels.subclass_names``), not the dataset's. ``pooled_exclude_sets`` (required,
    from the evidence rules; empty pools every set) names the sets left out of the pooled
    counts; each must be a set of the split or its ``<set>-retired`` bucket (``ConfigError``)."""
    names = subclass_names or SubclassNames()
    unknown = sorted(set(counted_tiers) - set(TIERS))
    if unknown or not counted_tiers:
        raise ValueError(f"counted_tiers must name tiers of {TIERS}, got {list(counted_tiers)}")
    counted = frozenset(counted_tiers)
    # A retired member keeps its set in the split but is counted apart from it, under
    # ``<set>-retired``, as the sandbox leaves it out of its set's draw.
    sets = tuple(sorted({*splits.sets, *(f"{s}{RETIRED_SUFFIX}" for s in splits.retired())}))
    known = {*splits.sets, *(f"{s}{RETIRED_SUFFIX}" for s in splits.sets)}
    bad = [s for s in pooled_exclude_sets if s not in known]
    if bad:
        raise ConfigError(
            None, [f"pooled_exclude_sets: {s!r} is not a set of split {splits.split_id!r}" for s in bad]
        )
    excluded = frozenset(pooled_exclude_sets)
    docs = sorted(documents, key=lambda d: d.document_id)
    missing = [d.document_id for d in docs if splits.set_of(d.document_id) is None]
    if missing:
        raise ConfigError(
            None,
            [f"{doc}: has no set in split {splits.split_id!r}" for doc in missing[:20]]
            + ([f"and {len(missing) - 20} more"] if len(missing) > 20 else []),
        )

    per_class: dict[str, dict[str, Any]] = {}
    for cls, spec in sorted(profile.classes.items()):
        per_class[cls] = {
            "documents": 0,
            "documents_by_set": dict.fromkeys(sets, 0),
            "subclass_documents": {},
            "subclass_documents_by_set": defaultdict(lambda: dict.fromkeys(sets, 0)),
            "unverified": [],
            "tallies": {f: _Tally(sets) for f in spec.fields},
            "sub_tallies": {f: defaultdict(lambda: _Tally(sets)) for f in spec.fields},
        }
    for doc in docs:
        if doc.doc_class not in per_class:
            continue  # a class the profile does not know has no field to report
        row = per_class[doc.doc_class]
        if not doc.verified:
            row["unverified"].append(doc.document_id)
            continue
        set_name = splits.set_of(doc.document_id) or ""
        if splits.is_retired(doc.document_id):
            set_name += RETIRED_SUFFIX
        sub = names.schema_name(doc.doc_class, doc.subclass) or _NO_SUBCLASS
        row["documents"] += 1
        row["documents_by_set"][set_name] += 1
        row["subclass_documents"][sub] = row["subclass_documents"].get(sub, 0) + 1
        row["subclass_documents_by_set"][sub][set_name] += 1
        for name in doc.scorable_fields:
            if name not in row["tallies"]:
                continue
            label = doc.fields[name]
            valued = label.presence == "populated" and not is_empty_value(label.value)
            is_counted = label.tier in counted
            pooled = set_name not in excluded
            row["tallies"][name].add(set_name, label.tier, label.value, valued, is_counted, pooled)
            row["sub_tallies"][name][sub].add(set_name, label.tier, label.value, valued, is_counted, pooled)

    classes: dict[str, Any] = {}
    for cls, row in per_class.items():
        declared = scoring_fields.get(cls, {})
        subclass_docs = dict(sorted(row["subclass_documents"].items()))
        fields: dict[str, Any] = {}
        for name, tally in sorted(row["tallies"].items()):
            scoring = declared.get(name)
            offered = scoring[1] if scoring is not None else None
            if offered is not None:  # the scoring profile may spell a subclass as the dataset does
                offered = tuple(sorted({names.schema_name(cls, s) or s for s in offered}))
            top_key, top_count = tally.top()
            subs = row["sub_tallies"][name]
            by_subclass = {}
            within_top = 0
            for sub in sorted(set(subclass_docs) | set(offered or ())):
                st = subs.get(sub) or _Tally(sets)
                s_key, s_count = st.top()
                within_top += s_count
                by_subclass[sub] = {
                    "documents": subclass_docs.get(sub, 0),
                    "documents_by_set": dict(
                        row["subclass_documents_by_set"].get(sub) or dict.fromkeys(sets, 0)
                    ),
                    "labelled": st.labelled,
                    "valued": st.valued,
                    "labelled_by_set": dict(st.labelled_by_set),
                    "valued_by_set": dict(st.valued_by_set),
                    "labelled_by_tier": dict(st.labelled_by_tier),
                    "valued_by_tier": dict(st.valued_by_tier),
                    "valued_by_set_by_tier": {k: dict(v) for k, v in st.valued_by_set_by_tier.items()},
                    "dominant_share": _share(s_count, st.labelled),
                }
            fields[name] = {
                "type": profile.classes[cls].fields[name].type,
                "scoring_type": scoring[0] if scoring is not None else None,
                "scope": "class" if offered is None else "subclass",
                "offered_by": list(offered) if offered is not None else None,
                "labelled": tally.labelled,
                "valued": tally.valued,
                "labelled_by_set": dict(tally.labelled_by_set),
                "valued_by_set": dict(tally.valued_by_set),
                "labelled_by_tier": dict(tally.labelled_by_tier),
                "valued_by_tier": dict(tally.valued_by_tier),
                "valued_by_set_by_tier": {k: dict(v) for k, v in tally.valued_by_set_by_tier.items()},
                "dominant_share": _share(top_count, tally.labelled),
                "dominant_value": (
                    None
                    if top_key is None
                    else "(empty)"
                    if top_key == _EMPTY_KEY
                    else value_token(tally.example[top_key])
                ),
                "within_subclass_dominant_share": (
                    _share(within_top, tally.labelled) if offered is None else None
                ),
                "by_subclass": by_subclass,
            }
        classes[cls] = {
            "verified_documents": row["documents"],
            "verified_documents_by_set": dict(row["documents_by_set"]),
            "subclass_documents": subclass_docs,
            "unverified_documents": len(row["unverified"]),
            "unverified_document_ids": sorted(row["unverified"]),
            "fields": fields,
        }
    return {
        "report": EVIDENCE_REPORT_SCHEMA,
        "client": profile.client,
        **dict(header or {}),
        "counted_tiers": [t for t in TIERS if t in counted],
        "pooled_exclude_sets": sorted(excluded),
        "sets": list(sets),
        "classes": classes,
    }


def _depth(value: Any) -> int:
    """How deep lists and mappings nest: 0 for a plain value, 1 for a list of plain values."""
    if isinstance(value, dict):
        return 1 + max((_depth(v) for v in value.values()), default=0)
    if isinstance(value, list):
        return 1 + max((_depth(v) for v in value), default=0)
    return 0


def _is_leaf(value: Any) -> bool:
    """A list or mapping at most two levels deep (a by-tier count, a by-set-by-tier count, a
    list of ids): written on one line."""
    return _depth(value) <= 2


def _json_lines(value: Any, indent: int) -> str:
    pad, inner = " " * indent, " " * (indent + 2)
    if not isinstance(value, (dict, list)) or _is_leaf(value) or not value:
        return json.dumps(value, sort_keys=True)
    if isinstance(value, dict):
        body = ",\n".join(
            f"{inner}{json.dumps(k)}: {_json_lines(v, indent + 2)}" for k, v in sorted(value.items())
        )
        return "{\n" + body + "\n" + pad + "}"
    return "[\n" + ",\n".join(f"{inner}{_json_lines(v, indent + 2)}" for v in value) + "\n" + pad + "]"


def report_json(report: Mapping[str, Any]) -> str:
    """The report as the committed JSON text: sorted keys, two-space indent, and every list or
    mapping at most two levels deep (a by-tier or by-set count, a by-set-by-tier count, a list
    of ids) on one line, so the per-tier breakdowns stay readable. Parses back to the same object; the same
    report always gives the same text."""
    return _json_lines(report, 0) + "\n"


def _file_ref(path: Path) -> dict[str, str]:
    """A config file as the report names it: its file name and sha256, never a local path."""
    return {"name": path.name, "sha256": sha256(path.read_bytes()).hexdigest()}


def evidence_from_files(
    *,
    profile: Path | str,
    label_sets: Path | str,
    label_set: str,
    labels_root: Path | str,
    splits: Path | str,
    scoring: Path | str,
    pooled_exclude_sets: Sequence[str],
    counted_tiers: Sequence[str] = TIERS,
    subclass_names: Path | str | None = None,
) -> dict[str, Any]:
    """Load the named label set (strictly: ``QualityGateFailed`` on any error or unknown
    warning), the split and the scoring profile, and return ``field_evidence`` with a header
    naming each input by id and hash: the label set's snapshots and their manifest hashes, the
    split's manifest hash, the profile's sha256, the hash of the scoring profile's field types
    (``scoring_fields``: ``scoring_fields_ref``, not the file's sha256, so a scoring edit that
    changes no field type leaves the report byte-identical) and, with ``subclass_names``, that
    file's sha256 (documents are then counted by schema subclass name).
    ``pooled_exclude_sets`` is the evidence rules' key of that name (``field_evidence``)."""
    from mailroom_labels.labelset import label_set_directories, load_label_set
    from mailroom_labels.profile import load_profile

    profile_path, scoring_path = Path(profile), Path(scoring)
    prof = load_profile(profile_path)
    loaded = load_label_set(label_set_directories(label_sets, label_set, labels_root), prof)
    split = load_splits(splits)
    scoring_fields = read_scoring_fields(scoring_path)
    header = {
        "label_set": {
            "name": label_set,
            "manifest_hash": loaded.manifest_hash,
            "snapshots": [dict(r) for r in loaded.snapshot_refs()],
        },
        "split": {"split_id": split.split_id, "manifest_hash": split.manifest_hash},
        "profile": _file_ref(profile_path),
        "scoring_fields": scoring_fields_ref(scoring_path.name, scoring_fields, prof),
    }
    names = None
    if subclass_names is not None:
        names = load_subclass_names(subclass_names, prof, required=True)
        header["subclass_names"] = dict(names.ref)
    return field_evidence(
        loaded.documents(),
        prof,
        split,
        scoring_fields,
        pooled_exclude_sets=pooled_exclude_sets,
        counted_tiers=counted_tiers,
        header=header,
        subclass_names=names,
    )


def _fmt(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def _cell(text: str) -> str:
    return str(text).replace("\\", "\\\\").replace("|", "\\|")


def _verdict_cell(evidence: Mapping[str, Any]) -> str:
    """``pass``, or ``fail:`` and the failing rules (``mailroom_labels.evidence_rules``)."""
    return "pass" if not evidence["failing"] else "fail: " + ", ".join(evidence["failing"])


def render_evidence_markdown(report: Mapping[str, Any]) -> str:
    """A Markdown rendering of ``field_evidence(...)``: the header, then per class a field table
    and, for subclass-scoped fields, a per-subclass table with each subclass's documents over
    every set and in the pooled sets (``evidence_rules.pooled_documents``), which its scaled
    bars are sized on. A report judged by the evidence rules
    (``mailroom_labels.evidence_rules.judge_report``) also shows the rules' status, the passing
    fields and a verdict column. Counts, field names, hashes and tokens only."""
    sets = list(report["sets"])
    judged = "evidence_rules" in report
    lines = [f"# Field evidence: {report['client']}", ""]
    rules = report.get("evidence_rules")
    if rules is not None:
        lines += [
            f"**Evidence rules: {rules['name']} version {rules['version']}, status {rules['status']}.** "
            + (
                "Every threshold is provisional until the threshold method sets it "
                f"({rules['threshold_method']}). "
                if rules["status"] == "provisional"
                else ""
            )
            + "The rules gate; they do not pick.",
            "",
        ]
    shown_apart = {"report", "client", "classes", "sets", "counted_tiers", "pooled_exclude_sets"}
    for key in sorted(k for k in report if k not in shown_apart):
        lines.append(f"- {key}: `{json.dumps(report[key], sort_keys=True)}`")
    excluded = list(report.get("pooled_exclude_sets", []))
    lines += [
        f"- counted tiers: {', '.join(report['counted_tiers'])} (every count below rests on these; "
        "`by tier` columns show all tiers)",
        f"- sets: {', '.join(sets)}",
        "- pooled counts leave out: "
        + (
            f"{', '.join(excluded)} (their documents count only in their own `Valued <set>` columns; "
            "`Labelled`, `Valued`, the by-tier columns, the shares and the documents the scaled "
            "bars are sized on leave them out)"
            if excluded
            else "none (every set is pooled)"
        ),
        "",
        "Counts are documents. `valued` counts non-empty truth; `labelled` adds documented absences. "
        "Dominant share: the most common value's share of the labelled documents (empty is one value). "
        "Values appear only as tokens.",
        "",
    ]
    for cls, c in report["classes"].items():
        by_set = ", ".join(f"{s} {c['verified_documents_by_set'][s]}" for s in sets)
        lines += [
            f"## {cls}",
            "",
            f"Verified documents: {c['verified_documents']} "
            f"({by_set}); "
            f"unverified, not used: {c['unverified_documents']}.",
            "",
        ]
        if judged:
            passing = ", ".join(c["passing_fields"]) or "none"
            unconfirmed = ", ".join(c.get("unconfirmed_only_fields", [])) or "none"
            lines += [f"Fields that pass the evidence rules: {_cell(passing)}.", ""]
            if "unconfirmed_only_fields" in c:
                lines += [
                    "Fields failing only `unconfirmed_by_truth` (enough tier-weighted truth, too little "
                    f"gold or ground truth; gold gate candidates): {_cell(unconfirmed)}.",
                    "",
                ]
            class_measures = next(
                (f["evidence"]["measures"] for f in c["fields"].values() if "measures" in f["evidence"]),
                None,
            )
            if class_measures and class_measures["bars"]:
                shown = ", ".join(f"{k} {v}" for k, v in class_measures["bars"].items())
                lines += [
                    f"Class-scope bars, scaled to the class's {class_measures['documents']} documents "
                    f"in the pooled sets: {shown}.",
                    "",
                ]
        lines += [
            "| Field | Type | Scope | Labelled | Valued | "
            + " | ".join(f"Valued {s}" for s in sets)
            + " | Valued by tier (gold/gt/silver) | Dominant share | Within-subclass share"
            + " | Dominant value |"
            + (" Verdict |" if judged else ""),
            "| --- | --- | --- | ---: | ---: | "
            + " | ".join("---:" for _ in sets)
            + " | --- | ---: | ---: | --- |"
            + (" --- |" if judged else ""),
        ]
        for name, f in c["fields"].items():
            tiers = "/".join(str(f["valued_by_tier"][t]) for t in TIERS)
            scope = "class" if f["scope"] == "class" else f"subclass ({len(f['offered_by'])})"
            lines.append(
                f"| {_cell(name)} | {f['type']} | {scope} | {f['labelled']} | {f['valued']} | "
                + " | ".join(str(f["valued_by_set"][s]) for s in sets)
                + f" | {tiers} | {_fmt(f['dominant_share'])} | {_fmt(f['within_subclass_dominant_share'])} | "
                f"{_cell(_fmt(f['dominant_value']))} |"
                + (f" {_verdict_cell(f['evidence'])} |" if judged else "")
            )
        lines.append("")
        scoped = {n: f for n, f in c["fields"].items() if f["scope"] == "subclass"}
        if scoped:
            lines += [
                f"### {cls}: subclass-scoped fields",
                "",
                "| Field | Subclass | Documents | Pooled documents | Labelled | Valued | Valued per set"
                + " | Valued by tier (gold/gt/silver) | Dominant share |"
                + (" Verdict |" if judged else ""),
                "| --- | --- | ---: | ---: | ---: | ---: | --- | --- | ---: |" + (" --- |" if judged else ""),
            ]
            for name, f in scoped.items():
                for sub in f["offered_by"]:
                    s = f["by_subclass"][sub]
                    per_set = ", ".join(f"{k} {s['valued_by_set'][k]}" for k in sets)
                    sub_tiers = "/".join(str(s["valued_by_tier"][t]) for t in TIERS)
                    pooled = pooled_documents(s["documents"], s["documents_by_set"], excluded)
                    lines.append(
                        f"| {_cell(name)} | {_cell(sub)} | {s['documents']} | {pooled} | {s['labelled']} | "
                        f"{s['valued']} | {per_set} | {sub_tiers} | {_fmt(s['dominant_share'])} |"
                        + (f" {_verdict_cell(s['evidence'])} |" if judged else "")
                    )
            lines.append("")
    return "\n".join(lines)
