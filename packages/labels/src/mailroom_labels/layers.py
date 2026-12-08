"""Layer readers: turn each snapshot kind's native rows into ``LayerRecord``s.

Native shapes (one JSON object per line), keyed by the manifest's ``kind`` and
``layer_schema``:

``hub`` / ``mailroom-labels/hub/v2`` — one row per dataset document (rank ``hub`` for a
populated field, ``hub:absent`` for a documented absence or ``not_applicable``)::

    {"document_id", "doc_class", "subclass", "split", "content_sha256", "filename",
     "source_corpus", "group_role", "matter_id",
     "fields": {<field>: {"value": <json>, "presence": <presence>}}}

  ``source_corpus``, ``group_role`` and ``matter_id`` are the dataset's own routing columns,
  each a name or null: the corpus a document comes from, its place in a claim file or package
  (a claim form, an attachment, a whole package) and the matter its file belongs to
  (ADR-0027). Null means the dataset did not say: a standalone document. A v1 row
  (``mailroom-labels/hub/v1``, without the three keys) is upgraded at read time with all
  three null.

  ``presence`` is ``populated``, ``schema_documented_absence``, ``not_applicable`` or
  ``unlabeled``; an ``unlabeled`` field yields no label. Every row also becomes a
  ``CorpusEntry``. The manifest's ``source.text_unverified_documents`` (a list of document
  ids whose Hub text did not hash to ``content_sha256`` at import) marks entries unverified.

``interim`` / ``mailroom-interim-labels/v1`` — the sandbox interim overlay, one row per
document: ``{"doc_id", "doc_class", "doc_subclass", "doc_sha256", "labels": {<field>:
{"status", "value", "basis", "use_as_truth", ...}}, "source": {"gate_run", ...}}``.
  ``status`` ``gap_fill``, ``derived`` and ``correction`` are truth; ``disputed`` is recorded
  under the untrusted rank ``interim:disputed``. ``use_as_truth`` must follow the status: a
  label whose flag contradicts it is an ``inconsistent_truth_flag`` finding and is recorded
  under the untrusted rank ``interim:flag_mismatch``, never applied as truth.
  Presence is ``schema_documented_absence`` for a null value, else ``populated`` (the
  sandbox's ``apply_overlay`` rule).

``near_gold`` / ``mailroom-interim-labels/v1`` — the sandbox near-gold overlay: the same
outer shape; every label has ``basis`` ``near_gold:<how>`` and a ``presence``. Its native
``status`` word is the overlay's (``gap_fill``) and is ignored: the layer is near_gold.

``staged`` / ``mailroom-labels/staged/v1`` — a staged overlay cut (the sandbox's rc.19), one
row per document (rank and status ``staged``, tier silver; ADR-0011)::

    {"document_id", "doc_class", "subclass", "content_sha256",
     "fields": {<field>: {"value": <json>, "presence": <presence>}}}

  ``presence`` is ``populated``, ``schema_documented_absence`` or ``not_applicable``;
  ``content_sha256`` is 16 to 64 lowercase hex digits or null. The rows add no corpus entry:
  the Hub stays the index, so a staged label whose hash or class disagrees with it is stale.
  Its ``subclass`` is the sandbox's reviewed subclass correction: never staleness, and the
  document's subclass when a staged snapshot covers it (``resolve``). The subclass travels on
  the field labels, so a row with an empty ``fields`` is a ``malformed_record``, never a
  subclass correction dropped silently.

``transformed`` / ``mailroom-labels/transformed/v1`` — labels a versioned transform derives
from an expert label set the Hub publishes (MAUD answers, CUAD annotations; ADR-0017), one
(document, field) per line::

    {"doc_id", "doc_class", "field", "value", "presence", "status", "trace"}

  ``status`` is ``transformed_exact`` (rank ``transformed:exact``: the rule needs no judgement)
  or ``transformed_heuristic`` (rank ``transformed:heuristic``: a parser's guess); any other
  status is a ``malformed_record``. A row carries no ``tier``: the profile's tier map gives it.
  ``value`` and ``presence`` are read as written (an annotated contract with no span for a field
  is an exact ``schema_documented_absence``, which keeps the exact rank). ``trace`` is an object
  naming the source cell by hashes and offsets only, never its text; the reader checks two of its
  keys: ``grade`` must agree with the status (``exact`` or ``heuristic``), and
  ``content_sha256`` (the Hub row's document hash, 16 to 64 lowercase hex digits or null) is the
  label's hash for the staleness check. The rows add no corpus entry and name no subclass.

``subclass_correction`` / ``mailroom-labels/subclass-corrections/v1`` — reviewed subclass
decisions (the sandbox's ``data/labels/review/subclass_corrections.jsonl``), one per line::

    {"document_id", "doc_class", "hub_subclass", "subclass", "verdict", "reviewed_at",
     "reviewer"}

  ``verdict`` is ``correct`` (the Hub's ``hub_subclass`` is wrong and ``subclass`` is right)
  or ``rejected`` (the Hub subclass stands). The rows yield no label: each becomes a
  ``SubclassCorrection`` in ``LayerRead.subclass_corrections``, which ``resolve`` consults
  (a ``correct`` decision that fits the index is the document's subclass, and a layer row
  carrying it is not stale) and the quality gate checks against the index.

``review`` / ``mailroom-labels/review/v2`` (current) — v1 (below) plus ``reviewer.id`` and
``reviewer.initials`` (id a name or null; initials 2 to 6 capital letters or null) and an
optional ``gate`` block, null or ``{"round_id", "basis", "signed_by"}``, ``basis`` one of
``GATE_BASES``, ``signed_by`` initials or null. **The gate is the only route to gold**: a
decision is ``review:gold`` only when its gate block names a round (``round_id``) and a
signature (``signed_by``), with basis ``human_decision``
or ``human_audit`` (reviewer ``human``) or ``model_accept_in_passed_round`` (any other
reviewer). A ``legacy_human`` gate is gold only on a row upgraded from v1 in one of the pinned
pre-gate review snapshots (below), never in a native v2 file. Every other decision, a
person's outside a signed round included, is ``review:near_gold``. A gate whose basis does
not fit the reviewer, a ``signed_by`` that is not initials, and a signed ``human_*`` decision
whose reviewer has no initials are ``malformed_record``s. A v1 row whose reviewer already has
an ``id`` or ``initials`` key stays malformed: the upgrade never overwrites them.

``review`` / ``mailroom-labels/review/v1`` — one decision per line: ``{"doc_id", "field",
"verdict", "reviewer": {"model", "role"}, "note"?, "entry": {"value", "evidence"?,
"absent"?, "basis"?}, "origin"?, "reviewed_at"?}``. ``origin`` (a list of
``<source file>:<line>`` strings) and ``reviewed_at`` (a timestamp string or null) are
provenance only and never change how a decision resolves. ``verdict`` is ``correct`` or
``accept``. The v1 -> v2 upgrade (``UPGRADES``) gives a ``human`` decision the gate
``{round_id: null, basis: legacy_human, signed_by: null}`` and any other reviewer's decision
no gate. That gate is gold **only in a pinned pre-gate review snapshot**: the client profile's
``legacy_gold_reviews`` (snapshot id -> manifest hash; the decisions made before the gold gate,
ADR-0011), passed to ``read_layer`` as ``legacy_gold_reviews``. In any other v1 snapshot the
decision is ``review:near_gold``, silver. Source is ``review:<model>-<role>``. An ``absent``
reason makes the presence ``schema_documented_absence``.

A row that does not have its shape, or holds a value a record model refuses, is a
``malformed_record`` finding and yields nothing; a
label with a status its layer does not allow is a ``status_not_allowed`` finding. Readers
never raise on bad rows. A new native version is an entry in ``UPGRADES`` (a function from
the old row to the new one, applied at read time; ADR-0005), never a rewrite of the files.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from mailroom_labels.errors import CorruptLine, UnknownSnapshotSchema
from mailroom_labels.findings import finding
from mailroom_labels.models import (
    PRESENCES,
    RANK_STATUS,
    CorpusEntry,
    Finding,
    LayerRecord,
    SubclassCorrection,
)
from mailroom_labels.snapshot import MANIFEST_NAME, LabelSnapshot, Row

__all__ = [
    "CURRENT_LAYER_SCHEMA",
    "HUB_ROUTING_KEYS",
    "HUB_V1_SCHEMA",
    "SNAPSHOT_SCHEMA",
    "TRANSFORMED_STATUSES",
    "GATE_BASES",
    "HUB_PRESENCES",
    "REVIEW_V1_SCHEMA",
    "HUB_UNLABELED",
    "INITIALS",
    "UPGRADES",
    "LayerRead",
    "corpus_index",
    "corrected_subclasses",
    "hash_matches",
    "is_legacy_gold",
    "read_layer",
    "read_layers",
    "supports",
]

CURRENT_LAYER_SCHEMA: dict[str, str] = {
    "hub": "mailroom-labels/hub/v2",
    "interim": "mailroom-interim-labels/v1",
    "near_gold": "mailroom-interim-labels/v1",
    "review": "mailroom-labels/review/v2",
    "staged": "mailroom-labels/staged/v1",
    "transformed": "mailroom-labels/transformed/v1",
}
#: The current schema of every snapshot kind: the label layers above, and the reviewed
#: subclass decisions, which yield no label (so they are no label layer).
SNAPSHOT_SCHEMA: dict[str, str] = {
    **CURRENT_LAYER_SCHEMA,
    "subclass_correction": "mailroom-labels/subclass-corrections/v1",
}
#: The first Hub row version, without the routing keys; read through the upgrade below. The
#: committed ``hub-ccd040f6`` snapshot is v1.
HUB_V1_SCHEMA = "mailroom-labels/hub/v1"
#: The Hub row keys v2 adds: the dataset's routing columns (ADR-0027).
HUB_ROUTING_KEYS: tuple[str, ...] = ("source_corpus", "group_role", "matter_id")
#: The first review row version, read through the upgrade below. ``import-review`` writes v2
#: (with no gate block); the committed pre-gate snapshot is v1.
REVIEW_V1_SCHEMA = "mailroom-labels/review/v1"

#: How a gate-round decision passed (``gate.basis``). ``legacy_human`` marks a v1 human
#: decision and is gold only through the v1 upgrade of a pinned snapshot.
GATE_BASES = ("human_decision", "human_audit", "model_accept_in_passed_round", "legacy_human")
_HUMAN_BASES = ("human_decision", "human_audit")
_LEGACY = "legacy_human"


def _review_v1_to_v2(row: dict[str, Any]) -> dict[str, Any]:
    """A v1 review decision as v2: no reviewer id or initials, and a ``legacy_human`` gate on
    a human decision (none on any other). A v1 row that already holds a ``gate`` key, or a
    reviewer ``id`` or ``initials`` (keys v1 does not have), is left with them under a marker,
    so the reader reports it as malformed rather than trusting or overwriting them."""
    out = dict(row)
    reviewer = out.get("reviewer")
    if isinstance(reviewer, dict):
        if "id" in reviewer or "initials" in reviewer:
            out["reviewer"] = {**reviewer, "v1_reviewer_with_id_or_initials": True}
        else:
            out["reviewer"] = {**reviewer, "id": None, "initials": None}
    if "gate" in out:
        out["gate"] = {"v1_row_with_a_gate": out["gate"]}
        return out
    human = isinstance(reviewer, dict) and reviewer.get("model") == "human"
    out["gate"] = {"round_id": None, "basis": _LEGACY, "signed_by": None} if human else None
    return out


def _hub_v1_to_v2(row: dict[str, Any]) -> dict[str, Any]:
    """A v1 Hub row as v2: the three routing keys, all null (v1 recorded none of them). A v1
    row that already holds one of them is left with a marker key, so the reader reports it
    as malformed rather than trusting a key its version does not have."""
    out = dict(row)
    if any(key in out for key in HUB_ROUTING_KEYS):
        out["v1_row_with_routing_keys"] = True
        return out
    return {**out, **dict.fromkeys(HUB_ROUTING_KEYS)}


#: ``(kind, old_schema) -> (new_schema, upgrade_row)``. Applied until the current schema.
UPGRADES: dict[tuple[str, str], tuple[str, Callable[[dict[str, Any]], dict[str, Any]]]] = {
    ("review", REVIEW_V1_SCHEMA): (CURRENT_LAYER_SCHEMA["review"], _review_v1_to_v2),
    ("hub", HUB_V1_SCHEMA): (CURRENT_LAYER_SCHEMA["hub"], _hub_v1_to_v2),
}

#: The Hub presence that means "not labelled yet": the reader skips the field (no label).
HUB_UNLABELED = "unlabeled"
#: Every presence the Hub reader accepts; the Hub importer writes no other. A tuple, not a
#: set: ``in`` must answer False for an unhashable value (a list code), never raise.
HUB_PRESENCES: tuple[str, ...] = (*PRESENCES, HUB_UNLABELED)
INTERIM_TRUTH = ("gap_fill", "derived", "correction")
#: The rank of an interim label whose ``use_as_truth`` contradicts its status: recorded, never truth.
FLAG_MISMATCH_RANK = "interim:flag_mismatch"
INTERIM_STATUSES = (*INTERIM_TRUTH, "disputed")
REVIEW_VERDICTS = ("correct", "accept")
_HASH = re.compile(r"^[0-9a-f]{16,64}\Z")
#: A person's initials: 2 to 6 capital letters (``reviewer.initials``, ``gate.signed_by``).
INITIALS = re.compile(r"^[A-Z]{2,6}\Z")  # \Z: "$" would also match before a final newline


@dataclass
class LayerRead:
    """What one snapshot contributed: labels, corpus entries (Hub only), reviewed subclass
    corrections (``subclass_correction`` only) and findings."""

    records: list[LayerRecord] = field(default_factory=list)
    corpus: list[CorpusEntry] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    subclass_corrections: list[SubclassCorrection] = field(default_factory=list)

    def extend(self, other: LayerRead) -> None:
        self.records.extend(other.records)
        self.corpus.extend(other.corpus)
        self.findings.extend(other.findings)
        self.subclass_corrections.extend(other.subclass_corrections)


def hash_matches(label_hash: str | None, index_hash: str | None) -> bool:
    """True when a label's recorded hash names the indexed text: the index hash starts
    with it (the sandbox overlays store a 16-hex prefix). A label with no hash claims
    nothing and matches; a label with a hash cannot match an index without one, and a
    label hash that is not 16 to 64 lowercase hex digits (empty, short, uppercase) never
    matches."""
    if label_hash is None:
        return True
    return bool(_HASH.match(label_hash)) and index_hash is not None and index_hash.startswith(label_hash)


def _is_name(value: object) -> bool:
    return isinstance(value, str) and value != "" and value.strip() == value


def _opt_name(value: object) -> bool:
    return value is None or _is_name(value)


def _opt_initials(value: object) -> bool:
    return value is None or (isinstance(value, str) and bool(INITIALS.match(value)))


class _Ctx:
    """Where a row came from, for findings and records."""

    def __init__(self, snapshot: LabelSnapshot, row: Row) -> None:
        self.snapshot_id = snapshot.snapshot_id
        self.kind = snapshot.kind
        self.row = row
        self.location = f"{snapshot.snapshot_id}/{row.file}:{row.line}"

    def bad(self, detail: str, doc: object = None, fld: object = None) -> Finding:
        return finding(
            "malformed_record",
            doc=doc if isinstance(doc, str) else None,
            field=fld if isinstance(fld, str) else None,
            layer=self.kind,
            detail=detail,
            location=self.location,
        )

    def record(self, **kw: Any) -> LayerRecord:
        return LayerRecord(
            layer=self.kind, snapshot_id=self.snapshot_id, file=self.row.file, line=self.row.line, **kw
        )


#: A label that says ``populated`` must carry a value. A null one is refused, never ranked
#: as a populated label (where the Hub's would outrank an interim gap fill) or skipped.
_POPULATED_NULL = "presence populated with a null value"


def _absence(value: Any) -> str:
    return "schema_documented_absence" if value is None else "populated"


def _read_hub(snap: LabelSnapshot, row: Row, out: LayerRead, unverified: frozenset[str]) -> None:
    ctx, d = _Ctx(snap, row), row.data
    doc = d.get("document_id")
    expected = {"document_id", "doc_class", "subclass", "split", "content_sha256", "filename", "fields"}
    expected |= set(HUB_ROUTING_KEYS)
    problems = []
    if set(d) != expected:
        problems.append(f"keys must be {sorted(expected)}, got {sorted(d)}")
    if not _is_name(doc):
        problems.append("document_id must be a name")
    if not _is_name(d.get("doc_class")):
        problems.append("doc_class must be a name")
    for key in ("subclass", "split", "filename", *HUB_ROUTING_KEYS):
        if not _opt_name(d.get(key)):
            problems.append(f"{key} must be a name or null")
    sha = d.get("content_sha256")
    if sha is not None and not (isinstance(sha, str) and len(sha) == 64 and _HASH.match(sha)):
        problems.append("content_sha256 must be 64 lowercase hex digits or null")
    if not isinstance(d.get("fields"), dict):
        problems.append("fields must be an object")
    if problems:
        out.findings.append(ctx.bad("; ".join(problems), doc))
        return
    out.corpus.append(
        CorpusEntry(
            document_id=doc,
            doc_class=d["doc_class"],
            subclass=d["subclass"],
            split=d["split"],
            content_sha256=sha,
            text_verified=doc not in unverified,
            source_corpus=d["source_corpus"],
            group_role=d["group_role"],
            matter_id=d["matter_id"],
        )
    )
    for fname, lab in sorted(d["fields"].items()):
        if not _is_name(fname) or not isinstance(lab, dict) or set(lab) != {"value", "presence"}:
            out.findings.append(ctx.bad("a field must be {value, presence}", doc, fname))
            continue
        presence = lab["presence"]
        if presence not in HUB_PRESENCES:
            out.findings.append(ctx.bad("unknown presence code", doc, fname))
            continue
        if presence == HUB_UNLABELED:
            continue
        if presence == "populated" and lab["value"] is None:
            out.findings.append(ctx.bad(_POPULATED_NULL, doc, fname))
            continue
        out.records.append(
            ctx.record(
                document_id=doc,
                field=fname,
                value=lab["value"],
                presence=presence,
                rank="hub" if presence == "populated" else "hub:absent",
                native_status="hub",
                source=f"hub:{snap.snapshot_id}",
                content_sha256=sha,
                doc_class=d["doc_class"],
                subclass=d["subclass"],
            )
        )


def _overlay_header(ctx: _Ctx, d: Mapping[str, Any]) -> list[str]:
    problems = []
    for key in ("doc_id", "doc_class"):
        if not _is_name(d.get(key)):
            problems.append(f"{key} must be a name")
    if not _opt_name(d.get("doc_subclass")):
        problems.append("doc_subclass must be a name or null")
    sha = d.get("doc_sha256")
    if sha is not None and not (isinstance(sha, str) and _HASH.match(sha)):
        problems.append("doc_sha256 must be 16 to 64 lowercase hex digits or null")
    if not isinstance(d.get("labels"), dict):
        problems.append("labels must be an object")
    if "source" in d and not isinstance(d["source"], dict):
        problems.append("source must be an object")
    return problems


def _read_interim(snap: LabelSnapshot, row: Row, out: LayerRead) -> None:
    ctx, d = _Ctx(snap, row), row.data
    problems = _overlay_header(ctx, d)
    if problems:
        out.findings.append(ctx.bad("; ".join(problems), d.get("doc_id")))
        return
    doc = d["doc_id"]
    gate = (d.get("source") or {}).get("gate_run")
    source = f"interim:{gate}" if isinstance(gate, str) and gate else "interim"
    for fname, lab in sorted(d["labels"].items()):
        if not _is_name(fname) or not isinstance(lab, dict) or "value" not in lab or "status" not in lab:
            out.findings.append(ctx.bad("a label must be an object with status and value", doc, fname))
            continue
        status = lab["status"]
        if status not in INTERIM_STATUSES:
            out.findings.append(
                finding(
                    "status_not_allowed",
                    doc=doc,
                    field=fname,
                    layer="interim",
                    detail=f"interim status is not allowed (allowed: {', '.join(INTERIM_STATUSES)})",
                    location=ctx.location,
                )
            )
            continue
        rank = f"interim:{status}"
        if lab.get("use_as_truth") is not (status in INTERIM_TRUTH):
            out.findings.append(
                finding(
                    "inconsistent_truth_flag",
                    doc=doc,
                    field=fname,
                    layer="interim",
                    detail="status does not match use_as_truth",
                    location=ctx.location,
                )
            )
            rank = FLAG_MISMATCH_RANK  # never truth: the label contradicts itself
        basis = lab.get("basis")
        out.records.append(
            ctx.record(
                document_id=doc,
                field=fname,
                value=lab["value"],
                presence=_absence(lab["value"]),
                rank=rank,
                native_status=status,
                source=source,
                basis=basis if isinstance(basis, str) else None,
                content_sha256=d.get("doc_sha256"),
                doc_class=d["doc_class"],
                subclass=d.get("doc_subclass"),
            )
        )


def _read_near_gold(snap: LabelSnapshot, row: Row, out: LayerRead) -> None:
    ctx, d = _Ctx(snap, row), row.data
    problems = _overlay_header(ctx, d)
    if problems:
        out.findings.append(ctx.bad("; ".join(problems), d.get("doc_id")))
        return
    doc = d["doc_id"]
    for fname, lab in sorted(d["labels"].items()):
        if not _is_name(fname) or not isinstance(lab, dict) or "value" not in lab:
            out.findings.append(ctx.bad("a label must be an object with a value", doc, fname))
            continue
        basis = lab.get("basis")
        if not (isinstance(basis, str) and basis.startswith("near_gold:") and len(basis) > 10):
            out.findings.append(
                finding(
                    "status_not_allowed",
                    doc=doc,
                    field=fname,
                    layer="near_gold",
                    detail="basis must be near_gold:<how> with a method after the prefix",
                    location=ctx.location,
                )
            )
            continue
        presence = lab.get("presence")
        if presence not in PRESENCES:
            out.findings.append(ctx.bad("unknown presence code", doc, fname))
            continue
        if presence == "populated" and lab["value"] is None:
            out.findings.append(ctx.bad(_POPULATED_NULL, doc, fname))
            continue
        if lab.get("use_as_truth"):
            out.findings.append(
                finding(
                    "inconsistent_truth_flag",
                    doc=doc,
                    field=fname,
                    layer="near_gold",
                    detail="a near_gold label claims use_as_truth",
                    location=ctx.location,
                )
            )
        out.records.append(
            ctx.record(
                document_id=doc,
                field=fname,
                value=lab["value"],
                presence=presence,
                rank="near_gold",
                native_status=str(lab.get("status")),
                source=basis,
                basis=basis,
                content_sha256=d.get("doc_sha256"),
                doc_class=d["doc_class"],
                subclass=d.get("doc_subclass"),
            )
        )


def _read_staged(snap: LabelSnapshot, row: Row, out: LayerRead) -> None:
    ctx, d = _Ctx(snap, row), row.data
    doc = d.get("document_id")
    expected = {"document_id", "doc_class", "subclass", "content_sha256", "fields"}
    problems = []
    if set(d) != expected:
        problems.append(f"keys must be {sorted(expected)}, got {sorted(d)}")
    if not _is_name(doc):
        problems.append("document_id must be a name")
    if not _is_name(d.get("doc_class")):
        problems.append("doc_class must be a name")
    if not _opt_name(d.get("subclass")):
        problems.append("subclass must be a name or null")
    sha = d.get("content_sha256")
    if sha is not None and not (isinstance(sha, str) and _HASH.match(sha)):
        problems.append("content_sha256 must be 16 to 64 lowercase hex digits or null")
    if not isinstance(d.get("fields"), dict):
        problems.append("fields must be an object")
    elif not d["fields"]:
        # the subclass travels on the field labels: an empty row would drop it silently
        problems.append("fields must hold at least one field (a staged row's subclass needs one)")
    if problems:
        out.findings.append(ctx.bad("; ".join(problems), doc))
        return
    for fname, lab in sorted(d["fields"].items()):
        if not _is_name(fname) or not isinstance(lab, dict) or set(lab) != {"value", "presence"}:
            out.findings.append(ctx.bad("a field must be {value, presence}", doc, fname))
            continue
        presence = lab["presence"]
        if presence not in PRESENCES:
            out.findings.append(ctx.bad("unknown presence code", doc, fname))
            continue
        if presence == "populated" and lab["value"] is None:
            out.findings.append(ctx.bad(_POPULATED_NULL, doc, fname))
            continue
        out.records.append(
            ctx.record(
                document_id=doc,
                field=fname,
                value=lab["value"],
                presence=presence,
                rank="staged",
                native_status="staged",
                source=f"staged:{snap.snapshot_id}",
                content_sha256=sha,
                doc_class=d["doc_class"],
                subclass=d["subclass"],
            )
        )


#: The status words a ``transformed`` row may carry, each with its trace grade and rank
#: (ADR-0017), read off ``RANK_STATUS``: ``transformed_exact`` -> (``exact``,
#: ``transformed:exact``) and ``transformed_heuristic`` -> (``heuristic``,
#: ``transformed:heuristic``).
TRANSFORMED_STATUSES: dict[str, tuple[str, str]] = {
    status: (rank.removeprefix("transformed:"), rank)
    for rank, status in RANK_STATUS.items()
    if rank.startswith("transformed:")
}


def _read_transformed(snap: LabelSnapshot, row: Row, out: LayerRead) -> None:
    ctx, d = _Ctx(snap, row), row.data
    doc, fname = d.get("doc_id"), d.get("field")
    expected = {"doc_id", "doc_class", "field", "value", "presence", "status", "trace"}
    problems = []
    if set(d) != expected:
        problems.append(f"keys must be {sorted(expected)}, got {sorted(d)}")
    if not _is_name(doc):
        problems.append("doc_id must be a name")
    if not _is_name(fname):
        problems.append("field must be a name")
    if not _is_name(d.get("doc_class")):
        problems.append("doc_class must be a name")
    status = d.get("status")
    known = TRANSFORMED_STATUSES.get(status) if isinstance(status, str) else None
    if known is None:
        problems.append(f"status must be one of {', '.join(TRANSFORMED_STATUSES)}")
    presence = d.get("presence")
    if presence not in PRESENCES:
        problems.append("unknown presence code")
    elif presence == "populated" and d.get("value") is None:
        problems.append(_POPULATED_NULL)
    elif presence != "populated" and d.get("value") is not None:
        # An exact absence outranks populated silver (ADR-0017), so it must not carry a value.
        problems.append("an absence code must carry a null value")
    trace = d.get("trace")
    sha = None
    if not isinstance(trace, dict):
        problems.append("trace must be an object")
    else:
        if known is not None and trace.get("grade") != known[0]:
            problems.append(f"trace.grade must be {known[0]!r} for status {status!r}")
        if "content_sha256" not in trace:
            problems.append("trace must name content_sha256")
        sha = trace.get("content_sha256")
        if sha is not None and not (isinstance(sha, str) and _HASH.match(sha)):
            problems.append("trace.content_sha256 must be 16 to 64 lowercase hex digits or null")
    if problems or known is None:
        out.findings.append(ctx.bad("; ".join(problems), doc, fname))
        return
    out.records.append(
        ctx.record(
            document_id=doc,
            field=fname,
            value=d["value"],
            presence=presence,
            rank=known[1],
            native_status=status,
            source=f"transformed:{snap.snapshot_id}",
            content_sha256=sha,
            doc_class=d["doc_class"],
        )
    )


def _gate_problem(gate: object, human: bool, initials: object) -> str | None:
    """Why a v2 ``gate`` value is malformed, or None when it is null or well formed.
    ``initials`` is the reviewer's: a gold claim by a person (a named round and a signature
    with basis ``human_decision`` or ``human_audit``) must carry them."""
    if gate is None:
        return None
    if not (isinstance(gate, dict) and set(gate) == {"round_id", "basis", "signed_by"}):
        return "gate must be null or {round_id, basis, signed_by}"
    if gate["basis"] not in GATE_BASES:
        return f"gate.basis must be one of {', '.join(GATE_BASES)}"
    if not all(isinstance(gate[k], (str, type(None))) for k in ("round_id", "signed_by")):
        return "gate.round_id and gate.signed_by must be strings or null"
    if not _opt_initials(gate["signed_by"]):
        return "gate.signed_by must be initials (2 to 6 capital letters) or null"
    if gate["basis"] in (*_HUMAN_BASES, _LEGACY) and not human:
        return f"gate.basis {gate['basis']} needs a human reviewer"
    if gate["basis"] == "model_accept_in_passed_round" and human:
        return "gate.basis model_accept_in_passed_round needs a model reviewer"
    signed = _is_name(gate["round_id"]) and gate["signed_by"] is not None
    if signed and gate["basis"] in _HUMAN_BASES and initials is None:
        return f"a signed {gate['basis']} decision needs reviewer.initials"
    return None


def _is_gold(gate: dict[str, Any] | None, *, legacy_gold: bool) -> bool:
    """The gate-only rule: gold needs a named round and a signature, or a v1 human decision
    in a pinned pre-gate snapshot (``legacy_gold``)."""
    if gate is None:
        return False
    if gate["basis"] == _LEGACY:
        return legacy_gold
    return _is_name(gate["round_id"]) and _is_name(gate["signed_by"])


def _read_review(snap: LabelSnapshot, row: Row, out: LayerRead, *, legacy_gold: bool) -> None:
    ctx, d = _Ctx(snap, row), row.data
    doc, fname = d.get("doc_id"), d.get("field")
    problems = []
    allowed = {"doc_id", "field", "verdict", "reviewer", "note", "entry", "origin", "reviewed_at", "gate"}
    extra = set(d) - allowed
    if extra:
        problems.append(f"unknown keys {sorted(extra)}")
    origin = d.get("origin", [])
    if not (isinstance(origin, list) and all(_is_name(o) for o in origin)):
        problems.append("origin must be a list of names")
    if not isinstance(d.get("reviewed_at"), (str, type(None))):
        problems.append("reviewed_at must be a string or null")
    if not _is_name(doc):
        problems.append("doc_id must be a name")
    if not _is_name(fname):
        problems.append("field must be a name")
    reviewer = d.get("reviewer")
    if not (
        isinstance(reviewer, dict)
        and {"model", "role"} <= set(reviewer) <= {"model", "role", "id", "initials"}
        and _is_name(reviewer["model"])
        and _is_name(reviewer["role"])
        and _opt_name(reviewer.get("id"))
        and _opt_initials(reviewer.get("initials"))
    ):
        problems.append(
            "reviewer must be {model, role, id?, initials?}: model and role named, id a name or"
            " null, initials 2 to 6 capital letters or null"
        )
    else:
        gate_problem = _gate_problem(d.get("gate"), reviewer["model"] == "human", reviewer.get("initials"))
        if gate_problem:
            problems.append(gate_problem)
    entry = d.get("entry")
    if not (
        isinstance(entry, dict)
        and "value" in entry
        and set(entry) <= {"value", "evidence", "absent", "basis"}
        and isinstance(entry.get("absent"), (str, type(None)))
    ):
        problems.append("entry must be {value, evidence?, absent?, basis?}")
    if "note" in d and not isinstance(d["note"], (str, type(None))):
        problems.append("note must be a string or null")
    if problems:
        out.findings.append(ctx.bad("; ".join(problems), doc, fname))
        return
    if d.get("verdict") not in REVIEW_VERDICTS:
        out.findings.append(
            finding(
                "status_not_allowed",
                doc=doc,
                field=fname,
                layer="review",
                detail=f"verdict is not allowed (allowed: {', '.join(REVIEW_VERDICTS)})",
                location=ctx.location,
            )
        )
        return
    gold = _is_gold(d.get("gate"), legacy_gold=legacy_gold)
    value = entry["value"]
    absent = entry.get("absent")
    basis = entry.get("basis")
    out.records.append(
        ctx.record(
            document_id=doc,
            field=fname,
            value=value,
            presence="schema_documented_absence" if absent else _absence(value),
            rank="review:gold" if gold else "review:near_gold",
            native_status=d["verdict"],
            source=f"review:{reviewer['model']}-{reviewer['role']}",
            reviewer=f"{reviewer['model']}:{reviewer['role']}",
            basis=basis if isinstance(basis, str) else None,
        )
    )


_CORRECTION_KEYS = {
    "document_id",
    "doc_class",
    "hub_subclass",
    "subclass",
    "verdict",
    "reviewed_at",
    "reviewer",
}


def _read_subclass_correction(snap: LabelSnapshot, row: Row, out: LayerRead) -> None:
    ctx, d = _Ctx(snap, row), row.data
    doc = d.get("document_id")
    problems = []
    if set(d) != _CORRECTION_KEYS:
        problems.append(f"keys must be {sorted(_CORRECTION_KEYS)}, got {sorted(d)}")
    for key in ("document_id", "doc_class", "subclass", "reviewer"):
        if not _is_name(d.get(key)):
            problems.append(f"{key} must be a name")
    if not _opt_name(d.get("hub_subclass")):
        problems.append("hub_subclass must be a name or null")
    if d.get("verdict") not in ("correct", "rejected"):
        problems.append("verdict must be correct or rejected")
    if not (d.get("reviewed_at") is None or isinstance(d.get("reviewed_at"), str)):
        problems.append("reviewed_at must be text or null")
    if problems:
        out.findings.append(ctx.bad("; ".join(problems), doc))
        return
    out.subclass_corrections.append(
        SubclassCorrection(
            document_id=doc,
            doc_class=d["doc_class"],
            hub_subclass=d["hub_subclass"],
            subclass=d["subclass"],
            verdict=d["verdict"],
            snapshot_id=snap.snapshot_id,
            location=ctx.location,
        )
    )


def _upgrade_steps(kind: str, schema: str) -> list[Callable[[dict[str, Any]], dict[str, Any]]] | None:
    """The upgrade functions from ``schema`` to the current one, or None if there is no path."""
    steps = []
    seen: set[str] = set()
    while schema != SNAPSHOT_SCHEMA[kind]:
        if schema in seen or (kind, schema) not in UPGRADES:
            return None
        seen.add(schema)
        schema, step = UPGRADES[(kind, schema)]
        steps.append(step)
    return steps


def supports(kind: str, layer_schema: str) -> bool:
    """True when this code can read ``layer_schema`` for ``kind`` (current, or upgradable)."""
    return kind in SNAPSHOT_SCHEMA and _upgrade_steps(kind, layer_schema) is not None


def is_legacy_gold(snapshot: LabelSnapshot, legacy_gold_reviews: Mapping[str, str] | None) -> bool:
    """True when ``snapshot`` is a v1 review snapshot pinned (id and manifest hash) as a
    pre-gate review whose human decisions read as gold ``legacy_human``."""
    pins = legacy_gold_reviews or {}
    return (
        snapshot.kind == "review"
        and snapshot.manifest.layer_schema == REVIEW_V1_SCHEMA
        and pins.get(snapshot.snapshot_id) == snapshot.manifest_hash
    )


def read_layer(snapshot: LabelSnapshot, *, legacy_gold_reviews: Mapping[str, str] | None = None) -> LayerRead:
    """Read one verified snapshot into normalised records and findings; never raises on a
    bad row (a corrupt line becomes a ``corrupt_line`` finding). Raises
    ``UnknownSnapshotSchema`` when the kind's ``layer_schema`` has no upgrade path.
    ``legacy_gold_reviews`` is the profile's pin of pre-gate review snapshots (``snapshot_id
    -> manifest_hash``); without it no v1 decision is gold."""
    kind, schema = snapshot.kind, snapshot.manifest.layer_schema
    legacy_gold = is_legacy_gold(snapshot, legacy_gold_reviews)
    steps = _upgrade_steps(kind, schema)
    if steps is None:
        raise UnknownSnapshotSchema(schema, snapshot.directory / MANIFEST_NAME)
    out = LayerRead()

    def on_corrupt(exc: CorruptLine) -> None:
        out.findings.append(
            finding(
                "corrupt_line",
                layer=kind,
                detail=exc.detail,
                location=f"{snapshot.snapshot_id}/{exc.path.relative_to(snapshot.directory).as_posix()}:{exc.line}",
            )
        )

    unverified = frozenset()
    if kind == "hub":
        listed = snapshot.manifest.source.get("text_unverified_documents", [])
        unverified = (
            frozenset(x for x in listed if isinstance(x, str)) if isinstance(listed, list) else frozenset()
        )
    for row in snapshot.rows(on_corrupt=on_corrupt):
        if steps:
            data = row.data
            try:
                for step in steps:
                    data = step(data)
            except (KeyError, TypeError, ValueError) as exc:
                out.findings.append(_Ctx(snapshot, row).bad(f"cannot upgrade {schema}: {exc!r}"))
                continue
            row = Row(row.file, row.line, data)
        marks = (len(out.records), len(out.corpus), len(out.findings), len(out.subclass_corrections))
        try:
            if kind == "hub":
                _read_hub(snapshot, row, out, unverified)
            elif kind == "interim":
                _read_interim(snapshot, row, out)
            elif kind == "near_gold":
                _read_near_gold(snapshot, row, out)
            elif kind == "staged":
                _read_staged(snapshot, row, out)
            elif kind == "transformed":
                _read_transformed(snapshot, row, out)
            elif kind == "subclass_correction":
                _read_subclass_correction(snapshot, row, out)
            else:
                _read_review(snapshot, row, out, legacy_gold=legacy_gold)
        except ValidationError as exc:
            # Defence in depth (the snapshot depth cap should stop it first): a value a
            # record model refuses makes the whole row malformed, so it yields nothing,
            # not even what its earlier fields already added.
            del out.records[marks[0] :], out.corpus[marks[1] :], out.findings[marks[2] :]
            del out.subclass_corrections[marks[3] :]
            doc = row.data.get("document_id", row.data.get("doc_id"))
            detail = f"a value the {exc.title} model refuses ({exc.error_count()} error(s))"
            out.findings.append(_Ctx(snapshot, row).bad(detail, doc))
    return out


def read_layers(
    snapshots: Iterable[LabelSnapshot], *, legacy_gold_reviews: Mapping[str, str] | None = None
) -> LayerRead:
    """``read_layer`` over several snapshots, concatenated in the order given."""
    out = LayerRead()
    for snap in snapshots:
        out.extend(read_layer(snap, legacy_gold_reviews=legacy_gold_reviews))
    return out


@dataclass(frozen=True)
class CorrectedSubclasses:
    """``corrected_subclasses``' answer: ``applied`` (document id -> reviewed subclass),
    ``mismatched`` (a ``correct`` decision that does not fit the index, with why) and
    ``conflicts`` (document id -> the different subclasses its decisions name)."""

    applied: Mapping[str, str]
    mismatched: tuple[tuple[SubclassCorrection, str], ...]
    conflicts: Mapping[str, tuple[str, ...]]


def corrected_subclasses(
    corrections: Iterable[SubclassCorrection], index: Mapping[str, CorpusEntry]
) -> CorrectedSubclasses:
    """Which reviewed subclass corrections apply. A ``correct`` decision applies when its
    document is indexed with the same class and the index still files it under the decision's
    ``hub_subclass`` (a decision written against another Hub revision is not applied), and no
    other applicable decision of that document names another subclass (then none applies). A
    ``rejected`` decision changes nothing."""
    fitting: dict[str, set[str]] = {}
    mismatched: list[tuple[SubclassCorrection, str]] = []
    for c in sorted(corrections, key=lambda c: (c.document_id, c.location)):
        if c.verdict != "correct":
            continue
        entry = index.get(c.document_id)
        if entry is None:
            mismatched.append((c, "the document is not in the corpus index"))
        elif entry.doc_class != c.doc_class:
            mismatched.append((c, f"class {c.doc_class!r}, the index says {entry.doc_class!r}"))
        elif entry.subclass != c.hub_subclass:
            mismatched.append(
                (c, f"written against Hub subclass {c.hub_subclass!r}, the index says {entry.subclass!r}")
            )
        else:
            fitting.setdefault(c.document_id, set()).add(c.subclass)
    return CorrectedSubclasses(
        applied={doc: next(iter(subs)) for doc, subs in sorted(fitting.items()) if len(subs) == 1},
        mismatched=tuple(mismatched),
        conflicts={doc: tuple(sorted(subs)) for doc, subs in sorted(fitting.items()) if len(subs) > 1},
    )


def corpus_index(entries: Iterable[CorpusEntry]) -> dict[str, CorpusEntry]:
    """Corpus entries by document id. A repeated id keeps its first entry (the quality
    gate reports the repeat as ``duplicate_document``)."""
    index: dict[str, CorpusEntry] = {}
    for entry in entries:
        index.setdefault(entry.document_id, entry)
    return index
