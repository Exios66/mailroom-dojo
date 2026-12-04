"""Check that a specialist prompt set asks for exactly the fields of its extraction schemas.

A core prompt set lives in ``config/prompts/<prompt_set>/`` with a ``manifest.yaml`` naming,
per specialist, the prompt file, its sha256, the document class and the core schema it is
written against (the lineage id and the sha256 of the lineage file). The schema lineages are
``config/clients/<client>/extraction-schema/<class>/core.v<N>.yaml``.

Reported as problems:

- a prompt file whose sha256 differs from the manifest, or a schema file whose sha256 differs
  from the pin (the prompt was written against another version: re-read it, then re-pin);
- a prompt written against a schema whose ``selection_status`` is not ``selected`` (a
  placeholder core says not to build prompts on it);
- a class with a selected core schema of the pinned version and no prompt in the set;
- a prompt whose ``Fields`` list is not exactly the schema's fields, in the schema's order;
- a backticked name in a prompt that is neither one of its schema's fields nor a trace key;
- any other field of the client profile, written with an underscore, anywhere in a prompt;
- a provider or model name, or a missing plain-text request for JSON output.

``--write`` rewrites the sha256 pins in the manifest from the files on disk and keeps every
other key. Exit status: 0 clean, 1 problems found, 2 when an input is missing or unreadable.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

__all__ = ["PromptSetError", "check_prompt_set", "main", "write_pins"]

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SET = ROOT / "config" / "prompts" / "core_v1"

_FIELD_LINE = re.compile(r"^- `([a-z][a-z0-9_]*)`:")
_BACKTICKED = re.compile(r"`([a-z][a-z0-9_]*)`")
# Words that name a model vendor, a hosting service or a model family. A prompt never names
# one (CLAUDE.md, "Providers"); the agent-to-model map lives in the run spec.
_PROVIDER_WORDS = (
    "anthropic",
    "claude",
    "openai",
    "gpt",
    "gemini",
    "google",
    "llama",
    "meta",
    "mistral",
    "qwen",
    "deepseek",
    "cohere",
    "openrouter",
    "ollama",
    "vllm",
    "modal",
    "bedrock",
    "azure",
)
_PROVIDER = re.compile(r"\b(?:" + "|".join(_PROVIDER_WORDS) + r")\b", re.IGNORECASE)
_JSON_REQUEST = "Output JSON only."


class PromptSetError(Exception):
    """An input of the check is missing or cannot be read."""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_yaml(path: Path) -> Any:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise PromptSetError(f"{path}: cannot be read ({exc})") from exc


def _manifest(prompt_set: Path) -> dict[str, Any]:
    data = _load_yaml(prompt_set / "manifest.yaml")
    if not isinstance(data, dict) or not isinstance(data.get("agents"), dict):
        raise PromptSetError(f"{prompt_set / 'manifest.yaml'}: needs an `agents` mapping")
    return data


def _field_list(text: str) -> list[str]:
    """The names in the prompt's ``Fields`` block: the bullets after the line starting ``Fields``."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.startswith("Fields"):
            names = []
            for bullet in lines[index + 1 :]:
                match = _FIELD_LINE.match(bullet)
                if not match:
                    break
                names.append(match.group(1))
            return names
    return []


def _profile_fields(profile: Any) -> set[str]:
    names: set[str] = set()
    classes = profile.get("classes", {}) if isinstance(profile, dict) else {}
    for spec in classes.values():
        fields = spec.get("fields", {}) if isinstance(spec, dict) else {}
        names.update(fields)
    return names


def _schema_path(root: Path, client: str, schema_id: str) -> Path:
    """``insurance_claim/core@v1`` is ``<class>/core.v1.yaml`` under the client's schemas."""
    match = re.fullmatch(r"([a-z_]+)/core@v(\d+)", schema_id)
    if not match:
        raise PromptSetError(f"schema id {schema_id!r} is not <class>/core@v<N>")
    klass, version = match.groups()
    return root / "config" / "clients" / client / "extraction-schema" / klass / f"core.v{version}.yaml"


