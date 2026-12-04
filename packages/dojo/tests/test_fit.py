"""The fit command: the fitted file, ``mailroom-dojo fit`` and ``fit --check`` (threshold method
plan, task 5, with the predecessor lessons' L3 additions). Every row here is synthetic."""

from __future__ import annotations

import json
import random
import shutil
from pathlib import Path

import pytest
import yaml

from dojo_testkit import REPOSITORY_ROOT
from mailroom_common.errors import ConfigError
from mailroom_dojo import cli
from mailroom_dojo.fit import check, fit, read_fit_rows, write_fitted

REGISTRY = REPOSITORY_ROOT / "config" / "thresholds.yaml"


def synthetic_rows(count: int = 160, seed: int = 4) -> list[dict]:
    """Two classes of dev gold rows at the archive cutoff; wrong archives thin out as the score rises."""
    generator = random.Random(seed)
    rows = []
    for index in range(count):
        score = round(generator.random(), 3)
        rows.append(
            {
                "doc_id": f"doc-{index:04d}",
                "doc_class": ("contract", "letter")[index % 2],
                "score": score,
                "archive_wrong": generator.random() < 0.6 * (1 - score) ** 2,
                "missed_key_fields": int(generator.random() < 0.1),
                "spend_usd": 0.005,
                "scorable": generator.random() > 0.05,
                "label_tier": ("gold", "ground_truth")[index % 3 == 0],
                "split": "dev",
                "decision_point": "route.archive_cutoff",
            }
        )
    return rows


def write_rows(path: Path, rows: list[dict]) -> Path:
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


@pytest.fixture
def workspace(tmp_path: Path) -> dict[str, Path]:
    """A copy of the committed registry, a synthetic rows file and a labels manifest, all under tmp_path."""
    registry = tmp_path / "thresholds.yaml"
    shutil.copyfile(REGISTRY, registry)
    labels = tmp_path / "manifest.json"
    labels.write_text('{"snapshot": "synthetic"}\n', encoding="utf-8")
    return {
        "registry": registry,
        "rows": write_rows(tmp_path / "rows.jsonl", synthetic_rows()),
        "labels": labels,
        "out": tmp_path / "thresholds-fitted.yaml",
    }


def run(workspace: dict[str, Path], *extra: str) -> int:
    return cli.main(
        [
            "fit",
            "--registry",
            str(workspace["registry"]),
            "--rows",
            str(workspace["rows"]),
            "--labels-manifest",
            str(workspace["labels"]),
            "--out",
            str(workspace["out"]),
            *extra,
        ]
    )


def test_same_inputs_give_identical_bytes(workspace, tmp_path):
    """Two fits of the same inputs, and a fit of the same rows in another order, write the same bytes."""
    first, second, shuffled = tmp_path / "a.yaml", tmp_path / "b.yaml", tmp_path / "c.yaml"
    write_fitted(fit(workspace["registry"], workspace["rows"], inputs={"labels_manifest": "x"}), first)
    write_fitted(fit(workspace["registry"], workspace["rows"], inputs={"labels_manifest": "x"}), second)
    rows = synthetic_rows()
    random.Random(9).shuffle(rows)
    reordered = write_rows(tmp_path / "shuffled.jsonl", rows)
    write_fitted(fit(workspace["registry"], reordered, inputs={"labels_manifest": "x"}), shuffled)
    assert first.read_bytes() == second.read_bytes() == shuffled.read_bytes()
    assert first.read_text(encoding="utf-8").startswith("# Written by `mailroom-dojo fit`")


def test_fitted_document_carries_each_class_and_its_signal(workspace):
    """Each class of the fitted id has a basis, its out-of-fold rates and its signal check."""
    doc = fit(workspace["registry"], workspace["rows"], inputs={})
    assert doc["schema"] == "mailroom.thresholds_fitted/v1"
    assert sorted(doc["fitted"]) == ["route.archive_cutoff"]
    assert doc["unfitted"] == ["route.judge_band"]
    classes = doc["fitted"]["route.archive_cutoff"]
    assert sorted(classes) == ["contract", "letter"]
    for fitted in classes.values():
        assert fitted["basis"] in {"fitted", "pooled", "review_all", "no_signal"}
        assert {"auroc", "auroc_lower", "positives", "negatives", "ceiling_breached"} <= set(fitted)
        assert fitted["unscorable"] > 0
    assert sorted(doc["sweep"]["route.archive_cutoff"]) == [
        "dollars_per_review",
        "missed_key_field",
        "wrong_archive",
    ]


def test_projections_per_million_documents(workspace):
    """Projected reviews are the out-of-fold review rate times a million, with its bound; spend likewise."""
    doc = fit(workspace["registry"], workspace["rows"], inputs={})
    classes = doc["fitted"]["route.archive_cutoff"]
    projected = doc["projections"]["route.archive_cutoff"]
    for name, fitted in classes.items():
        mine = projected["classes"][name]
        assert mine["reviews_per_million"] == pytest.approx(fitted["review_rate"] * 1_000_000)
        assert mine["reviews_per_million_upper"] == pytest.approx(fitted["review_rate_upper"] * 1_000_000)
        assert mine["spend_per_million_usd"] == pytest.approx(5_000)
    total = projected["total"]
    n = sum(fitted["n"] for fitted in classes.values())
    reviewed = sum(fitted["reviewed"] for fitted in classes.values())
    assert total["n"] == n
    assert total["reviews_per_million"] == pytest.approx(reviewed / n * 1_000_000)


