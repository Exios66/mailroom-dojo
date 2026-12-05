"""Prepare a gold gate round: build its cells, draw the audit sample and write the blind packet.

Gold gate plan, step G6 (cells and the seeded sampler) and the export half of the blind review
packet. Deterministic, offline, and no model call. A round draws from ``dev`` only in this stage;
held-out and retired documents are refused at every step.

Run from the workspace root with the workspace virtual environment::

    # 1. the round's cells (ids and hashes only; may be committed)
    .venv/bin/python packages/dojo/scripts/gate_round.py cells --queue <promotion-queue.csv> \\
        [--select <core-field-review-queue.csv>] --split dev --round-id <round_id> \\
        --assignments-dir config/clients/mailroom-dataset/splits/runbook-v2 \\
        --labels-dir labels/gold-review-2026-11-18-r2 --out <cells.jsonl>

    # 2. the seeded audit sample; prints the allocation per class and stratum
    .venv/bin/python packages/dojo/scripts/gate_round.py sample --cells <cells.jsonl> --seed <N> \\
        --assignments-dir config/clients/mailroom-dataset/splits/runbook-v2 --out <audit.jsonl> \\
        [--registry config/thresholds.yaml]

    # 3. the blind packet (packet.csv holds values: write it OUTSIDE the repository)
    .venv/bin/python packages/dojo/scripts/gate_round.py packet --cells <audit.jsonl> \\
        --queue <promotion-queue.csv> --seed <N> --round-id <round_id> \\
        --assignments-dir config/clients/mailroom-dataset/splits/runbook-v2 --out <dir outside the repo>

``cells`` reads the promotion queue (``--queue``), keeps only the ``round_eligible == yes`` rows of
``--select`` in its ``review_order`` when given, and leaves out the cells a person already decided
in ``<labels-dir>/decisions.jsonl``. ``packet`` refuses an output directory inside this repository
or any git working tree: the filled packet goes to the project's shared files.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from mailroom_dojo.gold_gate import (
    GateInputError,
    build_cells,
    build_packet,
    draw_audit,
    load_assignments,
    load_audit_policy,
    load_existing_gold,
    read_cells,
    read_queue,
    read_selection,
    refuse_outside_split,
    write_cells,
    write_packet,
)

ROUND_SPLIT = "dev"


def repository_root() -> Path:
    """The workspace root this script lives in (looked up at call time, so tests can patch it)."""
    return Path(__file__).resolve().parents[3]


def default_registry() -> Path:
    return repository_root() / "config" / "thresholds.yaml"


def refuse_inside_repository(out_dir: Path) -> None:
    """Refuse an output directory inside this repository or any git working tree."""
    target = out_dir.resolve()
    root = repository_root().resolve()
    inside = target == root or root in target.parents
    inside = inside or any((folder / ".git").exists() for folder in (target, *target.parents))
    if inside:
        raise GateInputError(
            "the packet holds candidate values and must not be written inside a git working tree; "
            "write it outside the repository: the filled packet goes to the project's shared files"
        )


def _cells(args: argparse.Namespace) -> int:
    candidates = read_queue(args.queue)
    selection = read_selection(args.select) if args.select else None
    assignments = load_assignments(args.assignments_dir)
    gold = load_existing_gold(Path(args.labels_dir) / "decisions.jsonl")
    cells = build_cells(
        candidates,
        assignments,
        split=args.split,
        round_id=args.round_id,
        existing_gold=gold,
        selection=selection,
    )
    count = write_cells(args.out, cells)
    on_split = sum(1 for candidate in candidates if assignments.get(candidate.document_id) == args.split)
    print(f"candidates read: {len(candidates)}; on {args.split}: {on_split}")
    print(f"already gold, left out: {sum(1 for c in candidates if c.key in gold)}")
    if selection is not None:
        print(f"selected (round_eligible == yes): {len(selection)}")
    print(f"cells written: {count} -> {Path(args.out).name}")
    by_class: dict[str, int] = {}
    for cell in cells:
        by_class[cell.doc_class] = by_class.get(cell.doc_class, 0) + 1
    for doc_class in sorted(by_class):
        print(f"  {doc_class}: {by_class[doc_class]}")
    return 0


def _sample(args: argparse.Namespace) -> int:
    cells = read_cells(args.cells)
    refuse_outside_split(cells, load_assignments(args.assignments_dir), split=ROUND_SPLIT)
    policy = load_audit_policy(args.registry or default_registry())
    draw = draw_audit(cells, policy, args.seed)
    write_cells(args.out, draw.cells)
    print(
        f"policy: rate {policy.rate} min_per_class {policy.min_per_class} "
        f"stratum_min_cells {policy.stratum_min_cells}; seed {args.seed}"
    )
    for allocation in draw.classes:
        print(
            f"class {allocation.doc_class}: cells {allocation.cells} target {allocation.target} "
            f"drawn {allocation.drawn}"
        )
        for stratum in draw.strata:
            if stratum.doc_class == allocation.doc_class:
                kind = "pooled" if stratum.pooled else "own"
                print(f"  {stratum.stratum} ({kind}): cells {stratum.cells} drawn {stratum.drawn}")
    print(f"audit cells written: {len(draw.cells)} -> {Path(args.out).name}")
    return 0


def _packet(args: argparse.Namespace) -> int:
    out_dir = Path(args.out)
    refuse_inside_repository(out_dir)
    cells = read_cells(args.cells)
    refuse_outside_split(cells, load_assignments(args.assignments_dir), split=ROUND_SPLIT)
    values = {candidate.key: candidate.value for candidate in read_queue(args.queue)}
    packet = build_packet(cells, values, round_id=args.round_id, seed=args.seed)
    csv_path, manifest_path = write_packet(packet, out_dir)
    print(f"packet items: {packet.manifest['items']}; cells sha256 {packet.manifest['cells_sha256'][:12]}")
    print(f"wrote {csv_path.name} (values: keep out of git) and {manifest_path.name} (ids and hashes)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gate_round.py", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)

    cells = commands.add_parser("cells", help="build the round's cell list")
    cells.add_argument("--queue", required=True, help="the rc.19 promotion queue CSV")
    cells.add_argument("--select", help="the core-field review queue CSV (round_eligible rows, in order)")
    cells.add_argument("--split", required=True, help="the split the round draws from (dev only)")
    cells.add_argument("--round-id", required=True)
    cells.add_argument("--assignments-dir", required=True, help="the runbook-v2 split folder")
    cells.add_argument("--labels-dir", required=True, help="the review snapshot holding decisions.jsonl")
    cells.add_argument("--out", required=True, help="the cell file to write (JSON Lines)")
    cells.set_defaults(run=_cells)

    sample = commands.add_parser("sample", help="draw the seeded audit sample")
    sample.add_argument("--cells", required=True)
    sample.add_argument("--seed", required=True, type=int)
    sample.add_argument("--assignments-dir", required=True, help="the runbook-v2 split folder")
    sample.add_argument("--registry", help="the threshold registry (default: config/thresholds.yaml)")
    sample.add_argument("--out", required=True, help="the audit cell file to write (JSON Lines)")
    sample.set_defaults(run=_sample)

    packet = commands.add_parser("packet", help="write the blind review packet")
    packet.add_argument("--cells", required=True)
    packet.add_argument("--queue", required=True, help="the rc.19 promotion queue CSV (the values)")
    packet.add_argument("--seed", required=True, type=int)
    packet.add_argument("--round-id", required=True)
    packet.add_argument("--assignments-dir", required=True, help="the runbook-v2 split folder")
    packet.add_argument("--out", required=True, help="a directory outside the repository")
    packet.set_defaults(run=_packet)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.run(args))
    except GateInputError as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