def check_prompt_set(prompt_set: Path, root: Path = ROOT) -> list[str]:
    """Every problem found in ``prompt_set``, as one line each (empty when clean)."""
    manifest = _manifest(prompt_set)
    client = str(manifest.get("client", ""))
    version = manifest.get("schema_version")
    trace_keys = set(manifest.get("trace_keys", []))
    profile = _load_yaml(root / "config" / "clients" / client / "profile.yaml")
    all_fields = _profile_fields(profile)
    problems: list[str] = []
    covered: set[str] = set()

    for agent, entry in sorted(manifest["agents"].items()):
        prompt_path = prompt_set / str(entry.get("file", ""))
        if not prompt_path.is_file():
            raise PromptSetError(f"{agent}: prompt file {prompt_path} is missing")
        schema = entry.get("schema", {})
        schema_path = _schema_path(root, client, str(schema.get("id", "")))
        if not schema_path.is_file():
            raise PromptSetError(f"{agent}: schema file {schema_path} is missing")
        lineage = _load_yaml(schema_path)
        klass = str(lineage.get("class"))
        covered.add(klass)
        text = prompt_path.read_text(encoding="utf-8")

        if entry.get("class") != klass:
            problems.append(f"{agent}: manifest class {entry.get('class')!r}, schema class {klass!r}")
        if entry.get("sha256") != _sha256(prompt_path):
            problems.append(f"{agent}: prompt sha256 differs from the manifest (re-pin with --write)")
        if schema.get("sha256") != _sha256(schema_path):
            problems.append(f"{agent}: {schema.get('id')} changed since the prompt was pinned to it")
        if lineage.get("selection_status") != "selected":
            problems.append(
                f"{agent}: {schema.get('id')} is {lineage.get('selection_status')!r}, not selected"
            )

        wanted = [str(field["name"]) for field in lineage.get("fields", [])]
        listed = _field_list(text)
        if listed != wanted:
            problems.append(f"{agent}: Fields list {listed} is not the schema's {wanted}")
        for name in sorted(set(_BACKTICKED.findall(text)) - set(wanted) - trace_keys):
            problems.append(f"{agent}: names `{name}`, which its schema does not request")
        for name in sorted(n for n in all_fields - set(wanted) if "_" in n):
            if re.search(rf"\b{re.escape(name)}\b", text):
                problems.append(f"{agent}: mentions profile field {name}, outside its schema")
        for word in sorted({m.group(0).lower() for m in _PROVIDER.finditer(text)}):
            problems.append(f"{agent}: names a provider or model ({word})")
        if _JSON_REQUEST not in text:
            problems.append(f"{agent}: lacks the plain-text request {_JSON_REQUEST!r}")

    schemas = root / "config" / "clients" / client / "extraction-schema"
    for core in sorted(schemas.glob(f"*/core.v{version}.yaml")):
        lineage = _load_yaml(core)
        klass = str(lineage.get("class"))
        if lineage.get("selection_status") == "selected" and klass not in covered:
            problems.append(f"{klass}: a selected core v{version} schema with no prompt in the set")
    return problems


def write_pins(prompt_set: Path, root: Path = ROOT) -> None:
    """Rewrite each agent's prompt and schema sha256 in the manifest from the files on disk."""
    manifest = _manifest(prompt_set)
    client = str(manifest.get("client", ""))
    for entry in manifest["agents"].values():
        entry["sha256"] = _sha256(prompt_set / str(entry["file"]))
        schema = entry["schema"]
        schema["sha256"] = _sha256(_schema_path(root, client, str(schema["id"])))
    text = yaml.safe_dump(manifest, sort_keys=False, width=100, allow_unicode=True)
    (prompt_set / "manifest.yaml").write_text(text, encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("prompt_set", nargs="?", type=Path, default=DEFAULT_SET)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--write", action="store_true", help="re-pin the sha256 values first")
    args = parser.parse_args(argv)
    try:
        if args.write:
            write_pins(args.prompt_set, args.root)
        problems = check_prompt_set(args.prompt_set, args.root)
    except PromptSetError as exc:
        print(f"check_prompt_alignment: {exc}", file=sys.stderr)
        return 2
    for problem in problems:
        print(problem)
    agents = len(_manifest(args.prompt_set)["agents"])
    print(f"check_prompt_alignment: {agents} prompts, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
