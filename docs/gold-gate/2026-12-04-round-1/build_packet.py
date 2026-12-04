"""Build the round-one gold review packet: a stratified, blind person-review cell list.

A dated, one-off build script kept beside the packet it made, for provenance, as the
dated `docs/label-roadmap/` folder of PR #27 does. Nothing imports it. Once a later round
needs it again it moves into a package's `scripts/` with tests. The sampling constants below
are draft choices marked as guesses; a later round reads them from `config/`.

What it does, for the fields named in `ROUND` below:

1. Reads the near-gold label snapshot (`labels/near-gold-2026-11-30-r4/`) as the candidate
   source. Every candidate is silver (ADR-0011). A document's subclass is the snapshot's
   `doc_subclass`, which already carries the reviewed subclass corrections.
2. Keeps only documents whose runbook-v2 set is `pool`, `calibration` or `dev`; `heldout`
   is never drawn.
3. For each (class, subclass) stratum, sets a quota per field from the subclass confirming bar
   of `evidence-rules.yaml` (`unconfirmed_by_truth.subclass`: clamp(ceil(share * documents),
   floor, cap)), read from the file, not copied. `documents` are the stratum's documents in the
   snapshot, every set included, as the rule says.
4. Samples whole documents, so a reviewer opens a document once and checks all of the round's
   fields on it. Documents are ranked by sha256 of `<round_id>|<doc_id>` (deterministic, no
   seed state). The primary list grows in rank order until every field has at least its quota
   of populated candidates, or the stratum runs out. The next `ceil(RESERVE_SHARE * quota)`
   documents (at least `RESERVE_MIN`) are the reserve, used only to replace cells a reviewer
   answers `unsure`.
5. Writes `packet.csv` (one row per cell), `strata.csv` (one row per stratum and field),
   `inputs.json` (the pinned inputs and their sha256) and `reviewer-prompt.md`, rendered from
   the field contracts of the round's fields. `--check` rebuilds everything and reports drift,
   so a contract change shows up as soon as the check is run (no CI runs it).

The packet holds document ids, field names and the candidate's `label_id` in the snapshot,
never a label value or document text. The review tool looks the value up by `label_id`.
`candidate_basis` is for the round's report only: the review tool must not show it.

Run from the repository root with any Python 3.11 that has PyYAML:

    python3 -I docs/gold-gate/2026-12-04-round-1/build_packet.py --out docs/gold-gate/2026-12-04-round-1

Add `--check` to rebuild in memory and compare with the committed files (exit 1 on drift).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import yaml

ROUND_ID = "gold-r1-2026-12-04"
ALLOWED_SETS = ("pool", "calibration", "dev")
RESERVE_SHARE = 0.3  # Guess: covers an unsure rate up to about a third; no measured rate yet.
RESERVE_MIN = 2

# The round's fields, in review priority order (issue #25, roadmap section 2).
ROUND = {
    "correspondence": ("sender", "recipient", "communication_date"),
    "corporate_record": ("effective_date", "jurisdiction"),
}
# Subclasses left out, with the reason (written into strata.csv).
EXCLUDED_SUBCLASSES = {
    ("corporate_record", "subsidiary_list"): (
        "jurisdiction is core_excluded_here (core fields v1) and the effective_date contract "
        "says the subclass excludes it (2 of 53 valued)"
    ),
}

SNAPSHOT = Path("labels/near-gold-2026-11-30-r4")
ASSIGNMENTS = Path("config/clients/mailroom-dataset/splits/runbook-v2/assignments.jsonl")
EVIDENCE_RULES = Path("config/clients/mailroom-dataset/extraction-schema/evidence-rules.yaml")
PROFILE = Path("config/clients/mailroom-dataset/profile.yaml")

PACKET_COLUMNS = (
    "item",
    "round_id",
    "doc_class",
    "subclass",
    "set",
    "doc_id",
    "doc_rank",
    "queue",
    "field",
    "field_type",
    "candidate_label_id",
    "candidate_presence",
    "candidate_basis",
)
STRATA_COLUMNS = (
    "doc_class",
    "subclass",
    "field",
    "documents",
    "eligible_documents",
    "quota",
    "primary_documents",
    "primary_populated",
    "primary_absent",
    "primary_unlabelled",
    "reserve_documents",
    "meets_quota",
    "note",
)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rank_key(doc_id: str) -> str:
    return hashlib.sha256(f"{ROUND_ID}|{doc_id}".encode()).hexdigest()


def subclass_bar(rules_path: Path) -> dict[str, float]:
    rules = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    bar = rules["rules"]["unconfirmed_by_truth"]["subclass"]
    return {"share": float(bar["share_of_documents"]), "floor": bar["floor"], "cap": bar["cap"]}


def quota_for(documents: int, bar: dict[str, float]) -> int:
    return int(min(max(math.ceil(bar["share"] * documents), bar["floor"]), bar["cap"]))


def field_types(profile_path: Path) -> dict[tuple[str, str], str]:
    profile = yaml.safe_load(profile_path.read_text(encoding="utf-8"))
    out: dict[tuple[str, str], str] = {}
    for cls, fields in ROUND.items():
        declared = profile["classes"][cls]["fields"]
        for field in fields:
            out[(cls, field)] = declared[field]["type"]
    return out


def build(contracts_path: Path) -> tuple[str, str, str, dict[str, object]]:
    bar = subclass_bar(EVIDENCE_RULES)
    types = field_types(PROFILE)
    contracts = yaml.safe_load(contracts_path.read_text(encoding="utf-8"))["contracts"]
    for cls, fields in ROUND.items():
        for field in fields:
            contract = contracts.get(f"{cls}.{field}")
            if contract is None:
                sys.exit(f"no field contract for {cls}.{field}")
            if contract.get("type") != types[(cls, field)]:
                sys.exit(f"{cls}.{field}: contract type {contract.get('type')!r} is not the profile's")

    sets: dict[str, str] = {}
    for line in ASSIGNMENTS.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        sets[row["id"]] = row["set"]

    cls_label_ids: set[str] = set()
    packet_rows: list[dict[str, object]] = []
    strata_rows: list[dict[str, object]] = []
    item = 0
    for cls, fields in ROUND.items():
        docs_by_sub: dict[str, list[dict[str, object]]] = defaultdict(list)
        for line in (SNAPSHOT / f"{cls}.jsonl").read_text(encoding="utf-8").splitlines():
            doc = json.loads(line)
            docs_by_sub[str(doc["doc_subclass"])].append(doc)
            cls_label_ids.update(str(x["label_id"]) for x in doc["labels"].values())
        for sub in sorted(docs_by_sub):
            docs = docs_by_sub[sub]
            if (cls, sub) in EXCLUDED_SUBCLASSES:
                for field in fields:
                    strata_rows.append(
                        dict.fromkeys(STRATA_COLUMNS, "")
                        | {
                            "doc_class": cls,
                            "subclass": sub,
                            "field": field,
                            "documents": len(docs),
                            "eligible_documents": 0,
                            "quota": 0,
                            "meets_quota": "excluded",
                            "note": EXCLUDED_SUBCLASSES[(cls, sub)],
                        }
                    )
                continue
            quota = quota_for(len(docs), bar)
            eligible = [
                d
                for d in docs
                if sets.get(str(d["doc_id"])) in ALLOWED_SETS and any(f in d["labels"] for f in fields)
            ]
            eligible.sort(key=lambda d: rank_key(str(d["doc_id"])))
            populated = dict.fromkeys(fields, 0)
            primary: list[dict[str, object]] = []
            rest = list(eligible)
            while rest and any(populated[f] < quota for f in fields):
                doc = rest.pop(0)
                primary.append(doc)
                for f in fields:
                    label = doc["labels"].get(f)
                    if label and label["presence"] == "populated":
                        populated[f] += 1
            reserve = rest[: max(RESERVE_MIN, math.ceil(RESERVE_SHARE * quota))]
            for queue, chosen in (("primary", primary), ("reserve", reserve)):
                for doc in chosen:
                    doc_id = str(doc["doc_id"])
                    for f in fields:
                        label = doc["labels"].get(f)
                        if label is None:
                            continue
                        item += 1
                        packet_rows.append(
                            {
                                "item": f"r1-{item:04d}",
                                "round_id": ROUND_ID,
                                "doc_class": cls,
                                "subclass": sub,
                                "set": sets[doc_id],
                                "doc_id": doc_id,
                                "doc_rank": rank_key(doc_id)[:12],
                                "queue": queue,
                                "field": f,
                                "field_type": types[(cls, f)],
                                "candidate_label_id": label["label_id"],
                                "candidate_presence": label["presence"],
                                "candidate_basis": label["basis"],
                            }
                        )
            for f in fields:
                absent = sum(
                    1 for d in primary if d["labels"].get(f) and d["labels"][f]["presence"] != "populated"
                )
                unlabelled = sum(1 for d in primary if f not in d["labels"])
                meets = populated[f] >= quota
                note = ""
                if not meets:
                    note = (
                        f"stratum runs out: {populated[f]} populated candidates "
                        f"in {len(eligible)} eligible documents"
                    )
                strata_rows.append(
                    {
                        "doc_class": cls,
                        "subclass": sub,
                        "field": f,
                        "documents": len(docs),
                        "eligible_documents": len(eligible),
                        "quota": quota,
                        "primary_documents": len(primary),
                        "primary_populated": populated[f],
                        "primary_absent": absent,
                        "primary_unlabelled": unlabelled,
                        "reserve_documents": len(reserve),
                        "meets_quota": "yes" if meets else "no",
                        "note": note,
                    }
                )

    def render(columns: tuple[str, ...], rows: list[dict[str, object]]) -> str:
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        return buf.getvalue()

    check_invariants(packet_rows, sets, cls_label_ids)
    prompt = render_prompt(contracts, yaml.safe_load(contracts_path.read_text(encoding="utf-8")), types)
    inputs = {
        "round_id": ROUND_ID,
        "allowed_sets": list(ALLOWED_SETS),
        "reserve_share": RESERVE_SHARE,
        "reserve_min": RESERVE_MIN,
        "subclass_bar": bar,
        "inputs_sha256": {
            str(SNAPSHOT / f"{cls}.jsonl"): sha256_file(SNAPSHOT / f"{cls}.jsonl") for cls in ROUND
        }
        | {
            str(ASSIGNMENTS): sha256_file(ASSIGNMENTS),
            str(EVIDENCE_RULES): sha256_file(EVIDENCE_RULES),
            str(PROFILE): sha256_file(PROFILE),
            str(contracts_path): sha256_file(contracts_path),
        },
    }
    return render(PACKET_COLUMNS, packet_rows), render(STRATA_COLUMNS, strata_rows), prompt, inputs


def check_invariants(rows: list[dict[str, object]], sets: dict[str, str], label_ids: set[str]) -> None:
    """Stop if the packet breaks a promise the README makes."""
    problems = []
    items = [r["item"] for r in rows]
    if len(items) != len(set(items)):
        problems.append("item ids are not unique")
    drawn = {sets[str(r["doc_id"])] for r in rows}
    if not drawn <= set(ALLOWED_SETS):
        problems.append(f"documents drawn from {sorted(drawn - set(ALLOWED_SETS))}")
    missing = [r["item"] for r in rows if r["candidate_label_id"] not in label_ids]
    if missing:
        problems.append(f"{len(missing)} candidate label ids not in the snapshot")
    if problems:
        sys.exit("packet invariants broken: " + "; ".join(problems))


PROMPT_HEAD = """\
# Gold review: check one candidate value

