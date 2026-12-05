"""Specialist prompts generated from the extraction schema lineages and the field contracts
(ADR-0018: one source for what a field means; ADR-0019: one prompt per class core and per
subclass).

A prompt set lives in ``config/prompts/<prompt_set>/``:

- ``prompt-set.yaml`` (hand-written, schema ``mailroom-labels/specialist-prompt-set/v1``): per
  class the specialist ``agent`` (the profile's ``specialist``), its ``role`` and, per subclass,
  a short ``label`` and a one-line ``looks_like``; and the ``output`` rules and ``trace_keys``
  every prompt shares. It never names a field.
- ``<class>/core.txt`` and ``<class>/<subclass slug>.txt`` (generated): the prompt for a
  document of that class whose subclass is unknown, and the prompt for each subclass.
- ``manifest.yaml`` (generated): each prompt's id, agent, class, subclass, file sha256, the id
  and hash of the effective schema it asks for and its field list, the contracts version and
  sha256, and the classes that wait (a placeholder core gets no prompt).

A prompt asks for exactly the effective schema's fields, in order. Per field it gives the
contract's ``what``, its ``source`` (the subclass's own ``by_subclass`` line in a subclass
prompt; every ``by_subclass`` line, labelled by subclass, in the core prompt), its ``empty``
rule and its ``normalisation``, then the type rule of each type used and, for a ``label``
field, every allowed value of its vocabulary. Lessons and open questions stay out: they belong
to the labeler and reviewer prompts, and a lesson reaches a specialist only as a measured prompt
variant (ADR-0018).

``build_prompt_set`` refuses a set a prompt could not rest on, listing every problem in one
``ConfigError``: an unknown key, a class the profile lacks, an agent that is not the profile's
specialist, a selected class left out, a placeholder class listed, a subclass with a lineage
but no description or a description with no lineage, an effective field with no contract, a
trace key that is a profile field, a ``prompt_set`` that is not its folder's name, and in the
hand-written text any field name of its class (a whole word, with or without underscores), a
backtick or a listed provider or model family name (``PROVIDER_WORDS``). After rendering, a
prompt may not name a snake_case field of its class outside its schema, backtick anything but
its fields and trace keys, or name a listed provider or an expert label set
(``LABEL_SOURCE_WORDS``); every hand-written line is rendered, so that check covers them too.
Contract prose may use plain words that happen to be field names, such as "the adjuster".
``check_prompt_set`` lists every file that is missing, differs or does not belong, every
symlink at or below the set folder and every entry that is not a regular file;
``write_prompt_set`` never writes through a link at or below the set folder (links above it are
not checked) and replaces each file from a fresh temporary file.
``select_prompt`` picks the prompt a specialist runs for a document by the effective schema
``Lineages.effective_schema`` returns, so the prompt and its JSON schema always agree and an
unknown subclass falls back to the core prompt exactly as the schema does (ADR-0019).
"""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

import yaml

from mailroom_labels.contracts import FieldContract, FieldContracts
from mailroom_labels.errors import ConfigError
from mailroom_labels.extraction_schema import SELECTED, EffectiveSchema, Lineages, slug
from mailroom_labels.profile import ClientProfile, load_unique_yaml

SPEC_SCHEMA = "mailroom-labels/specialist-prompt-set/v1"
MANIFEST_SCHEMA = "mailroom-labels/specialist-prompt-manifest/v1"
SPEC_FILE = "prompt-set.yaml"
MANIFEST_FILE = "manifest.yaml"
CORE_PROMPT = "core"
STATUSES = ("candidate", "default", "retired")

