"""Field contracts: what each extraction field means, read and checked (gold gate design,
section 4b; core extraction schema design, section 4; plan step G5).

One contract per ``<class>.<field>`` in the client's ``extraction-schema/contracts.yaml``: what
the field is, where the value comes from (with per-subclass sources where templates differ),
what an empty answer means, how a value is normalised, the known failure patterns as lessons
that each name their source, and the questions still open for the owner. A judged field (today
correspondence ``urgency``) also carries an ordered scale: a definition and concrete flags per
level, one rating method and an ordinal scoring rule (a credit per distance in levels).

The contracts are the single source the labeler and reviewer prompts are generated from, so
``load_contracts`` refuses anything a prompt could not rest on: a field or subclass the client
profile does not define, a type that differs from the profile's, a blank part, a lesson without
a known source, a scale on a field with no vocabulary or one that is not the field's whole
vocabulary in its order, a credit list that does not start at 1 or that rises, text that is not
valid Unicode, or an unknown key. Every problem is listed in one ``ConfigError``; the loaded
mappings are read-only.

A field the owner has ruled out of the contracts is named under the top-level ``withheld``
mapping, ``<class>.<field>`` to one line giving the ruling and how the field can return. The
loader refuses a withheld key that is not a profile field, a blank or multi-line reason, and a
field that is both withheld and contracted. ``missing_contracts`` names every key without a contract, withheld
or not; ``uncovered_fields`` also leaves out the withheld ones, so a coverage check (every
candidate the field evidence report names has a contract or a recorded ruling) passes on a
withheld field only while the owner's ruling is on record in the file, and fails on any other
field without a contract.

The evidence rules read only each contract's ``scale``
(``mailroom_labels.evidence_rules.load_contract_scales``); this module reads the rest.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType
from typing import Any

import yaml

from mailroom_labels.errors import ConfigError
from mailroom_labels.profile import ClientProfile, load_unique_yaml

SCHEMA = "mailroom-labels/field-contracts/v1"
STATUSES = ("provisional", "approved")

_TOP_KEYS = {"schema", "version", "status", "design", "sources", "type_rules", "contracts", "withheld"}
_SOURCE_KEYS = {"repository", "commit", "path", "note"}
_CONTRACT_REQUIRED = ("type", "what", "source", "empty", "normalisation", "lessons")
_SCALE_KEYS = {"scale", "levels", "rating_method", "scoring"}
_CONTRACT_KEYS = set(_CONTRACT_REQUIRED) | {"by_subclass", "open_questions"} | _SCALE_KEYS
_LEVEL_KEYS = {"definition", "flags"}
_SCORING_KEYS = {"method", "credit_by_steps", "status", "calibration"}
_SCORING_METHODS = ("ordinal",)


@dataclass(frozen=True)
class Lesson:
    """A known failure pattern and how to avoid it, with the id of the source it came from."""

    text: str
    source: str


@dataclass(frozen=True)
class Level:
    """One level of an ordered scale: what it means and the flags that put a document there."""

    name: str
    definition: str
    flags: tuple[str, ...]


@dataclass(frozen=True)
class Scoring:
    """How a prediction on the scale scores: ``credit_by_steps[n]`` is the credit when the
    prediction is ``n`` levels away from the expected level (1 on the same level, never rising
    with distance). The numbers are calibrated to the scale, so they carry their own status."""

    method: str
    credit_by_steps: tuple[float, ...]
    status: str
    calibration: str


@dataclass(frozen=True)
class Scale:
    """An ordered scale, lowest first, with one rating method and an ordinal scoring rule."""

    levels: tuple[Level, ...]
    rating_method: str
    scoring: Scoring

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(level.name for level in self.levels)

    def credit(self, expected: str, predicted: str) -> float:
        """The ordinal credit of ``predicted`` against ``expected``: the scoring's credit for the
        number of levels between them. A prediction off the scale earns 0; an expected value off
        the scale is a ``ValueError`` (the label layer never holds one)."""
        names = self.names
        if expected not in names:
            raise ValueError(f"expected value {expected!r} is not on the scale {list(names)}")
        if predicted not in names:
            return 0.0
        return self.scoring.credit_by_steps[abs(names.index(expected) - names.index(predicted))]


@dataclass(frozen=True)
class FieldContract:
    """The contract of one ``<class>.<field>``."""

    doc_class: str
    field: str
    type: str
    what: str
    source: str
    by_subclass: Mapping[str, str]
    empty: str
    normalisation: str
    lessons: tuple[Lesson, ...]
    open_questions: tuple[str, ...]
    scale: Scale | None

    @property
    def key(self) -> str:
        return f"{self.doc_class}.{self.field}"


@dataclass(frozen=True)
class FieldContracts:
    """The client's contracts file, validated against its profile."""

    version: str
    status: str
    sha256: str
    sources: Mapping[str, Mapping[str, str]]
    type_rules: Mapping[str, str]
    contracts: Mapping[str, FieldContract]
    withheld: Mapping[str, str]
    """``<class>.<field>`` keys the owner ruled out of the contracts, each with its one-line
    reason (the ruling and how the field can return); none of them has a contract."""

    def get(self, doc_class: str, field: str) -> FieldContract | None:
        return self.contracts.get(f"{doc_class}.{field}")

    def keys(self) -> tuple[str, ...]:
        return tuple(self.contracts)


