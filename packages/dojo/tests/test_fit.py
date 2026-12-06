"""The fit command: the fitted file, ``mailroom-dojo fit`` and ``fit --check`` (threshold method
plan, task 5, with the predecessor lessons' L3 additions). Every row here is synthetic."""

from __future__ import annotations

import ast
import dataclasses
import errno
import importlib.util
import json
import os
import random
import re
import shutil
import stat
from pathlib import Path

import pytest
import yaml

from dojo_testkit import REPOSITORY_ROOT, synthetic_band_rows, synthetic_rows, write_fit_splits, write_rows
from mailroom_common.errors import ConfigError
from mailroom_common.hashing import hash_obj
from mailroom_dojo import cli
from mailroom_dojo import fit as fit_module
from mailroom_dojo.fit import check, fit, read_fit_rows, rows_sha256, write_fitted
from mailroom_dojo.fit_report import render_report
from mailroom_dojo.statistics.calibration import clopper_pearson_upper

REGISTRY = REPOSITORY_ROOT / "config" / "thresholds.yaml"


@pytest.fixture
def workspace(tmp_path: Path) -> dict[str, Path]:
    """A copy of the committed registry, a synthetic rows file, split assignments putting every
    synthetic document (cutoff and judge band rows alike) in the fit split (calibration) and a
    labels manifest, all under tmp_path."""
    registry = tmp_path / "thresholds.yaml"
    shutil.copyfile(REGISTRY, registry)
    labels = tmp_path / "manifest.json"
    labels.write_text('{"snapshot": "synthetic"}\n', encoding="utf-8")
    return {
        "registry": registry,
        "rows": write_rows(tmp_path / "rows.jsonl", synthetic_rows()),
        "labels": labels,
        "splits": write_fit_splits(tmp_path / "assignments.jsonl", synthetic_rows() + synthetic_band_rows()),
        "out": tmp_path / "thresholds-fitted.yaml",
    }


def varied_spend(rows: list[dict]) -> list[dict]:
    """The rows with a spend that differs from row to row (0 to 0.006 USD)."""
    for index, item in enumerate(rows):
        item["spend_usd"] = 0.0001 * (index * 37 % 61)
    return rows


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
            "--splits",
            str(workspace["splits"]),
            "--out",
            str(workspace["out"]),
            *extra,
        ]
    )


@pytest.mark.parametrize("band", [False, True], ids=["cutoff", "cutoff-and-band"])
def test_same_inputs_give_identical_bytes(workspace, tmp_path, band):
    """Two fits of the same inputs, and a fit of the same rows in another order, write the same bytes,
    with or without judge band rows.

    Spend varies by row, so the seeded spend bootstrap must take the rows in a fixed order too.
    """
    first, second, shuffled = tmp_path / "a.yaml", tmp_path / "b.yaml", tmp_path / "c.yaml"
    rows = varied_spend(synthetic_rows() + (synthetic_band_rows() if band else []))
    write_rows(workspace["rows"], rows)
    write_fitted(
        fit(
            workspace["registry"],
            workspace["rows"],
            splits_path=workspace["splits"],
            inputs={"labels_manifest": "x"},
        ),
        first,
    )
    write_fitted(
        fit(
            workspace["registry"],
            workspace["rows"],
            splits_path=workspace["splits"],
            inputs={"labels_manifest": "x"},
        ),
        second,
    )
    random.Random(9).shuffle(rows)
    reordered = write_rows(tmp_path / "shuffled.jsonl", rows)
    write_fitted(
        fit(
            workspace["registry"], reordered, splits_path=workspace["splits"], inputs={"labels_manifest": "x"}
        ),
        shuffled,
    )
    assert first.read_bytes() == second.read_bytes() == shuffled.read_bytes()
    assert first.read_text(encoding="utf-8").startswith("# Written by `mailroom-dojo fit`")


def test_fitted_document_carries_each_class_and_its_signal(workspace):
    """Each class of the fitted id has a basis, its out-of-fold rates and its signal check."""
    doc = fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})
    assert sorted(doc["fitted"]) == ["route.archive_cutoff"]
    assert doc["unfitted"] == ["route.judge_band"]
    classes = doc["fitted"]["route.archive_cutoff"]
    assert sorted(classes) == ["contract", "letter"]
    for fitted in classes.values():
        assert fitted["basis"] in {"fitted", "pooled", "review_all", "no_signal"}
        assert {"auroc", "auroc_lower", "positives", "negatives", "ceiling_breached"} <= set(fitted)
        assert {"aurc", "aurc_optimal"} <= set(fitted)
        assert fitted["unscorable"] > 0
    assert sorted(doc["sweep"]["route.archive_cutoff"]) == [
        "dollars_per_review",
        "missed_key_field",
        "wrong_archive",
    ]


def test_fitted_schema_is_v3(workspace):
    """Guards the schema id: v3 since the fitted entries carry AURC (field risk routing design, stage 1)."""
    doc = fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})
    assert doc["schema"] == "mailroom.thresholds_fitted/v3" == fit_module.SCHEMA


def _oracle_aurc(rows: list[dict]) -> tuple[float, float]:
    """AURC and its optimum for "safe to archive", written out by hand: for each position the share
    of errors among the items scored at least as high as it (a tied group counts whole)."""
    safe = [(row["score"], not row["archive_wrong"] and row["missed_key_fields"] == 0) for row in rows]
    total = len(safe)
    risks = []
    for score, _ in safe:
        above = [item for item in safe if item[0] >= score]
        risks.append(sum(1 for _, ok in above if not ok) / len(above))
    right = sum(1 for _, ok in safe if ok)
    best = [max(0, k - right) / k for k in range(1, total + 1)]
    return sum(risks) / total, sum(best) / total


def test_fit_records_aurc_on_signal_rows(workspace):
    """Guards where AURC is measured: on the class's scorable rows, exactly as the signal check is
    (the unscorable rows are left out), with the "safe to archive" outcome; an independent hand
    oracle agrees. Mutation: computing it on every row turns this red."""
    doc = fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})
    rows = synthetic_rows()
    assert any(not row["scorable"] for row in rows)
    for name, fitted in doc["fitted"]["route.archive_cutoff"].items():
        own = [row for row in rows if row["doc_class"] == name and row["scorable"]]
        expected, optimal = _oracle_aurc(own)
        assert fitted["aurc"] == pytest.approx(expected, rel=1e-12)
        assert fitted["aurc_optimal"] == pytest.approx(optimal, rel=1e-12)
        assert fitted["aurc_optimal"] <= fitted["aurc"]


def test_fitted_document_names_the_label_tiers_its_numbers_rest_on(workspace):
    """Label-work rule (review 2, finding 13): the fitted file counts its rows per decision point,
    class and tier (gold, ground_truth), so every number in it says which tiers it rests on."""
    rows = synthetic_rows()
    doc = fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})
    expected = {
        name: {
            tier: sum(1 for item in rows if (item["doc_class"], item["label_tier"]) == (name, tier))
            for tier in ("gold", "ground_truth")
        }
        for name in ("contract", "letter")
    }
    assert doc["rows_by_tier"] == {"route.archive_cutoff": expected}
    assert all(count > 0 for counts in expected.values() for count in counts.values())


