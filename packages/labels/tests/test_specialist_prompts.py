"""Specialist prompts generated from the schema lineages and field contracts (ADR-0018,
ADR-0019): the committed core_v1 set is current and asks each schema for exactly its fields,
subclass prompts carry only their own source lines, placeholder cores get no prompt, and every
refusal of the hand-written spec."""

from __future__ import annotations

import dataclasses
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest
import yaml

from mailroom_labels.contracts import FieldContracts, load_contracts
from mailroom_labels.errors import ConfigError
from mailroom_labels.extraction_schema import EffectiveSchema, Lineages, SchemaField, load_lineages
from mailroom_labels.profile import ClientProfile, load_profile
from mailroom_labels.specialist_prompts import (
    MANIFEST_FILE,
    SPEC_FILE,
    PromptSet,
    build_prompt_set,
    check_prompt_set,
    load_spec,
    parse_spec,
    render_prompt,
    select_prompt,
    write_prompt_set,
)

ROOT = Path(__file__).resolve().parents[3]
CLIENT = ROOT / "config/clients/mailroom-dataset"
SCHEMA_DIR = CLIENT / "extraction-schema"
SET_DIR = ROOT / "config/prompts/core_v1"
SCRIPT = ROOT / "packages/labels/scripts/build_specialist_prompts.py"


@pytest.fixture(scope="module")
def inputs() -> tuple[ClientProfile, Lineages, FieldContracts]:
    profile = load_profile(CLIENT / "profile.yaml")
    return profile, load_lineages(SCHEMA_DIR), load_contracts(SCHEMA_DIR / "contracts.yaml", profile)


@pytest.fixture(scope="module")
def built(inputs: tuple[ClientProfile, Lineages, FieldContracts]) -> PromptSet:
    profile, lineages, contracts = inputs
    return build_prompt_set(load_spec(SET_DIR / SPEC_FILE), lineages, contracts, profile)


def _spec_raw() -> dict[str, Any]:
    raw = yaml.safe_load((SET_DIR / SPEC_FILE).read_text(encoding="utf-8"))
    assert isinstance(raw, dict)
    return raw


def _build(raw: dict[str, Any], inputs: tuple[ClientProfile, Lineages, FieldContracts]) -> PromptSet:
    profile, lineages, contracts = inputs
    return build_prompt_set(parse_spec(raw, digest="0" * 64), lineages, contracts, profile)


def test_committed_set_is_current(built: PromptSet) -> None:
    """The committed core_v1 files are byte for byte what the generator writes, with no stray
    file: a schema or contract change that was not regenerated fails here."""
    assert check_prompt_set(built, SET_DIR) == []


def test_each_prompt_asks_for_exactly_its_effective_fields_in_order(
    built: PromptSet, inputs: tuple[ClientProfile, Lineages, FieldContracts]
) -> None:
    """Every selected class has a core prompt and one per subclass lineage, and each lists
    exactly its effective schema's fields, in order, in both the field list and the keys line."""
    _, lineages, _ = inputs
    by_file = {p.file: p for p in built.prompts}
    for cls, subs in lineages.applicability().items():
        if lineages.core(cls).schema.selection_status != "selected":
            continue
        targets = [("core", lineages.core(cls).schema)]
        targets += [(sub, lineages.effective_schema(cls, sub)) for sub in subs]
        for name, schema in targets:
            prompt = by_file[f"{cls}/{name}.txt"]
            listed = re.findall(r"^- `([a-z_]+)`:", prompt.text, flags=re.MULTILINE)
            keys_line = next(
                line for line in prompt.text.splitlines() if line.startswith("- One JSON object")
            )
            assert listed == list(schema.field_names), prompt.file
            assert re.findall(r"`([a-z_]+)`", keys_line) == list(schema.field_names), prompt.file
            assert prompt.schema.hash == schema.hash


def test_subclass_prompt_carries_only_its_own_source_line(built: PromptSet) -> None:
    """A subclass prompt gives that subclass's printed line for a field (inpatient: the claim
    period start), not the general source and not another template's; the core prompt lists
    every template's line, labelled."""
    by_file = {p.file: p.text for p in built.prompts}
    inpatient = by_file["insurance_claim/inpatient.txt"]
    assert "Where: The Claim period start" in inpatient
    assert "The Service start date" not in inpatient
    assert "On " not in inpatient
    core = by_file["insurance_claim/core.txt"]
    assert "On Medicare Part A inpatient notices: The Claim period start" in core
    assert "On Medicare Part D pharmacy statements: The Date of service" in core


