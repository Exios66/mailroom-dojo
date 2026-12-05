"""``mailroom-dojo intake-classifier``: train, diagnose and cross-check, offline (issue #79).

::

    mailroom-dojo intake-classifier train --docs <docs.jsonl> --out <model.json>
        [--level class|subclass] [--splits <assignments.jsonl>] [--settings <config.yaml>]
    mailroom-dojo intake-classifier diagnose --model <model.json> --docs <docs.jsonl>
        [--set dev] [--top-k 3] [--splits ...] [--settings ...] [--out <report.json>]
    mailroom-dojo intake-classifier disagree --model <model.json> --docs <docs.jsonl>
        --sorter <answers.jsonl> [--set dev] [--min-confidence <floor>] [--allow-unpaired]
        [--splits ...] [--settings ...] [--out <report.json>]

Training settings and the default floor come from ``config/intake-classifier.yaml``
(``--settings``); ``--min-confidence`` overrides the floor for one run, and the report says
which floor was used. ``diagnose`` reads no setting from the file; every command hashes it
into its report all the same. How a model was trained is the ``settings`` block of the model
file itself, which may differ from the file's current values, and its ``training_inputs``
block holds the hashes of the documents, split and settings files it was trained from.

Training reads ``pool`` and ``calibration``; the other two read ``dev`` only. A documents or
sorter file naming a held-out or retired document is refused (:mod:`.inputs`): that holds for
the committed runbook-v2 assignments, the default ``--splits``; another ``--splits`` file is the
caller's responsibility, and its hash is recorded. A bad input
exits 2 with a message naming it (a flag, a count, a file and row), never a value from it.
Reports are JSON with the hashes of every input; they hold counts, rates, labels and document
ids, never document text. Each names the tier of the labels it was scored against,
``"labels_tier": "ground_truth"``: the documents file holds the published Hub values, which
are ground truth under ADR-0011 (``.claude/rules/label-work.md``).
The model file holds words from the training documents' vocabulary, so it is kept out of git.
"""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import replace
from pathlib import Path
from typing import Any

from mailroom_common.errors import ConfigError
from mailroom_common.hashing import canonical_json, sha256_file
from mailroom_common.jsonl import parse_json

from .. import fit as fitting
from .diagnostics import diagnose
from .disagreement import disagreement_report
from .inputs import (
    EVALUATION_SETS,
    TRAINING_SETS,
    label_of,
    read_documents,
    read_settings,
    read_sorter_answers,
    refuse_held_out_ids,
    select,
)
from .model import TRAINING_INPUTS, IntakeClassifier, train_classifier