def test_projections_count_unscorable_documents(workspace):
    """Regression (fit review, finding 1): unscorable rows still pass the decision point and cost spend.

    Each is reviewed when its score is below its class's final cutoff (or the class has none),
    else archived; projected reviews are the scorable out-of-fold reviews plus those, over every
    row, with a Clopper-Pearson bound on that combined count; spend is over every row. One
    unscorable row per class sits exactly at the cutoff, and is archived (review 2, finding 8).
    """
    rows = synthetic_rows()
    for index, item in enumerate(rows):
        item["scorable"] = index % 5 != 0
        item["spend_usd"] = (0.004, 0.006)[index % 2]
    write_rows(workspace["rows"], rows)
    cutoffs = {
        name: item["cutoff"]
        for name, item in fit(
            workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={}
        )["fitted"]["route.archive_cutoff"].items()
    }
    assert None not in cutoffs.values()
    for name, cutoff in cutoffs.items():
        next(item for item in rows if item["doc_class"] == name and not item["scorable"])["score"] = cutoff
    write_rows(workspace["rows"], rows)
    doc = fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})
    classes = doc["fitted"]["route.archive_cutoff"]
    assert {
        name: item["cutoff"] for name, item in classes.items()
    } == cutoffs  # unscorable rows move no cutoff
    projected = doc["projections"]["route.archive_cutoff"]
    totals = {"documents": 0, "reviews": 0, "spend": 0.0}
    for name, fitted in classes.items():
        mine = [item for item in rows if item["doc_class"] == name]
        cutoff = fitted["cutoff"]
        unscorable_reviews = sum(
            1 for item in mine if not item["scorable"] and (cutoff is None or item["score"] < cutoff)
        )
        reviews = fitted["reviewed"] + unscorable_reviews
        spend = sum(item["spend_usd"] for item in mine)
        out = projected["classes"][name]
        assert out["documents"] == len(mine) == fitted["n"] + fitted["unscorable"]
        assert out["scorable_share"] == pytest.approx(fitted["n"] / len(mine))
        assert out["reviews_per_million"] == pytest.approx(reviews / len(mine) * 1_000_000)
        upper = clopper_pearson_upper(reviews, len(mine), confidence=0.95)
        assert out["reviews_per_million_upper"] == pytest.approx(upper * 1_000_000)
        assert out["spend_per_million_usd"] == pytest.approx(spend / len(mine) * 1_000_000)
        totals["documents"] += len(mine)
        totals["reviews"] += reviews
        totals["spend"] += spend
    total = projected["total"]
    assert total["documents"] == len(rows) == 160
    assert total["reviews_per_million"] == pytest.approx(totals["reviews"] / 160 * 1_000_000)
    assert total["spend_per_million_usd"] == pytest.approx(totals["spend"] / 160 * 1_000_000)


def test_projections_add_qa_spot_checks_to_human_reviews(workspace):
    """PR #67 adversarial review, finding 5: the desk spot-checks a share of the archives
    (``policy.desk.sample.rate``), so the human reviews a cutoff causes are the flagged reviews
    plus those spot checks. Each projection carries the spot checks per million (archived
    documents times the rate) and the human reviews per million, with an upper bound from the
    flagged reviews' bound (human reviews rise with flagged ones). The rate is read from the
    registry (0.1 here) and recorded under ``policy``."""
    set_registry_value(workspace["registry"], "desk.sample.rate", "0.1")
    doc = fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})
    assert doc["policy"]["desk.sample.rate"] == {"value": 0.1, "provisional": True}
    assert "policy.desk.sample.rate" in doc["provisional"]
    items = doc["projections"]["route.archive_cutoff"]
    for item in [*items["classes"].values(), items["total"]]:
        flagged = item["reviews_per_million"]
        assert 0 < flagged < 1_000_000
        assert item["spot_checks_per_million"] == pytest.approx((1_000_000 - flagged) * 0.1)
        assert item["human_reviews_per_million"] == pytest.approx(flagged + (1_000_000 - flagged) * 0.1)
        upper = item["reviews_per_million_upper"]
        assert item["human_reviews_per_million_upper"] == pytest.approx(upper + (1_000_000 - upper) * 0.1)


def test_a_cutoff_point_outside_the_human_review_points_has_no_human_reviews(workspace):
    """PR #67 adversarial review, finding 10: at a cutoff point whose documents below the cutoff go
    on to a next step (``route.judge_band`` fitted as one cutoff, as before the band: below it the
    judge decides), its projections carry no spot checks or human reviews, and the report calls
    that column documents below the cutoff, not reviews."""
    text = workspace["registry"].read_text(encoding="utf-8")
    workspace["registry"].write_text(
        text.replace(
            "route.judge_band: {per: subclass, fit: cost_min_band,",
            "route.judge_band: {per: class, fit: cost_min,",
        ),
        encoding="utf-8",
    )
    rows = synthetic_rows()
    write_rows(workspace["rows"], rows + [{**item, "decision_point": "route.judge_band"} for item in rows])
    doc = fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})
    assert "low" not in doc["fitted"]["route.judge_band"]["letter"]  # fitted as a cutoff
    assert doc["projections"]["route.archive_cutoff"]["human_review"] is True
    band = doc["projections"]["route.judge_band"]
    assert band["human_review"] is False
    for item in [*band["classes"].values(), band["total"]]:
        assert item["reviews_per_million"] is not None
        assert item["spot_checks_per_million"] is None
        assert item["human_reviews_per_million"] is item["human_reviews_per_million_upper"] is None
    report = render_report(doc)
    archive = report.split("## `route.archive_cutoff`")[1].split("\n## ")[0]
    judge = report.split("## `route.judge_band`")[1].split("\n## ")[0]
    assert "Flagged reviews per million (no spot checks)" in archive
    assert "| Documents below the cutoff per million (not human reviews) | Model spend" in judge
    assert "Flagged reviews" not in judge and "Human reviews" not in judge


def test_spend_per_million_carries_a_seeded_bootstrap_upper_bound(workspace):
    """Spend per million has a percentile-bootstrap upper bound on the mean spend per document,
    seeded from ``method.seed``: at or above the mean, equal to it when spend never varies, and
    moved by the seed."""
    rows = varied_spend(synthetic_rows())
    write_rows(workspace["rows"], rows)
    doc = fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})
    assert doc["method"]["spend_bootstrap_resamples"]["value"] > 0
    items = doc["projections"]["route.archive_cutoff"]
    for item in [*items["classes"].values(), items["total"]]:
        assert item["spend_per_million_usd_upper"] > item["spend_per_million_usd"]
        assert item["spend_per_million_usd_upper"] < 0.006 * 1_000_000
    text = workspace["registry"].read_text(encoding="utf-8")
    workspace["registry"].write_text(text.replace("seed: {value: 42", "seed: {value: 43"), encoding="utf-8")
    reseeded = fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})[
        "projections"
    ]["route.archive_cutoff"]
    assert reseeded["total"]["spend_per_million_usd_upper"] != items["total"]["spend_per_million_usd_upper"]
    for item in rows:
        item["spend_usd"] = 0.005
    write_rows(workspace["rows"], rows)
    flat = fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})[
        "projections"
    ]["route.archive_cutoff"]["total"]
    assert flat["spend_per_million_usd_upper"] == pytest.approx(flat["spend_per_million_usd"])


def test_a_binding_ceiling_is_listed_with_what_it_cost(workspace):
    """A tight ceiling that moves a cutoff is listed in ``ceiling_binding`` with its extra wrong archives."""
    text = workspace["registry"].read_text(encoding="utf-8")
    tight = text.replace(
        "review_ceiling_share:\n    {value: 1.0,", "review_ceiling_share:\n    {value: 0.05,"
    )
    assert tight != text
    workspace["registry"].write_text(tight, encoding="utf-8")
    doc = fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})
    classes = doc["fitted"]["route.archive_cutoff"]
    expected = [
        {
            "id": "route.archive_cutoff",
            "class": name,
            "extra_wrong": fitted["ceiling_extra_wrong"],
            "extra_mean_cost": fitted["ceiling_extra_mean_cost"],
        }
        for name, fitted in sorted(classes.items())
        if fitted["ceiling_binds"]
    ]
    assert expected and doc["ceiling_binding"] == expected
    assert all(item["extra_mean_cost"] > 0 for item in expected)


