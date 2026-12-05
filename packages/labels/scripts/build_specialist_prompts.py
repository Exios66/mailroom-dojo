"""Build a specialist prompt set from the extraction schema lineages and the field contracts
(ADR-0018, ADR-0019; ``mailroom_labels.specialist_prompts``).

    python packages/labels/scripts/build_specialist_prompts.py            # write what changed
    python packages/labels/scripts/build_specialist_prompts.py --check    # compare only

Reads ``config/prompts/<set>/prompt-set.yaml`` (default set ``core_v1``), the client profile,
the lineages and ``contracts.yaml`` in ``config/clients/mailroom-dataset/extraction-schema/``.
Writes ``<class>/core.txt`` and ``<class>/<subclass>.txt`` for every class whose core is
selected, and ``manifest.yaml``, beside the spec. The output names fields, ids and hashes only.

Exit 0: written (or, under ``--check``, every file current and nothing stray); 1: an input is
invalid, or (``--check``) any file missing, different or not generated; 2: usage.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from mailroom_labels.contracts import load_contracts
from mailroom_labels.errors import LabelsError
from mailroom_labels.extraction_schema import load_lineages
from mailroom_labels.profile import load_profile
from mailroom_labels.specialist_prompts import (
    SPEC_FILE,
    build_prompt_set,
    check_prompt_set,
    load_spec,
    write_prompt_set,
)

CLIENT = Path("config/clients/mailroom-dataset")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Build a specialist prompt set.")
    p.add_argument("--set-dir", type=Path, default=Path("config/prompts/core_v1"))
    p.add_argument("--schema-dir", type=Path, default=CLIENT / "extraction-schema")
    p.add_argument("--profile", type=Path, default=CLIENT / "profile.yaml")
    p.add_argument("--check", action="store_true", help="compare with the committed set; write nothing")
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        profile = load_profile(args.profile)
        spec = load_spec(args.set_dir / SPEC_FILE)
        contracts = load_contracts(args.schema_dir / "contracts.yaml", profile)
        built = build_prompt_set(spec, load_lineages(args.schema_dir), contracts, profile)
        if args.check:
            problems = check_prompt_set(built, args.set_dir)
            for line in problems:
                print(line)
            print(
                f"prompts: {len(built.prompts)} built, {len(built.waiting)} classes waiting, "
                f"{len(problems)} problems"
            )
            return 1 if problems else 0
        written = write_prompt_set(built, args.set_dir)
    except (LabelsError, OSError, ValueError) as exc:
        print(f"prompts not built: {exc.__class__.__name__}: {exc}", file=sys.stderr)
        return 1
    for rel in written:
        print(f"wrote {args.set_dir / rel}")
    print(f"prompts: {len(built.prompts)} built, {len(written)} files written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
