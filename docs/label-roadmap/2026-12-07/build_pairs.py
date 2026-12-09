"""Build grounding pairs for the Phase 0 baseline (schema name fields; pool and dev by default).

Run from a mailroom-dojo checkout (CPU, no model):
  python -I build_pairs.py --repo <mailroom-dojo checkout> --parquet-dir <Hub default parquet dir> \
      --revision ccd040f6a1b6b414bdefd161cdc622b68f6dacf8 --sets pool,dev --out pairs.jsonl
Refuses heldout and heldout-retired. Prints counts per class, field, tier and kind; writes no text.
"""

from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pairs import (
    check_sets,
    check_tiers,
    load_assignments,
    negatives,
    read_jsonl,
    select_positives,
    write_jsonl,
)
from sources import MailroomParquetSource


def schema_name_fields(map_path):
    return {
        (r["cls"], r["field"]): r["type"]
        for r in json.load(open(map_path))
        if r["type"] in ("name", "entity_list:name")
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--parquet-dir", required=True)
    ap.add_argument("--revision", required=True)
    ap.add_argument("--sets", default="pool,dev")
    ap.add_argument("--schema-map", default=os.path.join(os.path.dirname(__file__), "schema_map.json"))
    ap.add_argument("--near-gold", default="labels/near-gold-2026-11-30-r4")
    ap.add_argument("--seed", type=int, default=20261207)
    ap.add_argument("--tiers", default="silver,ground_truth", help="calibration takes ground_truth only")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    sets = set(a.sets.split(","))
    check_sets(sets)
    tiers = set(a.tiers.split(","))
    check_tiers(tiers)
    if "calibration" in sets and tiers != {"ground_truth"}:
        sys.exit("refused: calibration is read for ground truth only (--tiers ground_truth)")
    split = load_assignments(f"{a.repo}/config/clients/mailroom-dataset/splits/runbook-v2/assignments.jsonl")
    fields = schema_name_fields(a.schema_map)
    # only the asked splits' documents are loaded: no other document's text is hashed or kept
    wanted = {doc_id for doc_id, s in split.items() if s in sets}
    src = MailroomParquetSource(
        a.parquet_dir, a.revision, f"{a.repo}/labels/hub-ccd040f6/documents.jsonl", doc_ids=wanted
    )
    # silver (near-gold) labels are read only when asked for, so calibration never reads them
    ng = (
        [row for f in sorted(glob.glob(f"{a.repo}/{a.near_gold}/*.jsonl")) for row in read_jsonl(f)]
        if "silver" in tiers
        else []
    )
    # ground truth (Hub) pairs only when asked for, so --tiers silver writes silver only
    hub = read_jsonl(f"{a.repo}/labels/hub-ccd040f6/documents.jsonl") if "ground_truth" in tiers else []
    pos = select_positives(tiers, ng, hub, split, sets, fields, src.name)
    pos = [p for p in pos if src.text(p.doc_id)]
    neg = negatives(pos, src.text, random.Random(a.seed))
    allp = pos + neg
    write_jsonl(allp, a.out)
    c = collections.Counter((p.doc_class, p.field, p.tier, p.kind) for p in allp)
    print(
        f"documents with text: {len(src._texts)}; asked without text: {len(src.missing)}; "
        f"text unverified: {len(src.unverified)}; pairs: {len(allp)}"
    )
    for k, v in sorted(c.items()):
        print(*k, v)


if __name__ == "__main__":
    main()