@pytest.mark.parametrize("moved", ["registry", "rows", "tier", "splits", "labels_manifest"])
def test_check_names_the_moved_input(workspace, moved):
    """After a fit, changing one input makes --check name exactly that input."""
    assert run(workspace) == 0
    inputs = {"labels_manifest": "unchanged"}
    labels_hash = yaml.safe_load(workspace["out"].read_text(encoding="utf-8"))["inputs"]["labels_manifest"]
    inputs["labels_manifest"] = labels_hash
    assert (
        check(
            workspace["out"],
            workspace["registry"],
            workspace["rows"],
            splits_path=workspace["splits"],
            inputs=inputs,
        )
        == []
    )
    if moved == "registry":
        text = workspace["registry"].read_text(encoding="utf-8")
        workspace["registry"].write_text(text.replace("value: 20, provisional", "value: 25, provisional", 1))
    elif moved in ("rows", "tier"):
        rows = synthetic_rows()
        if moved == "rows":
            rows[0]["archive_wrong"] = not rows[0]["archive_wrong"]
        else:  # a row promoted from ground truth to gold moves the rows hash too
            rows[0]["label_tier"] = "gold" if rows[0]["label_tier"] == "ground_truth" else "ground_truth"
        write_rows(workspace["rows"], rows)
    elif moved == "splits":  # a retired list added beside the assignments moves the splits hash
        (workspace["splits"].parent / "pool-retired.ids").write_text("unrelated\n", encoding="utf-8")
    else:
        inputs["labels_manifest"] = "0" * 64
    expected = "rows" if moved == "tier" else moved
    assert check(
        workspace["out"],
        workspace["registry"],
        workspace["rows"],
        splits_path=workspace["splits"],
        inputs=inputs,
    ) == [expected]


CODE_PACKAGES = ("mailroom_dojo", "mailroom_common")


def module_path(module: str) -> Path | None:
    """The source file of a workspace module, or None for a package, a name inside a module, or
    anything outside the workspace packages (package ``__init__`` files only re-export)."""
    if module.split(".")[0] not in CODE_PACKAGES:
        return None
    try:
        spec = importlib.util.find_spec(module)
    except ModuleNotFoundError:  # ``module.name``: a function or class, not a module
        return None
    if spec is None or spec.origin is None or spec.origin.endswith("__init__.py"):
        return None
    return Path(spec.origin)


def modules_the_fit_imports() -> set[str]:
    """Every workspace module reachable from ``mailroom_dojo.fit`` through its imports, as
    ``<package>/<path>`` (the form ``CODE_FILES`` uses), read from the source with ``ast``."""
    found: set[str] = set()
    todo = ["mailroom_dojo.fit"]
    while todo:
        module = todo.pop()
        path = module_path(module)
        top = module.split(".")[0]
        name = f"{top}/{path.relative_to(fit_module.CODE_ROOTS[top]).as_posix()}"
        if name in found:
            continue
        found.add(name)
        package = module.rpartition(".")[0]
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                base = importlib.util.resolve_name("." * node.level + (node.module or ""), package)
                candidates = [base, *(f"{base}.{alias.name}" for alias in node.names)]
            elif isinstance(node, ast.Import):
                candidates = [alias.name for alias in node.names]
            else:
                continue
            todo += [candidate for candidate in candidates if module_path(candidate) is not None]
    return found


def test_code_hash_covers_the_modules_that_decide_the_fit():
    """Regression (fit review 2, finding 2): CODE_FILES left out bootstrap.py (the spend bound),
    _checks.py and the mailroom_common modules, so a change there left a fitted file "current".

    Every workspace module the fit reaches through its imports must be hashed.
    """
    reached = modules_the_fit_imports()
    assert {"mailroom_dojo/statistics/bootstrap.py", "mailroom_common/hashing.py"} <= reached
    assert sorted(reached - set(fit_module.CODE_FILES)) == []


@pytest.mark.parametrize("changed", fit_module.CODE_FILES)
def test_a_change_to_any_fit_module_makes_check_name_the_code(workspace, tmp_path, monkeypatch, changed):
    """A byte change to any CODE_FILES module (in a scratch copy) changes code_sha256; --check names it."""
    assert run(workspace) == 0
    labels = {
        "labels_manifest": yaml.safe_load(workspace["out"].read_text(encoding="utf-8"))["inputs"][
            "labels_manifest"
        ]
    }
    copy = tmp_path / "code"
    for name in fit_module.CODE_FILES:
        package, relative = name.split("/", 1)
        (copy / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(fit_module.CODE_ROOTS[package] / relative, copy / name)
    original = fit_module.code_sha256()
    monkeypatch.setattr(
        fit_module, "CODE_ROOTS", {package: copy / package for package in fit_module.CODE_ROOTS}
    )
    assert fit_module.code_sha256() == original
    assert (
        check(
            workspace["out"],
            workspace["registry"],
            workspace["rows"],
            splits_path=workspace["splits"],
            inputs=labels,
        )
        == []
    )
    with (copy / changed).open("a", encoding="utf-8") as stream:
        stream.write("\n# changed\n")
    assert fit_module.code_sha256() != original
    assert check(
        workspace["out"],
        workspace["registry"],
        workspace["rows"],
        splits_path=workspace["splits"],
        inputs=labels,
    ) == ["code"]


@pytest.mark.parametrize("name", ["registry", "rows", "splits", "code"])
@pytest.mark.parametrize("entry", ["fit", "check"])
def test_a_caller_hash_may_not_take_an_input_name_the_fit_computes(workspace, entry, name):
    """``fit`` and ``check`` alike refuse a caller hash named like one of their own inputs.
    Regression (PR #67 bot review): ``check`` let a caller pass the recorded ``registry`` hash,
    which replaced the fresh one, so an edited registry read as current."""
    doc = fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})
    write_fitted(doc, workspace["out"])
    paths = (workspace["registry"], workspace["rows"])
    with pytest.raises(ConfigError, match="these input names are the fit's own"):
        if entry == "fit":
            fit(*paths, splits_path=workspace["splits"], inputs={name: doc["inputs"][name]})
        else:
            check(
                workspace["out"], *paths, splits_path=workspace["splits"], inputs={name: doc["inputs"][name]}
            )


def test_check_without_a_fitted_file_names_it(workspace):
    """No fitted file is never current."""
    assert check(
        workspace["out"], workspace["registry"], workspace["rows"], splits_path=workspace["splits"]
    ) == ["fitted_file"]


def test_provisional_costs_are_marked_in_the_output(workspace):
    """Every provisional cost and method value the fit used is flagged and listed."""
    doc = fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})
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


@pytest.mark.parametrize("field", ["score", "spend_usd", "missed_key_fields"])
def test_cli_refuses_an_integer_too_large_for_a_float(workspace, capsys, field):
    """Regression (fit review, finding 3): a JSON integer past the float range was a raw OverflowError."""
    rows = synthetic_rows()
    rows[4][field] = 10**400
    write_rows(workspace["rows"], rows)
    assert run(workspace) == 2
    err = capsys.readouterr().err
    assert f"{field} must be a finite number" in err and "row=5" in err


def test_cli_refuses_an_integer_score_a_float_cannot_hold(workspace, capsys):
    """Regression (PR #67 review): an integer score past 2**53 became a cutoff that merged it with
    its neighbour; refused with its row number. 2**53 itself is exact and still read."""
    rows = synthetic_rows()
    rows[4]["score"] = 2**53 + 1
    write_rows(workspace["rows"], rows)
    assert run(workspace) == 2
    err = capsys.readouterr().err
    assert "score must be a number a float holds exactly" in err and "row=5" in err
    rows[4]["score"] = 2**53
    assert read_fit_rows(write_rows(workspace["rows"], rows))[4].score == 2**53


def test_cli_refuses_a_document_twice_at_one_decision_point(workspace, capsys):
    """Regression (fit review, finding 3): a repeated doc_id at one decision point was a raw ValueError."""
    rows = synthetic_rows()
    rows[7]["doc_id"] = rows[2]["doc_id"]
    write_rows(workspace["rows"], rows)
    assert run(workspace) == 2
    err = capsys.readouterr().err
    assert "more than one row" in err and "row=8" in err and "first_row=3" in err


