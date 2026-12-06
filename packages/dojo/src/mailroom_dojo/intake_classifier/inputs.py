"""The intake classifier's input files, and the split rule that keeps held-out documents out.

* Documents: JSON Lines, one object per document with string ``document_id``, ``doc_class``,
  ``doc_subclass`` and ``doc_text`` (built locally from the pinned dataset; never committed).
* Sorter answers: JSON Lines with string ``document_id`` and ``doc_class`` (a sorter run's
  class per document; a ``class/subclass`` answer is refused, not cut to its class).

Ids and labels reach the reports, so each is checked for its shape and free text is refused:
a document id is letters, digits, ``_``, ``.`` and ``-``, starting with a letter or digit; a
class is a lowercase token (:data:`mailroom_dojo.fit.TOKEN`); a subclass is a published Hub
value, so it may hold capitals and spaces, but only letters, digits, ``_``, ``-`` and spaces,
starting with a letter or digit, at most 64 characters (every subclass in the runbook-v2
assignments fits). A subclass value of that shape reaches the reports as written.
* Split assignments: ``--splits``, the committed runbook-v2 file by default, read by
  :func:`mailroom_dojo.fit.read_splits`; the command hashes and parses one read of its bytes,
  as it does for every other input.
* Settings: ``config/intake-classifier.yaml`` (:func:`read_settings`): the training settings,
  ``class_weight`` for both levels among them, and the cross-check's default confidence floor.

Training reads ``pool`` and ``calibration`` (``pool`` alone holds two of the five classes).
Diagnostics and the disagreement check read ``dev`` only, so they never score the sets the
model learned from. ``heldout`` and the retired held-out documents are refused everywhere: a
documents or sorter file that names one is an error before any of its text is kept, and no
``--set`` opens them (``.claude/rules/label-work.md``). Build the documents file without them.
The guard holds whatever ``--splits`` file is given: the command adds every id the committed
runbook-v2 assignments mark ``heldout``, and every id in the committed retired list, to the ids
it refuses (it passes them in as ``retired``), and refuses to run when it cannot read the
committed files. Those files are read only to refuse their held-out ids.
Errors name the file and row or a count, never a document id or text.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, fields
from pathlib import Path

from mailroom_common.errors import ConfigError, IntegrityError
from mailroom_common.jsonl import iter_jsonl
from mailroom_common.yamlio import load_yaml

from .. import fit as fitting
from .model import LEVELS, SUBCLASS_VALUE, ClassifierSettings

__all__ = [
    "EVALUATION_SETS",
    "TRAINING_SETS",
    "Document",
    "held_out_ids",
    "label_of",
    "read_documents",
    "read_settings",
    "read_sorter_answers",
    "refuse_held_out_ids",
    "select",
]

#: The sets training reads.
TRAINING_SETS = frozenset({"pool", "calibration"})
#: The sets diagnostics and the disagreement check may read: never one the model trained on.
EVALUATION_SETS = frozenset({"dev"})
_HELD_OUT = "heldout"
#: A document id: no spaces, no punctuation beyond ``_``, ``.`` and ``-``.
_DOCUMENT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


@dataclass(frozen=True)
class Document:
    document_id: str
    doc_class: str
    doc_subclass: str
    text: str = ""


def label_of(document: Document, level: str) -> str:
    """The label the classifier learns: the class, or ``class/subclass``."""
    if level == "class":
        return document.doc_class
    if level == "subclass":
        return f"{document.doc_class}/{document.doc_subclass}"
    raise ValueError("level must be 'class' or 'subclass'")


def _rows(path: Path, keys: tuple[str, ...]) -> Iterable[tuple[int, dict[str, str]]]:
    try:
        for number, data in enumerate(iter_jsonl(path), start=1):
            if not isinstance(data, dict) or any(not isinstance(data.get(key), str) for key in keys):
                raise ConfigError(f"each row needs string {', '.join(keys)}", path=str(path), row=number)
            yield number, data
    except IntegrityError as error:
        raise ConfigError("not valid JSON Lines", **error.context) from error


def _refuse_shape(path: Path, number: int, value: str, pattern: re.Pattern[str], what: str) -> None:
    """Refuse a value that does not have its shape, naming the file and row, never the value."""
    if pattern.fullmatch(value) is None:
        raise ConfigError(f"a row's {what}", path=str(path), row=number)


def _refuse_class(path: Path, number: int, value: str) -> None:
    if "/" in value:
        raise ConfigError(
            "a doc_class holds '/', the separator of class/subclass labels", path=str(path), row=number
        )
    _refuse_shape(path, number, value, fitting.TOKEN, "doc_class is not a lowercase class token")


def read_documents(
    path: str | Path, assignments: Mapping[str, str], retired: frozenset[str]
) -> list[Document]:
    """Every document row. An id given twice, or an id, class or subclass without its shape
    (module docstring), is refused, and so is a file that names any held-out document (assigned
    ``heldout``, or in ``retired``: every id refused whatever its assignment): each row's id is
    checked before its text is kept, and the refusal gives only the count."""
    documents: list[Document] = []
    seen: set[str] = set()
    held_out = 0
    path = Path(path)
    for number, data in _rows(path, ("document_id", "doc_class", "doc_subclass", "doc_text")):
        doc_id = data["document_id"]
        if doc_id in seen:
            raise ConfigError("a document id is given twice", path=str(path), row=number)
        seen.add(doc_id)
        _refuse_shape(path, number, doc_id, _DOCUMENT_ID, "document_id is not an id")
        if _is_held_out(doc_id, assignments, retired):
            held_out += 1
            continue
        _refuse_class(path, number, data["doc_class"])
        _refuse_shape(
            path, number, data["doc_subclass"], SUBCLASS_VALUE, "doc_subclass is not a subclass value"
        )
        documents.append(Document(doc_id, data["doc_class"], data["doc_subclass"], data["doc_text"]))
    if held_out:
        raise ConfigError(
            f"--docs names {held_out} held-out documents; build it without them", path=str(path)
        )
    return documents


def read_sorter_answers(path: str | Path) -> dict[str, str]:
    """The sorter's class per document id. An id given twice, an id without its shape and a
    ``doc_class`` that is not a class token are refused; a ``class/subclass`` answer is refused
    as in the documents file, never cut to its class."""
    answers: dict[str, str] = {}
    path = Path(path)
    for number, data in _rows(path, ("document_id", "doc_class")):
        if data["document_id"] in answers:
            raise ConfigError("a document id is given twice", path=str(path), row=number)
        _refuse_shape(path, number, data["document_id"], _DOCUMENT_ID, "document_id is not an id")
        _refuse_class(path, number, data["doc_class"])
        answers[data["document_id"]] = data["doc_class"]
    return answers


def select(
    documents: Iterable[Document],
    assignments: Mapping[str, str],
    retired: frozenset[str],
    sets: frozenset[str],
) -> list[Document]:
    """The documents assigned to one of ``sets``, in input order.

    Asking for ``heldout`` is refused. A document with no assignment is left out, as is every
    held-out or retired document, whatever ``sets`` says.
    """
    if _HELD_OUT in sets:
        raise ConfigError("the held-out split is never read by the intake classifier")
    unknown = sets - (TRAINING_SETS | EVALUATION_SETS)
    if unknown:
        raise ConfigError(f"unknown split set: {', '.join(sorted(unknown))}")
    return [
        document
        for document in documents
        if document.document_id not in retired and assignments.get(document.document_id) in sets
    ]


def _is_held_out(doc_id: str, assignments: Mapping[str, str], retired: frozenset[str]) -> bool:
    return doc_id in retired or assignments.get(doc_id) == _HELD_OUT


def held_out_ids(assignments: Mapping[str, str], retired: frozenset[str]) -> frozenset[str]:
    """Every id ``assignments`` marks ``heldout``, and every retired id: the ids to refuse."""
    return frozenset(doc_id for doc_id, set_name in assignments.items() if set_name == _HELD_OUT) | retired


def refuse_held_out_ids(
    ids: Iterable[str], assignments: Mapping[str, str], retired: frozenset[str], source: str
) -> None:
    """Refuse an input that names any held-out or retired document (counted, ids not printed)."""
    count = sum(1 for doc_id in ids if _is_held_out(doc_id, assignments, retired))
    if count:
        raise ConfigError(f"{source} names {count} held-out documents; held-out is never read here")


_SETTINGS_SCHEMA = "mailroom-dojo/intake-classifier-config/v2"


def read_settings(path: str | Path) -> tuple[ClassifierSettings, float]:
    """The training settings and the cross-check's default ``min_confidence`` from the config
    file. Every training setting is required and an unknown key is refused, so the file, not the
    code, decides every value; ``class_weight`` must set both levels. A file that is not valid
    YAML is refused with the file and line only: the loader's own text can quote the bad value."""
    where: dict[str, object] = {"path": str(path)}
    try:
        data = load_yaml(path)
    except ConfigError as error:
        if not error.message.startswith("invalid YAML"):
            raise ConfigError("cannot read the intake classifier config", **where) from error
        line = error.context.get("line")
        raise ConfigError(
            "the config is not valid YAML", **where, **({} if line is None else {"line": line})
        ) from error
    if not isinstance(data, dict) or data.get("schema") != _SETTINGS_SCHEMA:
        raise ConfigError(f"not an intake classifier config (schema {_SETTINGS_SCHEMA})", **where)
    if set(data) != {"schema", "training", "check"}:
        raise ConfigError("the config holds exactly schema, training and check", **where)
    training, check = data["training"], data["check"]
    names = {field.name for field in fields(ClassifierSettings)}
    if not isinstance(training, dict) or set(training) != names:
        raise ConfigError(f"training must set exactly: {', '.join(sorted(names))}", **where)
    try:
        settings = ClassifierSettings(**training)
    except ValueError as error:
        raise ConfigError(f"training: {error}", **where) from error
    # The file decides the weighting of each level.
    if {level for level, _ in settings.class_weight} != set(LEVELS):
        raise ConfigError(f"training: class_weight must set exactly: {', '.join(LEVELS)}", **where)
    if not isinstance(check, dict) or set(check) != {"min_confidence"}:
        raise ConfigError("check must set exactly: min_confidence", **where)
    floor = check["min_confidence"]
    is_number = isinstance(floor, (int, float)) and not isinstance(floor, bool)
    # The range check before any float conversion: it also refuses NaN and the infinities, and an
    # integer too large for a float, which ``math.isfinite`` or ``float`` would raise on.
    if not is_number or not 0 <= floor <= 1:
        raise ConfigError("check.min_confidence must be a number in [0, 1]", **where)
    return settings, float(floor)