def test_excluded_field_is_not_asked(built: PromptSet) -> None:
    """A field the subclass lineage excludes (subsidiary_list: jurisdiction, effective_date)
    appears nowhere in that subclass's prompt."""
    text = {p.file: p.text for p in built.prompts}["corporate_record/subsidiary_list.txt"]
    assert "`entity_name`" in text
    assert "jurisdiction" not in text and "effective_date" not in text


def test_placeholder_core_waits_and_may_not_be_listed(
    built: PromptSet, inputs: tuple[ClientProfile, Lineages, FieldContracts]
) -> None:
    """Contract and merger cores are placeholders: no prompt, listed as waiting; text for one
    in the spec is refused."""
    assert {cls for cls, _ in built.waiting} == {"contract", "merger_agreement"}
    assert not any(p.doc_class in {"contract", "merger_agreement"} for p in built.prompts)
    raw = _spec_raw()
    raw["classes"]["contract"] = {
        "agent": "contracts_specialist",
        "role": "You read contracts.",
        "subclasses": {"license": {"label": "licences", "looks_like": "a licence."}},
    }
    with pytest.raises(ConfigError, match="placeholder"):
        _build(raw, inputs)


def _set(raw: dict[str, Any], path: tuple[str, ...], value: Any) -> None:
    node = raw
    for key in path[:-1]:
        node = node[key]
    if value is None:
        del node[path[-1]]
    else:
        node[path[-1]] = value


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        (("classes", "insurance_claim", "role"), "Return the policy_number first.", "names fields"),
        (("classes", "insurance_claim", "role"), "Use `adjuster` too.", "no backticks"),
        (("output", "rules"), ["Answer as a GPT would."], "provider or model"),
        (("classes", "insurance_claim", "agent"), "claims_agent", "not the profile's specialist"),
        (("classes", "insurance_claim", "subclasses", "pde"), None, "no description"),
        (
            ("classes", "insurance_claim", "subclasses", "boat"),
            {"label": "boats", "looks_like": "a boat claim."},
            "no lineage",
        ),
        (("classes", "correspondence"), None, "has no text for it"),
        (("classes", "insurance_claim", "colour"), "blue", "unknown keys"),
        (("status",), "shipped", "status must be"),
        (("classes", "correspondence", "role"), "Return the sender first.", "names fields ['sender']"),
        (("output", "rules"), ["Answer as Sonnet would."], "provider or model"),
        (("output", "trace_keys"), ["confidence", "claim_checklist"], "are profile fields"),
        (("client",), "another-client", "is not the profile's"),
        (
            ("classes", "boat_claim"),
            {
                "agent": "boats",
                "role": "You read boats.",
                "subclasses": {"x": {"label": "x", "looks_like": "x."}},
            },
            "not a class of the profile",
        ),
        (("classes", "insurance_claim", "role"), "Bad \ud800 text.", "not valid Unicode"),
        (("classes", "insurance_claim", "role"), "One line\rand another.", "one non-blank line"),
        (("classes", "insurance_claim", "role"), "Read it like a CUAD clause.", "names an expert label set"),
    ],
    ids=[
        "field-name-in-role",
        "backtick-in-role",
        "provider-in-rules",
        "agent-mismatch",
        "subclass-missing",
        "subclass-without-lineage",
        "selected-class-left-out",
        "unknown-key",
        "bad-status",
        "single-word-field-in-role",
        "unlisted-model-family",
        "field-as-trace-key",
        "client-mismatch",
        "unknown-class",
        "lone-surrogate",
        "carriage-return",
        "label-set-in-role",
    ],
)
def test_spec_refusals(
    path: tuple[str, ...],
    value: Any,
    message: str,
    inputs: tuple[ClientProfile, Lineages, FieldContracts],
) -> None:
    """Each hand-written mistake that would let a prompt drift from its schema is refused."""
    raw = _spec_raw()
    _set(raw, path, value)
    with pytest.raises(ConfigError, match=re.escape(message)):
        _build(raw, inputs)