def _text(value: Any, where: str, problems: list[str]) -> str:
    if not (isinstance(value, str) and value.strip()):
        problems.append(f"{where}: must be non-blank text")
        return ""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        problems.append(f"{where}: must be valid Unicode text")
        return ""
    return value.strip()


def _show(value: Any) -> str:
    """A bounded, always-printable rendering of a config value for a problem message: a short
    string's repr, a long one cut, anything else by its type alone (a huge integer cannot even be
    printed)."""
    if isinstance(value, str):
        return repr(value) if len(value) <= 60 else repr(value[:57]) + "..."
    return f"<{type(value).__name__}>"


def _unknown(raw: Mapping[Any, Any], allowed: set[str], where: str, problems: list[str]) -> None:
    for key in sorted((k for k in raw if k not in allowed), key=_show):
        problems.append(f"{where}: unknown key {_show(key)}")


def _scale(
    raw: Mapping[str, Any], key: str, vocabulary: tuple[str, ...] | None, problems: list[str]
) -> Scale | None:
    """The ordered scale of a judged field: ``scale`` (level names, lowest first: the only part
    the evidence rules read), ``levels`` (a definition and flags per level), ``rating_method`` and
    ``scoring``. All four or none."""
    where = f"contracts.{key}"
    present = [part for part in _SCALE_KEYS if part in raw]
    if not present:
        return None
    for part in sorted(_SCALE_KEYS - set(present)):
        problems.append(f"{where}: a scale needs {part} as well")
    names_raw = raw.get("scale")
    if not (
        isinstance(names_raw, list)
        and len(names_raw) > 1
        and all(isinstance(n, str) and n.strip() for n in names_raw)
        and len(set(names_raw)) == len(names_raw)
    ):
        problems.append(f"{where}.scale: must list at least two distinct level names, lowest first")
        names_raw = []
    names = [str(n) for n in names_raw]
    if vocabulary is None:
        problems.append(f"{where}.scale: only a field with a closed vocabulary can have a scale")
    elif names and tuple(names) != vocabulary:
        problems.append(
            f"{where}.scale: must be exactly the field's vocabulary in its order {list(vocabulary)}"
        )
    levels_raw = raw.get("levels", {})
    if not isinstance(levels_raw, Mapping):
        problems.append(f"{where}.levels: must map each level to its definition and flags")
        levels_raw = {}
    if not all(isinstance(k, str) for k in levels_raw):
        problems.append(f"{where}.levels: every level name must be text")
        levels_raw = {k: v for k, v in levels_raw.items() if isinstance(k, str)}
    if names and sorted(map(str, levels_raw)) != sorted(names):
        problems.append(f"{where}.levels: must define exactly the scale's levels")
    levels: list[Level] = []
    for name in names:
        body = levels_raw.get(name)
        at = f"{where}.levels.{name}"
        if not isinstance(body, Mapping):
            if name in levels_raw:
                problems.append(f"{at}: must map definition and flags")
            continue
        _unknown(body, _LEVEL_KEYS, at, problems)
        definition = _text(body.get("definition"), f"{at}.definition", problems)
        flags_raw = body.get("flags")
        flags: list[str] = []
        if not (isinstance(flags_raw, list) and flags_raw):
            problems.append(f"{at}.flags: must list at least one non-blank flag")
        else:
            flags = [_text(f, f"{at}.flags[{i}]", problems) for i, f in enumerate(flags_raw)]
        levels.append(Level(name, definition, tuple(flags)))
    rating = _text(raw.get("rating_method"), f"{where}.rating_method", problems)
    scoring = _scoring(raw.get("scoring"), f"{where}.scoring", len(names), problems)
    return Scale(tuple(levels), rating, scoring)