@pytest.mark.parametrize("field", ["doc_class", "split", "decision_point"])
@pytest.mark.parametrize(
    "value", ["x | injected", "letter\n# Heading", "Letter", ""], ids=["pipe", "newline", "upper", "empty"]
)
def test_class_split_and_decision_point_must_be_tokens(tmp_path, field, value):
    """Regression (fit review, finding 5; review 2, finding 7): free text in doc_class, split or
    decision_point reached the report's tables or an error message."""
    rows = synthetic_rows(4)
    rows[1][field] = value
    with pytest.raises(ConfigError, match=field) as raised:
        read_fit_rows(write_rows(tmp_path / "rows.jsonl", rows))
    assert raised.value.context["row"] == 2


def test_unknown_keys_are_named_only_when_they_are_tokens(tmp_path):
    """Regression (fit review 2, finding 7): an unknown key is raw input; the error names token keys
    and only counts the others, so free text never reaches the message."""
    rows = synthetic_rows(4)
    rows[1] = {**rows[1], "note": 1, "Raw Key | x": 2}
    with pytest.raises(ConfigError, match="unknown or missing keys") as raised:
        read_fit_rows(write_rows(tmp_path / "rows.jsonl", rows))
    assert raised.value.context["unknown"] == ["note"]
    assert raised.value.context["unknown_not_tokens"] == 1
    assert "Raw Key" not in str(raised.value)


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
        fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})
    assert raised.value.context["silver_rows"] == 3


@pytest.mark.parametrize("split", ["test", "heldout", "dev", "pool"])
def test_rows_outside_the_fit_split_are_refused(workspace, split):
    """Only calibration rows are fitted (owner ruling Q3, 2026-12-04): a row whose split field is
    dev, pool, test or held-out is refused, with the count."""
    rows = synthetic_rows()
    rows[5]["split"] = split
    write_rows(workspace["rows"], rows)
    with pytest.raises(ConfigError, match="calibration rows only") as raised:
        fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})
    assert raised.value.context["rows_by_split"] == {split: 1}


COMMITTED_SPLITS = REPOSITORY_ROOT / cli.DEFAULT_SPLITS


def committed_ids(set_name: str) -> list[str]:
    """The committed split assignments' document ids in one set, sorted (read at run time)."""
    rows = [json.loads(line) for line in COMMITTED_SPLITS.read_text(encoding="utf-8").splitlines()]
    return sorted(item["id"] for item in rows if item["set"] == set_name)


@pytest.mark.parametrize(
    "case", ["heldout-in-committed-splits", "dev-in-committed-splits", "absent", "retired"]
)
def test_a_document_the_split_assignments_do_not_put_in_calibration_is_refused(
    workspace, capsys, monkeypatch, case
):
    """Regression (PR #67 adversarial review, finding 3): a row's own ``split`` was trusted, so a
    held-out document labelled with the fit split was fitted. Each row's document is checked against the split
    assignments: one they put in another set, leave out or list as retired is refused, exit 2,
    naming the row number and never the document id. The held-out case uses the committed
    assignments through the default ``--splits``, with every other row a committed calibration
    document; the dev case guards the owner ruling (Q3) that the fit reads calibration, never dev."""
    rows = synthetic_rows()
    splits = rows
    if case.endswith("-in-committed-splits"):
        for item, doc_id in zip(rows, committed_ids("calibration"), strict=False):
            item["doc_id"] = doc_id
        rows[5]["doc_id"] = committed_ids(case.removesuffix("-in-committed-splits"))[0]
        monkeypatch.chdir(REPOSITORY_ROOT)
    elif case == "absent":
        splits = rows[:5] + rows[6:]
    else:
        (workspace["splits"].parent / "heldout-retired.ids").write_text(
            "# synthetic\n" + rows[5]["doc_id"] + "\n", encoding="utf-8"
        )
    write_rows(workspace["rows"], rows)
    write_fit_splits(workspace["splits"], splits)
    arguments = ["fit", "--registry", str(workspace["registry"]), "--rows", str(workspace["rows"])]
    arguments += ["--out", str(workspace["out"])]
    if not case.endswith("-in-committed-splits"):
        arguments += ["--splits", str(workspace["splits"])]
    assert cli.main(arguments) == 2
    err = capsys.readouterr().err
    assert "split assignments put in calibration only" in err and "row=6" in err
    expected = {
        "heldout-in-committed-splits": "rows_by_assigned_set={'heldout': 1}",
        "dev-in-committed-splits": "rows_by_assigned_set={'dev': 1}",
        "absent": "absent_rows=1",
        "retired": "retired_rows=1",
    }[case]
    assert expected in err
    assert rows[5]["doc_id"] not in err
    assert not workspace["out"].exists()


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("[]", "needs a string id"),
        ('{"set": "dev"}', "needs a string id"),
        ('{"id": "doc-0000", "set": "Dev Set"}', "set must be a token"),
        ('{"id": "doc-0001", "set": "dev"}', "more than one split assignment"),
    ],
    ids=["not-an-object", "no-id", "set-not-a-token", "id-twice"],
)
def test_a_malformed_split_assignments_row_is_refused(workspace, line, message):
    """The split assignments are parsed strictly: a row that is not an object with a string id and
    a token set, or an id given twice, is refused naming the file's row number (the second row)."""
    workspace["splits"].write_text('{"id": "doc-0001", "set": "dev"}\n' + line + "\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=message) as raised:
        fit_module.read_splits(workspace["splits"])
    assert raised.value.context["row"] == 2


def test_unregistered_decision_point_is_refused(workspace):
    """A row for a decision point the registry does not hold would be fitted with nowhere to go."""
    rows = synthetic_rows()
    rows[0]["decision_point"] = "route.unregistered"
    write_rows(workspace["rows"], rows)
    with pytest.raises(ConfigError, match="decision point"):
        fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})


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


def test_cli_check_fails_after_a_hand_edit_of_the_fitted_file(workspace, capsys):
    """Regression (PR #67 adversarial review, finding 7): ``--check`` compared only the input
    hashes, so a cutoff edited by hand in the fitted file passed as current. The file records the
    sha256 of its own body (``body_sha256``); an edit makes ``--check`` exit 1 and say so."""
    assert run(workspace) == 0
    text = workspace["out"].read_text(encoding="utf-8")
    assert "body_sha256: " in text
    edited, count = re.subn(r"cutoff: [0-9.]+", "cutoff: 0.01", text, count=1)
    assert count == 1 and edited != text
    workspace["out"].write_text(edited, encoding="utf-8")
    capsys.readouterr()
    assert run(workspace, "--check") == 1
    assert capsys.readouterr().out.startswith(f"edited: {workspace['out']} is not the file the fit wrote")
    labels = {"labels_manifest": yaml.safe_load(text)["inputs"]["labels_manifest"]}
    arguments = (workspace["out"], workspace["registry"], workspace["rows"])
    assert check(*arguments, splits_path=workspace["splits"], inputs=labels) == ["fitted_body"]
    # An edit JSON cannot hash (a YAML date) is an edit too, not a crash.
    workspace["out"].write_text(text.replace("unfitted:", "edited_on: 2026-12-04\nunfitted:", 1))
    assert check(*arguments, splits_path=workspace["splits"], inputs=labels) == ["fitted_body"]


def test_cli_bad_rows_exit_2(workspace, capsys):
    """A bad rows file is a clear error, exit 2, and no fitted file is written."""
    workspace["rows"].write_text('{"doc_id": "x"}\n', encoding="utf-8")
    assert run(workspace) == 2
    assert "error:" in capsys.readouterr().err
    assert not workspace["out"].exists()