def _whole_number_at_least_one(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value < 1:
        raise argparse.ArgumentTypeError("--top-k must be a whole number, 1 or more")
    return value


def _probability(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not 0.0 <= value <= 1.0:  # false for NaN too
        raise argparse.ArgumentTypeError("--min-confidence must be a number in [0, 1]")
    return value


__all__ = ["add_parser", "run"]


#: The classifier's settings and the cross-check's default floor.
DEFAULT_SETTINGS = "config/intake-classifier.yaml"
#: The tier of the labels the checks score against: the documents file's published Hub values
#: (ADR-0011). Every report says it, so no number reads as gold.
LABELS_TIER = "ground_truth"


def add_parser(commands: Any, default_splits: str) -> None:
    """Add the ``intake-classifier`` command and its three subcommands."""
    command = commands.add_parser(
        "intake-classifier", help="offline intake classifier and sorter cross-check"
    )
    actions = command.add_subparsers(dest="action", required=True)

    train = actions.add_parser("train", help="train on pool and calibration")
    train.add_argument("--docs", required=True, help="documents, JSON Lines with their text")
    train.add_argument("--out", required=True, help="the model file to write (keep it out of git)")
    train.add_argument("--level", choices=("class", "subclass"), default="class")
    train.add_argument("--splits", default=default_splits, help="the split assignments")
    train.add_argument("--settings", default=DEFAULT_SETTINGS, help="the classifier config")

    for name, text in (
        ("diagnose", "score the model on one split"),
        ("disagree", "flag sorter disagreements"),
    ):
        action = actions.add_parser(name, help=text)
        action.add_argument("--model", required=True, help="a model file written by train")
        action.add_argument("--docs", required=True, help="documents, JSON Lines with their text")
        action.add_argument("--set", choices=sorted(EVALUATION_SETS), default="dev", dest="split_set")
        action.add_argument("--splits", default=default_splits, help="the split assignments")
        action.add_argument("--settings", default=DEFAULT_SETTINGS, help="the classifier config")
        action.add_argument("--out", help="also write the JSON report here")
        if name == "diagnose":
            action.add_argument("--top-k", type=_whole_number_at_least_one, default=3)
        else:
            action.add_argument("--sorter", required=True, help="sorter answers, JSON Lines")
            action.add_argument("--min-confidence", type=_probability, help="override the config's floor")
            action.add_argument("--allow-unpaired", action="store_true")


def _refuse_output_over_input(arguments: argparse.Namespace) -> None:
    named = [("--docs", arguments.docs), ("--splits", arguments.splits), ("--settings", arguments.settings)]
    named += [("retired list", str(path)) for path in fitting.split_files(arguments.splits)[1:]]
    for flag in ("model", "sorter"):
        if getattr(arguments, flag, None) is not None:
            named.append((f"--{flag}", getattr(arguments, flag)))
    out = getattr(arguments, "out", None)
    if out is None:
        return
    for flag, path in named:
        if Path(out).resolve() == Path(path).resolve():
            raise ConfigError(f"--out names the same file as {flag}")


def _load_model(path: str) -> IntakeClassifier:
    try:
        data = parse_json(Path(path).read_bytes())
    except ValueError as error:  # its text can name a key, so only the kind is given
        raise ConfigError("not a usable model file: not valid JSON", path=path) from error
    try:
        return IntakeClassifier.from_dict(data)
    except ValueError as error:  # names a field, never a value
        raise ConfigError(f"not a usable model file: {error}", path=path) from error


def _unchanged(arguments: argparse.Namespace, before: dict[str, str]) -> None:
    """Refuse when an input's bytes moved while it was read, so the hashes a report or model
    records are those of the bytes it was built from."""
    if _inputs(arguments) != before:
        raise ConfigError("an input changed while it was read; run again")


def _report_text(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"


def _inputs(arguments: argparse.Namespace) -> dict[str, str]:
    hashes = {
        "docs": sha256_file(arguments.docs),
        "splits": fitting.splits_sha256(arguments.splits),
        "settings": sha256_file(arguments.settings),
    }
    if getattr(arguments, "model", None) is not None:
        hashes["model_file"] = sha256_file(arguments.model)
    if getattr(arguments, "sorter", None) is not None:
        hashes["sorter"] = sha256_file(arguments.sorter)
    return hashes


def _interval(ci: tuple[float, float] | None) -> str:
    return "no interval" if ci is None else f"95% Wilson {ci[0]:.3f}-{ci[1]:.3f}"


def _train(arguments: argparse.Namespace) -> int:
    before = _inputs(arguments)
    settings, _ = read_settings(arguments.settings)
    assignments, retired = fitting.read_splits(arguments.splits)
    documents = select(
        read_documents(arguments.docs, assignments, retired), assignments, retired, TRAINING_SETS
    )
    if not documents:
        raise ConfigError("no training document (pool or calibration) is in --docs")
    try:
        model = train_classifier(
            [d.text for d in documents],
            [label_of(d, arguments.level) for d in documents],
            settings,
        )
    except ValueError as error:  # its messages carry counts and setting names only
        raise ConfigError(f"cannot train: {error}") from error
    _unchanged(arguments, before)
    model = replace(
        model,
        splits_sha256=before["splits"],
        training_inputs=tuple(sorted((name, before[name]) for name in TRAINING_INPUTS)),
    )
    fitting.write_text_atomic(canonical_json(model.to_dict()).decode("utf-8") + "\n", arguments.out)
    print(
        f"wrote {arguments.out}: {model.training_documents} documents, {len(model.labels)} labels, "
        f"out-of-fold accuracy {model.out_of_fold_accuracy:.3f} ({_interval(model.out_of_fold_ci)}, "
        f"n={model.training_documents}), temperature {model.temperature:.3f}, "
        f"model {model.content_hash[:12]}"
    )
    return 0


def _evaluate(arguments: argparse.Namespace) -> int:
    before = _inputs(arguments)
    model = _load_model(arguments.model)
    if model.splits_sha256 != before["splits"]:
        raise ConfigError("the model was trained under other split assignments than --splits; train it again")
    level = "subclass" if any("/" in label for label in model.labels) else "class"
    assignments, retired = fitting.read_splits(arguments.splits)
    documents = select(
        read_documents(arguments.docs, assignments, retired),
        assignments,
        retired,
        frozenset({arguments.split_set}),
    )
    if not documents:
        raise ConfigError(f"no {arguments.split_set} document is in --docs")
    try:
        predictions = model.predict([d.text for d in documents])
    except ValueError as error:  # names the fault, never a value
        raise ConfigError(f"not a usable model file: {error}", path=arguments.model) from error
    report: dict[str, Any] = {
        "set": arguments.split_set,
        "level": level,
        "labels_tier": LABELS_TIER,
        "model": model.content_hash,
        "inputs": before,
    }
    if arguments.action == "diagnose":
        truths = [label_of(d, level) for d in documents]
        report["diagnostics"] = diagnose(predictions, truths, model.labels, top_k=arguments.top_k).to_dict()
    else:
        _, config_floor = read_settings(arguments.settings)
        floor = config_floor if arguments.min_confidence is None else arguments.min_confidence
        sorter = read_sorter_answers(arguments.sorter)
        refuse_held_out_ids(sorter, assignments, retired, "--sorter")
        by_id = {d.document_id: p for d, p in zip(documents, predictions, strict=True)}
        truth = {d.document_id: d.doc_class for d in documents}
        try:
            report["disagreement"] = disagreement_report(
                by_id,
                sorter,
                truth,
                min_confidence=floor,
                allow_unpaired=arguments.allow_unpaired,
            ).to_dict()
        except ValueError as error:  # its messages carry counts only
            hint = "; pass --allow-unpaired to leave them out" if "only one of" in str(error) else ""
            raise ConfigError(f"{error}{hint}") from error
    _unchanged(arguments, before)
    text = _report_text(report)
    if arguments.out is not None:
        fitting.write_text_atomic(text, arguments.out)
    print(text, end="")
    return 0


def run(arguments: argparse.Namespace) -> int:
    """Run one ``intake-classifier`` subcommand; returns the exit status."""
    _refuse_output_over_input(arguments)
    if arguments.action == "train":
        return _train(arguments)
    return _evaluate(arguments)