#: Provider and model family names a prompt may never contain (a workspace hard rule: the
#: agent-to-model map lives in the run spec, never in a prompt). Matched as whole words,
#: ignoring case.
PROVIDER_WORDS = (
    "anthropic",
    "azure",
    "bedrock",
    "chatgpt",
    "claude",
    "cohere",
    "deepseek",
    "gemini",
    "gemma",
    "google",
    "gpt[a-z0-9.-]*",
    "grok",
    "haiku",
    "hugging ?face",
    "llama",
    "mistral",
    "modal",
    "ollama",
    "openai",
    "openrouter",
    "opus",
    "phi-?[0-9]+",
    "qwen",
    "sonnet",
    "vllm",
)
_PROVIDER_RE = re.compile(r"\b(" + "|".join(PROVIDER_WORDS) + r")\b", re.IGNORECASE)
#: The expert label sets the contract and merger labels are transformed from. Schema fields,
#: contracts and prompts never name them (merger and contract design, section 1f). Matched as
#: whole words, ignoring case, so a profile name such as ``cuad_family`` is not caught.
LABEL_SOURCE_WORDS = ("cuad", "maud")
_LABEL_SOURCE_RE = re.compile(r"\b(" + "|".join(LABEL_SOURCE_WORDS) + r")\b", re.IGNORECASE)
_WORD_RE = re.compile(r"\b[a-z][a-z0-9_]*\b")
_TOKEN_RE = re.compile(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b")

_TOP_KEYS = {"schema", "prompt_set", "status", "client", "output", "classes"}
_OUTPUT_KEYS = {"trace_keys", "rules"}
_CLASS_KEYS = {"agent", "role", "subclasses"}
_SUBCLASS_KEYS = {"label", "looks_like"}


@dataclass(frozen=True)
class SubclassText:
    label: str
    looks_like: str


@dataclass(frozen=True)
class ClassText:
    agent: str
    role: str
    subclasses: Mapping[str, SubclassText]


@dataclass(frozen=True)
class PromptSetSpec:
    """The hand-written ``prompt-set.yaml``."""

    prompt_set: str
    status: str
    client: str
    trace_keys: tuple[str, ...]
    rules: tuple[str, ...]
    classes: Mapping[str, ClassText]
    sha256: str


@dataclass(frozen=True)
class Prompt:
    id: str
    agent: str
    doc_class: str
    subclass: str | None
    file: str
    text: str
    schema: EffectiveSchema

    @property
    def sha256(self) -> str:
        return sha256(self.text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class PromptSet:
    """Every generated file of a set, by its path relative to the set folder."""

    spec: PromptSetSpec
    prompts: tuple[Prompt, ...]
    waiting: tuple[tuple[str, str], ...]  # (class, core schema id)
    manifest: str

    @property
    def files(self) -> dict[str, str]:
        out = {p.file: p.text for p in self.prompts}
        out[MANIFEST_FILE] = self.manifest
        return out


def _text(value: Any, where: str, problems: list[str]) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.splitlines()) != 1:
        problems.append(f"{where}: must be one non-blank line of text")
        return ""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        problems.append(f"{where}: is not valid Unicode text")
        return ""
    return value.strip()


def _unknown(raw: Mapping[Any, Any], allowed: set[str], where: str, problems: list[str]) -> None:
    extra = sorted(str(k) for k in raw if k not in allowed)
    if extra:
        problems.append(f"{where}: unknown keys {extra}")


def parse_spec(raw: Any, *, digest: str, path: Path | None = None) -> PromptSetSpec:
    """Validate the shape of ``prompt-set.yaml`` (the profile and lineage checks are in
    ``build_prompt_set``)."""
    problems: list[str] = []
    if not isinstance(raw, Mapping):
        raise ConfigError(path, ["must be a mapping"])
    _unknown(raw, _TOP_KEYS, "top level", problems)
    if raw.get("schema") != SPEC_SCHEMA:
        problems.append(f"schema must be {SPEC_SCHEMA!r}")
    name = raw.get("prompt_set")
    if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", name):
        problems.append("prompt_set must be a lower-case word (letters, digits, underscores)")
    status = raw.get("status")
    if status not in STATUSES:
        problems.append(f"status must be one of {list(STATUSES)}")
    client = _text(raw.get("client"), "client", problems)
    output = raw.get("output")
    trace_keys: list[str] = []
    rules: list[str] = []
    if not isinstance(output, Mapping):
        problems.append("output must be a mapping with trace_keys and rules")
    else:
        _unknown(output, _OUTPUT_KEYS, "output", problems)
        tk = output.get("trace_keys")
        if not isinstance(tk, list) or not all(
            isinstance(k, str) and re.fullmatch(r"[a-z_]+", k) for k in tk
        ):
            problems.append("output.trace_keys must be a list of lower-case keys")
        else:
            trace_keys = list(tk)
        rl = output.get("rules")
        if not isinstance(rl, list) or not rl:
            problems.append("output.rules must be a non-empty list")
        else:
            rules = [_text(r, f"output.rules[{i}]", problems) for i, r in enumerate(rl)]
    classes: dict[str, ClassText] = {}
    raw_classes = raw.get("classes")
    if not isinstance(raw_classes, Mapping) or not raw_classes:
        problems.append("classes must be a non-empty mapping")
        raw_classes = {}
    for cls, body in raw_classes.items():
        where = f"classes.{cls}"
        if not isinstance(body, Mapping):
            problems.append(f"{where}: must be a mapping")
            continue
        _unknown(body, _CLASS_KEYS, where, problems)
        subs: dict[str, SubclassText] = {}
        raw_subs = body.get("subclasses")
        if not isinstance(raw_subs, Mapping) or not raw_subs:
            problems.append(f"{where}.subclasses: must be a non-empty mapping")
            raw_subs = {}
        for sub, sbody in raw_subs.items():
            swhere = f"{where}.subclasses.{sub}"
            if not isinstance(sbody, Mapping):
                problems.append(f"{swhere}: must be a mapping with label and looks_like")
                continue
            _unknown(sbody, _SUBCLASS_KEYS, swhere, problems)
            subs[str(sub)] = SubclassText(
                _text(sbody.get("label"), f"{swhere}.label", problems),
                _text(sbody.get("looks_like"), f"{swhere}.looks_like", problems),
            )
        classes[str(cls)] = ClassText(
            _text(body.get("agent"), f"{where}.agent", problems),
            _text(body.get("role"), f"{where}.role", problems),
            subs,
        )
    if problems:
        raise ConfigError(path, problems)
    return PromptSetSpec(str(name), str(status), client, tuple(trace_keys), tuple(rules), classes, digest)


def load_spec(path: Path | str) -> PromptSetSpec:
    path = Path(path)
    data = path.read_bytes()
    try:
        raw = load_unique_yaml(data.decode("utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError) as exc:
        raise ConfigError(path, [f"not valid YAML: {exc.__class__.__name__}"]) from exc
    spec = parse_spec(raw, digest=sha256(data).hexdigest(), path=path)
    if spec.prompt_set != path.parent.name:
        raise ConfigError(
            path, [f"prompt_set {spec.prompt_set!r} is not its folder's name {path.parent.name!r}"]
        )
    return spec


def _hand_written(spec: PromptSetSpec) -> list[tuple[str, str]]:
    out = [(f"output.rules[{i}]", r) for i, r in enumerate(spec.rules)]
    for cls, ct in spec.classes.items():
        out.append((f"classes.{cls}.role", ct.role))
        for sub, st in ct.subclasses.items():
            out.append((f"classes.{cls}.subclasses.{sub}.label", st.label))
            out.append((f"classes.{cls}.subclasses.{sub}.looks_like", st.looks_like))
    return out


def _field_lines(
    contract: FieldContract,
    subclass: str | None,
    labels: Mapping[str, SubclassText],
    vocabulary: tuple[str, ...],
) -> list[str]:
    lines = [f"- `{contract.field}`: {contract.what}"]
    if subclass is not None:
        lines.append(f"  Where: {contract.by_subclass.get(subclass, contract.source)}")
    else:
        lines.append(f"  Where: {contract.source}")
        for sub, text in contract.by_subclass.items():
            label = labels[sub].label if sub in labels else sub
            lines.append(f"  On {label}: {text}")
    lines.append(f"  Empty: {contract.empty}")
    lines.append(f"  Form: {contract.normalisation}")
    if vocabulary:
        lines.append(f"  Allowed values: {', '.join(vocabulary)}.")
    return lines


def render_prompt(
    spec: PromptSetSpec,
    doc_class: str,
    subclass: str | None,
    schema: EffectiveSchema,
    contracts: FieldContracts,
    profile: ClientProfile,
) -> str:
    """The prompt text for one effective schema. Every field must have a contract."""
    ct = spec.classes[doc_class]
    lines = [ct.role]
    if subclass is not None:
        lines.append(
            f"This document was sorted as one of the {ct.subclasses[subclass].label}: "
            f"{ct.subclasses[subclass].looks_like}"
        )
    lines.append("")
    lines.append(f"Fields to return ({len(schema.fields)}):")
    types: list[str] = []
    for f in schema.fields:
        contract = contracts.get(doc_class, f.name)
        if contract is None:
            raise ConfigError(None, [f"{schema.id}: field {f.name} has no contract"])
        spec_field = profile.classes[doc_class].fields.get(f.name)
        vocab_name = spec_field.vocabulary if spec_field is not None else None
        vocabulary = profile.vocabularies.get(vocab_name, ()) if vocab_name else ()
        lines.extend(_field_lines(contract, subclass, ct.subclasses, tuple(vocabulary)))
        if f.type not in types:
            types.append(f.type)
    lines.append("")
    lines.append("Value forms:")
    for t in types:
        rule = contracts.type_rules.get(t)
        if rule is not None:
            lines.append(f"- {t}: {rule}")
    lines.append("")
    lines.append("Output:")
    keys = ", ".join(f"`{f.name}`" for f in schema.fields)
    lines.append(f"- One JSON object with the keys {keys}, plus any trace keys your JSON schema adds.")
    lines.extend(f"- {r}" for r in spec.rules)
    return "\n".join(lines) + "\n"


def _check_prompt_text(prompt: Prompt, profile: ClientProfile, trace_keys: tuple[str, ...]) -> list[str]:
    """A prompt names no profile field of its class outside its schema and no provider."""
    problems: list[str] = []
    asked = set(prompt.schema.field_names)
    others = set(profile.classes[prompt.doc_class].fields) - asked - set(trace_keys)
    named = set(_TOKEN_RE.findall(prompt.text))
    stray = sorted(named & others)
    if stray:
        problems.append(f"{prompt.file}: names fields outside its schema {stray}")
    backticked = set(re.findall(r"`([^`]*)`", prompt.text))
    unknown = sorted(backticked - asked - set(trace_keys))
    if unknown:
        problems.append(f"{prompt.file}: backticks names that are not its fields {unknown}")
    m = _PROVIDER_RE.search(prompt.text)
    if m:
        problems.append(f"{prompt.file}: names a provider or model ({m.group(0)!r})")
    m = _LABEL_SOURCE_RE.search(prompt.text)
    if m:
        problems.append(f"{prompt.file}: names an expert label set ({m.group(0)!r})")
    return problems


def _manifest(
    spec: PromptSetSpec, prompts: list[Prompt], waiting: list[tuple[str, str]], contracts: FieldContracts
) -> str:
    doc = {
        "schema": MANIFEST_SCHEMA,
        "prompt_set": spec.prompt_set,
        "status": spec.status,
        "client": spec.client,
        "spec": {"name": SPEC_FILE, "sha256": spec.sha256},
        "contracts": {"version": contracts.version, "status": contracts.status, "sha256": contracts.sha256},
        "trace_keys": list(spec.trace_keys),
        "prompts": [
            {
                "id": p.id,
                "agent": p.agent,
                "class": p.doc_class,
                "subclass": p.subclass,
                "file": p.file,
                "sha256": p.sha256,
                "schema": {"id": p.schema.id, "hash": p.schema.hash},
                "fields": list(p.schema.field_names),
            }
            for p in prompts
        ],
        "waiting": [
            {
                "class": cls,
                "schema": sid,
                "reason": "the class core is a placeholder; no prompt until it is selected",
            }
            for cls, sid in waiting
        ],
    }
    header = (
        "# GENERATED by packages/labels/scripts/build_specialist_prompts.py from prompt-set.yaml, the\n"
        "# extraction schema lineages and contracts.yaml: do not edit by hand (--check compares).\n"
    )
    return header + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=100)


def build_prompt_set(
    spec: PromptSetSpec, lineages: Lineages, contracts: FieldContracts, profile: ClientProfile
) -> PromptSet:
    """Render every prompt of the set, or raise ``ConfigError`` listing every problem."""
    problems: list[str] = []
    if spec.client != profile.client:
        problems.append(f"client {spec.client!r} is not the profile's ({profile.client!r})")
    for where, text in _hand_written(spec):
        if "`" in text:
            problems.append(f"{where}: no backticks in hand-written text")
        m = _PROVIDER_RE.search(text)
        if m:
            problems.append(f"{where}: names a provider or model ({m.group(0)!r})")
    all_fields = {f for spec_cls in profile.classes.values() for f in spec_cls.fields}
    bad_keys = sorted(set(spec.trace_keys) & all_fields)
    if bad_keys:
        problems.append(f"output.trace_keys: {bad_keys} are profile fields, not trace keys")
    applicability = lineages.applicability()
    prompts: list[Prompt] = []
    waiting: list[tuple[str, str]] = []
    for cls in sorted(profile.classes):
        try:
            core = lineages.core(cls)
        except KeyError:
            if cls in spec.classes:
                problems.append(f"classes.{cls}: has no core schema lineage")
            continue
        ct = spec.classes.get(cls)
        if core.schema.selection_status != SELECTED:
            waiting.append((cls, core.schema.id))
            if ct is not None:
                problems.append(f"classes.{cls}: its core is a placeholder; no prompt may rest on it")
            continue
        if ct is None:
            problems.append(f"classes.{cls}: the core is selected but the set has no text for it")
            continue
        if ct.agent != profile.classes[cls].specialist:
            problems.append(f"classes.{cls}.agent: {ct.agent!r} is not the profile's specialist")
        field_names = set(profile.classes[cls].fields)
        for where, text in _hand_written(spec):
            if where.startswith(f"classes.{cls}.") or where.startswith("output."):
                stray = sorted(set(_WORD_RE.findall(text.lower())) & field_names)
                if stray:
                    problems.append(f"{where}: names fields {stray}")
        subs = set(applicability.get(cls, {}))
        missing = sorted(subs - set(ct.subclasses))
        extra = sorted(set(ct.subclasses) - subs)
        if missing:
            problems.append(f"classes.{cls}.subclasses: no description for {missing}")
        if extra:
            problems.append(f"classes.{cls}.subclasses: no lineage for {extra}")
        if missing or extra:
            continue
        targets: list[tuple[str | None, EffectiveSchema]] = [(None, core.schema)]
        targets += [(sub, lineages.effective_schema(cls, sub)) for sub in sorted(subs)]
        for sub, schema in targets:
            no_contract = [f.name for f in schema.fields if contracts.get(cls, f.name) is None]
            if no_contract:
                problems.append(f"{schema.id}: fields without a contract {no_contract}")
                continue
            name = CORE_PROMPT if sub is None else slug(sub)
            text = render_prompt(spec, cls, sub, schema, contracts, profile)
            prompt = Prompt(
                id=f"{spec.prompt_set}/{cls}/{name}",
                agent=ct.agent,
                doc_class=cls,
                subclass=sub,
                file=f"{cls}/{name}.txt",
                text=text,
                schema=schema,
            )
            problems.extend(_check_prompt_text(prompt, profile, spec.trace_keys))
            prompts.append(prompt)
    for cls in sorted(set(spec.classes) - set(profile.classes)):
        problems.append(f"classes.{cls}: not a class of the profile")
    if problems:
        raise ConfigError(None, problems)
    return PromptSet(spec, tuple(prompts), tuple(waiting), _manifest(spec, prompts, waiting, contracts))


def select_prompt(prompt_set: PromptSet, schema: EffectiveSchema) -> Prompt:
    """The prompt a specialist runs for a document whose effective schema (from
    ``Lineages.effective_schema``, with the document's class and handed-over subclass) is
    ``schema``: the prompt built from that same schema id and hash. A subclass the lineages map
    to the class core (none given, or no lineage) gets the core prompt. Raises ``KeyError`` when
    the set has no prompt for the schema: a placeholder class, or lineages other than the ones
    the set was built from (ADR-0019)."""
    for p in prompt_set.prompts:
        if p.schema.id == schema.id and p.schema.hash == schema.hash:
            return p
    raise KeyError(f"prompt set {prompt_set.spec.prompt_set!r} has no prompt for schema {schema.id!r}")


def _walk_set(set_dir: Path) -> tuple[list[str], list[str], list[str]]:
    """The regular files, the symlinks and the other entries (FIFOs, sockets, devices) under
    ``set_dir``, as POSIX paths relative to it. Links are listed, never followed, and no entry
    is opened. A folder that cannot be read raises ``OSError``: the drift check fails closed
    rather than reading an unlistable folder as clean."""
    files: list[str] = []
    links: list[str] = []
    special: list[str] = []
    pending = [set_dir]
    while pending:
        folder = pending.pop()
        with os.scandir(folder) as entries:
            for entry in entries:
                rel = Path(entry.path).relative_to(set_dir).as_posix()
                if entry.is_symlink():
                    links.append(rel)
                elif entry.is_dir(follow_symlinks=False):
                    pending.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=False):
                    files.append(rel)
                else:
                    special.append(rel)
    return sorted(files), sorted(links), sorted(special)


def check_prompt_set(built: PromptSet, set_dir: Path | str) -> list[str]:
    """Every generated file that is missing or differs, every file in the set folder that the
    set does not generate (the hand-written spec apart), and every symlink in the set folder
    (``linked: <path>``; a link is drift even when the bytes it points at match), and every
    entry that is not a regular file (``not a regular file: <path>``; never opened). A linked
    set folder is itself drift. A folder that cannot be read raises ``OSError``."""
    set_dir = Path(set_dir)
    if set_dir.is_symlink():
        return [f"linked: {set_dir.name}"]
    files, links, special = _walk_set(set_dir) if set_dir.is_dir() else ([], [], [])
    problems = [f"linked: {rel}" for rel in links]
    problems.extend(f"not a regular file: {rel}" for rel in special)
    present = set(files)
    linked_parts = tuple(f"{rel}/" for rel in links)
    expected = built.files
    for rel, text in sorted(expected.items()):
        if rel in links or rel in special or rel.startswith(linked_parts):
            continue
        if rel not in present:
            problems.append(f"missing: {rel}")
        elif (set_dir / rel).read_bytes() != text.encode("utf-8"):
            problems.append(f"differs: {rel}")
    problems.extend(f"not generated: {rel}" for rel in files if rel != SPEC_FILE and rel not in expected)
    return problems


_FILE_MODE = 0o666


def _current_umask() -> int:
    """The process umask (read by setting it and restoring it at once)."""
    mask = os.umask(0)
    os.umask(mask)
    return mask


def _refuse_links(set_dir: Path, rel: str) -> None:
    """Raise ``ConfigError`` when the set folder, a folder on the way to ``rel`` or ``rel``
    itself is a symlink: a write never goes through a link."""
    if set_dir.is_symlink():
        raise ConfigError(set_dir, ["the prompt set folder is a symlink; refusing to write through it"])
    current = set_dir
    for part in Path(rel).parts:
        current = current / part
        if current.is_symlink():
            rel_link = current.relative_to(set_dir).as_posix()
            raise ConfigError(set_dir, [f"{rel_link} is a symlink; refusing to write through it"])


def write_prompt_set(built: PromptSet, set_dir: Path | str) -> list[str]:
    """Write every generated file that is missing or differs; returns their paths. A file the
    set no longer generates is reported by ``check_prompt_set``, never deleted here. A symlink
    on the way to a file (the set folder, a class folder or the file) raises ``ConfigError``.
    Each file is written to a fresh temporary file beside it (created exclusively, never an
    existing path, with the mode a plain write would give under the current umask) and renamed
    over it, so a planted file or link is never written through. A failed write removes its
    temporary file. Links above the set folder are not checked.
    Writes are not locked: run one build at a time, as with the schema derivation."""
    set_dir = Path(set_dir)
    written: list[str] = []
    for rel, text in sorted(built.files.items()):
        _refuse_links(set_dir, rel)
        path = set_dir / rel
        data = text.encode("utf-8")
        if path.is_file() and path.read_bytes() == data:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        _refuse_links(set_dir, rel)
        fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".partial", dir=path.parent)
        try:
            os.fchmod(fd, _FILE_MODE & ~_current_umask())  # mkstemp creates 0600
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        written.append(rel)
    return written