def test_fitted_file_and_report_are_synced_before_the_rename(workspace, tmp_path, monkeypatch):
    """Crash safety (fit review, finding 7): each file's bytes reach the disk before it replaces the old one.

    The fitted file and the ``--report`` file both go through the atomic write: a temporary file,
    flushed and fsynced, then ``os.replace``, then the folder fsynced (review 2, finding 8); a
    replace that fails leaves the old file and no temporary file behind.
    """
    events: list[tuple[str, int]] = []
    real_fsync, real_replace = os.fsync, os.replace
    folder = tmp_path.stat().st_ino

    def fsync(descriptor):
        events.append(("fsync", os.fstat(descriptor).st_ino))
        return real_fsync(descriptor)

    def replace(source, target):
        events.append((f"replace {Path(target).name}", os.stat(source).st_ino))
        return real_replace(source, target)

    monkeypatch.setattr(os, "fsync", fsync)
    monkeypatch.setattr(os, "replace", replace)
    report = tmp_path / "report.md"
    assert run(workspace, "--report", str(report)) == 0
    replaces = [i for i, (event, _) in enumerate(events) if event.startswith("replace ")]
    for name in (workspace["out"].name, report.name):
        [(index, inode)] = [(i, ino) for i, (event, ino) in enumerate(events) if event == f"replace {name}"]
        assert ("fsync", inode) in events[:index], f"{name} was renamed before its bytes were synced"
        # The folder sync belongs to this rename: before the next one (PR #67 bot review: the
        # report's later folder sync hid a missing one after the fitted file's rename).
        following = [i for i in replaces if i > index]
        window = events[index + 1 : following[0] if following else len(events)]
        assert ("fsync", folder) in window, f"the folder was not synced after renaming {name}"

    report.write_text("old report\n", encoding="utf-8")
    fitted_before = workspace["out"].read_bytes()

    def refuse(source, target):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", refuse)
    assert run(workspace, "--report", str(report)) == 2
    assert workspace["out"].read_bytes() == fitted_before
    assert report.read_text(encoding="utf-8") == "old report\n"
    assert not [path.name for path in tmp_path.iterdir() if path.name.endswith(".tmp")]


@pytest.mark.parametrize(
    ("written", "clash"),
    [
        ("--report", "--out"),
        *[
            (flag, source)
            for flag in ("--out", "--report")
            for source in ("--rows", "--registry", "--labels-manifest", "--splits")
        ],
        ("--out", "retired list"),
    ],
)
def test_cli_refuses_an_output_at_another_file_it_names(workspace, capsys, written, clash):
    """Regression (PR #67 reviews): --report at the --out path overwrote the fitted file, and --out
    or --report at an input (the rows, the registry, the labels manifest, the split assignments or
    a retired list beside them) overwrote that input. Each is refused, exit 2, before anything is
    written, however the path is spelled (here through its parent folder)."""
    retired = workspace["splits"].parent / "heldout-retired.ids"
    retired.write_text("# none\n", encoding="utf-8")
    paths = {
        "--out": workspace["out"],
        "--rows": workspace["rows"],
        "--registry": workspace["registry"],
        "--labels-manifest": workspace["labels"],
        "--splits": workspace["splits"],
        "retired list": retired,
    }
    target = paths[clash]
    spelled = target.parent / ".." / target.parent.name / target.name
    before = {name: path.read_bytes() for name, path in paths.items() if path.exists()}
    extra = ["--report", str(spelled)] if written == "--report" else []
    if written == "--out":
        workspace = {**workspace, "out": spelled}
    assert run(workspace, *extra) == 2
    err = capsys.readouterr().err
    assert f"{written} names the same file as {clash}" in err
    assert {name: path.read_bytes() for name, path in paths.items() if path.exists()} == before
    assert not paths["--out"].exists()


def test_a_registry_edited_while_it_is_read_is_refused(workspace, monkeypatch):
    """Regression (PR #67 review): the registry was parsed, then hashed from a second read, so an
    edit in between paired the old settings with the new hash and `--check` called it current."""
    real_load = fit_module.load_registry

    def load_then_edit(path):
        registry = real_load(path)
        with Path(path).open("a", encoding="utf-8") as handle:
            handle.write("# edited while the fit ran\n")
        return registry

    monkeypatch.setattr(fit_module, "load_registry", load_then_edit)
    with pytest.raises(ConfigError, match="the registry changed while the fit read it"):
        fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})


def test_split_files_edited_while_they_are_read_are_refused(workspace, monkeypatch):
    """Regression (PR #67 bot review): as for the registry, a split file edited while the check
    reads it is refused, so the recorded hash always names the files the check read."""
    real_read = fit_module.read_splits

    def read_then_retire(path):
        read = real_read(path)
        (Path(path).parent / "calibration-retired.ids").write_text("retired\n", encoding="utf-8")
        return read

    monkeypatch.setattr(fit_module, "read_splits", read_then_retire)
    with pytest.raises(ConfigError, match="the split files changed while the fit read them"):
        fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})


def test_the_splits_hash_is_that_of_the_files_the_rows_were_checked_against(workspace, monkeypatch):
    """Regression (PR #67 bot review): the split files were read for the check, then hashed again
    after the fit, so a document retired in between was in the recorded hash although the fit had
    read it, and `--check` called the file current. The hash recorded is that of the files the
    check read, so the later retirement makes `--check` name ``splits``."""
    real_cross_fit = fit_module.cross_fit_by_class
    retired = workspace["splits"].parent / "calibration-retired.ids"

    def retire_then_fit(rows, *args, **kwargs):
        retired.write_text(f"{rows[0].doc_id}\n", encoding="utf-8")
        return real_cross_fit(rows, *args, **kwargs)

    monkeypatch.setattr(fit_module, "cross_fit_by_class", retire_then_fit)
    doc = fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})
    write_fitted(doc, workspace["out"])
    moved = check(workspace["out"], workspace["registry"], workspace["rows"], splits_path=workspace["splits"])
    assert moved == ["splits"]


def set_registry_value(registry: Path, key: str, value: str) -> None:
    """Set one registry entry's ``value`` in the copied registry's text (inline or wrapped form)."""
    text = registry.read_text(encoding="utf-8")
    pattern = rf"(\b{re.escape(key)}:\s*(?:\{{value: |\n\s*value: ))[^,\n]+"
    changed, count = re.subn(pattern, rf"\g<1>{value}", text, count=1)
    assert count == 1, key
    registry.write_text(changed, encoding="utf-8")


@pytest.mark.parametrize(
    ("entry_id", "value"),
    [
        ("policy.review_ceiling_share", "1.5"),
        ("policy.review_ceiling_share", "-0.1"),
        ("method.folds", "1"),
        ("method.confidence", "1.0"),
        ("method.confidence", "0.49"),  # PR #67 bot review: a level below 0.5 lifts the AUROC bound
        ("method.min_documents", "-1"),
        ("method.signal_min_auroc_lower", "1.5"),
        ("method.spend_bootstrap_resamples", "100001"),  # PR #67 review: one mean per draw is held
        ("costs.wrong_archive", "-1"),
        ("costs.missed_key_field", "-0.5"),
        ("costs.dollars_per_review", "0"),
        ("policy.desk.sample.rate", "1.5"),
        ("policy.desk.sample.rate", "-0.1"),
    ],
    ids=lambda item: str(item),
)
def test_cli_refuses_a_registry_value_outside_its_domain(workspace, capsys, entry_id, value):
    """Regression (fit review 2, finding 1): an out-of-range registry value escaped as a raw ValueError.

    Each is now a ConfigError naming the registry entry, exit 2, and no fitted file is written.
    """
    set_registry_value(workspace["registry"], entry_id.split(".", 1)[1], value)
    assert run(workspace) == 2
    err = capsys.readouterr().err
    assert err.startswith("error: ") and f"entry='{entry_id}'" in err
    assert not workspace["out"].exists()


def test_cli_refuses_a_negative_sweep_value(workspace, capsys):
    """A provisional cost's sweep value is fitted too, so it has the cost's own domain."""
    text = workspace["registry"].read_text(encoding="utf-8")
    workspace["registry"].write_text(text.replace("sweep: [5, 10,", "sweep: [-5, 10,", 1), encoding="utf-8")
    assert run(workspace) == 2
    assert "entry='costs.wrong_archive'" in capsys.readouterr().err