def test_effective_field_without_contract_is_refused(
    inputs: tuple[ClientProfile, Lineages, FieldContracts],
) -> None:
    """A prompt cannot rest on a field with no contract: drop one and the build fails, naming it."""
    profile, lineages, contracts = inputs
    fewer = {k: v for k, v in contracts.contracts.items() if k != "correspondence.sender"}
    thin = dataclasses.replace(contracts, contracts=MappingProxyType(fewer))
    with pytest.raises(ConfigError, match=r"fields without a contract \['sender'\]"):
        build_prompt_set(load_spec(SET_DIR / SPEC_FILE), lineages, thin, profile)


def test_label_field_lists_every_allowed_value(
    inputs: tuple[ClientProfile, Lineages, FieldContracts],
) -> None:
    """A label field's prompt lists its whole closed vocabulary (master design, checks before
    a paid run), shown on correspondence urgency, which has a contract but is no core field."""
    profile, _, contracts = inputs
    schema = EffectiveSchema(
        "correspondence/test@v1",
        "0" * 64,
        "correspondence",
        None,
        (SchemaField("urgency", "label", "confirmed", "core"),),
    )
    text = render_prompt(load_spec(SET_DIR / SPEC_FILE), "correspondence", None, schema, contracts, profile)
    vocabulary = profile.vocabularies["urgency"]
    assert f"Allowed values: {', '.join(vocabulary)}." in text


def test_check_reports_missing_different_and_stray_files(built: PromptSet, tmp_path: Path) -> None:
    """The drift check names a missing file, a changed file and a file the set does not make;
    writing repairs the first two and never deletes the third."""
    out = tmp_path / "core_v1"
    shutil.copytree(SET_DIR, out)
    (out / "insurance_claim/auto.txt").unlink()
    (out / "correspondence/memo.txt").write_text("changed\n", encoding="utf-8")
    (out / "corporate_record/extra.txt").write_text("stray\n", encoding="utf-8")
    assert check_prompt_set(built, out) == [
        "differs: correspondence/memo.txt",
        "missing: insurance_claim/auto.txt",
        "not generated: corporate_record/extra.txt",
    ]
    assert write_prompt_set(built, out) == ["correspondence/memo.txt", "insurance_claim/auto.txt"]
    assert check_prompt_set(built, out) == ["not generated: corporate_record/extra.txt"]


def test_write_ignores_a_planted_partial_link_and_check_names_it(built: PromptSet, tmp_path: Path) -> None:
    """Regression (audit of #32): a symlink planted at a file's old fixed ``.partial`` name made
    the write overwrite the file it points at, outside the set. Writes now go through a fresh
    temporary file, the target ends up a regular file, and the drift check names the link."""
    out = tmp_path / "core_v1"
    shutil.copytree(SET_DIR, out)
    target = out / "insurance_claim/auto.txt"
    target.unlink()
    victim = tmp_path / "unrelated.bin"
    victim.write_bytes(b"ORIGINAL")
    (out / "insurance_claim/auto.txt.partial").symlink_to(victim)
    assert write_prompt_set(built, out) == ["insurance_claim/auto.txt"]
    assert victim.read_bytes() == b"ORIGINAL"
    assert target.is_file() and not target.is_symlink()
    umask = os.umask(0)
    os.umask(umask)
    assert target.stat().st_mode & 0o777 == 0o666 & ~umask  # a rewrite keeps the usual mode
    assert check_prompt_set(built, out) == ["linked: insurance_claim/auto.txt.partial"]


