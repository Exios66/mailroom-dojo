"""The fit report (threshold method plan, task 6): what the owner reads to choose the costs.
Every row here is synthetic."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from dojo_testkit import REPOSITORY_ROOT, synthetic_rows, write_fit_splits, write_rows
from mailroom_dojo import cli
from mailroom_dojo.fit import dumps_fitted, fit
from mailroom_dojo.fit_report import render_report


@pytest.fixture
def fitted(tmp_path: Path) -> dict:
    registry = tmp_path / "thresholds.yaml"
    shutil.copyfile(REPOSITORY_ROOT / "config" / "thresholds.yaml", registry)
    rows = write_rows(tmp_path / "rows.jsonl", synthetic_rows())
    splits = write_fit_splits(tmp_path / "assignments.jsonl", synthetic_rows())
    return fit(registry, rows, splits_path=splits, inputs={"labels_manifest": "ab" * 32})


def test_report_shows_provisional_banner(fitted):
    """Every provisional value the fit used is named in a banner at the top."""
    report = render_report(fitted)
    banner = report.splitlines()[2]
    assert banner.startswith("> **Provisional.**")
    for entry_id in ("costs.wrong_archive", "method.min_documents", "policy.review_ceiling_share"):
        assert f"`{entry_id}`" in banner
    without = render_report({**fitted, "provisional": []})
    assert "**Provisional.**" not in without


def test_report_names_the_label_tiers(fitted):
    """Label-work rule (review 2, finding 13): each fitted id says how many gold and ground-truth
    rows its numbers rest on."""
    counts = fitted["rows_by_tier"]["route.archive_cutoff"]
    gold = sum(item["gold"] for item in counts.values())
    truth = sum(item["ground_truth"] for item in counts.values())
    line = (
        f"Fitted on {gold + truth} rows: {gold} gold and {truth} ground truth "
        f"(contract {counts['contract']['gold']} and {counts['contract']['ground_truth']}, "
        f"letter {counts['letter']['gold']} and {counts['letter']['ground_truth']}); "
        "rows labelled silver are refused."
    )
    assert line in render_report(fitted)


def test_report_has_no_document_ids(fitted):
    """The report carries class names, counts and rates, never a document id."""
    report = render_report(fitted)
    assert "doc-0" not in report
    assert "contract" in report and "letter" in report


def test_report_is_deterministic(fitted):
    """The same document gives the same text, also after a round trip through the fitted file."""
    reloaded = yaml.safe_load(dumps_fitted(fitted))
    assert render_report(fitted) == render_report(fitted) == render_report(reloaded)


def test_report_labels_projections_and_lists_breaches(fitted):
    """Per-million figures are called projections, and each ceiling breach and unfitted id is listed."""
    report = render_report(fitted)
    assert "projections from the fitted rows" in report
    total = fitted["projections"]["route.archive_cutoff"]["total"]
    spend = f"{total['spend_per_million_usd']:.2f} (upper {total['spend_per_million_usd_upper']:.2f})"
    assert "| all classes | 160 | " in report and spend in report
    # PR #67 adversarial review, finding 5: spot checks and human reviews have their own columns,
    # and the column without spot checks says so.
    header = (
        "| Class | Documents | Scorable share | Flagged reviews per million (no spot checks) "
        "| QA spot checks per million | Human reviews per million (flagged plus spot checks) "
        "| Model spend per million (USD) |"
    )
    assert header in report
    row = next(line for line in report.splitlines() if line.startswith("| all classes |"))
    assert row.split(" | ")[4:6] == [
        f"{total['spot_checks_per_million']:.4f}",
        f"{total['human_reviews_per_million']:.4f} (upper {total['human_reviews_per_million_upper']:.4f})",
    ]
    assert "## Review ceiling breaches (out-of-fold review rate above the ceiling)\n\nNone." in report
    breached = {**fitted, "ceiling_breaches": [{"id": "route.archive_cutoff", "class": "letter"}]}
    assert "- `route.archive_cutoff`, class letter" in render_report(breached)
    assert "- `route.judge_band`" in report


def test_report_lists_each_binding_ceiling_with_its_cost(fitted):
    """A ceiling that moved a cutoff is listed with the wrong archives and cost it forced, and marked."""
    item = {"id": "route.archive_cutoff", "class": "letter", "extra_wrong": 20, "extra_mean_cost": 3.6}
    point = fitted["fitted"]["route.archive_cutoff"]
    point["letter"] = {**point["letter"], "ceiling_binds": True, "ceiling_breached": False}
    report = render_report({**fitted, "ceiling_binding": [item]})
    assert (
        "- `route.archive_cutoff`, class letter: 20 more wrong archives, 3.6000 more review units" in report
    )
    assert report.splitlines()[
        [line.startswith("| letter |") for line in report.splitlines()].index(True)
    ].endswith("| binds |")
    assert "## Review ceilings that bind" in render_report(fitted)


def test_report_shows_a_no_signal_class_as_review_all(fitted):
    """A class with no signal shows its basis, no cutoff and its AUROC with the lower bound that failed."""
    point = fitted["fitted"]["route.archive_cutoff"]
    point["letter"] = {
        **point["letter"],
        "basis": "no_signal",
        "cutoff": None,
        "auroc": 0.5,
        "auroc_lower": 0.4,
    }
    report = render_report(fitted)
    assert "| letter | no_signal | none (review all) |" in report
    assert "| 0.5000 (lower 0.4000) |" in report


def test_cli_writes_the_report(tmp_path):
    """`mailroom-dojo fit --report` writes the rendered report beside the fitted file."""
    registry = tmp_path / "thresholds.yaml"
    shutil.copyfile(REPOSITORY_ROOT / "config" / "thresholds.yaml", registry)
    rows = write_rows(tmp_path / "rows.jsonl", synthetic_rows())
    out, report = tmp_path / "fitted.yaml", tmp_path / "report.md"
    splits = write_fit_splits(tmp_path / "assignments.jsonl", synthetic_rows())
    arguments = [
        "fit",
        "--registry",
        str(registry),
        "--rows",
        str(rows),
        "--splits",
        str(splits),
        "--out",
        str(out),
    ]
    assert cli.main([*arguments, "--report", str(report)]) == 0
    assert report.read_text(encoding="utf-8") == render_report(
        yaml.safe_load(out.read_text(encoding="utf-8"))
    )


def test_report_says_which_numbers_are_out_of_fold(fitted):
    """Regression (fit review 2, finding 9): the report called every number out of fold, but the
    signal check and the ceiling costs are on the fitting rows and unscorable documents follow
    the final cutoff. Updated (PR #67 review): each fold is also gated on its own training rows."""
    report = render_report(fitted)
    assert "Every count, rate and cost is out of fold" not in report
    assert (
        "Rates and costs in the class tables are out of fold; the basis, the signal check and the "
        "ceiling costs are on all the fitting rows. When that signal check fails every row is "
        "reviewed in every fold (a cautious direction, so those rates are not strictly out of fold); "
        "when it passes, each fold is also gated on its own training rows. Unscorable documents in "
        "the projections follow the final cutoff."
    ) in report


def test_wrong_rate_is_shown_beside_its_archive_count(fitted):
    """Regression (PR #67 bot review): the wrong rate is per archive, so each class row shows the
    archived count, the rate's denominator, beside the scorable count. The rate's cell shows its
    upper bound, not the rate twice (PR #67 adversarial review, finding 2)."""
    point = fitted["fitted"]["route.archive_cutoff"]
    point["letter"] = {
        **point["letter"],
        "n": 40,
        "archived": 17,
        "wrong": 2,
        "wrong_rate": 2 / 17,
        "wrong_rate_upper": 0.3,
        "missed_rate": 1 / 17,
        "missed_rate_upper": 0.25,
    }
    report = render_report(fitted)
    assert (
        "| Class | Basis | Cutoff | n | Archived | Unscorable | Wrong rate per archive "
        "| Missed-field rate per archive |"
    ) in report
    row = next(line for line in report.splitlines() if line.startswith("| letter |"))
    assert row.split(" | ")[3:5] == ["40", "17"]
    assert row.split(" | ")[6:8] == ["0.1176 (upper 0.3000)", "0.0588 (upper 0.2500)"]


def test_sweep_rows_show_the_rates_denominators(fitted):
    """Regression (PR #67 bot review): each sweep row shows its scorable count and archive
    count, the denominators of its review rate and its per-archive wrong rate."""
    report = render_report(fitted)
    header = (
        "| Value | Class | Basis | Cutoff | n | Archived | Wrong rate per archive "
        "| Missed-field rate per archive | Review rate | Mean cost |"
    )
    assert header in report
    first_cost = min(fitted["sweep"]["route.archive_cutoff"])
    step = fitted["sweep"]["route.archive_cutoff"][first_cost][0]
    name, fit = sorted(step["classes"].items())[0]
    assert {"n", "archived", "missed_rate", "missed_rate_upper"} <= set(fit)
    assert fit["missed_rate"] is not None
    lines = report.splitlines()
    row = lines[lines.index(header) + 2]  # the first row of the first sweep table
    assert row.split(" | ")[1] == name
    assert row.split(" | ")[7] == f"{fit['missed_rate']:.4f} (upper {fit['missed_rate_upper']:.4f})"


def test_a_pooled_class_the_ceiling_helped_reads_fewer_not_negative_more(fitted):
    """Regression (PR #67 cross-thread review): a pooled class's share of the ceiling's harm can be
    negative when the move helped that class; the report says "fewer", never "-N more"."""
    item = {"id": "route.archive_cutoff", "class": "letter", "extra_wrong": -2, "extra_mean_cost": -0.375}
    report = render_report({**fitted, "ceiling_binding": [item]})
    assert (
        "- `route.archive_cutoff`, class letter: 2 fewer wrong archives, 0.3750 fewer review units" in report
    )
    assert "-0.3750" not in report and "-2 more" not in report
