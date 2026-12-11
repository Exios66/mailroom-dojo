"""The command registry: every ``mailroom`` command with its one effect class (ADR-0025, decision 2).

The registry is data, ``config/commands/registry.v1.yaml``, loaded through
:func:`mailroom_common.config.load_config` and checked here. The command line resolves each
invocation to its entry before anything runs (:func:`resolve`). The registry's location is
fixed (``config/commands/`` above this package), so a caller cannot swap in another file with
other effect classes. The gate covers the ``mailroom`` command only: the packages' own entry
points (``mailroom-record``, ``mailroom-labels``, ``mailroom-dojo``, ``mailroom-engine``) stay
ungated until the agent permission lists deny them (ADR-0025, decision 2).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator

from mailroom_common.config import ConfigModel, config_hash, load_config
from mailroom_common.errors import ConfigError

__all__ = [
    "EFFECTS",
    "GATED_EFFECTS",
    "CommandEntry",
    "Registry",
    "Variant",
    "default_registry_path",
    "effective_effect",
    "load_registry",
    "resolve",
]

Effect = Literal[
    "read", "network-read", "write-local", "spend", "write-config", "hosted-write", "destructive"
]

#: The closed list of effect classes, from least to most consequential (ADR-0025, decision 2).
EFFECTS: tuple[Effect, ...] = (
    "read",
    "network-read",
    "write-local",
    "spend",
    "write-config",
    "hosted-write",
    "destructive",
)
#: Effects only a person may run: an agent (no terminal) is refused with exit 3.
GATED_EFFECTS: frozenset[str] = frozenset({"spend", "write-config", "hosted-write", "destructive"})
#: Effects that are never MCP gateway tools (ADR-0025, decision 9).
_NEVER_GATEWAY: frozenset[str] = frozenset({"write-config", "hosted-write", "destructive"})
#: Environment variable naming another registry file (tests, a checkout elsewhere).
_REGISTRY_RELATIVE = Path("config") / "commands" / "registry.v1.yaml"


class Variant(ConfigModel):
    """A flag that changes a command's effect class when it is given."""

    flag: str
    effect: Effect

    @field_validator("flag")
    @classmethod
    def _flag_is_long_option(cls, value: str) -> str:
        if not value.startswith("--") or len(value) < 3:
            raise ValueError(f"a variant flag is a long option such as --check, not {value!r}")
        return value


class CommandEntry(ConfigModel):
    """One registered command."""

    name: str
    owner: Literal["launcher", "record", "labels", "dojo", "engine", "desk", "gateway"]
    purpose: str
    effect: Effect
    output: str
    status: Literal["built", "planned"]
    variants: tuple[Variant, ...] = ()
    gateway_tool: str | None = None

    @field_validator("name")
    @classmethod
    def _name_is_words(cls, value: str) -> str:
        words = value.split(" ")
        if not value or any(not w or w.startswith("-") or w != w.strip() for w in words):
            raise ValueError(f"a command name is words separated by single spaces, not {value!r}")
        return value

    @field_validator("purpose", "output")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value

    @property
    def group(self) -> str:
        """The first word of the name."""
        return self.name.split(" ")[0]

    @property
    def words(self) -> tuple[str, ...]:
        return tuple(self.name.split(" "))


class Registry(ConfigModel):
    """The whole registry file."""

    schema_: Literal["mailroom.commands/v1"] = Field(alias="schema")
    commands: tuple[CommandEntry, ...]

    def by_name(self) -> dict[str, CommandEntry]:
        return {entry.name: entry for entry in self.commands}

    def entry(self, name: str) -> CommandEntry:
        try:
            return self.by_name()[name]
        except KeyError:
            raise KeyError(f"no registered command {name!r}") from None

    @property
    def hash(self) -> str:
        """The registry's content hash (canonical JSON), recorded in every envelope."""
        return config_hash(self)