def test_a_linked_prompt_file_is_drift_and_is_never_written_through(built: PromptSet, tmp_path: Path) -> None:
    """A generated file that is a symlink fails the check even when the bytes it points at
    match, and the write refuses it rather than replacing or following it."""
    out = tmp_path / "core_v1"
    shutil.copytree(SET_DIR, out)
    target = out / "insurance_claim/auto.txt"
    outside = tmp_path / "outside.txt"
    outside.write_bytes(target.read_bytes())
    target.unlink()
    target.symlink_to(outside)
    assert check_prompt_set(built, out) == ["linked: insurance_claim/auto.txt"]
    outside.write_text("changed\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="insurance_claim/auto.txt"):
        write_prompt_set(built, out)
    assert outside.read_text(encoding="utf-8") == "changed\n"
    assert target.is_symlink()


def test_a_linked_class_or_set_folder_is_drift_and_refused(built: PromptSet, tmp_path: Path) -> None:
    """Regression (audit of #32): a class folder moved out and linked back, with a stray file
    added, passed the drift check. A linked class folder or set folder is now drift, and the
    write refuses both."""
    out = tmp_path / "core_v1"
    shutil.copytree(SET_DIR, out)
    external = tmp_path / "external"
    shutil.move(str(out / "insurance_claim"), external)
    (external / "stray.txt").write_text("stray\n", encoding="utf-8")
    (out / "insurance_claim").symlink_to(external, target_is_directory=True)
    assert check_prompt_set(built, out) == ["linked: insurance_claim"]
    with pytest.raises(ConfigError, match="insurance_claim"):
        write_prompt_set(built, out)
    linked_set = tmp_path / "linked_set"
    linked_set.symlink_to(out, target_is_directory=True)
    assert check_prompt_set(built, linked_set) == ["linked: linked_set"]
    with pytest.raises(ConfigError, match="linked_set"):
        write_prompt_set(built, linked_set)


def test_an_unreadable_folder_fails_the_check_instead_of_passing(
    built: PromptSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The drift check fails closed: a folder it cannot list raises, never reads as clean."""
    out = tmp_path / "core_v1"
    shutil.copytree(SET_DIR, out)
    (out / "insurance_claim/stray.txt").write_text("stray\n", encoding="utf-8")
    real_scandir = os.scandir
    blocked = str(out / "insurance_claim")

    def scandir(path: Any = ".") -> Any:
        if os.fspath(path) == blocked:
            raise PermissionError(13, "Permission denied", blocked)
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", scandir)
    with pytest.raises(PermissionError):
        check_prompt_set(built, out)


def test_a_special_file_at_a_prompt_path_is_drift_not_a_hang(built: PromptSet, tmp_path: Path) -> None:
    """A FIFO where a prompt belongs is reported as not a regular file; the check never opens
    it (opening a FIFO with no writer blocks forever)."""
    out = tmp_path / "core_v1"
    shutil.copytree(SET_DIR, out)
    target = out / "insurance_claim/auto.txt"
    target.unlink()
    os.mkfifo(target)
    assert check_prompt_set(built, out) == ["not a regular file: insurance_claim/auto.txt"]


def test_a_failed_write_leaves_no_temporary_file(
    built: PromptSet, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When the rename fails, the write raises and removes its temporary file, so no stray
    file is left for the next drift check to trip on."""
    out = tmp_path / "core_v1"
    shutil.copytree(SET_DIR, out)
    (out / "insurance_claim/auto.txt").unlink()

    def fail(src: Any, dst: Any) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError):
        write_prompt_set(built, out)
    assert sorted(p.name for p in (out / "insurance_claim").iterdir() if p.name.endswith(".partial")) == []


def test_script_check_exit_codes(tmp_path: Path) -> None:
    """The script's --check exits 0 on the committed set and 1 once the manifest is edited."""
    ok = subprocess.run([sys.executable, str(SCRIPT), "--check"], cwd=ROOT, capture_output=True, text=True)
    assert ok.returncode == 0, ok.stdout + ok.stderr
    out = tmp_path / "core_v1"
    shutil.copytree(SET_DIR, out)
    manifest = out / MANIFEST_FILE
    manifest.write_text(
        manifest.read_text(encoding="utf-8").replace("candidate", "default"), encoding="utf-8"
    )
    bad = subprocess.run(
        [sys.executable, str(SCRIPT), "--check", "--set-dir", str(out)],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert bad.returncode == 1
    assert "differs: manifest.yaml" in bad.stdout


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("Read the claim_checklist first.", "names fields outside its schema ['claim_checklist']"),
        ("Also fill `adjuster`.", "backticks names that are not its fields"),
        ("As openrouter models do.", "provider or model"),
        ("As the Maud answers put it.", "names an expert label set"),
    ],
    ids=["dropped-field", "stray-backtick", "provider", "label-set"],
)
def test_rendered_prompt_guard(
    text: str, message: str, inputs: tuple[ClientProfile, Lineages, FieldContracts]
) -> None:
    """Contract text that would make a rendered prompt ask for a field outside its schema, or
    name a provider, is refused after rendering (ADR-0018, decision 2)."""
    profile, lineages, contracts = inputs
    key = "insurance_claim.claim_number"
    changed = dataclasses.replace(contracts.contracts[key], what=text)
    edited = dataclasses.replace(contracts, contracts=MappingProxyType({**contracts.contracts, key: changed}))
    with pytest.raises(ConfigError, match=re.escape(message)):
        build_prompt_set(load_spec(SET_DIR / SPEC_FILE), lineages, edited, profile)


