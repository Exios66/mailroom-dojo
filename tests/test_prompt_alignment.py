"""The core specialist prompt set against its schemas, and the checker on synthetic trees."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from check_prompt_alignment import PromptSetError, check_prompt_set, main, write_pins

ROOT = Path(__file__).resolve().parent.parent
CORE_V1 = ROOT / "config" / "prompts" / "core_v1"

PROMPT = """\
You are the widget specialist. Fill the JSON schema you are given.

Fields (the core schema; fill only the keys your JSON schema has):
- `widget_id`: the widget's printed number.
- `made_on`: the date it was made.

Fill `confidence` when your schema has it.
Return exactly the keys of your JSON schema, and no other key. Output JSON only.
"""


def make_tree(root: Path, *, status: str = "selected", prompt: str = PROMPT) -> Path:
    """A client with two classes (one selected core, one placeholder) and a one-prompt set."""
    client = root / "config" / "clients" / "demo"
    profile: dict[str, object] = {
        "classes": {
            "widget": {"fields": {"widget_id": {}, "made_on": {}, "widget_colour": {}}},
            "gadget": {"fields": {"gadget_id": {}}},
        }
    }
    client.mkdir(parents=True)
    (client / "profile.yaml").write_text(yaml.safe_dump(profile), encoding="utf-8")
    for klass, fields, selection in (
        ("widget", ["widget_id", "made_on"], status),
        ("gadget", ["gadget_id"], "placeholder"),
    ):
        folder = client / "extraction-schema" / klass
        folder.mkdir(parents=True)
        lineage = {
            "id": f"{klass}/core@v1",
            "class": klass,
            "selection_status": selection,
            "fields": [{"name": name} for name in fields],
        }
        (folder / "core.v1.yaml").write_text(yaml.safe_dump(lineage), encoding="utf-8")
    prompt_set = root / "config" / "prompts" / "demo_v1"
    prompt_set.mkdir(parents=True)
    (prompt_set / "widget_specialist.txt").write_text(prompt, encoding="utf-8")
    manifest = {
        "prompt_set": "demo_v1",
        "client": "demo",
        "schema_version": 1,
        "trace_keys": ["confidence", "reasoning"],
        "agents": {
            "widget_specialist": {
                "class": "widget",
                "file": "widget_specialist.txt",
                "sha256": None,
                "schema": {"id": "widget/core@v1", "sha256": None},
            }
        },
    }
    (prompt_set / "manifest.yaml").write_text(yaml.safe_dump(manifest), encoding="utf-8")
    write_pins(prompt_set, root)
    return prompt_set


def edit_prompt(prompt_set: Path, old: str, new: str) -> None:
    path = prompt_set / "widget_specialist.txt"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")
    write_pins(prompt_set, prompt_set.parents[2])


def test_the_committed_core_set_is_aligned_with_its_schemas() -> None:
    assert check_prompt_set(CORE_V1, ROOT) == []


def test_the_committed_core_set_covers_every_selected_core_and_no_placeholder() -> None:
    manifest = yaml.safe_load((CORE_V1 / "manifest.yaml").read_text(encoding="utf-8"))
    classes = {entry["class"] for entry in manifest["agents"].values()}
    assert classes == {"insurance_claim", "correspondence", "corporate_record"}


def test_a_clean_synthetic_set_passes(tmp_path: Path) -> None:
    assert check_prompt_set(make_tree(tmp_path), tmp_path) == []


def test_a_field_outside_the_schema_in_the_fields_list_fails(tmp_path: Path) -> None:
    prompt_set = make_tree(tmp_path)
    edit_prompt(prompt_set, "- `made_on`:", "- `made_on`: x.\n- `widget_colour`:")
    problems = check_prompt_set(prompt_set, tmp_path)
    assert any("Fields list" in p for p in problems)
    assert any("widget_colour" in p for p in problems)


def test_a_missing_schema_field_fails(tmp_path: Path) -> None:
    prompt_set = make_tree(tmp_path)
    edit_prompt(prompt_set, "- `made_on`: the date it was made.\n", "")
    assert any("Fields list" in p for p in check_prompt_set(prompt_set, tmp_path))


def test_a_backticked_name_outside_the_schema_fails(tmp_path: Path) -> None:
    prompt_set = make_tree(tmp_path)
    edit_prompt(prompt_set, "Fill `confidence`", "Fill `intent` and `confidence`")
    assert any("`intent`" in p for p in check_prompt_set(prompt_set, tmp_path))


def test_another_profile_field_in_prose_fails(tmp_path: Path) -> None:
    prompt_set = make_tree(tmp_path)
    edit_prompt(prompt_set, "You are the widget", "Also give gadget_id. You are the widget")
    assert any("gadget_id" in p for p in check_prompt_set(prompt_set, tmp_path))


def test_a_provider_name_fails(tmp_path: Path) -> None:
    prompt_set = make_tree(tmp_path)
    edit_prompt(prompt_set, "You are the widget", "As tuned for Mistral, you are the widget")
    assert any("provider" in p for p in check_prompt_set(prompt_set, tmp_path))


def test_a_missing_json_request_fails(tmp_path: Path) -> None:
    prompt_set = make_tree(tmp_path)
    edit_prompt(prompt_set, " Output JSON only.", "")
    assert any("JSON" in p for p in check_prompt_set(prompt_set, tmp_path))


def test_a_prompt_on_a_placeholder_schema_fails(tmp_path: Path) -> None:
    prompt_set = make_tree(tmp_path, status="placeholder")
    assert any("not selected" in p for p in check_prompt_set(prompt_set, tmp_path))


def test_an_edited_prompt_or_schema_needs_a_new_pin(tmp_path: Path) -> None:
    prompt_set = make_tree(tmp_path)
    prompt = prompt_set / "widget_specialist.txt"
    prompt.write_text(prompt.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    schema = tmp_path / "config/clients/demo/extraction-schema/widget/core.v1.yaml"
    schema.write_text(schema.read_text(encoding="utf-8") + "# edited\n", encoding="utf-8")
    problems = check_prompt_set(prompt_set, tmp_path)
    assert any("prompt sha256" in p for p in problems)
    assert any("changed since" in p for p in problems)


def test_a_selected_core_without_a_prompt_fails(tmp_path: Path) -> None:
    prompt_set = make_tree(tmp_path)
    gadget = tmp_path / "config/clients/demo/extraction-schema/gadget/core.v1.yaml"
    lineage = yaml.safe_load(gadget.read_text(encoding="utf-8"))
    lineage["selection_status"] = "selected"
    gadget.write_text(yaml.safe_dump(lineage), encoding="utf-8")
    assert any(p.startswith("gadget:") for p in check_prompt_set(prompt_set, tmp_path))


def test_main_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    prompt_set = make_tree(tmp_path)
    assert main([str(prompt_set), "--root", str(tmp_path)]) == 0
    edit_prompt(prompt_set, "Fill `confidence`", "Fill `intent`")
    assert main([str(prompt_set), "--root", str(tmp_path)]) == 1
    assert main([str(tmp_path / "nowhere"), "--root", str(tmp_path)]) == 2
    assert "1 problems" in capsys.readouterr().out


def test_a_missing_manifest_is_an_input_error(tmp_path: Path) -> None:
    with pytest.raises(PromptSetError):
        check_prompt_set(tmp_path, tmp_path)
