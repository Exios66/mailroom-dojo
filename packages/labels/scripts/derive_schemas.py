"""Derive the client's extraction schema lineages: one core schema per class, one per family of
subclasses and one per subclass (gold gate plan, step G2; ``mailroom_labels.extraction_schema``),
and calibrate the family policy (``mailroom_labels.schema_calibration``).

    python packages/labels/scripts/derive_schemas.py --date 2026-12-04   # write new versions
    python packages/labels/scripts/derive_schemas.py --check             # compare only
    python packages/labels/scripts/derive_schemas.py --calibrate --date 2026-12-04          # write
    python packages/labels/scripts/derive_schemas.py --calibrate --date 2026-12-04 --check  # compare

Reads ``config/clients/mailroom-dataset/extraction-schema/`` (``schema-selection.yaml``,
``derivation-rules.yaml``, ``evidence-rules.yaml``, ``subclass-names.yaml`` and ``contracts.yaml``
when they exist), the client profile (the subclasses of each class, under their schema names) and
the committed field evidence report, which must have been judged by the current evidence rules
and contracts file and counted by the current subclass names. Writes
``<class>/core.v<N>.yaml`` and ``<class>/<subclass>.v<N>.yaml`` beside them, only for a lineage
whose derivation differs from its latest version, each as the next version with an entry in
``admission-log.jsonl`` (family files under ``<class>/families/``). A committed lineage file is
never rewritten. ``--calibrate`` writes ``docs/reports/labels/schema-calibration-<date>.json`` and
``.md`` instead (copy its chosen values into ``derivation-rules.yaml`` by hand). The output holds
field names, counts and hashes only.

Exit 0: written (or, under ``--check``, every lineage current, every file logged with its sha256
and the log's chain intact, or the calibration report identical); 1: an input is invalid, or
(``--check``) any problem; 2: usage.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from hashlib import sha256
from pathlib import Path

from mailroom_labels.errors import LabelsError
from mailroom_labels.evidence_rules import load_evidence_rules
from mailroom_labels.extraction_schema import (
    DerivationInputs,
    check_lineages,
    load_contract_keys,
    load_derivation_rules,
    load_selection,
    plan_lineages,
    write_lineages,
)
from mailroom_labels.profile import load_profile
from mailroom_labels.schema_calibration import calibrate, to_json, to_markdown
from mailroom_labels.subclass_names import SUBCLASS_NAMES_FILE, load_subclass_names

CLIENT = Path("config/clients/mailroom-dataset")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Derive the extraction schema lineages.")
    p.add_argument("--schema-dir", type=Path, default=CLIENT / "extraction-schema")
    p.add_argument("--profile", type=Path, default=CLIENT / "profile.yaml")
    p.add_argument("--report", type=Path, default=Path("docs/reports/labels/field-evidence-2026-12-09.json"))
    p.add_argument("--date", help="the date of the log entries (YYYY-MM-DD); required unless --check")
    p.add_argument("--check", action="store_true", help="compare with the committed lineages; write nothing")
    p.add_argument("--calibrate", action="store_true", help="sweep the family policy and write its report")
    p.add_argument(
        "--reports", type=Path, default=Path("docs/reports/labels"), help="where --calibrate writes"
    )
    return p


def run_calibration(args: argparse.Namespace) -> int:
    report = calibrate(load_inputs(args), date=args.date)
    outputs = {
        args.reports / f"schema-calibration-{args.date}.json": to_json(report),
        args.reports / f"schema-calibration-{args.date}.md": to_markdown(report),
    }
    if args.check:
        stale = [p for p, text in outputs.items() if not p.exists() or p.read_text(encoding="utf-8") != text]
        for p in stale:
            print(f"stale: {p}; run with --calibrate --date {args.date}")
        print(f"calibration: {'identical' if not stale else f'{len(stale)} files differ'}")
        return 1 if stale else 0
    for p, text in outputs.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        print(f"wrote {p}")
    chosen = report["chosen"]
    print(
        f"calibration: {len(report['settings'])} settings, chosen "
        f"{chosen['values'] if chosen else None}, current policy "
        f"{'matches' if report['current_matches_chosen'] else 'differs'}"
    )
    return 0


def load_inputs(args: argparse.Namespace) -> DerivationInputs:
    d = args.schema_dir
    dataset_profile = load_profile(args.profile)
    profile_sha256 = sha256(args.profile.read_bytes()).hexdigest()
    names = load_subclass_names(d / SUBCLASS_NAMES_FILE, dataset_profile)
    profile = names.apply(dataset_profile)  # the schemas name subclasses by their schema names
    rules = load_evidence_rules(d / "evidence-rules.yaml")
    contracts, contracts_ref = load_contract_keys(d / rules.contracts, dataset_profile)
    data = args.report.read_bytes()
    return DerivationInputs(
        report=json.loads(data),
        report_ref={"name": args.report.name, "sha256": sha256(data).hexdigest()},
        evidence_rules=rules,
        contracts=contracts,
        contracts_ref=contracts_ref,
        derivation_rules=load_derivation_rules(d / "derivation-rules.yaml"),
        selection=load_selection(d / "schema-selection.yaml", profile),
        profile=profile,
        profile_sha256=profile_sha256,
        subclass_names=names,
    )


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if (args.calibrate or not args.check) and not args.date:
        parser().error("--date is required unless --check (and always with --calibrate)")
    if args.date is not None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.date):
        parser().error("--date must be YYYY-MM-DD")
    try:
        if args.calibrate:
            return run_calibration(args)
        planned = plan_lineages(load_inputs(args), args.schema_dir)
        if args.check:
            problems = check_lineages(planned, args.schema_dir)
            for line in problems:
                print(line)
            current = sum(1 for p in planned if not p.changed)
            print(f"lineages: {len(planned)} derived, {current} current, {len(problems)} problems")
            return 1 if problems else 0
        written = write_lineages(planned, args.schema_dir, date=args.date)
    except (LabelsError, OSError, ValueError) as exc:
        print(f"schemas not derived: {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 1
    for p in written:
        print(f"wrote {p.rel_path}")
    print(f"lineages: {len(planned)} derived, {len(written)} new versions written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