<!-- Generated by build_packet.py from the field contracts (version {version}, status {status}).
     Do not edit by hand; change the contracts and rebuild. A draft for round one only: the
     generated reviewer prompts of gold gate step G5 part two replace it. -->

You are checking whether a candidate value for one field of one business document is right.
You see the document, the field's name and the candidate value. You do not know where the
candidate came from, who or what produced it, or what anyone else thought of it, and none of
that matters: judge it only against the document and the field's contract below.

## What to answer

Answer once per item, with one of three verdicts:

- `keep`: the candidate is exactly right under the contract, including its normalisation. An
  empty candidate is right when the document states no value the contract accepts.
- `correct`: the candidate is wrong, incomplete, wrongly normalised, or empty when the document
  states a value (or filled when it states none). Give the right value, normalised as the
  contract says, or an empty value when the document states none.
- `unsure`: the document does not settle it (unreadable, cut off, two readings the contract
  does not decide between). Say why in the comment. Do not guess.

Return one JSON object per item:

```json
{{"item": "r1-0001", "verdict": "keep | correct | unsure",
  "value": "the right value when correcting, else null",
  "evidence": "the shortest exact quote that supports your answer, or null for an empty value",
  "comment": "one sentence; required for correct and unsure",
  "confidence": 0.0}}
```