def default_registry_path() -> Path:
    """Where the registry lives: ``config/commands/registry.v1.yaml`` above this file.

    There is deliberately no environment override: the effect classes are what the gate reads,
    so whoever runs a command must not be able to point it at another file. Tests replace this
    function.
    """
    for parent in Path(__file__).resolve().parents:
        candidate = parent / _REGISTRY_RELATIVE
        if candidate.is_file():
            return candidate
    raise ConfigError(f"no {_REGISTRY_RELATIVE} above the launcher package")


def load_registry(path: Path | None = None) -> Registry:
    """Load and check the registry; every inconsistency is a :class:`ConfigError` naming the file."""
    source = path or default_registry_path()
    registry = load_config(source, Registry)
    problems = registry_problems(registry)
    if problems:
        raise ConfigError(f"{source}: " + "; ".join(problems))
    return registry


def registry_problems(registry: Registry) -> list[str]:
    """Checks the schema cannot express: unique names and tools, no gateway tool on a person-only effect."""
    problems: list[str] = []
    seen: set[str] = set()
    tools: set[str] = set()
    for entry in registry.commands:
        if entry.name in seen:
            problems.append(f"command {entry.name!r} is registered twice")
        seen.add(entry.name)
        if entry.gateway_tool is not None:
            if entry.gateway_tool in tools:
                problems.append(f"gateway tool {entry.gateway_tool!r} is named twice")
            tools.add(entry.gateway_tool)
            effects = {entry.effect, *(v.effect for v in entry.variants)}
            if effects & _NEVER_GATEWAY:
                problems.append(
                    f"{entry.name!r} is {sorted(effects & _NEVER_GATEWAY)[0]} and cannot be a gateway tool"
                )
        flags = [v.flag for v in entry.variants]
        if len(flags) != len(set(flags)):
            problems.append(f"{entry.name!r} names a variant flag twice")
    # A name may not be both a command and the start of another (a group cannot also be a leaf).
    names = sorted(seen)
    for name in names:
        for other in names:
            if other != name and other.startswith(name + " "):
                problems.append(f"{name!r} is both a command and a group of {other!r}")
    return problems


@dataclass(frozen=True)
class Resolution:
    """The registered command an argument list invokes, and the flags given after it."""

    entry: CommandEntry
    rest: tuple[str, ...]


def resolve(argv: Sequence[str], registry: Registry) -> Resolution | None:
    """The longest registered name the leading words of ``argv`` spell, or ``None``.

    Only the words before the first option count, as the command line parses them.
    """
    words: list[str] = []
    for token in argv:
        if token.startswith("-"):
            break
        words.append(token)
    names = registry.by_name()
    for size in range(len(words), 0, -1):
        entry = names.get(" ".join(words[:size]))
        if entry is not None:
            return Resolution(entry=entry, rest=tuple(argv[size:]))
    return None


def effective_effect(
    entry: CommandEntry, rest: Sequence[str], parsed: frozenset[str] | None = None
) -> Effect:
    """The effect class of one invocation: a variant's when its flag is given, else the entry's.

    The gate fails closed. A variant that raises the class applies when its flag appears among
    the raw tokens at all (``--flag=value`` counts). A variant that lowers it (``--check``) applies
    only when ``parsed``, the flags the command's own parser read as given, names it: a raw
    token can be another option's value, and must not lower the class. With several variants
    given, the most consequential effect wins.
    """
    base = EFFECTS.index(entry.effect)
    raw = {token.split("=", 1)[0] for token in rest if token.startswith("--")}
    given = raw | (parsed or frozenset())
    raising = [v.effect for v in entry.variants if EFFECTS.index(v.effect) > base and v.flag in given]
    if raising:
        return max(raising, key=EFFECTS.index)
    lowering = [v.effect for v in entry.variants if parsed is not None and v.flag in parsed]
    if lowering:
        return max(lowering, key=EFFECTS.index)
    return entry.effect
