"""Write the label EDA digest for one label revision (``mailroom_labels.eda.digest``).

    python packages/labels/scripts/label_eda_report.py --date 2026-12-05 \
        --revision current --out-dir docs/reports/labels          # --check: compare only

Writes ``label-eda-<date>.json`` and ``label-eda-<date>.md``: for every document class, the
shape and segments, the field profile (completeness bands, distinct values, quality flags), the
latest schema lineages checked against the counted labels, field presence co-occurrence and
clusters, the family and subclass-add uniting checks with the derivation's thresholds, the CUAD
clause analysis for contracts and the MAUD deal-point table for mergers, and recommended
follow-ups. ``--revision`` is a set of ``label-sets.yaml`` or a committed snapshot id. Inputs
are the committed client configuration under ``--root`` (default: the current folder):
``config/clients/mailroom-dataset/`` and ``labels/``; the field evidence report is the newest
committed ``docs/reports/labels/field-evidence-<date>.json`` unless ``--evidence-report`` names
one.

Every count leaves out the sets the evidence rules name under ``pooled_exclude_sets``
(``heldout`` and ``heldout-retired``); the header names them, the counted tiers and sets, and
every input by id and hash, never by a local path. The digest holds counts, shares, field
names, ids, hashes and value tokens only. Never edit it by hand.

Exit 0: written (or identical under ``--check``); 1: the revision fails its gate, an input is
invalid, or (``--check``) the committed digest differs; 2: usage.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from mailroom_labels.eda.digest import build_digest, eda_inputs, render_digest_markdown
from mailroom_labels.errors import LabelsError
from mailroom_labels.evidence import report_json


def build(args: argparse.Namespace) -> tuple[str, str]:
    """The digest's JSON and Markdown text."""
    report = (
        None if args.evidence_report is None else args.root / "docs/reports/labels" / args.evidence_report
    )
    inputs = eda_inputs(args.root, args.revision, client=args.client, evidence_report=report)
    digest = build_digest(inputs, args.date)
    return report_json(digest), render_digest_markdown(digest)


def _date(text: str) -> str:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        raise argparse.ArgumentTypeError("a date is YYYY-MM-DD")
    return text


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Write the label EDA digest.")
    p.add_argument("--date", required=True, type=_date, help="the digest date in its file name (YYYY-MM-DD)")
    p.add_argument(
        "--revision", default="current", help="a set of label-sets.yaml or a committed snapshot id"
    )
    p.add_argument("--root", type=Path, default=Path("."), help="the workspace root")
    p.add_argument("--client", default="mailroom-dataset")
    p.add_argument(
        "--evidence-report",
        help="the field evidence report's file name under docs/reports/labels (default: the newest)",
    )
    p.add_argument("--out-dir", type=Path, default=Path("docs/reports/labels"))
    p.add_argument("--check", action="store_true", help="compare with the committed digest; write nothing")
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        json_text, md_text = build(args)
    except (LabelsError, OSError, ValueError) as exc:
        print(f"label EDA digest not built: {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 1
    suffix = "" if args.revision == "current" else f"-{args.revision}"
    outputs = {
        args.out_dir / f"label-eda-{args.date}{suffix}.json": json_text,
        args.out_dir / f"label-eda-{args.date}{suffix}.md": md_text,
    }
    if args.check:
        stale = [p for p, text in outputs.items() if not p.is_file() or p.read_text(encoding="utf-8") != text]
        for path in stale:
            print(f"differs from a fresh build: {path}")
        print("label EDA digest identical" if not stale else "label EDA digest DIFFERS")
        return 1 if stale else 0
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for path, text in outputs.items():
        path.write_text(text, encoding="utf-8")
    print("wrote " + ", ".join(str(p) for p in outputs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
