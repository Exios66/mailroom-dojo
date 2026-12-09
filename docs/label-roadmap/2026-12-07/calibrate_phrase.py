"""Fit the Dojo audit's phrase cut-off on calibration ground truth and report it beside the 70% token rule.

Run from the repository root with its virtual environment (no model, no network):

    .venv/bin/python -I docs/label-roadmap/2026-12-07/calibrate_phrase.py \
        --parquet-dir <Hub default parquet at ccd040f6> \
        --hub-index labels/hub-ccd040f6/documents.jsonl \
        --pairs pairs_cal.jsonl swaps_cal.jsonl pairs.jsonl swaps.jsonl \
        --out docs/label-roadmap/2026-12-07/phrase_calibration.json

It scores every pair with the repository's own ``phrase_support`` (under the search limits of
``--profile``'s audit section) and with token coverage, fits the lowest raw score reaching
``--min-precision`` (unrounded) on calibration ground truth (role swaps left out of the fit), and
reports recall and the share of each negative kind accepted per set, tier and field. Held-out pairs are
refused, and only the input pairs' documents are loaded. The output holds counts and rates only, never
a value; it records the cut-off rounded to 4 places and unrounded.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pairs import REFUSED_SETS, read_jsonl  # noqa: E402
from sources import MailroomParquetSource  # noqa: E402

from mailroom_dojo.normalization.text import containment_tokens, phrase_support  # noqa: E402
from mailroom_dojo.profile import load_scoring_profile  # noqa: E402

KINDS = ("near_miss", "cross_doc", "in_doc_swap")


def precision_without_swaps(rows: list[dict], method: str, cut: float) -> float | None:
    """Unrounded precision at ``cut``, role swaps left out; None when nothing is accepted."""
    tp = sum(r[method] >= cut for r in rows if r["label"])
    fp = sum(r[method] >= cut for r in rows if not r["label"] and r["kind"] != "in_doc_swap")
    return tp / (tp + fp) if tp + fp else None


def fit_cutoff(rows: list[dict], min_precision: float) -> float | None:
    """The lowest raw ``phrase`` score whose unrounded precision reaches ``min_precision``, or None.

    Candidates are the rows' own scores, unrounded, so a row scoring exactly the cut-off is accepted by
    ``score >= cut``; rounding happens only in the report.
    """
    passing = [
        cut
        for cut in sorted({r["phrase"] for r in rows})
        if (precision_without_swaps(rows, "phrase", cut) or 0) >= min_precision
    ]
    return passing[0] if passing else None


def at(rows: list[dict], method: str, cut: float) -> dict:
    """Recall, the share of each negative kind accepted, and precision without role swaps, at ``cut``
    (rounded for the report)."""
    positives = [r for r in rows if r["label"]]
    out: dict = {"n": len(rows), "true": len(positives)}
    out["recall"] = round(sum(r[method] >= cut for r in positives) / max(1, len(positives)), 3)
    for kind in KINDS:
        negatives = [r for r in rows if r["kind"] == kind]
        out[f"accepted_{kind}"] = (
            round(sum(r[method] >= cut for r in negatives) / len(negatives), 3) if negatives else None
        )
    precision = precision_without_swaps(rows, method, cut)
    out["precision_without_swaps"] = round(precision, 3) if precision is not None else None
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--parquet-dir", required=True)
    ap.add_argument("--hub-index", required=True)
    ap.add_argument("--pairs", nargs="+", required=True)
    ap.add_argument("--min-precision", type=float, default=0.98)
    ap.add_argument(
        "--profile",
        default="config/clients/mailroom-dataset/scoring.yaml",
        help="the scoring profile whose audit section sets phrase_support's search limits",
    )
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rows = [row for path in a.pairs for row in read_jsonl(path)]
    if any(r["set"] in REFUSED_SETS for r in rows):
        sys.exit("refused: held-out pairs in input")
    if any(r["set"] == "calibration" and r["tier"] != "ground_truth" for r in rows):
        sys.exit("refused: calibration is read for ground truth only")
    _, limits = load_scoring_profile(a.profile).audit.phrase_rule()
    source = MailroomParquetSource(
        a.parquet_dir, "ccd040f6", a.hub_index, doc_ids={r["doc_id"] for r in rows}
    )
    for r in rows:
        text = source.text(r["doc_id"])
        value_tokens, text_tokens = containment_tokens(r["value"]), containment_tokens(text)
        r["token"] = (
            len(value_tokens & text_tokens) / len(value_tokens) if value_tokens and text_tokens else 0.0
        )
        r["phrase"] = phrase_support(r["value"], text, limits)
    fit = [
        r
        for r in rows
        if r["set"] == "calibration" and r["tier"] == "ground_truth" and r["kind"] != "in_doc_swap"
    ]
    cut = fit_cutoff(fit, a.min_precision)
    if cut is None:
        sys.exit(f"no cut-off reaches precision {a.min_precision} on the calibration fit")
    shown = round(cut, 4)
    groups = collections.defaultdict(list)
    for r in rows:
        groups[f"{r['set']}|{r['tier']}|ALL"].append(r)
        groups[f"{r['set']}|{r['tier']}|{r['doc_class']}.{r['field']}"].append(r)
    report = {
        "fit": {
            "set": "calibration",
            "tier": "ground_truth",
            "pairs": len(fit),
            "min_precision": a.min_precision,
        },
        "phrase_cutoff": shown,
        "phrase_cutoff_unrounded": cut,
        "phrase_limits": {
            "max_tokens": limits.max_tokens,
            "max_chars": limits.max_chars,
            "candidates": limits.candidates,
            "run_slack": limits.run_slack,
        },
        "groups": {
            k: {"token@0.7": at(v, "token", 0.7), f"phrase@{shown}": at(v, "phrase", cut)}
            for k, v in sorted(groups.items())
        },
    }
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print(
        f"phrase cut-off {shown} ({cut!r}) fitted on {len(fit)} calibration ground-truth pairs; wrote {a.out}"
    )


if __name__ == "__main__":
    main()