def test_cli_refuses_a_document_id_that_is_not_utf8_text(workspace, capsys):
    """Regression (fit review 2, finding 1): a lone surrogate in doc_id escaped from the rows hash
    as a raw UnicodeEncodeError; it is refused with its row number, and the id is not echoed."""
    rows = synthetic_rows()
    rows[3]["doc_id"] = "doc-\ud800"
    write_rows(workspace["rows"], rows)
    assert run(workspace) == 2
    err = capsys.readouterr().err
    assert "doc_id must be UTF-8 text" in err and "row=4" in err
    assert "ud800" not in err


def test_cli_refuses_a_row_nested_too_deeply(workspace, capsys):
    """Regression (fit review 2, finding 1): deep nesting escaped from the JSON parser as a raw
    RecursionError; it is refused with its row number."""
    lines = workspace["rows"].read_text(encoding="utf-8").splitlines(keepends=True)
    lines.insert(2, "[" * 100_000 + "]" * 100_000 + "\n")
    workspace["rows"].write_text("".join(lines), encoding="utf-8")
    assert run(workspace) == 2
    err = capsys.readouterr().err
    assert "nested too deeply" in err and "row=3" in err


@pytest.mark.parametrize(
    ("error", "message"),
    [
        pytest.param(
            ValueError("raw input text"), "error: an input value is outside its domain\n", id="ValueError"
        ),
        pytest.param(
            OverflowError("raw input text"),
            "error: an input number is too large to compute with\n",
            id="OverflowError",
        ),
        pytest.param(
            RecursionError("raw input text"),
            "error: an input is nested too deeply to read\n",
            id="RecursionError",
        ),
        pytest.param(
            UnicodeEncodeError("utf-8", "raw input text", 0, 1, "surrogates not allowed"),
            "error: an input holds text that is not valid UTF-8\n",
            id="UnicodeEncodeError",
        ),
    ],
)
def test_cli_turns_an_unexpected_input_error_into_exit_2(workspace, capsys, monkeypatch, error, message):
    """The CLI promises exit 2 with a message for a bad input: an input error no check caught is
    still exit 2, named by its kind (PR #67 bot review: each kind's own message is asserted), and
    never echoes the raw input text."""

    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(fit_module, "fit", fail)
    assert run(workspace) == 2
    err = capsys.readouterr().err
    assert err == message and "raw input text" not in err


@pytest.mark.parametrize("rows_at_max", [1, 160], ids=["one-row", "every-row"])
def test_spend_too_large_for_the_projections_is_refused(workspace, rows_at_max):
    """Regression (fit review 2, finding 6): spend near the float maximum gave ``.inf`` projections
    (one row) or a raw OverflowError from the total (every row); both are a ConfigError naming
    the decision point, so no fitted file carries a non-finite number."""
    rows = synthetic_rows()
    for item in rows[:rows_at_max]:
        item["spend_usd"] = 1e308
    write_rows(workspace["rows"], rows)
    with pytest.raises(ConfigError, match="not finite") as raised:
        fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})
    assert raised.value.context["decision_point"] == "route.archive_cutoff"


def test_judge_spend_too_large_for_the_projections_is_refused(band_workspace):
    """A judge spend near the float maximum is refused like a pipeline spend, and the message
    names judge_spend_usd among the inputs that can be too large. A review priced as high keeps
    each judge call at 0.1 review units, so the judge is still used and its spend summed."""
    set_registry_value(band_workspace["registry"], "dollars_per_review", "1.0e+308")
    rows = synthetic_band_rows()
    for item in rows:
        item["judge_spend_usd"] = 1e307
    write_rows(band_workspace["rows"], synthetic_rows() + rows)
    with pytest.raises(ConfigError, match="judge_spend_usd") as raised:
        fit(
            band_workspace["registry"],
            band_workspace["rows"],
            splits_path=band_workspace["splits"],
            inputs={},
        )
    assert raised.value.context["decision_point"] == "route.judge_band"


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
def test_atomic_write_keeps_the_old_mode_or_gives_0644(tmp_path):
    """Regression (fit review 2, finding 5): the temporary file's 0600 mode replaced the fitted
    file's, so a file others could read became private. A new file gets 0644; a rewrite keeps
    the old file's mode."""
    fresh = tmp_path / "fresh.yaml"
    fit_module.write_text_atomic("a\n", fresh)
    assert stat.S_IMODE(fresh.stat().st_mode) == 0o644
    kept = tmp_path / "kept.yaml"
    kept.write_text("old\n", encoding="utf-8")
    kept.chmod(0o640)
    fit_module.write_text_atomic("new\n", kept)
    assert stat.S_IMODE(kept.stat().st_mode) == 0o640
    assert kept.read_text(encoding="utf-8") == "new\n"


@pytest.mark.skipif(not Path("/proc/self/fd").is_dir(), reason="counts open descriptors in /proc")
def test_a_failure_setting_the_mode_closes_the_temporary_file(tmp_path, monkeypatch):
    """Regression (PR #67 bot review): the mode was set before ``os.fdopen`` owned the descriptor
    from ``mkstemp``, so a failure there leaked it. The old file and no temporary file are left,
    and no descriptor stays open."""
    target = tmp_path / "kept.yaml"
    target.write_text("old\n", encoding="utf-8")

    def refuse(*args, **kwargs):
        raise OSError("mode not supported")

    monkeypatch.setattr(os, "chmod", refuse)
    monkeypatch.setattr(os, "fchmod", refuse)
    open_before = len(os.listdir("/proc/self/fd"))
    with pytest.raises(OSError, match="mode not supported"):
        fit_module.write_text_atomic("new\n", target)
    assert len(os.listdir("/proc/self/fd")) == open_before
    assert target.read_text(encoding="utf-8") == "old\n"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["kept.yaml"]


@pytest.mark.skipif(not hasattr(os, "O_DIRECTORY"), reason="a platform that can open a folder to sync it")
def test_a_folder_that_cannot_be_opened_for_sync_is_an_error(tmp_path, monkeypatch):
    """Regression (PR #67 bot review): any error opening the folder for its sync was read as a
    platform that cannot sync folders, so an I/O error reported a durable write. It is raised; the
    rename has happened, so the file already holds the new text."""
    target = tmp_path / "fitted.yaml"
    real_open = os.open

    def fail_on_the_folder(path, flags, *args, **kwargs):
        if Path(path) == tmp_path:
            raise OSError(errno.EIO, "input/output error")
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", fail_on_the_folder)
    with pytest.raises(OSError, match="input/output error"):
        fit_module.write_text_atomic("new\n", target)
    assert target.read_text(encoding="utf-8") == "new\n"


def test_a_report_that_fails_to_render_leaves_the_fitted_file_untouched(workspace, tmp_path, monkeypatch):
    """Regression (fit review 2, finding 11): the fitted file was written before the report was
    rendered, so a report failure left a new fitted file beside an old report. Both are rendered
    first; a failure writes neither."""
    assert run(workspace) == 0
    before = workspace["out"].read_bytes()
    text = workspace["registry"].read_text(encoding="utf-8")
    workspace["registry"].write_text(text.replace("seed: {value: 42", "seed: {value: 43"), encoding="utf-8")

    def fail(doc):
        raise ValueError("the report could not be rendered")

    monkeypatch.setattr(cli, "render_report", fail)
    report = tmp_path / "report.md"
    assert run(workspace, "--report", str(report)) == 2
    assert workspace["out"].read_bytes() == before
    assert not report.exists()


# The judge band (judge band design, 2026-12-04).


@pytest.fixture
def band_workspace(workspace) -> dict[str, Path]:
    """The workspace with judge band rows beside the cutoff rows, and the judge's quality bar at 1
    (never binding) so the synthetic bands keep their judge step."""
    write_rows(workspace["rows"], synthetic_rows() + synthetic_band_rows())
    set_registry_value(workspace["registry"], "judge_max_miss_rate_upper", "1.0")
    return workspace


