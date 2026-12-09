"""Prepare a gold gate round: build its cells, draw the audit sample and write the blind packet.

Gold gate plan, step G6 (cells and the seeded sampler) and the export half of the blind review
packet. Deterministic, offline, and no model call. A round draws from ``dev`` only in this stage;
held-out and retired documents are refused at every step.

Run from the workspace root with the workspace virtual environment::

    # 1. the round's cells (ids and hashes only; may be committed)
    .venv/bin/python packages/dojo/scripts/gate_round.py cells --queue <promotion-queue.csv> \\
        [--select <core-field-review-queue.csv>] --split dev --round-id <round_id> \\
        --assignments-dir config/clients/mailroom-dataset/splits/runbook-v2 \\
        --labels-dir labels/gold-review-2026-11-18-r2 --out <cells.jsonl> \\
        [--profile config/clients/mailroom-dataset/profile.yaml]

    # 2. the seeded audit sample and <audit>.manifest.json; prints the allocation
    .venv/bin/python packages/dojo/scripts/gate_round.py sample --cells <accepted-cells.jsonl> \\
        --seed <N> --assignments-dir config/clients/mailroom-dataset/splits/runbook-v2 \\
        --out <audit.jsonl> [--registry config/thresholds.yaml]

    # 3. the blind packet (packet.csv holds values: write it OUTSIDE the repository)
    .venv/bin/python packages/dojo/scripts/gate_round.py packet --cells <audit.jsonl> \\
        --queue <promotion-queue.csv> --seed <N> --round-id <round_id> \\
        --assignments-dir config/clients/mailroom-dataset/splits/runbook-v2 --out <dir outside the repo>

Inputs. ``--queue`` is the rc.19 promotion queue and ``--select`` the core-field review queue, in
the formats of ``docs/label-roadmap/2026-12-04/silver_promotion_queue_without_heldout.csv`` (on
``main`` since #95) and of the file PR #98 adds (not on ``main`` yet). The queue applies the
promotion-candidate rule still pending as tracker #25's ruling 1, so the round's population is a
guess until that ruling and G4 land (Hub cells and unpromoted rc.19 values are not in it).
``cells`` keeps the ``--select`` file's ``round_eligible == yes`` rows in its ``review_order``;
without ``--select`` it keeps selected rows of core and family-add fields only. It leaves out the
cells a person already decided in ``<labels-dir>/decisions.jsonl``, and refuses a labels snapshot
the client profile (``--profile``) does not pin under ``legacy_gold_reviews`` by id and manifest
hash.

``sample --cells`` takes the cells the round's model review accepted (the design's audit queue).
Run before any model review, on the whole cell list, it is a direct person audit of silver
candidates, a departure from the design that the owner decides. Beside ``--out`` it writes
``<out stem>.manifest.json``: seed, policy, registry hash, cell-list hashes and the allocation.

``packet`` refuses an output directory inside this repository or any git working tree: the
filled packet goes to the project's shared files. Open its CSV with every column as text.

``cells`` and ``sample`` never overwrite: an ``--out`` (or the sample manifest) that already
exists, an input included, is refused.

A refused input exits 2 with a one-line message that names files by name only and points at a
column, key, line or row and its length, never at an input value. A short or long CSV row, a CSV
field over the csv module's size limit and a JSON line nested too deeply are refusals too.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path

from mailroom_common.errors import MailroomError
from mailroom_common.thresholds import registry_sha256
from mailroom_dojo.fit import write_text_atomic
from mailroom_dojo.gold_gate import (
    GateInputError,
    audit_manifest,
    build_cell_list,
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
from mailroom_labels.errors import LabelsError
from mailroom_labels.layers import is_legacy_gold
from mailroom_labels.profile import load_profile
from mailroom_labels.snapshot import load_snapshot

ROUND_SPLIT = "dev"
#: A quoted absolute path, as an error's context prints it (``path='/a b/c.csv'``): may hold spaces.
_QUOTED_PATH = re.compile(r"""(['"])((?:[A-Za-z]:)?[/\\][^'"\n]*)\1""")
#: An absolute path inside a message (not preceded by a word character, so ``class/subclass@v1`` stays).
_ABSOLUTE_PATH = re.compile(r"(?<![\w.@-])(?:[A-Za-z]:)?(?:[/\\][^/\\\s'\",)]+)+")


def repository_root() -> Path:
    """The workspace root this script lives in (looked up at call time, so tests can patch it)."""
    return Path(__file__).resolve().parents[3]


def default_registry() -> Path:
    return repository_root() / "config" / "thresholds.yaml"


def default_profile() -> Path:
    return repository_root() / "config" / "clients" / "mailroom-dataset" / "profile.yaml"


def without_paths(text: str) -> str:
    """``text`` with every absolute path cut to its last part (no local paths in output). A quoted
    path is cut whole, spaces included; an unquoted one ends at a space, quote or comma."""
    text = _QUOTED_PATH.sub(lambda match: match.group(1) + _last_part(match.group(2)) + match.group(1), text)
    return _ABSOLUTE_PATH.sub(lambda match: _last_part(match.group(0)), text)


def _last_part(path: str) -> str:
    return re.split(r"[/\\]", path.rstrip("/\\"))[-1]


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


def pinned_gold(labels_dir: Path, profile_path: Path) -> set[tuple[str, str]]:
    """The human decisions of a review snapshot the client profile pins under
    ``legacy_gold_reviews`` (its id and manifest hash, checked by ``mailroom_labels``); any other
    snapshot is refused. ``load_snapshot`` also checks every file against the manifest."""
    pins = load_profile(profile_path).legacy_gold_reviews
    snapshot = load_snapshot(labels_dir)
    if not is_legacy_gold(snapshot, pins):
        raise GateInputError(
            "the labels snapshot is not pinned under legacy_gold_reviews in the client profile "
            "(snapshot id and manifest hash)",
            snapshot=snapshot.snapshot_id,
        )
    return load_existing_gold(snapshot.directory / "decisions.jsonl")


def refuse_outputs(outputs: Sequence[Path]) -> None:
    """Refuse an output path that already exists: outputs never overwrite anything, so never an
    input either (every input exists by the time a command runs)."""
    for output in outputs:
        if output.exists() or output.is_symlink():
            raise GateInputError(
                "an output path exists already (an input or an earlier output)", file=output.name
            )


def _cells(args: argparse.Namespace) -> int:
    refuse_outputs([Path(args.out)])
    candidates = read_queue(args.queue)
    selection = read_selection(args.select) if args.select else None
    assignments = load_assignments(args.assignments_dir)
    gold = pinned_gold(Path(args.labels_dir), Path(args.profile or default_profile()))
    build = build_cell_list(
        candidates,
        assignments,
        split=args.split,
        round_id=args.round_id,
        existing_gold=gold,
        selection=selection,
    )
    count = write_cells(args.out, build.cells)
    print(f"candidates read: {build.candidates}; on {args.split}: {build.on_split}")
    rule = "not selected (--select)" if selection is not None else "not selected core or family_add"
    print(f"{rule}, left out: {build.not_in_round}")
    if selection is not None:
        print(f"selected but not on {args.split}, left out: {build.selected_off_split}")
    print(f"already gold, left out: {build.gold_left_out}")
    print(f"cells written: {count} -> {Path(args.out).name}")
    by_class: dict[str, int] = {}
    for cell in build.cells:
        by_class[cell.doc_class] = by_class.get(cell.doc_class, 0) + 1
    for doc_class in sorted(by_class):
        print(f"  {doc_class}: {by_class[doc_class]}")
    return 0


def sample_manifest_path(out: Path) -> Path:
    return out.with_name(f"{out.stem}.manifest.json")


def _sample(args: argparse.Namespace) -> int:
    out = Path(args.out)
    refuse_outputs([out, sample_manifest_path(out)])
    cells = read_cells(args.cells)
    refuse_outside_split(cells, load_assignments(args.assignments_dir), split=ROUND_SPLIT)
    registry = Path(args.registry or default_registry())
    policy = load_audit_policy(registry)
    draw = draw_audit(cells, policy, args.seed)
    manifest = audit_manifest(
        draw, policy, cells, registry_sha256=registry_sha256(registry), split=ROUND_SPLIT
    )
    write_cells(out, draw.cells)
    write_text_atomic(json.dumps(manifest, indent=2, sort_keys=True) + "\n", sample_manifest_path(out))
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
    print(f"audit cells written: {len(draw.cells)} -> {out.name} (+ {sample_manifest_path(out).name})")
    return 0


def _packet(args: argparse.Namespace) -> int:
    out_dir = Path(args.out)
    refuse_inside_repository(out_dir)
    cells = read_cells(args.cells)
    refuse_outside_split(cells, load_assignments(args.assignments_dir), split=ROUND_SPLIT)
    values = {candidate.key: candidate.value for candidate in read_queue(args.queue)}
    packet = build_packet(cells, values, round_id=args.round_id, seed=args.seed, split=ROUND_SPLIT)
    csv_path, manifest_path, manifest = write_packet(packet, out_dir)
    print(f"packet items: {manifest['items']}; cells sha256 {manifest['cells_sha256'][:12]}")
    print(
        f"wrote {csv_path.name} (values: keep out of git; open as text) "
        f"and {manifest_path.name} (ids, hashes)"
    )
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
    cells.add_argument("--labels-dir", required=True, help="the pinned review snapshot (decisions.jsonl)")
    cells.add_argument("--profile", help="the client profile (default: the mailroom-dataset profile)")
    cells.add_argument("--out", required=True, help="the cell file to write (JSON Lines)")
    cells.set_defaults(run=_cells)

    sample = commands.add_parser("sample", help="draw the seeded audit sample")
    sample.add_argument("--cells", required=True, help="the accepted cells (see the module docstring)")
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
    except (MailroomError, LabelsError) as error:
        message = str(error)
    except OSError as error:
        name = Path(error.filename).name if error.filename else "a file"
        message = f"cannot read or write {name}: {error.strerror or type(error).__name__}"
    except UnicodeDecodeError:
        message = "an input file is not valid UTF-8"
    except csv.Error:
        message = "a CSV input cannot be read"
    except RecursionError:
        message = "an input nests too deeply to read"
    print(f"refused: {without_paths(message)}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
