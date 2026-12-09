"""Document roles: what a document's ``group_role`` means for its class (ADR-0027).

A claim file holds documents that speak for the whole claim (a claim form, a determination
letter) beside attachments that value only what they print (a police report, a bill), and a
package reads several of them as one input. The dataset says which by the routing column
``group_role`` (``CorpusEntry.group_role``); this module says what each token of a class is,
from the client's ``document-roles.yaml``::

    schema: mailroom-labels/document-roles/v1
    classes:
      insurance_claim:
        claim_level: [claim_form, determination_letter]
        attachment: [police_report, receipts]
        package: [claim_submission, claim_file]

Every group is optional; a token sits in one group of its class only. **A document with no
role is standalone and reads as** ``claim_level``: no claim is assumed to carry attachments
(the owner's ruling of 2026-12-06), so a dataset without the column reads exactly as before.
A role token the file does not list for the document's class has no group (``None``): the
quality gate reports it rather than guessing one. No class or role name appears in this code
(R4): they are the client's configuration.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

import yaml

from mailroom_labels.errors import ConfigError
from mailroom_labels.profile import load_unique_yaml

__all__ = [
    "DOCUMENT_ROLES_SCHEMA",
    "NO_DOCUMENT_ROLES",
    "ROLE_GROUPS",
    "STANDALONE_GROUP",
    "DocumentRoles",
    "load_document_roles",
    "parse_document_roles",
]

DOCUMENT_ROLES_SCHEMA = "mailroom-labels/document-roles/v1"
#: The groups a role token can belong to, in the order the file lists them.
ROLE_GROUPS: tuple[str, ...] = ("claim_level", "attachment", "package")
#: The group of a document whose dataset gives no role: it speaks for its own claim.
STANDALONE_GROUP = "claim_level"


@dataclass(frozen=True)
class DocumentRoles:
    """Per class, each role token's group. Read-only; build it with ``parse_document_roles``."""

    groups: Mapping[str, Mapping[str, str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # Frozen all the way down: the empty default is every caller's default argument.
        frozen = {cls: MappingProxyType(dict(roles)) for cls, roles in self.groups.items()}
        object.__setattr__(self, "groups", MappingProxyType(frozen))

    def __reduce__(self) -> tuple[type[DocumentRoles], tuple[dict[str, dict[str, str]]]]:
        # A read-only mapping cannot be pickled; rebuild from plain dicts.
        return (DocumentRoles, ({cls: dict(roles) for cls, roles in self.groups.items()},))

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, DocumentRoles):
            return NotImplemented
        return {c: dict(r) for c, r in self.groups.items()} == {c: dict(r) for c, r in other.groups.items()}

    def __hash__(self) -> int:
        return hash(tuple(sorted((c, tuple(sorted(r.items()))) for c, r in self.groups.items())))

    def group_of(self, doc_class: str, role: str | None) -> str | None:
        """The group of ``role`` in ``doc_class``: ``STANDALONE_GROUP`` for no role, ``None``
        for a token the configuration does not list for that class."""
        if role is None:
            return STANDALONE_GROUP
        return self.groups.get(doc_class, {}).get(role)


#: No configuration: every document with a role is unknown, every one without is standalone.
NO_DOCUMENT_ROLES = DocumentRoles()


def _is_name(value: object) -> bool:
    return isinstance(value, str) and value != "" and value.strip() == value


def parse_document_roles(raw: object, path: Path | None = None) -> DocumentRoles:
    """Validate a parsed ``document-roles.yaml``; raise ``ConfigError`` listing every problem."""
    problems: list[str] = []
    if not isinstance(raw, dict):
        raise ConfigError(path, ["the file must be a mapping"])
    if set(raw) != {"schema", "classes"}:
        problems.append(f"top-level keys must be ['classes', 'schema'], got {sorted(map(str, raw))}")
    if raw.get("schema") != DOCUMENT_ROLES_SCHEMA:
        problems.append(f"schema must be {DOCUMENT_ROLES_SCHEMA!r}")
    classes = raw.get("classes")
    groups: dict[str, dict[str, str]] = {}
    if not isinstance(classes, dict):
        problems.append("classes must be a mapping of class to role groups")
        classes = {}
    for cls, spec in classes.items():
        if not _is_name(cls):
            problems.append(f"class {cls!r} must be a name")
            continue
        if not isinstance(spec, dict) or not spec:
            problems.append(f"{cls}: must map at least one of {list(ROLE_GROUPS)} to a list of roles")
            continue
        roles: dict[str, str] = {}
        for group, tokens in spec.items():
            if group not in ROLE_GROUPS:
                problems.append(f"{cls}: unknown group {group!r} (known: {', '.join(ROLE_GROUPS)})")
                continue
            if not isinstance(tokens, list) or not tokens:
                problems.append(f"{cls}.{group}: must be a non-empty list of role tokens")
                continue
            for token in tokens:
                if not _is_name(token):
                    problems.append(f"{cls}.{group}: role {token!r} must be a name")
                elif token in roles:
                    problems.append(f"{cls}: role {token!r} is in {roles[token]} and {group}")
                else:
                    roles[token] = group
        groups[cls] = roles
    if problems:
        raise ConfigError(path, problems)
    return DocumentRoles(groups)


def load_document_roles(path: Path | str) -> DocumentRoles:
    """Read and validate a client's ``document-roles.yaml``."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(path, [f"cannot read: {exc}"]) from exc
    try:
        raw = load_unique_yaml(text)
    except yaml.YAMLError as exc:
        raise ConfigError(path, [f"not valid YAML: {exc}"]) from exc
    except RecursionError as exc:  # nested past the parser's depth: a config error, not a traceback
        raise ConfigError(path, ["not valid YAML: nested too deeply"]) from exc
    return parse_document_roles(raw, path)