def test_band_point_fits_each_class_and_subclass(band_workspace):
    """The band point holds an ordered band per class and subclass, a small subclass pooled within
    its own class, the judge's quality per class and the band policy it read, marked provisional."""
    doc = fit(
        band_workspace["registry"], band_workspace["rows"], splits_path=band_workspace["splits"], inputs={}
    )
    bands = doc["fitted"]["route.judge_band"]
    assert {name: sorted(subclasses) for name, subclasses in bands.items()} == {
        "contract": ["license", "supply"],
        "letter": ["notice"],
    }
    assert (bands["contract"]["supply"]["basis"], bands["contract"]["supply"]["fitted_on"]) == (
        "class_pooled",
        "class",
    )
    for subclasses in bands.values():
        for band in subclasses.values():
            assert band["low"] is not None and (band["high"] is None or band["low"] <= band["high"])
            assert band["judged"] > 0
    assert sorted(doc["judge_quality"]["route.judge_band"]) == ["contract", "letter"]
    # both band policy values are the owner's choices (2026-12-04), so neither is provisional
    assert not {"policy.judge_band_class_pool", "policy.judge_max_miss_rate_upper"} & set(doc["provisional"])
    assert doc["policy"]["judge_band_class_pool"]["value"] == 1
    rows = synthetic_band_rows()
    assert doc["rows_by_tier"]["route.judge_band"]["contract"]["supply"] == {
        tier: sum(1 for item in rows if (item["doc_subclass"], item["label_tier"]) == ("supply", tier))
        for tier in ("gold", "ground_truth")
    }


def test_band_projections_count_reviews_and_judge_calls_of_every_row(band_workspace):
    """Reviews and judge calls per million: the scorable rows' out-of-fold counts, plus each
    unscorable row by its subclass's final band (judged in the band, reviewed below it or when the
    judge flags it), over every row; judge spend is added only for the rows the judge sees. Each
    upper bound is pinned to its own count (PR #68 adversarial review); 300 rows, because at the
    default 240 the judge calls and the reviews happen to be equal."""
    rows = synthetic_band_rows(300)
    write_rows(band_workspace["rows"], synthetic_rows() + rows)
    write_fit_splits(band_workspace["splits"], synthetic_rows() + rows)
    doc = fit(
        band_workspace["registry"], band_workspace["rows"], splits_path=band_workspace["splits"], inputs={}
    )
    bands = doc["fitted"]["route.judge_band"]
    reviewed = sum(band["reviewed"] for subclasses in bands.values() for band in subclasses.values())
    judged = sum(band["judged"] for subclasses in bands.values() for band in subclasses.values())
    extra_judge_spend = sum(
        band["mean_spend_usd"] * band["n"] - 0.005 * band["n"]
        for subclasses in bands.values()
        for band in subclasses.values()
    )
    for item in rows:
        if item["scorable"]:
            continue
        band = bands[item["doc_class"]][item["doc_subclass"]]
        if band["high"] is not None and item["score"] >= band["high"]:
            continue
        if band["low"] is not None and item["score"] >= band["low"]:
            judged += 1
            reviewed += not item["judge_pass"]
            extra_judge_spend += item["judge_spend_usd"]
        else:
            reviewed += 1
    assert any(not item["scorable"] for item in rows)
    total = doc["projections"]["route.judge_band"]["total"]
    assert total["documents"] == len(rows)
    assert total["reviews_per_million"] == pytest.approx(reviewed / len(rows) * 1_000_000)
    assert total["judge_calls_per_million"] == pytest.approx(judged / len(rows) * 1_000_000)
    assert judged != reviewed  # so a bound taken from the wrong count shows
    confidence = doc["method"]["confidence"]["value"]
    assert total["judge_calls_per_million_upper"] == pytest.approx(
        clopper_pearson_upper(judged, len(rows), confidence=confidence) * 1_000_000
    )
    assert total["reviews_per_million_upper"] == pytest.approx(
        clopper_pearson_upper(reviewed, len(rows), confidence=confidence) * 1_000_000
    )
    spend = (0.005 * len(rows) + extra_judge_spend) / len(rows) * 1_000_000
    assert total["spend_per_million_usd"] == pytest.approx(spend)


def test_band_projections_count_human_reviews_and_spot_checks(band_workspace):
    """Integration of PR #67 into PR #68: a band's reviews (below ``low``, or flagged by the judge)
    go to a person, so its projections are human reviews, and its archives (on the score, plus the
    judge's passes) draw QA spot checks at ``policy.desk.sample.rate``. Pinned to hand counts from
    the band's out-of-fold counts and each unscorable row by its final band; judge calls are no
    part of them."""
    set_registry_value(band_workspace["registry"], "desk.sample.rate", "0.1")
    rows = synthetic_band_rows(300)
    write_rows(band_workspace["rows"], synthetic_rows() + rows)
    write_fit_splits(band_workspace["splits"], synthetic_rows() + rows)
    doc = fit(
        band_workspace["registry"], band_workspace["rows"], splits_path=band_workspace["splits"], inputs={}
    )
    projection = doc["projections"]["route.judge_band"]
    assert projection["human_review"] is True
    bands = doc["fitted"]["route.judge_band"]
    archives = flagged = 0
    for subclasses in bands.values():
        for band in subclasses.values():
            archives += band["archived"] + band["judge_passed"]
            flagged += band["reviewed"] + band["unscorable_reviewed"]
            archives += band["unscorable"] - band["unscorable_reviewed"]
    assert archives + flagged == len(rows)
    assert any(band["unscorable_reviewed"] for subclasses in bands.values() for band in subclasses.values())
    total = projection["total"]
    assert total["reviews_per_million"] == pytest.approx(flagged / len(rows) * 1_000_000)
    assert total["spot_checks_per_million"] == pytest.approx(archives * 0.1 / len(rows) * 1_000_000)
    assert total["human_reviews_per_million"] == pytest.approx(
        (flagged + archives * 0.1) / len(rows) * 1_000_000
    )
    upper = clopper_pearson_upper(flagged, len(rows), confidence=doc["method"]["confidence"]["value"])
    assert total["human_reviews_per_million_upper"] == pytest.approx((upper + (1 - upper) * 0.1) * 1_000_000)
    for item in projection["classes"].values():
        flagged_share = item["reviews_per_million"]
        assert item["human_reviews_per_million"] == pytest.approx(
            flagged_share + (1_000_000 - flagged_share) * 0.1
        )


def test_projection_overlap_counts_documents_at_both_points(band_workspace):
    """Integration of PR #67 into PR #68: each point's projections count its own rows, so a
    document with rows at both the archive cutoff and the judge band is counted at each. The
    fitted document names the points and counts those documents, so no one adds the two points'
    human reviews up, and the report says so; a fit of one point carries no such key."""
    rows = synthetic_band_rows()
    shared = [{**item, "decision_point": "route.archive_cutoff"} for item in rows[:100]]
    write_rows(band_workspace["rows"], synthetic_rows() + shared + rows)
    doc = fit(
        band_workspace["registry"], band_workspace["rows"], splits_path=band_workspace["splits"], inputs={}
    )
    assert doc["projection_overlap"] == {
        "points": ["route.archive_cutoff", "route.judge_band"],
        "documents_at_more_than_one": 100,
    }
    report = render_report(doc)
    assert "must not be added up by hand" in report
    assert "documents with rows at more than one of them: 100." in report
    write_rows(band_workspace["rows"], synthetic_rows())
    alone = fit(
        band_workspace["registry"], band_workspace["rows"], splits_path=band_workspace["splits"], inputs={}
    )
    assert "projection_overlap" not in alone
    assert "Projections across decision points" not in render_report(alone)


