"""Check one stored run against its stage contract and print the report (M1, issue #38).

Usage::

    python scripts/check_stage_contracts.py --root <record root> --run <run id> \\
        [--contract config/contracts/stages/legacy/v2.yaml] [--json]

Reads the run header and its events from a local record (``mailroom_record``), checks them
with ``mailroom_common.contracts.check_run`` and prints the report: one line per rule
(stage, class, severity, checked, failed, reason counts), then the failures counted by
class, stage and reason. A run-scope ``error`` rule that failed on the run itself (an empty
run, from contract version 2) is named on a "run refused by" line. ``--json`` prints
``ContractReport.to_dict()`` instead. The report carries rule ids, document ids, sequence
numbers and reason tokens, never a value read from an event or a blob. Offline: no network
and no model call.

This lives in the workspace ``scripts/`` because it joins packages that do not import each
other: the record (it imports nothing of ours), ``common`` (a leaf, so it reads no
dictionary) and ``mailroom_dictionaries``, whose ``review_causes`` keys (deprecated ones
included) it passes to ``check_run``; the text header names each vocabulary's hash. The
gateway and the launcher will call ``check_run`` themselves.

Exit status: 0 when no error-severity rule failed, 1 when one did, 2 when the record, the
run, the contract or a dictionary cannot be read, the contract does not cover the run's
origin, or it names a vocabulary this command does not load. The
text report shows reason counts only; ``--json`` adds the failing document ids.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from mailroom_common.contracts import ContractReport, check_run, load_contract
from mailroom_common.errors import MailroomError
from mailroom_dictionaries import load_dictionary
from mailroom_record.blobs import BlobStore
from mailroom_record.log import EventLog

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONTRACT = ROOT / "config/contracts/stages/legacy/v2.yaml"


def render(report: ContractReport) -> str:
    """The report as text: a header, one line per rule, then the failure counts."""
    lines = [
        f"contract {report.lineage} v{report.version} ({report.contract_hash[:12]}) "
        f"run {report.run_id}: {report.documents} documents, ok={report.ok}, "
        f"excluded={len(report.excluded_documents())}, zeroed={len(report.zeroed_documents())}"
    ]
    if report.run_errors():  # an error on the run itself: a reader refuses the whole run
        lines.append(f"  run refused by: {', '.join(report.run_errors())}")
    for name, digest in sorted(report.vocabularies.items()):
        lines.append(f"  vocabulary {name} ({digest[:12]})")
    for r in report.results:
        reasons = ", ".join(f"{k} {v}" for k, v in sorted(r.reasons.items())) or "-"
        lines.append(
            f"  {r.rule_id:<40} {r.rule_class:<9} {r.severity:<7} "
            f"checked {r.checked:>5}  failed {r.failed:>5}  {reasons}"
        )
    summary = report.failure_summary()
    if summary:
        lines.append("failures by class, stage and reason:")
        for row in summary:
            cls, stage, reason, severity = row["class"], row["stage"], row["reason"], row["severity"]
            lines.append(f"  {cls:<9} {stage:<4} {reason:<20} {severity:<7} {row['failures']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument(
        "--root", type=Path, required=True, help="the record root (holds the run and its blobs)"
    )
    parser.add_argument("--run", required=True, help="the run id")
    parser.add_argument("--contract", type=Path, default=DEFAULT_CONTRACT, help="the stage contract file")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)
    try:
        contract = load_contract(args.contract)
        log = EventLog(args.root, BlobStore(args.root))
        run = log.read_run(args.run).model_dump(mode="json")
        events = (e.model_dump(mode="json") for e in log.iter_events(args.run))  # streamed
        # The shipped dictionaries a contract's in_vocabulary rules may name, deprecated keys
        # included: an old run carries the tokens of its day.
        vocabularies = {"review_causes": [e.key for e in load_dictionary("review_causes").entries]}
        report = check_run(contract, run, events, vocabularies=vocabularies)
    except (MailroomError, OSError, ValueError, TypeError, LookupError, RuntimeError) as exc:
        # TypeError: a damaged run header; RuntimeError: the record's unreadable-run errors
        # (a pruned run, a forked chain).
        # The type and the error code only: a message can carry a path or a value.
        code = getattr(exc, "code", None)
        suffix = f" ({code})" if code else ""
        print(f"check_stage_contracts: {type(exc).__name__}{suffix}", file=sys.stderr)
        return 2
    print(json.dumps(report.to_dict(), indent=2, sort_keys=True) if args.json else render(report))
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
