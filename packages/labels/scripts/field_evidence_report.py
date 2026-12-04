"""Write the field evidence report for the client's ``current`` label set.

    python packages/labels/scripts/field_evidence_report.py --date 2026-12-03 \
        --out-dir docs/reports/labels                         # --check: compare only

Writes ``field-evidence-<date>.json`` and ``field-evidence-<date>.md``
(``mailroom_labels.evidence``), judged by the evidence rules
(``mailroom_labels.evidence_rules``): counts rest on the rules' ``count_tiers``, the header
carries the rules' hash and status, and every field gets a verdict. Inputs default to the
committed client configuration: ``config/clients/mailroom-dataset/`` (``profile.yaml``,
``label-sets.yaml``, ``scoring.yaml``, ``splits/runbook-v2/``,
``extraction-schema/evidence-rules.yaml``, ``extraction-schema/subclass-names.yaml``) and
``labels/``; documents are counted by schema subclass name. The report names every input by
id and hash, never by a local path, and holds counts, field names, hashes and value tokens
only. Never edit the report by hand.

Exit 0: written (or identical under ``--check``); 1: the label set fails its gate, an input is
invalid, or (``--check``) the committed report differs; 2: usage.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from mailroom_labels.errors import LabelsError
from mailroom_labels.evidence import render_evidence_markdown, report_json
from mailroom_labels.evidence_rules import judged_evidence_from_files

CLIENT = Path("config/clients/mailroom-dataset")


def build(args: argparse.Namespace) -> tuple[str, str]:
    """The report's JSON and Markdown text."""
    report: dict[str, Any] = judged_evidence_from_files(
        rules=args.rules,
        profile=args.profile,
        label_sets=args.label_sets,
        label_set=args.label_set,
        labels_root=args.labels_root,
        splits=args.splits,
        scoring=args.scoring,
        subclass_names=args.subclass_names,
    )
    return report_json(report), render_evidence_markdown(report)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Write the field evidence report.")
    p.add_argument("--date", required=True, help="the report date in its file name (YYYY-MM-DD)")
    p.add_argument("--out-dir", type=Path, default=Path("docs/reports/labels"))
    p.add_argument("--profile", type=Path, default=CLIENT / "profile.yaml")
    p.add_argument("--label-sets", type=Path, default=CLIENT / "label-sets.yaml")
    p.add_argument("--label-set", default="current")
    p.add_argument("--labels-root", type=Path, default=Path("labels"))
    p.add_argument("--splits", type=Path, default=CLIENT / "splits/runbook-v2")
    p.add_argument("--scoring", type=Path, default=CLIENT / "scoring.yaml")
    p.add_argument(
        "--subclass-names",
        type=Path,
        default=CLIENT / "extraction-schema/subclass-names.yaml",
        help="count documents by schema subclass name (mailroom_labels.subclass_names)",
    )
    p.add_argument("--rules", type=Path, default=CLIENT / "extraction-schema/evidence-rules.yaml")
    p.add_argument("--check", action="store_true", help="compare with the committed report; write nothing")
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        json_text, md_text = build(args)
    except (LabelsError, OSError, ValueError) as exc:
        print(f"field evidence not built: {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 1
    outputs = {
        args.out_dir / f"field-evidence-{args.date}.json": json_text,
        args.out_dir / f"field-evidence-{args.date}.md": md_text,
    }
    if args.check:
        stale = [p for p, text in outputs.items() if not p.is_file() or p.read_text(encoding="utf-8") != text]
        for path in stale:
            print(f"differs from a fresh build: {path}")
        print("field evidence identical" if not stale else "field evidence DIFFERS")
        return 1 if stale else 0
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for path, text in outputs.items():
        path.write_text(text, encoding="utf-8")
    print("wrote " + ", ".join(str(p) for p in outputs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
