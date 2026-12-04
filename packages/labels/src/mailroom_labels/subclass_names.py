"""Schema subclass names: the name a class's schemas use for each subclass the dataset files.

The client profile lists each class's subclasses as the dataset writes them (for contracts, the
CUAD folder names: ``Affiliate_Agreements``, ``Joint Venture _ Filing``). The schemas name a
subclass by its canonical key instead (``affiliate``, ``joint_venture``), the keys the Dojo
scoring profile's subclass catalog uses. ``extraction-schema/subclass-names.yaml`` maps one to
the other, per class::

    schema: mailroom-labels/subclass-names/v1
    classes:
      contract:
        Affiliate_Agreements: affiliate
        Joint Venture: joint_venture
        Joint Venture _ Filing: joint_venture     # two dataset spellings, one schema subclass

A class the file names must map every subclass the profile lists for it, so a new dataset
spelling cannot slip into the schemas unnamed; a class it does not name keeps the profile's
names. Two dataset names may share a schema name (they are counted as one subclass). The field
evidence report counts documents by schema name, the schema lineages are derived and filed by
schema name, and ``Lineages.effective_schema`` accepts either spelling. The file's sha256 goes
into the evidence report's header and every lineage derived from it.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType
from typing import Any

import yaml

from mailroom_labels.errors import ConfigError
from mailroom_labels.profile import ClientProfile, load_unique_yaml

__all__ = [
    "SUBCLASS_NAMES_FILE",
    "SUBCLASS_NAMES_SCHEMA",
    "SubclassNames",
    "load_subclass_names",
    "parse_subclass_names",
]

SUBCLASS_NAMES_SCHEMA = "mailroom-labels/subclass-names/v1"
SUBCLASS_NAMES_FILE = "subclass-names.yaml"
_SCHEMA_NAME = re.compile(r"^[a-z0-9][a-z0-9_]*\Z")


@dataclass(frozen=True)
class SubclassNames:
    """Per class, each dataset subclass name's schema name. Empty when the file is absent."""

    classes: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    #: ``{"name": <file name>, "sha256": <hex or None while the file does not exist>}``.
    ref: Mapping[str, Any] = field(default_factory=lambda: {"name": SUBCLASS_NAMES_FILE, "sha256": None})

    def schema_name(self, doc_class: str, subclass: str | None) -> str | None:
        """The schema name of a dataset subclass name. A name the class's table does not hold,
        or a class the file does not name, is returned unchanged (a schema name passes
        through)."""
        if subclass is None:
            return None
        return self.classes.get(doc_class, MappingProxyType({})).get(subclass, subclass)

    def schema_subclasses(self, doc_class: str, dataset_subclasses: tuple[str, ...]) -> tuple[str, ...]:
        """The distinct schema names of a class's dataset subclasses, sorted."""
        return tuple(sorted({self.schema_name(doc_class, s) or s for s in dataset_subclasses}))

    def apply(self, profile: ClientProfile) -> ClientProfile:
        """The profile with each class's subclasses replaced by their schema names: the view the
        schema lineages are derived on."""
        classes = {
            cls: spec.model_copy(update={"subclasses": self.schema_subclasses(cls, spec.subclasses)})
            for cls, spec in profile.classes.items()
        }
        return profile.model_copy(update={"classes": classes})


def parse_subclass_names(
    raw: object,
    *,
    profile: ClientProfile | None = None,
    ref: Mapping[str, Any] | None = None,
    path: Path | None = None,
) -> SubclassNames:
    """Validate the file's content. With ``profile``, each named class must be a profile class
    whose every dataset subclass is mapped, and no unknown dataset name may be mapped."""
    problems: list[str] = []
    if not isinstance(raw, dict):
        raise ConfigError(path, ["must be a mapping with schema and classes"])
    for key in sorted(set(raw) - {"schema", "classes"}, key=str):
        problems.append(f"unknown key {key!r}")
    if raw.get("schema") != SUBCLASS_NAMES_SCHEMA:
        problems.append(f"schema must be {SUBCLASS_NAMES_SCHEMA!r}")
    body = raw.get("classes")
    if not isinstance(body, dict):
        raise ConfigError(path, [*problems, "classes must map a class to {dataset name: schema name}"])
    out: dict[str, dict[str, str]] = {}
    for cls, table in body.items():
        if not isinstance(cls, str) or not isinstance(table, dict) or not table:
            problems.append(f"classes.{cls}: must be a non-empty mapping of dataset name to schema name")
            continue
        names: dict[str, str] = {}
        for dataset_name, schema_name in table.items():
            if not isinstance(dataset_name, str) or not dataset_name.strip():
                problems.append(f"classes.{cls}: a dataset name must be non-empty text")
            elif not isinstance(schema_name, str) or not _SCHEMA_NAME.match(schema_name):
                problems.append(
                    f"classes.{cls}.{dataset_name}: schema name {schema_name!r} must be lowercase "
                    "letters, digits and underscores"
                )
            else:
                names[dataset_name] = schema_name
        if profile is not None:
            spec = profile.classes.get(cls)
            if spec is None:
                problems.append(f"classes.{cls}: not a class of the client profile")
            else:
                known = set(spec.subclasses)
                unknown = sorted(set(table) - known, key=str)
                if unknown:
                    problems.append(f"classes.{cls}: {unknown} are not subclasses the profile lists")
                missing = sorted(known - set(table))
                if missing:
                    problems.append(f"classes.{cls}: the profile's subclasses {missing} have no schema name")
        out[cls] = names
    if problems:
        raise ConfigError(path, problems)
    return SubclassNames(
        classes=MappingProxyType({cls: MappingProxyType(table) for cls, table in out.items()}),
        ref=MappingProxyType(dict(ref or {"name": SUBCLASS_NAMES_FILE, "sha256": None})),
    )


def load_subclass_names(
    path: Path | str, profile: ClientProfile | None = None, *, required: bool = False
) -> SubclassNames:
    """Read the file. An absent file is the empty table (every class keeps the profile's
    names), with a null sha256, unless ``required`` (a path a person named): then it is a
    ``ConfigError``, so a mistyped path cannot silently count by the dataset's names. The loaded
    tables are read-only."""
    path = Path(path)
    if not path.exists():
        if required:
            raise ConfigError(path, ["the subclass names file does not exist"])
        return SubclassNames(ref=MappingProxyType({"name": path.name, "sha256": None}))
    try:
        data = path.read_bytes()
        raw = load_unique_yaml(data.decode("utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError, RecursionError) as exc:
        raise ConfigError(path, [f"cannot read: {exc.__class__.__name__}"]) from exc
    ref = {"name": path.name, "sha256": sha256(data).hexdigest()}
    return parse_subclass_names(raw, profile=profile, ref=ref, path=path)