def _scoring(raw: Any, where: str, n_levels: int, problems: list[str]) -> Scoring:
    """An ordinal scoring rule: one credit per distance in levels, from 1 down, never rising."""
    if not isinstance(raw, Mapping):
        problems.append(f"{where}: must map method, credit_by_steps, status and calibration")
        return Scoring("", (), "", "")
    _unknown(raw, _SCORING_KEYS, where, problems)
    method = raw.get("method")
    if method not in _SCORING_METHODS:
        problems.append(f"{where}.method: must be one of {list(_SCORING_METHODS)}")
    credits_raw = raw.get("credit_by_steps")
    credits: tuple[float, ...] = ()
    if not (
        isinstance(credits_raw, list)
        and all(
            isinstance(c, float) or (isinstance(c, int) and not isinstance(c, bool) and abs(c) <= 1)
            for c in credits_raw
        )
    ):
        problems.append(f"{where}.credit_by_steps: must list one number per distance in levels")
    else:
        credits = tuple(float(c) for c in credits_raw)
        if n_levels and len(credits) != n_levels:
            problems.append(
                f"{where}.credit_by_steps: must hold {n_levels} credits, one per distance 0 to {n_levels - 1}"
            )
        elif credits and (
            credits[0] != 1.0
            or any(not 0.0 <= c <= 1.0 for c in credits)
            or any(b > a for a, b in zip(credits, credits[1:], strict=False))
        ):
            problems.append(f"{where}.credit_by_steps: must start at 1, stay within 0 to 1 and never rise")
    status = raw.get("status")
    if status not in STATUSES:
        problems.append(f"{where}.status: must be one of {list(STATUSES)}")
    calibration = _text(raw.get("calibration"), f"{where}.calibration", problems)
    return Scoring(
        method if isinstance(method, str) else "",
        credits,
        status if isinstance(status, str) else "",
        calibration,
    )