`confidence` (0 to 1) is how sure you are of your verdict. A person may leave it out.

## Rules for every field

- Read the whole document before you answer: the value may be in a header, a signature block
  or a stamp, and a later page may contradict an earlier one.
- Use only what the document states. Never compute, infer from outside knowledge or fill in a
  value the document does not print.
- Judge only the item's field. Another field of the same document is not your concern.
- A value that is right in substance but not normalised as the contract says is `correct`,
  with the normalised value.

## Value types
"""


def render_prompt(
    contracts: dict[str, dict[str, object]],
    whole: dict[str, object],
    types: dict[tuple[str, str], str],
) -> str:
    out = [PROMPT_HEAD.format(version=whole["version"], status=whole["status"])]
    type_rules = whole["type_rules"]
    assert isinstance(type_rules, dict)
    for t in sorted({types[k] for k in types}):
        out.append(f"- **{t}**: {type_rules[t]}\n")
    out.append("\n## Field contracts\n")
    for cls, fields in ROUND.items():
        for field in fields:
            c = contracts[f"{cls}.{field}"]
            out.append(f"\n### {cls} `{field}` ({types[(cls, field)]})\n\n")
            out.append(f"- **What it is:** {c['what']}\n")
            out.append(f"- **Where the value comes from:** {c['source']}\n")
            out.append(f"- **What empty means:** {c['empty']}\n")
            out.append(f"- **Normalisation:** {c['normalisation']}\n")
            lessons = c.get("lessons") or []
            assert isinstance(lessons, list)
            if lessons:
                out.append("- **Known mistakes to check for:**\n")
                for lesson in lessons:
                    out.append(f"  - {lesson['lesson']}\n")
            questions = c.get("open_questions") or []
            assert isinstance(questions, list)
            if questions:
                out.append("- **Not settled yet (answer `unsure` when this decides the item):**\n")
                for q in questions:
                    out.append(f"  - {q}\n")
    return "".join(out)


def main() -> int:
    if not EVIDENCE_RULES.is_file():
        sys.exit("run from the repository root: inputs are read by repository-relative paths")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--contracts",
        type=Path,
        default=Path("config/clients/mailroom-dataset/extraction-schema/contracts.yaml"),
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    packet, strata, prompt, inputs = build(args.contracts)
    files = {
        "packet.csv": packet,
        "strata.csv": strata,
        "reviewer-prompt.md": prompt,
        "inputs.json": json.dumps(inputs, indent=2, sort_keys=True) + "\n",
    }
    if args.check:
        drift = []
        for name, text in files.items():
            path = args.out / name
            if not path.is_file():
                drift.append(f"{name} (missing)")
            elif path.read_text(encoding="utf-8") != text:
                drift.append(name)
        if drift:
            print("drift: " + ", ".join(drift))
            return 1
        print("packet identical")
        return 0
    for name, text in files.items():
        (args.out / name).write_text(text, encoding="utf-8")
    print(f"wrote {', '.join(files)} to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