@pytest.mark.parametrize("moved", ["registry", "rows", "labels_manifest"])
def test_check_names_the_moved_input(workspace, moved):
    """After a fit, changing one input makes --check name exactly that input."""
    assert run(workspace) == 0
    inputs = {"labels_manifest": "unchanged"}
    labels_hash = yaml.safe_load(workspace["out"].read_text(encoding="utf-8"))["inputs"]["labels_manifest"]
    inputs["labels_manifest"] = labels_hash
    assert check(workspace["out"], workspace["registry"], workspace["rows"], inputs=inputs) == []
    if moved == "registry":
        text = workspace["registry"].read_text(encoding="utf-8")
        workspace["registry"].write_text(text.replace("value: 20, provisional", "value: 25, provisional", 1))
    elif moved == "rows":
        rows = synthetic_rows()
        rows[0]["archive_wrong"] = not rows[0]["archive_wrong"]
        write_rows(workspace["rows"], rows)
    else:
        inputs["labels_manifest"] = "0" * 64
    assert check(workspace["out"], workspace["registry"], workspace["rows"], inputs=inputs) == [moved]


def test_check_without_a_fitted_file_names_it(workspace):
    """No fitted file is never current."""
    assert check(workspace["out"], workspace["registry"], workspace["rows"]) == ["fitted_file"]


def test_provisional_costs_are_marked_in_the_output(workspace):
    """Every provisional cost and method value the fit used is flagged and listed."""
    doc = fit(workspace["registry"], workspace["rows"], inputs={})
    assert all(entry["provisional"] for entry in doc["costs"].values())
    assert doc["method"]["min_documents"]["provisional"] is True
    assert doc["method"]["folds"]["provisional"] is False
    assert {"costs.wrong_archive", "method.min_documents", "policy.review_ceiling_share"} <= set(
        doc["provisional"]
    )


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"note": "x"}, "unknown or missing keys"),
        ({"label_tier": None}, "label_tier"),
        ({"score": "0.9"}, "score"),
        ({"archive_wrong": 1}, "archive_wrong"),
        ({"missed_key_fields": -1}, "missed_key_fields"),
    ],
    ids=["unknown-key", "tier-null", "score-text", "flag-number", "negative-missed"],
)
def test_unknown_key_in_rows_is_refused(tmp_path, change, message):
    """A row with an unknown key, or a value of the wrong type, is refused with its row number."""
    rows = synthetic_rows(4)
    rows[2] = {**rows[2], **change}
    with pytest.raises(ConfigError, match=message) as raised:
        read_fit_rows(write_rows(tmp_path / "rows.jsonl", rows))
    assert raised.value.context["row"] == 3


def test_missing_key_in_rows_is_refused(tmp_path):
    """A row without its label tier is refused, never read as gold."""
    rows = synthetic_rows(2)
    del rows[1]["label_tier"]
    with pytest.raises(ConfigError, match="missing") as raised:
        read_fit_rows(write_rows(tmp_path / "rows.jsonl", rows))
    assert raised.value.context["missing"] == ["label_tier"]


def test_silver_rows_are_refused(workspace):
    """The fit reads gold and ground truth only (ADR-0011): silver rows are refused, with their count."""
    rows = synthetic_rows()
    for index in (3, 7, 11):
        rows[index]["label_tier"] = "silver"
    write_rows(workspace["rows"], rows)
    with pytest.raises(ConfigError, match="gold and ground-truth") as raised:
        fit(workspace["registry"], workspace["rows"], inputs={})
    assert raised.value.context["silver_rows"] == 3


@pytest.mark.parametrize("split", ["test", "heldout", "calibration"])
def test_rows_outside_dev_are_refused(workspace, split):
    """The test split never feeds a fit and the held-out split is never read: only dev rows are fitted."""
    rows = synthetic_rows()
    rows[5]["split"] = split
    write_rows(workspace["rows"], rows)
    with pytest.raises(ConfigError, match="dev rows only") as raised:
        fit(workspace["registry"], workspace["rows"], inputs={})
    assert raised.value.context["rows_by_split"] == {split: 1}


def test_unregistered_decision_point_is_refused(workspace):
    """A row for a decision point the registry does not hold would be fitted with nowhere to go."""
    rows = synthetic_rows()
    rows[0]["decision_point"] = "route.unregistered"
    write_rows(workspace["rows"], rows)
    with pytest.raises(ConfigError, match="decision point"):
        fit(workspace["registry"], workspace["rows"], inputs={})


def test_cli_fit_then_check_passes(workspace, capsys):
    """`fit` writes the file, and `fit --check` on unchanged inputs says it is current."""
    assert run(workspace) == 0
    assert workspace["out"].is_file()
    assert run(workspace, "--check") == 0
    assert "current" in capsys.readouterr().out


def test_cli_check_fails_after_registry_edit(workspace, capsys):
    """Editing the registry after a fit makes `fit --check` exit 1 and name the registry."""
    assert run(workspace) == 0
    text = workspace["registry"].read_text(encoding="utf-8")
    workspace["registry"].write_text(text.replace("seed: {value: 42", "seed: {value: 43"), encoding="utf-8")
    capsys.readouterr()
    assert run(workspace, "--check") == 1
    assert capsys.readouterr().out.startswith("stale: registry moved")


def test_cli_bad_rows_exit_2(workspace, capsys):
    """A bad rows file is a clear error, exit 2, and no fitted file is written."""
    workspace["rows"].write_text('{"doc_id": "x"}\n', encoding="utf-8")
    assert run(workspace) == 2
    assert "error:" in capsys.readouterr().err
    assert not workspace["out"].exists()