def _contract(
    key: Any, raw: Any, profile: ClientProfile, sources: Mapping[str, Any], problems: list[str]
) -> FieldContract | None:
    if not (isinstance(key, str) and key.count(".") == 1):
        problems.append(f"contracts: key {_show(key)} must be <class>.<field>")
        return None
    where = f"contracts.{key}"
    doc_class, field = key.split(".")
    spec = profile.classes.get(doc_class)
    field_spec = spec.fields.get(field) if spec else None
    if field_spec is None:
        problems.append(f"{where}: the profile has no such class and field")
        return None
    if not isinstance(raw, Mapping):
        problems.append(f"{where}: must be a mapping")
        return None
    _unknown(raw, _CONTRACT_KEYS, where, problems)
    for part in _CONTRACT_REQUIRED:
        if part not in raw:
            problems.append(f"{where}: missing {part}")
    if raw.get("type") != field_spec.type:
        problems.append(
            f"{where}.type: {_show(raw.get('type'))} differs from the profile's {field_spec.type!r}"
        )
    by_subclass_raw = raw.get("by_subclass", {})
    by_subclass: dict[str, str] = {}
    if not isinstance(by_subclass_raw, Mapping):
        problems.append(f"{where}.by_subclass: must map a subclass to where its value comes from")
        by_subclass_raw = {}
    for sub, text in by_subclass_raw.items():
        if sub not in (spec.subclasses if spec else ()):
            problems.append(f"{where}.by_subclass: {_show(sub)} is not a subclass of {doc_class}")
            continue
        by_subclass[sub] = _text(text, f"{where}.by_subclass.{sub}", problems)
    lessons: list[Lesson] = []
    lessons_raw = raw.get("lessons", [])
    if not (isinstance(lessons_raw, list) and lessons_raw):
        problems.append(f"{where}.lessons: must list at least one lesson")
        lessons_raw = []
    for i, item in enumerate(lessons_raw):
        at = f"{where}.lessons[{i}]"
        if not isinstance(item, Mapping):
            problems.append(f"{at}: must map lesson and source")
            continue
        _unknown(item, {"lesson", "source"}, at, problems)
        text = _text(item.get("lesson"), f"{at}.lesson", problems)
        source = item.get("source")
        if not (isinstance(source, str) and source in sources):
            problems.append(f"{at}.source: {_show(source)} is not a declared source")
            continue
        lessons.append(Lesson(text, source))
    questions_raw = raw.get("open_questions", [])
    if not isinstance(questions_raw, list):
        problems.append(f"{where}.open_questions: must be a list")
        questions_raw = []
    questions = tuple(_text(q, f"{where}.open_questions[{i}]", problems) for i, q in enumerate(questions_raw))
    vocabulary = profile.vocabularies.get(field_spec.vocabulary) if field_spec.vocabulary else None
    scale = _scale(raw, key, vocabulary, problems)
    return FieldContract(
        doc_class=doc_class,
        field=field,
        type=field_spec.type,
        what=_text(raw.get("what"), f"{where}.what", problems),
        source=_text(raw.get("source"), f"{where}.source", problems),
        by_subclass=MappingProxyType(by_subclass),
        empty=_text(raw.get("empty"), f"{where}.empty", problems),
        normalisation=_text(raw.get("normalisation"), f"{where}.normalisation", problems),
        lessons=tuple(lessons),
        open_questions=questions,
        scale=scale,
    )


def parse_contracts(
    raw: Any, profile: ClientProfile, *, digest: str, path: Path | None = None
) -> FieldContracts:
    """Validate a parsed contracts file against the client profile."""
    problems: list[str] = []
    if not isinstance(raw, Mapping):
        raise ConfigError(path, ["must be a mapping"])
    _unknown(raw, _TOP_KEYS, "top level", problems)
    if raw.get("schema") != SCHEMA:
        problems.append(f"schema: must be {SCHEMA}")
    version = _text(raw.get("version"), "version", problems)
    status = raw.get("status")
    if status not in STATUSES:
        problems.append(f"status: must be one of {list(STATUSES)}")
    _text(raw.get("design"), "design", problems)
    sources_raw = raw.get("sources")
    sources: dict[str, Mapping[str, str]] = {}
    if not (isinstance(sources_raw, Mapping) and sources_raw):
        problems.append("sources: must map a source id to its repository, commit and path")
        sources_raw = {}
    for sid, src in sources_raw.items():
        if not isinstance(sid, str):
            problems.append(f"sources: id {_show(sid)} must be text")
            continue
        if not _text(sid, f"sources: id {_show(sid)}", problems):
            continue
        if not isinstance(src, Mapping):
            problems.append(f"sources.{sid}: must be a mapping")
            continue
        _unknown(src, _SOURCE_KEYS, f"sources.{sid}", problems)
        entry = {
            part: _text(src.get(part), f"sources.{sid}.{part}", problems) for part in ("repository", "path")
        }
        if "note" in src:
            entry["note"] = _text(src.get("note"), f"sources.{sid}.note", problems)
        commit = src.get("commit")
        if "commit" in src:
            if isinstance(commit, str) and len(commit) == 40 and all(c in "0123456789abcdef" for c in commit):
                entry["commit"] = commit
            else:
                problems.append(f"sources.{sid}.commit: must be a 40-character commit or absent")
        sources[str(sid)] = MappingProxyType(entry)
    type_rules_raw = raw.get("type_rules")
    type_rules: dict[str, str] = {}
    if not isinstance(type_rules_raw, Mapping):
        problems.append("type_rules: must map a field type to its normalisation rule")
        type_rules_raw = {}
    for name, text in type_rules_raw.items():
        if not isinstance(name, str):
            problems.append(f"type_rules: type {_show(name)} must be text")
            continue
        type_rules[name] = _text(text, f"type_rules.{name}", problems)
    contracts_raw = raw.get("contracts")
    contracts: dict[str, FieldContract] = {}
    if not (isinstance(contracts_raw, Mapping) and contracts_raw):
        problems.append("contracts: must map <class>.<field> to a contract")
        contracts_raw = {}
    for key, body in contracts_raw.items():
        contract = _contract(key, body, profile, sources, problems)
        if contract is None:
            continue
        if contract.type not in type_rules:
            problems.append(f"contracts.{key}.type: no type_rules entry for {contract.type!r}")
        contracts[contract.key] = contract
    withheld = _withheld(raw.get("withheld", {}), profile, contracts_raw, problems)
    if problems:
        raise ConfigError(path, problems)
    return FieldContracts(
        version=version,
        status=str(status),
        sha256=digest,
        sources=MappingProxyType(sources),
        type_rules=MappingProxyType(type_rules),
        contracts=MappingProxyType(contracts),
        withheld=MappingProxyType(withheld),
    )


