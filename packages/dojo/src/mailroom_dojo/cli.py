"""The Dojo's command line, ``mailroom-dojo``.

``mailroom-dojo fit`` fits the registry's cutoffs from a rows file and writes the fitted file;
``mailroom-dojo fit --check`` names each input whose hash has moved since, without refitting
(threshold method design, sections 3 and 6)::

    mailroom-dojo fit --rows <rows.jsonl> [--registry config/thresholds.yaml]
        [--splits config/clients/mailroom-dataset/splits/runbook-v2/assignments.jsonl]
        [--labels-manifest <manifest>] [--out config/thresholds-fitted.yaml] [--report <report.md>]
    mailroom-dojo fit --check --rows <rows.jsonl> [--registry ...] [--splits ...]
        [--labels-manifest ...] [--out ...]

``mailroom-dojo intake-classifier train|diagnose|disagree`` trains the offline intake classifier,
scores it on one split and flags where it disagrees with a sorter run
(:mod:`mailroom_dojo.intake_classifier.command`; issue #79).

Exit status: 0 done (or the fitted file is current), 1 an input moved or the fitted file was
edited by hand (``--check``), 2 a bad
input (the message names it). Paths are relative to the working directory. ``--report`` also
writes the fit report (:mod:`mailroom_dojo.fit_report`). An ``--out`` or ``--report`` that names
an input file or the other output is refused before anything is written.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from mailroom_common.errors import ConfigError
from mailroom_common.hashing import sha256_file

from . import fit as fitting
from .fit_report import render_report
from .intake_classifier import command as intake_command

__all__ = ["build_parser", "main"]

DEFAULT_REGISTRY = "config/thresholds.yaml"
DEFAULT_FITTED = "config/thresholds-fitted.yaml"
#: The committed split assignments every fit row's document is checked against (the label-work
#: rule: the fit reads calibration documents only, owner ruling Q3). Retired lists beside it are read too.
DEFAULT_SPLITS = "config/clients/mailroom-dataset/splits/runbook-v2/assignments.jsonl"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mailroom-dojo", description="The Mailroom Dojo.")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("fit", help="fit the registry's cutoffs, or check a fitted file")
    command.add_argument("--rows", required=True, help="fit rows, JSON Lines")
    command.add_argument("--registry", default=DEFAULT_REGISTRY, help="the threshold registry")
    command.add_argument("--labels-manifest", help="the label snapshot manifest, hashed into the inputs")
    command.add_argument(
        "--splits",
        default=DEFAULT_SPLITS,
        help="the split assignments every row's document must be calibration in",
    )
    command.add_argument("--out", default=DEFAULT_FITTED, help="the fitted file to write or check")
    command.add_argument("--check", action="store_true", help="name moved inputs; write nothing")
    command.add_argument("--report", help="also write the fit report (markdown) here")
    intake_command.add_parser(commands, DEFAULT_SPLITS)
    return parser


def build_parser() -> argparse.ArgumentParser:
    """The command line's parser, for callers that list or mount its commands (the launcher)."""
    return _parser()


def _refuse_overwriting_a_named_file(arguments: argparse.Namespace) -> None:
    """Refuse an output (``--out``, ``--report``) that resolves to an input the fit reads (the
    rows, the registry, the labels manifest, the split assignments or a retired list beside them)
    or to the other output, before anything is written: writing it would destroy that file."""
    named: list[tuple[str, str]] = [("--rows", arguments.rows), ("--registry", arguments.registry)]
    if arguments.labels_manifest is not None:
        named.append(("--labels-manifest", arguments.labels_manifest))
    named += [("--splits", arguments.splits)]
    named += [("retired list", str(path)) for path in fitting.split_files(arguments.splits)[1:]]
    named.append(("--out", arguments.out))
    outputs = [("--out", arguments.out)] + (
        [] if arguments.report is None else [("--report", arguments.report)]
    )
    for flag, output in outputs:
        for other, path in named:
            if other != flag and Path(output).resolve() == Path(path).resolve():
                raise ConfigError(f"{flag} names the same file as {other}")


def _fit(arguments: argparse.Namespace) -> int:
    inputs = (
        {}
        if arguments.labels_manifest is None
        else {"labels_manifest": sha256_file(arguments.labels_manifest)}
    )
    if arguments.check:
        moved = fitting.check(
            arguments.out, arguments.registry, arguments.rows, splits_path=arguments.splits, inputs=inputs
        )
        if "fitted_body" in moved:
            print(f"edited: {arguments.out} is not the file the fit wrote (its body hash differs)")
        inputs_moved = [name for name in moved if name != "fitted_body"]
        if inputs_moved:
            print(f"stale: {', '.join(inputs_moved)} moved since {arguments.out} was fitted")
        if moved:
            return 1
        print(f"current: {arguments.out}")
        return 0
    _refuse_overwriting_a_named_file(arguments)
    doc = fitting.fit(arguments.registry, arguments.rows, splits_path=arguments.splits, inputs=inputs)
    # Render both texts before writing either, so a report that fails to render leaves the
    # fitted file as it was.
    fitted_text = fitting.dumps_fitted(doc)
    report_text = None if arguments.report is None else render_report(doc)
    fitting.write_text_atomic(fitted_text, arguments.out)
    if report_text is not None:
        fitting.write_text_atomic(report_text, arguments.report)
    provisional = ", ".join(doc["provisional"]) or "none"
    print(
        f"wrote {arguments.out}: {len(doc['fitted'])} fitted ids, "
        f"{len(doc['ceiling_binding'])} binding ceilings, {len(doc['ceiling_breaches'])} ceiling breaches, "
        f"provisional: {provisional}"
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line; returns the exit status."""
    arguments = _parser().parse_args(argv)
    try:
        if arguments.command == "intake-classifier":
            return intake_command.run(arguments)
        return _fit(arguments)
    except (ConfigError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    # Input errors no check named. Their text can carry raw input (a document id, a value), so
    # only their kind is printed.
    except RecursionError:
        print("error: an input is nested too deeply to read", file=sys.stderr)
        return 2
    except OverflowError:
        print("error: an input number is too large to compute with", file=sys.stderr)
        return 2
    except UnicodeError:
        print("error: an input holds text that is not valid UTF-8", file=sys.stderr)
        return 2
    except ValueError:
        print("error: an input value is outside its domain", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
