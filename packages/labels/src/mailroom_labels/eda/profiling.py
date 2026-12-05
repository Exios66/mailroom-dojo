"""Per-class profiling of the counted labels: shape and grain, segments, and a field profile.

The approach is the standard explore-data profile, applied to label cells rather than columns:

- **shape and grain** (``class_overview``): one row per document; documents per class and set,
  subclasses, fields, labelled and valued cells by tier, and the unverified documents left out;
- **segments** (``segments``): documents per class, subclass and set;
- **field profile** (``field_profile``): per field, its completeness (the valued documents
  among those that could carry it, over those documents: every document of the class, or only
  those of the subclasses the scoring profile offers it on; a valued cell on a subclass not
  offered the field is counted apart, in ``valued_not_offered``) and its band
  (``completeness_bands``: above the first edge, between edges, below the last), the
  distinct values and the top values as tokens, the dominant share (empty is one value, as in
  the field evidence report), and the quality flags:

  - ``placeholder``: valued cells holding a stand-in for "no value" (``placeholder_values``);
  - ``near_constant``: the dominant share reaches the evidence rules' ``near_constant`` bar;
  - ``format_inconsistent``: a date, money or id field whose most common value shape covers
    less than ``format_min_dominant_shape`` of its valued cells (a shape maps digits to ``9``
    and letters to ``a``, runs collapsed: our own token, never the value);
  - ``presence_contradiction``: a cell marked populated with an empty value, or marked absent
    with a value;
  - ``never_valued``: no valued cell at all;
- **subclass presence** (``subclass_presence``): each field's valued share per subclass, None
  where the scoring profile does not offer the field there.

Every output is counts, shares, field names, value tokens and shapes. Shares are rounded to
four places so a digest is stable.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from mailroom_labels.eda.data import EdaData, EdaRow
from mailroom_labels.evidence import is_empty_value, value_token
from mailroom_labels.models import TIERS
from mailroom_record.hashing import canonical_json

__all__ = [
    "FORMAT_TYPES",
    "band",
    "class_overview",
    "field_profile",
    "ratio",
    "segments",
    "subclass_presence",
    "value_shape",
]

#: The field types whose values have a format to check.
FORMAT_TYPES = ("date", "money", "id")
_PLACES = 4


def ratio(part: float, whole: float) -> float | None:
    """``part / whole`` rounded to four places; None when ``whole`` is 0."""
    return None if not whole else round(part / whole, _PLACES)


def band(share: float | None, edges: Sequence[float]) -> str | None:
    """The completeness band of a share: ``>99%`` above the first edge, ``95-99%`` between the
    first two, ..., ``<80%`` below the last (edges as given)."""
    if share is None:
        return None
    pct = [f"{e * 100:g}" for e in edges]
    if share > edges[0]:
        return f">{pct[0]}%"
    for hi, lo, hi_pct, lo_pct in zip(edges, edges[1:], pct, pct[1:], strict=False):
        if lo <= share <= hi:
            return f"{lo_pct}-{hi_pct}%"
    return f"<{pct[-1]}%"


_DIGITS = re.compile(r"[0-9]+")
_LETTERS = re.compile(r"[A-Za-z]+")


def value_shape(value: Any) -> str:
    """A value's shape: ``number`` for a JSON number, else the text with digit runs as ``9``
    and letter runs as ``a`` (``2024-01-31`` is ``9-9-9``, ``$1,200.50`` is ``$9,9.9``)."""
    if isinstance(value, bool) or value is None:
        return "literal"
    if isinstance(value, (int, float)):
        return "number"
    if not isinstance(value, str):
        return type(value).__name__
    return _LETTERS.sub("a", _DIGITS.sub("9", value.strip()))


def _key(value: Any) -> str:
    if is_empty_value(value):
        return ""
    if isinstance(value, list):
        return "\x00list:" + "\x00".join(sorted(str(canonical_json(v).decode("utf-8")) for v in value))
    return str(canonical_json(value).decode("utf-8"))


def _is_placeholder(value: Any, placeholders: frozenset[str]) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in placeholders
    if isinstance(value, list):
        return any(isinstance(v, str) and v.strip().lower() in placeholders for v in value)
    return False


def class_overview(data: EdaData) -> dict[str, Any]:
    """Shape and grain per class (see the module docstring)."""
    out: dict[str, Any] = {}
    for cls in data.classes:
        rows = data.rows_of(cls)
        ids = [r.document_id for r in rows]
        labelled_by_tier: Counter[str] = Counter()
        valued_by_tier: Counter[str] = Counter()
        for r in rows:
            for c in r.cells.values():
                labelled_by_tier[c.tier] += 1
                valued_by_tier[c.tier] += c.valued
        out[cls] = {
            "documents": len(rows),
            "duplicate_ids": len(ids) - len(set(ids)),
            "documents_by_set": {s: sum(r.set_name == s for r in rows) for s in data.sets},
            "subclasses": len({r.subclass for r in rows}),
            "profile_fields": len(data.fields.get(cls, {})),
            "fields_labelled": len({n for r in rows for n in r.cells}),
            "labelled_cells_by_tier": {t: labelled_by_tier[t] for t in TIERS},
            "valued_cells_by_tier": {t: valued_by_tier[t] for t in TIERS},
            "unverified_documents": data.unverified.get(cls, 0),
        }
    return out


def segments(data: EdaData) -> dict[str, dict[str, Any]]:
    """Documents per class and subclass (``(none)`` for no subclass), with the per-set split."""
    out: dict[str, dict[str, Any]] = {}
    for cls in data.classes:
        subs: dict[str, dict[str, Any]] = {}
        for r in data.rows_of(cls):
            sub = r.subclass or "(none)"
            row = subs.setdefault(sub, {"documents": 0, "by_set": dict.fromkeys(data.sets, 0)})
            row["documents"] += 1
            row["by_set"][r.set_name] += 1
        out[cls] = dict(sorted(subs.items()))
    return out


def _offered_rows(data: EdaData, cls: str, name: str, rows: Sequence[EdaRow]) -> list[EdaRow]:
    return [r for r in rows if data.offered(cls, name, r.subclass)]


def field_profile(
    data: EdaData,
    doc_class: str,
    *,
    bands: Sequence[float],
    placeholders: frozenset[str],
    near_constant: float,
    format_min_dominant_shape: float,
    top: int = 3,
) -> list[dict[str, Any]]:
    """One profile row per profile field of the class, sorted by field name (see the module
    docstring). ``near_constant`` is the evidence rules' bar."""
    rows = data.rows_of(doc_class)
    out = []
    for name, (ftype, offered_by) in sorted(data.fields.get(doc_class, {}).items()):
        offered = _offered_rows(data, doc_class, name, rows)
        cells = [r.cells[name] for r in rows if name in r.cells]
        valued = [c for c in cells if c.valued]
        keys = Counter(_key(c.value) for c in cells)
        examples: dict[str, Any] = {}
        for c in valued:
            examples.setdefault(_key(c.value), c.value)
        valued_keys = Counter(_key(c.value) for c in valued)
        top_values = [
            {"token": value_token(examples[k]), "count": n}
            for k, n in sorted(valued_keys.items(), key=lambda kv: (-kv[1], kv[0]))[:top]
        ]
        dominant = max(keys.values(), default=0)
        dominant_share = ratio(dominant, len(cells))
        placeholder = sum(_is_placeholder(c.value, placeholders) for c in valued)
        contradictions = sum(
            (c.presence == "populated" and is_empty_value(c.value))
            or (c.presence != "populated" and not is_empty_value(c.value))
            for c in cells
        )
        base_type = ftype.split(":")[-1]
        shapes: Counter[str] = Counter()
        if base_type in FORMAT_TYPES and not ftype.startswith("entity_list"):
            shapes = Counter(value_shape(c.value) for c in valued)
        dominant_shape = ratio(max(shapes.values(), default=0), sum(shapes.values()))
        valued_offered = sum(name in r.valued for r in offered)
        completeness = ratio(valued_offered, len(offered))
        flags = []
        if placeholder:
            flags.append("placeholder")
        if dominant_share is not None and dominant_share >= near_constant:
            flags.append("near_constant")
        if dominant_shape is not None and dominant_shape < format_min_dominant_shape:
            flags.append("format_inconsistent")
        if contradictions:
            flags.append("presence_contradiction")
        if not valued:
            flags.append("never_valued")
        out.append(
            {
                "field": name,
                "type": ftype,
                "scope": "class" if offered_by is None else "subclass",
                "offered_by": None if offered_by is None else list(offered_by),
                "documents": len(rows),
                "offered_documents": len(offered),
                "labelled": len(cells),
                "valued": len(valued),
                "valued_by_tier": {t: sum(c.tier == t for c in valued) for t in TIERS},
                "valued_not_offered": len(valued) - valued_offered,
                "completeness": completeness,
                "completeness_all_documents": ratio(len(valued), len(rows)),
                "band": band(completeness, bands),
                "distinct_values": len(valued_keys),
                "top_values": top_values,
                "dominant_share": dominant_share,
                "placeholder_cells": placeholder,
                "presence_contradictions": contradictions,
                "shapes": len(shapes),
                "dominant_shape_share": dominant_shape,
                "flags": flags,
            }
        )
    return out


def subclass_presence(data: EdaData, doc_class: str) -> dict[str, dict[str, Any]]:
    """``{subclass: {documents, fields: {field: valued share or None where not offered}}}``."""
    rows = data.rows_of(doc_class)
    subs = sorted({r.subclass or "(none)" for r in rows})
    out: dict[str, dict[str, Any]] = {}
    for sub in subs:
        sub_rows = [r for r in rows if (r.subclass or "(none)") == sub]
        shares: dict[str, float | None] = {}
        for name in sorted(data.fields.get(doc_class, {})):
            if not data.offered(doc_class, name, None if sub == "(none)" else sub):
                shares[name] = None
                continue
            shares[name] = ratio(sum(name in r.valued for r in sub_rows), len(sub_rows))
        out[sub] = {"documents": len(sub_rows), "fields": shares}
    return out


def flag_summary(profile: Sequence[Mapping[str, Any]]) -> dict[str, list[str]]:
    """``{flag: [fields]}`` of a field profile, flags and fields sorted."""
    out: dict[str, list[str]] = {}
    for row in profile:
        for flag in row["flags"]:
            out.setdefault(flag, []).append(row["field"])
    return dict(sorted(out.items()))
