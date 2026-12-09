"""Build grounding pairs: (doc, field, value, grounded 0/1) records, schema name fields only.

Record schema `mailroom.grounding_pair/v1` (JSONL). No document text is stored:
  source, doc_id, doc_class, subclass, set, field, field_type, value, label (1 grounded / 0 not),
  kind (positive | cross_doc | near_miss | scattered), tier (gold | ground_truth | silver),
  evidence (list of {start, end} for silver positives, else []).
Held-out and retired held-out documents are refused, never read.
"""

from __future__ import annotations

import collections
import json
import random
import re
from dataclasses import asdict, dataclass
from dataclasses import field as dfield

REFUSED_SETS = {"heldout", "heldout-retired"}
TIERS = ("silver", "ground_truth")
PAIR_SCHEMA = "mailroom.grounding_pair/v1"


@dataclass
class Pair:
    source: str
    doc_id: str
    doc_class: str
    subclass: str | None
    set: str
    field: str
    field_type: str
    value: str
    label: int
    kind: str
    tier: str
    evidence: list = dfield(default_factory=list)
    schema: str = PAIR_SCHEMA


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _items(value) -> list[str]:
    if isinstance(value, list):
        return [str(v) for v in value if str(v).strip()]
    return [str(value)] if value not in (None, "") and str(value).strip() else []


def read_jsonl(path: str) -> list[dict]:
    """Every line of a JSON Lines file, parsed."""
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]


def load_assignments(path: str) -> dict[str, str]:
    """The runbook-v2 split of every document id."""
    return {r["id"]: r["set"] for r in read_jsonl(path)}


def check_sets(sets) -> None:
    bad = set(sets) & REFUSED_SETS
    if bad:
        raise ValueError(f"refused: held-out sets are never read for pairs: {sorted(bad)}")


def check_tiers(tiers) -> None:
    """Refuse an empty tier list or a tier name this build does not know (a typo would drop it silently)."""
    unknown = set(tiers) - set(TIERS)
    if unknown or not tiers:
        raise ValueError(f"refused: --tiers takes a non-empty subset of {list(TIERS)}, got {sorted(tiers)}")


def select_positives(tiers, near_gold_rows, hub_rows, split, sets, schema_fields, source_name) -> list:
    """The positives of the asked tiers only: silver from near-gold rows, ground truth from Hub rows."""
    check_tiers(tiers)
    out: list = []
    if "silver" in tiers:
        out += positives_from_near_gold(near_gold_rows, split, sets, schema_fields, source_name)
    if "ground_truth" in tiers:
        out += positives_from_hub(hub_rows, split, sets, schema_fields, source_name)
    return out


def positives_from_near_gold(rows, split, sets, schema_fields, source_name):
    """Silver positives: populated near-gold values with evidence spans on schema name fields."""
    for r in rows:
        s = split.get(r["doc_id"])
        if s not in sets:
            continue
        for fname, lab in r["labels"].items():
            ftype = schema_fields.get((r["doc_class"], fname))
            if ftype is None or lab.get("presence") != "populated" or not lab.get("evidence"):
                continue
            ev = [{"start": e["start"], "end": e["end"]} for e in lab["evidence"]]
            for item in _items(lab.get("value")):
                yield Pair(
                    source_name,
                    r["doc_id"],
                    r["doc_class"],
                    r.get("doc_subclass"),
                    s,
                    fname,
                    ftype,
                    item,
                    1,
                    "positive",
                    "silver",
                    ev,
                )


def positives_from_hub(rows, split, sets, schema_fields, source_name):
    """Ground-truth positives: populated Hub values on schema name fields (no spans)."""
    for r in rows:
        s = split.get(r["document_id"])
        if s not in sets:
            continue
        for fname, cell in r["fields"].items():
            ftype = schema_fields.get((r["doc_class"], fname))
            if ftype is None or not isinstance(cell, dict) or cell.get("presence") != "populated":
                continue
            for item in _items(cell.get("value")):
                yield Pair(
                    source_name,
                    r["document_id"],
                    r["doc_class"],
                    r.get("subclass"),
                    s,
                    fname,
                    ftype,
                    item,
                    1,
                    "positive",
                    "ground_truth",
                )


def negatives(positives: list[Pair], text_of, rng: random.Random, per_positive: int = 2):
    """Negatives built from positives, each checked so its normalized value is not in the document text.

    Negatives keep the positive's cited evidence span: the case of a wrong value citing a real span.
    cross_doc: the same field's value from another document of the class (a plausible wrong entity).
    near_miss: the true value with one token swapped for a different token of another document's value
               (the case a 70% token-coverage rule lets through on long names); a swap that gives back the
               true value is not made.
    Donors come from documents of the positive's own split only, so a reporting split never feeds the
    calibration fit.
    """
    by_key = collections.defaultdict(list)
    for p in positives:
        by_key[(p.set, p.doc_class, p.field)].append(p.value)
    out = []
    for p in positives:
        text = text_of(p.doc_id)
        if not text:
            continue
        ntext = " " + _norm(text) + " "
        pool = [v for v in by_key[(p.set, p.doc_class, p.field)] if _norm(v) and _norm(v) != _norm(p.value)]
        made = 0
        for v in rng.sample(pool, min(len(pool), 20)):
            if made >= per_positive // 2 or f" {_norm(v)} " in ntext:
                continue
            out.append(Pair(**{**asdict(p), "value": v, "label": 0, "kind": "cross_doc"}))
            made += 1
        toks = p.value.split()
        if len(toks) >= 2:
            donors = [t for v in pool for t in v.split() if len(t) > 2 and f" {_norm(t)} " not in ntext]
            i = rng.randrange(len(toks)) if donors else 0
            donors = [t for t in donors if _norm(t) != _norm(toks[i])]
            if donors:
                swapped = " ".join(toks[:i] + [rng.choice(donors)] + toks[i + 1 :])
                if _norm(swapped) != _norm(p.value) and f" {_norm(swapped)} " not in ntext:
                    out.append(Pair(**{**asdict(p), "value": swapped, "label": 0, "kind": "near_miss"}))
    return out


def write_jsonl(pairs, path):
    with open(path, "w") as fh:
        for p in pairs:
            fh.write(json.dumps(asdict(p), sort_keys=True) + "\n")
