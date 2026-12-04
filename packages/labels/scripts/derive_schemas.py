"""Derive the client's extraction schema lineages: one core schema per class and one schema per
subclass (gold gate plan, step G2; ``mailroom_labels.extraction_schema``).

    python packages/labels/scripts/derive_schemas.py --date 2026-12-04   # write new versions
    python packages/labels/scripts/derive_schemas.py --check             # compare only

Reads ``config/clients/mailroom-dataset/extraction-schema/`` (``schema-selection.yaml``,
``derivation-rules.yaml``, ``evidence-rules.yaml`` and ``contracts.yaml`` when it exists), the
client profile (the subclasses of each class) and the committed field evidence report, which must
have been judged by the current evidence rules and contracts file. Writes
``<class>/core.v<N>.yaml`` and ``<class>/<subclass>.v<N>.yaml`` beside them, only for a lineage
whose derivation differs from its latest version, each as the next version with an entry in
``admission-log.jsonl``. A committed lineage file is never rewritten. The output holds field
names, counts and hashes only.

Exit 0: written (or, under ``--check``, every lineage current, every file logged with its sha256
and the log's chain intact); 1: an input is invalid, an add has no evidence or no contract, or
(``--check``) any problem; 2: usage.
"""

from __future__ import annotations

import argparse
import json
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

CLIENT = Path("config/clients/mailroom-dataset")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Derive the extraction schema lineages.")
    p.add_argument("--schema-dir", type=Path, default=CLIENT / "extraction-schema")
    p.add_argument("--profile", type=Path, default=CLIENT / "profile.yaml")
    p.add_argument("--report", type=Path, default=Path("docs/reports/labels/field-evidence-2026-12-03.json"))
    p.add_argument("--date", help="the date of the log entries (YYYY-MM-DD); required unless --check")
    p.add_argument("--check", action="store_true", help="compare with the committed lineages; write nothing")
    return p


def load_inputs(args: argparse.Namespace) -> DerivationInputs:
    d = args.schema_dir
    profile = load_profile(args.profile)
    profile_sha256 = sha256(args.profile.read_bytes()).hexdigest()
    rules = load_evidence_rules(d / "evidence-rules.yaml")
    contracts, contracts_ref = load_contract_keys(d / rules.contracts)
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
    )


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if not args.check and not args.date:
        parser().error("--date is required unless --check")
    try:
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
