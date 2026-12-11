"""In-document swap negatives: another name field's value from the same document, cited with this
field's evidence span. The value IS in the document (so a document-level check accepts it) but it is
the wrong entity for this field and, usually, not in the cited span: the role-confusion error
(sender for recipient, insurer for insured) that only a span- or field-aware check can catch.

Run: python -I build_swaps.py pairs.jsonl swaps.jsonl
"""

import collections
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pairs import read_jsonl  # noqa: E402


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


src, out = sys.argv[1], sys.argv[2]
pos = [p for p in read_jsonl(src) if p["kind"] == "positive"]
if any(p["set"] in {"heldout", "heldout-retired"} for p in pos):
    sys.exit("refused: held-out")
by_doc = collections.defaultdict(list)
for p in pos:
    by_doc[p["doc_id"]].append(p)
n = collections.Counter()
with open(out, "w") as fh:
    for p in pos:
        mine = {norm(q["value"]) for q in by_doc[p["doc_id"]] if q["field"] == p["field"]}
        for q in by_doc[p["doc_id"]]:
            v = norm(q["value"])
            if q["field"] == p["field"] or not v or any(v in m or m in v for m in mine):
                continue
            fh.write(
                json.dumps({**p, "value": q["value"], "label": 0, "kind": "in_doc_swap"}, sort_keys=True)
                + "\n"
            )
            n[(p["set"], p["tier"], p["doc_class"], p["field"])] += 1
            break
for k, v in sorted(n.items()):
    print(*k, v)