def test_class_without_core_lineage_is_refused(
    tmp_path: Path, inputs: tuple[ClientProfile, Lineages, FieldContracts]
) -> None:
    """A class the spec describes but whose core lineage is missing is refused, not skipped."""
    profile, _, contracts = inputs
    schema_dir = tmp_path / "extraction-schema"
    shutil.copytree(SCHEMA_DIR, schema_dir)
    shutil.rmtree(schema_dir / "corporate_record")
    with pytest.raises(ConfigError, match="classes.corporate_record: has no core schema lineage"):
        build_prompt_set(load_spec(SET_DIR / SPEC_FILE), load_lineages(schema_dir), contracts, profile)


def test_prompt_set_name_must_match_its_folder(tmp_path: Path) -> None:
    """A set copied to a new folder without renaming would record the old set's prompt ids."""
    copy = tmp_path / "core_v2"
    shutil.copytree(SET_DIR, copy)
    with pytest.raises(ConfigError, match="is not its folder's name 'core_v2'"):
        load_spec(copy / SPEC_FILE)


@pytest.mark.parametrize(
    ("doc_class", "subclass", "expected"),
    [
        ("insurance_claim", "auto", "core_v1/insurance_claim/auto"),
        ("corporate_record", "subsidiary_list", "core_v1/corporate_record/subsidiary_list"),
        ("insurance_claim", None, "core_v1/insurance_claim/core"),
        ("insurance_claim", "boat", "core_v1/insurance_claim/core"),
        ("contract", "Affiliate_Agreements", None),
    ],
    ids=["subclass", "subclass-with-exclude", "no-subclass", "subclass-without-lineage", "placeholder-class"],
)
def test_select_prompt_follows_the_effective_schema(
    doc_class: str,
    subclass: str | None,
    expected: str | None,
    built: PromptSet,
    inputs: tuple[ClientProfile, Lineages, FieldContracts],
) -> None:
    """The specialist runs the prompt built from the effective schema the lineages give the
    document, so an unknown subclass falls back to the core prompt exactly as the schema does,
    and a placeholder class gets none (ADR-0019)."""
    _, lineages, _ = inputs
    schema = lineages.effective_schema(doc_class, subclass)
    if expected is None:
        with pytest.raises(KeyError, match="has no prompt"):
            select_prompt(built, schema)
        return
    chosen = select_prompt(built, schema)
    assert chosen.id == expected
    assert chosen.schema.field_names == schema.field_names


def test_list_field_prompt_does_not_ask_for_null_where_its_field_says_empty_list(built: PromptSet) -> None:
    """Regression (PR #76): a prompt with a list field (corporate `signatories`) told the model
    "an empty list" in the field and "Answer null" in the shared output rules. Every prompt that
    asks for a list field must carry the empty-list exception in its null rule."""
    with_lists = [p for p in built.prompts if "entity_list:name:" in p.text]
    assert with_lists, "the committed set has a prompt with a list field"
    for prompt in with_lists:
        null_rule = next(line for line in prompt.text.splitlines() if line.startswith("- Answer null"))
        assert "empty list" in null_rule, prompt.file


def test_a_bundled_filing_reads_every_record_s_signature_and_nothing_else_beyond_the_first(
    built: PromptSet,
) -> None:
    """Regression (PR #76, PR #86 review): the corporate role said a bundled filing is read from
    its first record, so a signature on a later record was left out. Every other value still
    comes from the first record (the jurisdiction and date contracts say so), only an execution
    signature on a later record counts, and only the Secretary of State's certifying signature
    and a notary acknowledgment are excluded, so an officer's own certificate keeps its signer."""
    corporate = [p for p in built.prompts if p.file.startswith("corporate_record/")]
    assert corporate
    for prompt in corporate:
        role = prompt.text.splitlines()[0]
        assert "is read from its first record, except that a signature" in role, prompt.file
        assert "execution block of any record in the bundle" in role, prompt.file
        # The phrases above still match if the exclusion is flipped to "is an execution
        # signature". The whole clause has to stay an exclusion (PR #86 review).
        assert (
            "a Secretary of State's certifying signature or a notary acknowledgment "
            "is not an execution signature"
        ) in role, prompt.file
        assert "not a certifying signature" not in role, prompt.file