def _withheld(
    raw: Any, profile: ClientProfile, contracts_raw: Mapping[Any, Any], problems: list[str]
) -> dict[str, str]:
    """The ``withheld`` mapping: each key a ``<class>.<field>`` of the profile with no contract
    in this file, each value the one-line reason. Optional; absent means none is withheld."""
    if not isinstance(raw, Mapping):
        problems.append("withheld: must map <class>.<field> to the owner's ruling that withholds it")
        return {}
    out: dict[str, str] = {}
    for key, reason in raw.items():
        if not (isinstance(key, str) and key.count(".") == 1):
            problems.append(f"withheld: key {_show(key)} must be <class>.<field>")
            continue
        doc_class, field = key.split(".")
        spec = profile.classes.get(doc_class)
        if spec is None or field not in spec.fields:
            problems.append(f"withheld.{key}: the profile has no such class and field")
            continue
        if key in contracts_raw:
            problems.append(f"withheld.{key}: a withheld field has no contract; remove one of the two")
            continue
        text = _text(reason, f"withheld.{key}", problems)
        if text and len(text.splitlines()) > 1:
            problems.append(f"withheld.{key}: the reason must be one line")
        elif text:
            out[key] = text
    return out


def load_contracts(path: Path | str, profile: ClientProfile) -> FieldContracts:
    """Read and validate the contracts file; raise ``ConfigError`` listing every problem."""
    path = Path(path)
    try:
        data = path.read_bytes()
        raw = load_unique_yaml(data.decode("utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError, RecursionError, ValueError) as exc:
        raise ConfigError(path, [f"cannot read: {exc.__class__.__name__}"]) from exc
    return parse_contracts(raw, profile, digest=sha256(data).hexdigest(), path=path)


def missing_contracts(contracts: FieldContracts, keys: Iterable[str]) -> list[str]:
    """The ``<class>.<field>`` keys among ``keys`` that have no contract, sorted."""
    return sorted(k for k in set(keys) if k not in contracts.contracts)


def uncovered_fields(contracts: FieldContracts, keys: Iterable[str]) -> list[str]:
    """The keys among ``keys`` that the file does not account for, sorted: those with no
    contract (``missing_contracts``) that no owner's ruling recorded in the file withholds
    either (``FieldContracts.withheld``)."""
    return [k for k in missing_contracts(contracts, keys) if k not in contracts.withheld]
