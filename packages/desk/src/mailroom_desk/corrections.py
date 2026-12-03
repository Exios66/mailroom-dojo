"""The correction blob of a resolution, and its check against the resolution and the client profile.

``check_correction(resolution, correction, profile, reject_reason)`` returns every problem
(an empty list when the correction fits); ``Desk.resolve`` raises ``InvalidCorrection``
with them before it takes any lock. ``correction_blob(...)`` builds the blob's bytes
(``mailroom-desk/correction/v1``, canonical JSON, so the same decision on the same case
gives the same bytes and the same hash).

Validation against the client profile
-------------------------------------
The desk names no document class or field (R4) and imports only ``mailroom_record`` and
``mailroom_labels``, so the caller passes the client's ``mailroom_labels.profile.ClientProfile``
(``load_profile("config/clients/<client>/profile.yaml")``) to ``resolve``, and the desk
checks the correction against that data:

- the class decision names a class of the profile;
- every listed field is a field of that class (so a correction listing fields needs a
  class decision), and no field is listed twice;
- a field of a list type (``entity_list`` and ``entity_list:<item>``) holds a list, any
  other field holds no list or object; a ``label`` field with a vocabulary holds one of its
  values; ``None`` is always allowed (a missing value);
- an ``absent`` reason goes with the value ``None``;
- every string (notes, evidence, absent reasons, strings inside values, names) is UTF-8
  text: a lone surrogate cannot be stored as canonical JSON, so it is a problem here, before
  any lock, rather than an encoding error while the blob is written.

The profile's hash (``hash_obj`` of its JSON dump) is recorded in the resolution payload,
and its client name and hash in the blob, so the check can be repeated later.

Resolution rules
----------------
- ``approve_as_is``: every listed field is ``accept`` and a class decision, if any, is
  ``accept``. Only the listed fields are confirmed: nothing is confirmed by omission.
- ``correct``: at least one field is ``correct``; a class decision, if any, is ``accept``.
- ``reclassify``: a class decision ``correct`` (the new class); fields of the new class may
  be listed.
- ``reject``: a reject reason (a token, recorded as the event's ``cause``) and no field
  verdicts (a rejected document yields no label candidates); a class decision may be given.

Problems name positions (``fields[2]``), the rules above and names the profile defines;
never a value, an evidence quote, a note, or a name the profile does not define.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from mailroom_desk.models import (
    CORRECTION_SCHEMA,
    ROUTE_OF,
    Correction,
    FieldVerdict,
    ReviewerRef,
    is_token,
)
from mailroom_labels.profile import ClientProfile, FieldSpec
from mailroom_record.hashing import canonical_json, hash_obj
from mailroom_record.models import BlobRef

__all__ = ["check_correction", "correction_blob", "profile_hash"]

_LIST_TYPE = "entity_list"


def profile_hash(profile: ClientProfile) -> str:
    """The hash recorded for the profile a correction was checked against."""
    return hash_obj(profile.model_dump(mode="json"))


def _value_problem(where: str, verdict: FieldVerdict, spec: FieldSpec, profile: ClientProfile) -> str | None:
    entry = verdict.entry
    value = entry.value
    if entry.absent is not None and value is not None:
        return f"{where}: an absent reason goes with the value None"
    if value is None:
        return None
    listy = spec.type == _LIST_TYPE or spec.type.startswith(_LIST_TYPE + ":")
    if listy and not isinstance(value, list):
        return f"{where}: field {verdict.field!r} is of type {spec.type!r} and needs a list"
    if not listy and isinstance(value, (list, dict)):
        return f"{where}: field {verdict.field!r} is of type {spec.type!r} and holds one value"
    if spec.vocabulary is not None:
        allowed = profile.vocabularies.get(spec.vocabulary, ())
        if value not in allowed:
            return f"{where}: the value of field {verdict.field!r} is not in vocabulary {spec.vocabulary!r}"
    return None


def _not_utf8(value: Any) -> bool:
    """True when ``value`` (a string, or JSON holding strings) is not UTF-8 encodable."""
    try:
        canonical_json({"value": value})
    except UnicodeEncodeError:
        return True
    return False


def _text_problems(correction: Correction) -> list[str]:
    """A problem for each place of ``correction`` holding text that is not UTF-8 (by
    position, never the text)."""
    places: list[tuple[str, Any]] = [("note", correction.note)]
    if correction.doc_class is not None:
        places.append(("doc_class.value", correction.doc_class.value))
    for i, verdict in enumerate(correction.fields):
        where = f"fields[{i}]"
        places += [
            (f"{where}.field", verdict.field),
            (f"{where}.note", verdict.note),
            (f"{where}.entry.value", verdict.entry.value),
            (f"{where}.entry.evidence", verdict.entry.evidence),
            (f"{where}.entry.absent", verdict.entry.absent),
        ]
    return [f"{where}: not UTF-8 text (a lone surrogate)" for where, value in places if _not_utf8(value)]


def check_correction(
    resolution: str, correction: Correction, profile: ClientProfile, reject_reason: str | None
) -> list[str]:
    """Every problem with ``correction`` for ``resolution`` under ``profile`` (see the module doc)."""
    problems: list[str] = _text_problems(correction)
    fields = correction.fields
    cls = correction.doc_class
    verdicts = [f.verdict for f in fields]
    if resolution == "approve_as_is":
        if "correct" in verdicts:
            problems.append("approve_as_is accepts fields only; a corrected field is a 'correct' resolution")
        if cls is not None and cls.verdict != "accept":
            problems.append("approve_as_is accepts the class; a new class is a 'reclassify' resolution")
    elif resolution == "correct":
        if "correct" not in verdicts:
            problems.append("correct needs at least one field with the verdict 'correct'")
        if cls is not None and cls.verdict != "accept":
            problems.append("correct keeps the class; a new class is a 'reclassify' resolution")
    elif resolution == "reclassify" and (cls is None or cls.verdict != "correct"):
        problems.append("reclassify needs a class decision with the verdict 'correct'")
    if resolution == "reject":
        if not is_token(reject_reason):
            problems.append("reject needs a reject reason token")
        if fields:
            problems.append("reject lists no field verdicts (a rejected document yields no label)")
    elif reject_reason is not None:
        problems.append("only reject takes a reject reason")

    if fields and cls is None:
        problems.append("field verdicts need a class decision (the fields are checked against that class)")
    class_spec = None
    if cls is not None:
        class_spec = profile.classes.get(cls.value)
        if class_spec is None:
            problems.append(f"doc_class: not a class of profile {profile.client!r}")
    seen: set[str] = set()
    for i, verdict in enumerate(fields):
        where = f"fields[{i}]"
        if verdict.field in seen:
            problems.append(f"{where}: the field is listed twice")
            continue
        seen.add(verdict.field)
        if cls is None or class_spec is None:
            continue
        spec = class_spec.fields.get(verdict.field)
        if spec is None:
            problems.append(f"{where}: not a field of class {cls.value!r}")
            continue
        problem = _value_problem(where, verdict, spec, profile)
        if problem is not None:
            problems.append(problem)
    return problems


def correction_blob(
    *,
    run_id: str,
    doc_id: str,
    resolution: str,
    reviewer: ReviewerRef,
    correction: Correction,
    profile: ClientProfile,
    reject_reason: str | None,
    client_ref: str | None,
    case_seq: int,
    opened_seq: int,
    causes: Sequence[str],
    shown: Sequence[BlobRef],
) -> bytes:
    """The ``human_correction`` blob's bytes (canonical JSON):

    ``{schema, run_id, doc_id, resolution, route, reviewer, client_ref, reject_reason,
    doc_class, fields: [{field, verdict, entry: {value, evidence?, absent?}, note?}], note,
    profile: {client, hash}, case: {opened_seq, head_seq, causes}, shown: [{sha256, role}]}``

    ``shown`` are the blobs the episode's review events showed the reviewer (the versions
    shown), in order, each once.
    """
    content: dict[str, Any] = {
        "schema": CORRECTION_SCHEMA,
        "run_id": run_id,
        "doc_id": doc_id,
        "resolution": resolution,
        "route": ROUTE_OF[resolution],
        "reviewer": reviewer.model_dump(mode="json"),
        "client_ref": client_ref,
        "reject_reason": reject_reason,
        "doc_class": None if correction.doc_class is None else correction.doc_class.model_dump(mode="json"),
        "fields": [f.as_row() for f in correction.fields],
        "note": correction.note,
        "profile": {"client": profile.client, "hash": profile_hash(profile)},
        "case": {"opened_seq": opened_seq, "head_seq": case_seq, "causes": list(causes)},
        "shown": [{"sha256": r.sha256, "role": r.role} for r in shown],
    }
    return canonical_json(content)
