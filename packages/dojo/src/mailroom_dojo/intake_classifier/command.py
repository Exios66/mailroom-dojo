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
sorter file naming a held-out or retired document is refused (:mod:`.inputs`), whatever
``--splits`` file is given: every id the committed runbook-v2 assignments (the CLI's default
``--splits``) mark ``heldout`` or retire is refused too, and a run that cannot read those
committed files is refused. Each input file is read once and its hash recorded: ``docs``,
``settings``, ``model_file`` (the SHA-256 of the model file's bytes) and ``sorter``, ``splits``
(the ``--splits`` file and the retired lists beside it) and ``committed_splits`` (the committed
assignments and the retired lists beside the file they resolve to). A report's top-level
``model`` is the model's canonical content hash (``IntakeClassifier.content_hash``), not a file
hash. What the command parses comes from those bytes (``diagnose`` hashes
``--settings`` without parsing it). Before writing anything it hashes the files again and
refuses the run if any recorded hash changed; a change that is undone before that final check
is not seen, and cannot have changed the result. A model's ``training_inputs`` keep their three
keys (``docs``, ``settings``, ``splits``); ``committed_splits`` is in the before-and-after check
and in each report's ``inputs``. A bad input exits 2 with a message naming it (a flag, a count, a
file and row), never a value from it. Reports are JSON with the hash of every input file; they
hold counts, rates, labels and document ids, never document text. Each names the tier of the
labels it was scored against, ``"labels_tier": "ground_truth"``: the documents file holds the
published Hub values, which are ground truth under ADR-0011 (``.claude/rules/label-work.md``).
The model file holds words from the training documents' vocabulary, so it is kept out of git.
The model and report files are written with mode ``0600`` (:data:`PRIVATE_MODE`), a rewrite of
an existing file too.
"""

from __future__ import annotations

import argparse
import contextlib
import fnmatch
import json
import math
import tempfile
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

from mailroom_common.errors import ConfigError
from mailroom_common.hashing import canonical_json, hash_obj, sha256_file, sha256_hex
from mailroom_common.jsonl import parse_json

from .. import fit as fitting
from .diagnostics import diagnose
from .disagreement import disagreement_report
from .inputs import (
    EVALUATION_SETS,
    TRAINING_SETS,
    held_out_ids,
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
#: The mode of every file the command writes: the model holds training vocabulary and a report
#: holds document ids and labels, so neither is readable by other accounts, a rewrite included.
PRIVATE_MODE = 0o600
#: The tier of the labels the checks score against: the documents file's published Hub values
#: (ADR-0011). Every report says it, so no number reads as gold.
LABELS_TIER = "ground_truth"


def add_parser(commands: Any, default_splits: str) -> None:
    """Add the ``intake-classifier`` command and its three subcommands. ``default_splits`` is
    the committed split assignments file: the default ``--splits``, and the file whose held-out
    and retired ids are refused whatever ``--splits`` says."""
    command = commands.add_parser(
        "intake-classifier", help="offline intake classifier and sorter cross-check"
    )
    command.set_defaults(committed_splits=default_splits)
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
    """Refuse an ``--out`` that is an input, or that a later run would read as a retired list:
    a name matching ``RETIRED_GLOB`` beside either split assignments file, existing or not, or
    the file an existing retired list there resolves to (a retired-list link to an ordinary
    file would read the artifact the atomic write puts in that file's place).

    The name check reads the name ``--out`` gives, not the name a link there resolves to: the
    atomic write replaces a link with a file under the link's own name. Its folder is resolved,
    so a folder link into the splits folder is caught too, and both the folder a splits path
    names and the one it resolves to count (retired lists are read beside the path as given,
    and the committed ones beside the file it resolves to).

    It runs twice: before any input is read, and again just before the model or report is
    written, after the final unchanged check, so a retired-list link retargeted during the run
    to the file ``--out`` names is refused (a byte-identical target keeps every input hash). A
    link retargeted between that second check and the atomic rename is not seen: the window is
    narrowed, not closed."""
    named = [("--docs", arguments.docs), ("--splits", arguments.splits), ("--settings", arguments.settings)]
    named.append(("the committed split assignments", arguments.committed_splits))
    for flag in ("model", "sorter"):
        if getattr(arguments, flag, None) is not None:
            named.append((f"--{flag}", getattr(arguments, flag)))
    out = getattr(arguments, "out", None)
    if out is None:
        return
    target = Path(out).absolute()
    for flag, path in named:
        if target.resolve() == Path(path).resolve():
            raise ConfigError(f"--out names the same file as {flag}")
    folder, resolved = target.parent.resolve(), target.resolve()
    for splits in (arguments.splits, arguments.committed_splits):
        beside = {Path(splits).absolute().parent.resolve(), Path(splits).resolve().parent}
        named_like_one = folder in beside and fnmatch.fnmatchcase(target.name, fitting.RETIRED_GLOB)
        listed = {path.resolve() for place in beside for path in place.glob(fitting.RETIRED_GLOB)}
        if named_like_one or resolved in listed:
            raise ConfigError("--out would be read as a retired list beside the split assignments")


def _read_split_files(splits_path: str) -> tuple[str, dict[str, str], frozenset[str]]:
    """The split files' hash (as :func:`mailroom_dojo.fit.splits_sha256` computes it), their
    assignments and their retired ids, all from one read of the files' bytes: the bytes are
    copied to a private temporary folder and parsed there, so a file replaced and restored
    while the command runs cannot give assignments other than the ones the hash names."""
    files = fitting.split_files(splits_path)
    contents = [(path, path.read_bytes()) for path in files]
    digest = hash_obj({path.name: sha256_hex(data) for path, data in contents})
    with tempfile.TemporaryDirectory(prefix="intake-splits-") as scratch:
        for path, data in contents:
            (Path(scratch) / path.name).write_bytes(data)
        try:
            assignments, retired = fitting.read_splits(Path(scratch) / files[0].name)
        except ConfigError as error:  # name the file the caller gave, not the private copy
            context = dict(error.context)
            if "path" in context:
                context["path"] = str(files[0])
            raise ConfigError(error.message, **context) from error
    return digest, assignments, retired


def _committed_files(arguments: argparse.Namespace) -> Path:
    """The committed split assignments file, resolved: its retired lists are read beside the
    file it resolves to, so a link elsewhere cannot leave them out."""
    return Path(arguments.committed_splits).resolve()


def _committed_held_out(arguments: argparse.Namespace) -> tuple[str, frozenset[str]]:
    """The committed split files' hash and every id they mark ``heldout`` or retire, refused
    whatever ``--splits`` says, including a ``--splits`` that is the committed file or a link to
    it. Both come from one read of the files' bytes (:func:`_read_split_files`), and the hash is
    recorded as the ``committed_splits`` input, so the final unchanged check covers these files
    too. Read only to refuse those ids; a committed file that cannot be read is a refusal."""
    try:
        digest, assignments, retired = _read_split_files(str(_committed_files(arguments)))
    except (ConfigError, OSError) as error:
        raise ConfigError(
            "cannot check the committed held-out assignments, so another --splits file is refused",
            path=str(arguments.committed_splits),
        ) from error
    return digest, held_out_ids(assignments, retired)


def _load_model(path: str | Path) -> IntakeClassifier:
    try:
        data = parse_json(Path(path).read_bytes())
    except ValueError as error:  # its text can name a key, so only the kind is given
        raise ConfigError("not a usable model file: not valid JSON", path=str(path)) from error
    try:
        return IntakeClassifier.from_dict(data)
    except ValueError as error:  # names a field, never a value
        raise ConfigError(f"not a usable model file: {error}", path=str(path)) from error


def _unchanged(arguments: argparse.Namespace, before: dict[str, str]) -> None:
    """Refuse when an input's bytes changed since they were read: the run used the bytes its
    hashes name, but a file that no longer holds them would not reproduce it. A file that can no
    longer be read (removed or locked since) is a change too."""
    try:
        now = _inputs(arguments)
    except (ConfigError, OSError) as error:
        raise ConfigError("an input changed while it was read; run again") from error
    if now != before:
        raise ConfigError("an input changed while it was read; run again")


#: The inputs other than the split files, by flag, with the key of their hash.
_CAPTURED = (("docs", "docs"), ("settings", "settings"), ("model", "model_file"), ("sorter", "sorter"))


def _capture(arguments: argparse.Namespace, scratch: Path) -> tuple[dict[str, str], dict[str, Path]]:
    """Each non-split input's hash and a private copy of its bytes, from one read: the command
    parses the copy, so a file replaced and restored while the command runs cannot give results
    other than the ones its hash names (as :func:`_read_split_files` does for the split files)."""
    hashes: dict[str, str] = {}
    copies: dict[str, Path] = {}
    for flag, key in _CAPTURED:
        path = getattr(arguments, flag, None)
        if path is None:
            continue
        data = Path(path).read_bytes()
        hashes[key] = sha256_hex(data)
        copies[flag] = scratch / flag
        copies[flag].write_bytes(data)
    return hashes, copies


@contextlib.contextmanager
def _named_as_given(arguments: argparse.Namespace, copies: dict[str, Path]) -> Iterator[None]:
    """Name the file the caller gave, not its private copy, in an error raised while parsing."""
    try:
        yield
    except ConfigError as error:
        given = {str(copy): str(getattr(arguments, flag)) for flag, copy in copies.items()}
        context = {
            key: given.get(value, value) if isinstance(value, str) else value
            for key, value in error.context.items()
        }
        if context == error.context:
            raise
        raise ConfigError(error.message, **context) from error


def _report_text(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"


def _inputs(arguments: argparse.Namespace) -> dict[str, str]:
    """Every input's hash, from the files as they are now (the final unchanged check)."""
    hashes = {
        "splits": fitting.splits_sha256(arguments.splits),
        "committed_splits": fitting.splits_sha256(_committed_files(arguments)),
    }
    for flag, key in _CAPTURED:
        if getattr(arguments, flag, None) is not None:
            hashes[key] = sha256_file(getattr(arguments, flag))
    return hashes


def _interval(ci: tuple[float, float] | None) -> str:
    return "no interval" if ci is None else f"95% Wilson {ci[0]:.3f}-{ci[1]:.3f}"


def _train(arguments: argparse.Namespace) -> int:
    splits_hash, assignments, retired = _read_split_files(arguments.splits)
    committed_hash, committed_refused = _committed_held_out(arguments)
    refused = retired | committed_refused
    with tempfile.TemporaryDirectory(prefix="intake-inputs-") as scratch:
        captured, copies = _capture(arguments, Path(scratch))
        with _named_as_given(arguments, copies):
            settings, _ = read_settings(copies["settings"])
            documents = select(
                read_documents(copies["docs"], assignments, refused), assignments, refused, TRAINING_SETS
            )
    before = {**captured, "splits": splits_hash, "committed_splits": committed_hash}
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
    _refuse_output_over_input(arguments)  # again: a retired-list link may have moved since
    model = replace(
        model,
        splits_sha256=before["splits"],
        training_inputs=tuple(sorted((name, before[name]) for name in TRAINING_INPUTS)),
    )
    fitting.write_text_atomic(
        canonical_json(model.to_dict()).decode("utf-8") + "\n", arguments.out, mode=PRIVATE_MODE
    )
    print(
        f"wrote {arguments.out}: {model.training_documents} documents, {len(model.labels)} labels, "
        f"out-of-fold accuracy {model.out_of_fold_accuracy:.3f} ({_interval(model.out_of_fold_ci)}, "
        f"n={model.training_documents}), temperature {model.temperature:.3f}, "
        f"model {model.content_hash[:12]}"
    )
    return 0


def _evaluate(arguments: argparse.Namespace) -> int:
    splits_hash, assignments, retired = _read_split_files(arguments.splits)
    committed_hash, committed_refused = _committed_held_out(arguments)
    refused = retired | committed_refused
    before_splits = {"splits": splits_hash, "committed_splits": committed_hash}
    with tempfile.TemporaryDirectory(prefix="intake-inputs-") as scratch:
        captured, copies = _capture(arguments, Path(scratch))
        with _named_as_given(arguments, copies):
            return _evaluate_captured(arguments, {**captured, **before_splits}, copies, assignments, refused)


def _evaluate_captured(
    arguments: argparse.Namespace,
    before: dict[str, str],
    copies: dict[str, Path],
    assignments: dict[str, str],
    refused: frozenset[str],
) -> int:
    """:func:`_evaluate` on the private copies of its inputs (:func:`_capture`)."""
    model = _load_model(copies["model"])
    if model.splits_sha256 != before["splits"]:
        raise ConfigError("the model was trained under other split assignments than --splits; train it again")
    level = "subclass" if any("/" in label for label in model.labels) else "class"
    documents = select(
        read_documents(copies["docs"], assignments, refused),
        assignments,
        refused,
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
        _, config_floor = read_settings(copies["settings"])
        floor = config_floor if arguments.min_confidence is None else arguments.min_confidence
        sorter = read_sorter_answers(copies["sorter"])
        refuse_held_out_ids(sorter, assignments, refused, "--sorter")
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
    _refuse_output_over_input(arguments)  # again: a retired-list link may have moved since
    text = _report_text(report)
    if arguments.out is not None:
        fitting.write_text_atomic(text, arguments.out, mode=PRIVATE_MODE)
    print(text, end="")
    return 0


def run(arguments: argparse.Namespace) -> int:
    """Run one ``intake-classifier`` subcommand; returns the exit status."""
    _refuse_output_over_input(arguments)
    if arguments.action == "train":
        return _train(arguments)
    return _evaluate(arguments)
