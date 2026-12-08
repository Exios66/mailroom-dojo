"""The resolver: one effective label per (document, field), by the profile's precedence.

Rules (plan decision 1 and 4, ``docs/plans/2026-11-18-labels-plan.md``):

- The label whose rank comes first in ``profile.precedence`` wins. With the mailroom
  profile that is: a gold review decision, then an interim ``correction`` (it replaces the
  Hub value it corrects), then an exact transformed label (``transformed:exact``, its
  documented absences included, ADR-0017), then a staged overlay value (``staged``,
  ADR-0011), then a populated Hub value (``hub``), then near_gold review
  decisions, then interim ``gap_fill`` and ``derived``, then a Hub documented absence or
  ``not_applicable`` (``hub:absent``: the sandbox lets interim fills replace it, but not
  near_gold labels), then near_gold labels, then a heuristic transformed label
  (``transformed:heuristic``).
- A rank missing from the precedence is never truth; ``interim:disputed`` can never be in
  it. Such labels stay visible in ``layers_seen`` or, when nothing else labels the field, in
  ``DocumentLabels.untrusted``.
- A label is **stale** when it disagrees with the corpus index: its content hash does not
  name the indexed text, or its class or subclass differs. A staged label's subclass is the
  exception: it carries the sandbox's reviewed subclass correction (design section 3), so it
  is not compared with the index; the staged subclass becomes the document's subclass. Two
  staged labels of one document that name different subclasses are all stale (and the quality
  gate reports ``staged_subclass_conflict``). A **reviewed subclass correction** (a
  ``subclass_correction`` snapshot's ``correct`` decision that fits the index:
  ``layers.corrected_subclasses``) is the document's subclass when no staged row names one,
  and a label whose subclass is that corrected one is not stale: the index's subclass is
  known to be wrong, and the label was made for the right one. ``DocumentLabels.subclass_source``
  says whether the subclass came from the index (``hub``), a staged correction (``staged``), a
  reviewed correction (``correction``) or, with no index entry, a layer row (``layer``). A
  stale label
  is never truth
  (the sandbox's "a hash mismatch leaves the document untouched") and the document becomes
  unverified. An unverified document (also: not in the index, or Hub text not verified)
  keeps its resolved labels but has no ``scorable_fields``: it is flagged, never silently
  scored, and it never blocks another document.
- **A confirmed Hub label stays ground truth** (ADR-0011): when the winner is a gold gate
  decision (``review:gold``, any basis) whose value and presence equal a Hub label of the same
  field (``hub`` or ``hub:absent``, not stale), the Hub label is the effective one, status
  ``hub``, tier ground_truth; the decision stays in ``layers_seen``. A gate decision whose
  value differs from the Hub's, or where the Hub has no label, is gold.
- **A staged value equal to the Hub label is the Hub label** (design section 2): only a cell
  where the staged value differs from the Hub becomes silver. When the winner is ``staged``
  and a non-stale ``hub`` or ``hub:absent`` label has the same value and presence, the Hub
  label is effective (status ``hub``, tier ground_truth) and the staged row stays in
  ``layers_seen``.
- Every effective label carries the profile's ``tier`` of its status (gold, ground_truth or
  silver); scorability does not depend on it.
- ``scorable_fields``: fields of the document's class in the profile whose effective
  status is in ``profile.scorable_statuses`` and whose presence is not ``not_applicable``.

Pure and deterministic: no I/O, output sorted by document id and field name, and the
result does not depend on the order of ``records``. Ties inside one rank (a duplicate the
quality gate reports as an error) break on snapshot id, file, line and value.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable, Mapping

from mailroom_labels.layers import corrected_subclasses, hash_matches
from mailroom_labels.models import (
    RANK_STATUS,
    CorpusEntry,
    DocumentLabels,
    FieldLabel,
    LayerRecord,
    SubclassCorrection,
    SubclassSource,
)
from mailroom_labels.profile import ClientProfile
from mailroom_record.hashing import canonical_json

__all__ = ["is_stale", "resolve", "resolve_document"]

_GOLD = "review:gold"
_STAGED = "staged"
#: The Hub's ranks: a gate decision or staged value equal to one of these labels confirms it.
_HUB_RANKS = ("hub", "hub:absent")
#: Ranks above the Hub that resolve as the Hub label when they carry its value and presence.
_CONFIRMS_HUB = (_GOLD, _STAGED)


def is_stale(record: LayerRecord, entry: CorpusEntry | None, corrected: str | None = None) -> bool:
    """True when ``record`` disagrees with the corpus index entry of its document. A staged
    record's subclass is a reviewed correction, never compared with the index; any other
    record's subclass may be the index's or ``corrected`` (the document's reviewed subclass
    correction, when one applies)."""
    if entry is None:
        return False
    if not hash_matches(record.content_sha256, entry.content_sha256):
        return True
    if record.doc_class is not None and record.doc_class != entry.doc_class:
        return True
    if record.layer == _STAGED:
        return False
    return record.subclass is not None and record.subclass not in (entry.subclass, corrected)


def _value_key(value: object) -> str:
    """A total, never-raising sort key for a JSON value (a non-finite float included)."""
    try:
        return canonical_json(value).decode("utf-8")
    except (TypeError, ValueError):
        return json.dumps(value, sort_keys=True, default=repr)


def _origin(record: LayerRecord) -> tuple:
    return (record.snapshot_id, record.file, record.line, _value_key(record.value))


def resolve_document(
    document_id: str,
    records: Iterable[LayerRecord],
    profile: ClientProfile,
    entry: CorpusEntry | None,
    corrected: str | None = None,
) -> DocumentLabels:
    """Resolve one document's labels (``records`` must all belong to ``document_id``);
    ``corrected`` is the document's applicable reviewed subclass correction, if any."""
    recs = sorted(records, key=_origin)
    reasons: list[str] = []
    if entry is None:
        reasons.append("not_in_corpus_index")
    elif not entry.text_verified:
        reasons.append("hub_text_unverified")
    stale = {id(r): is_stale(r, entry, corrected) for r in recs}
    staged_subclasses = {r.subclass for r in recs if r.layer == _STAGED and r.subclass and not stale[id(r)]}
    if len(staged_subclasses) > 1:  # staged cuts disagree on the reviewed subclass: none is trusted
        stale.update({id(r): True for r in recs if r.layer == _STAGED and r.subclass})
    if any(stale.values()):
        reasons.append("stale_label")

    source: SubclassSource
    if entry is not None:
        doc_class, subclass, content = entry.doc_class, entry.subclass, entry.content_sha256
        source = "hub"
        if len(staged_subclasses) == 1:
            (subclass,) = staged_subclasses
            source = "staged"
        elif corrected is not None:
            subclass, source = corrected, "correction"
    else:
        doc_class = next((r.doc_class for r in recs if r.doc_class is not None), None)
        subclass = next((r.subclass for r in recs if r.subclass is not None), None)
        content = None
        source = "layer"

    never = len(profile.precedence)
    by_field: dict[str, list[LayerRecord]] = defaultdict(list)
    for r in recs:
        by_field[r.field].append(r)

    fields: dict[str, FieldLabel] = {}
    untrusted = {}
    for name in sorted(by_field):
        group = by_field[name]

        def order(r: LayerRecord) -> tuple:
            idx = profile.rank_index(r.rank)
            return (never if idx is None else idx, r.rank, *_origin(r))

        facts = tuple(r.fact(stale=stale[id(r)]) for r in sorted(group, key=order))
        candidates = [r for r in group if not stale[id(r)] and profile.rank_index(r.rank) is not None]
        if not candidates:
            untrusted[name] = facts
            continue
        win = min(candidates, key=order)
        if win.rank in _CONFIRMS_HUB:
            confirmed = [
                r
                for r in candidates
                if r.rank in _HUB_RANKS
                and r.presence == win.presence
                and _value_key(r.value) == _value_key(win.value)
            ]
            if confirmed:  # it agrees with the Hub label: that stays ground truth, never gold or silver
                win = min(confirmed, key=order)
        fields[name] = FieldLabel(
            value=win.value,
            status=RANK_STATUS[win.rank],
            tier=profile.tier_of(RANK_STATUS[win.rank]),
            presence=win.presence,
            source=win.source,
            reviewer=win.reviewer,
            rank=win.rank,
            layers_seen=facts,
        )

    verified = not reasons
    scorable = frozenset(
        name
        for name, label in fields.items()
        if verified
        and profile.field_spec(doc_class, name) is not None
        and label.status in profile.scorable_statuses
        and label.presence != "not_applicable"
    )
    return DocumentLabels(
        document_id=document_id,
        doc_class=doc_class,
        subclass=subclass,
        subclass_source=source if subclass is not None else None,
        content_sha256=content,
        verified=verified,
        unverified_reasons=tuple(reasons),
        fields=fields,
        untrusted=untrusted,
        scorable_fields=scorable,
    )


def resolve(
    records: Iterable[LayerRecord],
    profile: ClientProfile,
    corpus_index: Mapping[str, CorpusEntry],
    subclass_corrections: Iterable[SubclassCorrection] = (),
) -> tuple[DocumentLabels, ...]:
    """Resolve every document in the corpus index or in ``records``, sorted by id, applying
    the reviewed ``subclass_corrections`` that fit the index (``corrected_subclasses``)."""
    by_doc: dict[str, list[LayerRecord]] = defaultdict(list)
    for r in records:
        by_doc[r.document_id].append(r)
    applied = corrected_subclasses(subclass_corrections, corpus_index).applied
    return tuple(
        resolve_document(doc, by_doc.get(doc, ()), profile, corpus_index.get(doc), applied.get(doc))
        for doc in sorted(set(corpus_index) | set(by_doc))
    )