def test_band_fit_records_aurc(band_workspace):
    """Guards where a band fit's AURC is measured: on the rows its signal check reads (the
    subclass's own scorable rows, or its class's when it is pooled), against the hand oracle."""
    doc = fit(
        band_workspace["registry"], band_workspace["rows"], splits_path=band_workspace["splits"], inputs={}
    )
    rows = synthetic_band_rows()
    pooled = 0
    for name, subclasses in doc["fitted"]["route.judge_band"].items():
        for subclass, band in subclasses.items():
            pooled += band["fitted_on"] == "class"
            signal_rows = [
                row
                for row in rows
                if row["scorable"]
                and row["doc_class"] == name
                and (band["fitted_on"] == "class" or row["doc_subclass"] == subclass)
            ]
            expected, optimal = _oracle_aurc(signal_rows)
            assert band["aurc"] == pytest.approx(expected, rel=1e-12)
            assert band["aurc_optimal"] == pytest.approx(optimal, rel=1e-12)
    assert pooled > 0  # the pooled subclass reads its class's rows


def test_a_band_ceiling_breach_is_listed_with_its_class_and_subclass(band_workspace):
    """The ceiling does not constrain a band, but a band whose out-of-fold review rate is above it
    is listed in ``ceiling_breaches`` by id, class and subclass."""
    set_registry_value(band_workspace["registry"], "review_ceiling_share", "0.05")
    doc = fit(
        band_workspace["registry"], band_workspace["rows"], splits_path=band_workspace["splits"], inputs={}
    )
    bands = doc["fitted"]["route.judge_band"]
    expected = [
        {"id": "route.judge_band", "class": name, "subclass": subclass}
        for name, subclasses in sorted(bands.items())
        for subclass, band in sorted(subclasses.items())
        if band["reviewed"] > 0.05 * band["n"]
    ]
    assert expected
    assert all(bands[item["class"]][item["subclass"]]["ceiling_breached"] for item in expected)
    assert [item for item in doc["ceiling_breaches"] if item["id"] == "route.judge_band"] == expected


def test_a_band_row_the_split_assignments_do_not_put_in_calibration_is_refused(band_workspace):
    """PR #67 into PR #68: the split cross-check covers band rows as well as cutoff rows, so a
    judge band row whose document the assignments put in held-out is refused naming its row
    number (the 160 cutoff rows come first), never its id."""
    rows = synthetic_rows() + synthetic_band_rows()
    lines = [{"id": item["doc_id"], "set": "calibration"} for item in rows]
    lines[165]["set"] = "heldout"
    band_workspace["splits"].write_text("".join(json.dumps(item) + "\n" for item in lines), encoding="utf-8")
    with pytest.raises(ConfigError, match="split assignments put in calibration only") as raised:
        fit(
            band_workspace["registry"],
            band_workspace["rows"],
            splits_path=band_workspace["splits"],
            inputs={},
        )
    assert raised.value.context["row"] == 166
    assert raised.value.context["rows_by_assigned_set"] == {"heldout": 1}
    assert rows[165]["doc_id"] not in str(raised.value)


def test_check_finds_a_hand_edit_of_a_band_fitted_file(band_workspace, capsys):
    """PR #67 into PR #68: the body hash covers a band point's nested bands, so a fitted file with
    a judge band checks clean as written and names ``fitted_body`` after one band's ``low`` is
    edited by hand."""
    assert run(band_workspace) == 0
    text = band_workspace["out"].read_text(encoding="utf-8")
    labels = {"labels_manifest": yaml.safe_load(text)["inputs"]["labels_manifest"]}
    arguments = (band_workspace["out"], band_workspace["registry"], band_workspace["rows"])
    assert check(*arguments, splits_path=band_workspace["splits"], inputs=labels) == []
    edited, count = re.subn(r"low: [0-9.]+", "low: 0.01", text, count=1)
    assert count == 1 and edited != text
    band_workspace["out"].write_text(edited, encoding="utf-8")
    assert check(*arguments, splits_path=band_workspace["splits"], inputs=labels) == ["fitted_body"]
    capsys.readouterr()
    assert run(band_workspace, "--check") == 1
    assert capsys.readouterr().out.startswith("edited: ")


def test_a_cutoff_only_fit_reads_no_band_policy(workspace):
    """Without judge band rows the fit neither reads nor lists the band's policy, and carries no
    judge_quality: a cutoff-only fit holds the keys it held before the band existed."""
    doc = fit(workspace["registry"], workspace["rows"], splits_path=workspace["splits"], inputs={})
    assert sorted(doc["policy"]) == ["desk.sample.rate", "review_ceiling_share"]
    assert not any("judge" in entry_id for entry_id in doc["provisional"])
    assert "judge_quality" not in doc


def test_rows_hash_leaves_out_absent_judge_keys(tmp_path):
    """A cutoff row hashes as it did before the judge keys existed, so --check on an existing fit
    does not name the rows; a judge key that is present is hashed."""
    rows = synthetic_rows(6)
    parsed = read_fit_rows(write_rows(tmp_path / "rows.jsonl", rows))
    ordered = sorted(rows, key=lambda item: (item["decision_point"], item["doc_id"]))
    assert rows_sha256(parsed) == hash_obj(ordered)
    band = read_fit_rows(write_rows(tmp_path / "band.jsonl", synthetic_band_rows(6)))
    flipped = [dataclasses.replace(band[0], judge_pass=not band[0].judge_pass), *band[1:]]
    assert rows_sha256(flipped) != rows_sha256(band)


@pytest.mark.parametrize("missing", ["doc_subclass", "judge_pass", "judge_spend_usd"])
def test_band_rows_without_their_judge_keys_are_refused(band_workspace, capsys, missing):
    """A judge band row needs its subclass and the judge's verdict and spend: exit 2 with the count."""
    rows = synthetic_rows() + synthetic_band_rows()
    del rows[-1][missing]
    write_rows(band_workspace["rows"], rows)
    assert run(band_workspace) == 2
    err = capsys.readouterr().err
    assert "need doc_subclass, judge_pass and judge_spend_usd" in err and "rows_lacking=1" in err
    assert not band_workspace["out"].exists()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"judge_pass": "yes"}, "judge_pass"),
        ({"judge_spend_usd": -0.1}, "judge_spend_usd"),
        ({"judge_spend_usd": 10**400}, "judge_spend_usd"),
        ({"doc_subclass": "License Agreements"}, "doc_subclass"),
        ({"doc_subclass": None}, "doc_subclass"),
    ],
    ids=["pass-text", "negative-spend", "spend-too-large", "subclass-free-text", "subclass-null"],
)
def test_judge_keys_are_checked_when_present(tmp_path, change, message):
    """A judge key of the wrong type or outside its domain is refused with its row number."""
    rows = synthetic_band_rows(4)
    rows[2] = {**rows[2], **change}
    with pytest.raises(ConfigError, match=message) as raised:
        read_fit_rows(write_rows(tmp_path / "rows.jsonl", rows))
    assert raised.value.context["row"] == 3


@pytest.mark.parametrize("pairing", ["per: class, fit: cost_min_band", "per: subclass, fit: cost_min"])
def test_an_unknown_pairing_of_per_and_fit_is_refused(band_workspace, capsys, pairing):
    """The fit fits a cutoff per class or a band per subclass; another pairing is refused naming the entry."""
    text = band_workspace["registry"].read_text(encoding="utf-8")
    changed = text.replace(
        "route.judge_band: {per: subclass, fit: cost_min_band", f"route.judge_band: {{{pairing}"
    )
    assert changed != text
    band_workspace["registry"].write_text(changed, encoding="utf-8")
    assert run(band_workspace) == 2
    assert "entry='fitted.route.judge_band'" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("entry", "value"), [("judge_band_class_pool", "2"), ("judge_max_miss_rate_upper", "1.5")]
)
def test_cli_refuses_a_band_policy_value_outside_its_domain(band_workspace, capsys, entry, value):
    """The class pool switch is 0 or 1 and the miss-rate bar lies in [0, 1]; else exit 2 naming the entry."""
    set_registry_value(band_workspace["registry"], entry, value)
    assert run(band_workspace) == 2
    assert f"entry='policy.{entry}'" in capsys.readouterr().err
