"""Document roles (ADR-0027): what each ``group_role`` token means for its class, and the
refusals that keep a misconfigured file from reading an attachment as claim-level."""

from __future__ import annotations

import copy
import pickle
from pathlib import Path

import pytest

from mailroom_labels.document_roles import (
    DOCUMENT_ROLES_SCHEMA,
    NO_DOCUMENT_ROLES,
    STANDALONE_GROUP,
    DocumentRoles,
    load_document_roles,
    parse_document_roles,
)
from mailroom_labels.errors import ConfigError

ROOT = Path(__file__).resolve().parents[3]
COMMITTED = ROOT / "config/clients/mailroom-dataset/document-roles.yaml"


def config(**classes: object) -> dict[str, object]:
    return {"schema": DOCUMENT_ROLES_SCHEMA, "classes": classes}


def test_the_committed_roles_route_a_claim_file_by_group() -> None:
    """The client's file reads: a claim form speaks for the claim, a police report is an
    attachment, a claim file is a package, and no token of another class is borrowed. The
    Hub's own role (23 email thread members) reads as speaking for itself."""
    roles = load_document_roles(COMMITTED)
    assert roles.group_of("insurance_claim", "claim_form") == "claim_level"
    assert roles.group_of("insurance_claim", "police_report") == "attachment"
    assert roles.group_of("insurance_claim", "claim_file") == "package"
    assert roles.group_of("correspondence", "police_report") is None
    assert roles.group_of("correspondence", "correspondence") == "claim_level"


def test_no_role_is_standalone_and_an_unlisted_role_has_no_group() -> None:
    """A document without a role speaks for its claim (no claim is assumed to carry
    attachments); a role the file does not list is never guessed, with or without a file."""
    roles = parse_document_roles(config(letter={"attachment": ["enclosure"]}))
    assert roles.group_of("letter", None) == STANDALONE_GROUP == "claim_level"
    assert roles.group_of("letter", "memo") is None
    assert NO_DOCUMENT_ROLES.group_of("letter", None) == "claim_level"
    assert NO_DOCUMENT_ROLES.group_of("letter", "enclosure") is None


@pytest.mark.parametrize(
    ("raw", "problem"),
    [
        pytest.param({**config(), "extra": 1}, "top-level keys", id="extra-key"),
        pytest.param(
            {"schema": "mailroom-labels/document-roles/v9", "classes": {}}, "schema must be", id="schema"
        ),
        pytest.param(
            {"schema": DOCUMENT_ROLES_SCHEMA, "classes": []}, "classes must be a mapping", id="classes-list"
        ),
        pytest.param(config(**{" letter": {"package": ["a"]}}), "must be a name", id="padded-class"),
        pytest.param(config(letter={}), "must map at least one", id="empty-class"),
        pytest.param(config(letter={"enclosure_group": ["a"]}), "unknown group", id="unknown-group"),
        pytest.param(config(letter={"attachment": []}), "non-empty list", id="empty-list"),
        pytest.param(config(letter={"attachment": ["ok", ""]}), "must be a name", id="empty-token"),
        pytest.param(
            config(letter={"attachment": ["a"], "package": ["a"]}),
            "is in attachment and package",
            id="two-groups",
        ),
    ],
)
def test_a_misconfigured_file_is_refused(raw: dict[str, object], problem: str) -> None:
    """Each misconfiguration is refused with a problem naming it, never read with a default."""
    with pytest.raises(ConfigError) as caught:
        parse_document_roles(raw)
    assert any(problem in p for p in caught.value.problems), caught.value.problems


def test_every_problem_is_listed_in_one_error() -> None:
    raw = config(letter={"attachment": ["a"], "package": ["a"]}, memo={"unknown": ["b"]})
    with pytest.raises(ConfigError) as caught:
        parse_document_roles(raw)
    assert len(caught.value.problems) == 2


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("schema: [unclosed", id="not-yaml"),
        pytest.param(f"schema: {DOCUMENT_ROLES_SCHEMA}\nclasses: {{}}\nclasses: {{}}\n", id="duplicate-key"),
    ],
)
def test_an_unreadable_file_is_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "document-roles.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError):
        load_document_roles(path)


def test_roles_are_read_only_and_survive_a_copy(tmp_path: Path) -> None:
    """The shared default cannot be changed in place (it is every caller's default argument),
    and parsed roles pickle and deep-copy to equal roles (review of S2)."""
    with pytest.raises(TypeError):
        NO_DOCUMENT_ROLES.groups["letter"] = {"form": "claim_level"}  # type: ignore[index]
    assert NO_DOCUMENT_ROLES.group_of("letter", "form") is None
    built = DocumentRoles({"letter": {"form": "claim_level"}})
    with pytest.raises(TypeError):
        built.groups["letter"]["form"] = "package"  # type: ignore[index]
    roles = load_document_roles(COMMITTED)
    for twin in (pickle.loads(pickle.dumps(roles)), copy.deepcopy(roles)):
        assert twin == roles
        assert twin.group_of("insurance_claim", "claim_file") == "package"


def test_a_roles_file_nested_too_deeply_is_a_config_error(tmp_path: Path) -> None:
    """Regression (#105 review): YAML nested past the parser's depth raised ``RecursionError``
    out of ``load_document_roles``, so ``verify --document-roles`` printed a traceback instead
    of the configuration error and exit 2 the other loaders give."""
    path = tmp_path / "document-roles.yaml"
    path.write_text("schema: x\nclasses: " + "[" * 20000 + "]" * 20000 + "\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="nested too deeply"):
        load_document_roles(path)
