"""The fit report (threshold method plan, task 6): what the owner reads to choose the costs.
Every row here is synthetic."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from dojo_testkit import REPOSITORY_ROOT, synthetic_band_rows, synthetic_rows, write_fit_splits, write_rows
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


def test_report_prints_aurc_column(fitted, band_fitted):
    """Guards the report: an `AURC (optimal)` column beside the AUROC in the cutoff table and in the
    band table, showing the fitted AURC and, in brackets, a perfect ranking's."""
    report = render_report(fitted)
    cutoff_header = next(line for line in report.splitlines() if line.startswith("| Class | Basis | Cutoff"))
    cells = [cell.strip() for cell in cutoff_header.strip("|").split("|")]
    assert cells.index("AURC (optimal)") == cells.index("AUROC (lower bound)") + 1
    column = cells.index("AURC (optimal)")
    for name, item in fitted["fitted"]["route.archive_cutoff"].items():
        line = next(line for line in report.splitlines() if line.startswith(f"| {name} | "))
        row_cells = [cell.strip() for cell in line.strip("|").split("|")]
        assert row_cells[column] == f"{item['aurc']:.4f} ({item['aurc_optimal']:.4f})"
    band_report = render_report(band_fitted)
    band_header = next(
        line for line in band_report.splitlines() if line.startswith("| Class | Subclass | Basis")
    )
    band_cells = [cell.strip() for cell in band_header.strip("|").split("|")]
    assert band_cells[-1] == "AURC (optimal)"
    for name, subclasses in band_fitted["fitted"]["route.judge_band"].items():
        for subclass, band in subclasses.items():
            line = next(
                item for item in band_report.splitlines() if item.startswith(f"| {name} | {subclass} | ")
            )
            pool = "pool: " if band["fitted_on"] == "class" else ""  # a pooled AURC says so
            assert line.endswith(f"| {pool}{band['aurc']:.4f} ({band['aurc_optimal']:.4f}) |")


def test_report_shows_an_undefined_aurc_as_na(fitted):
    """Guards a class with no AURC (one outcome only): the cell reads `n/a`, never an error."""
    entry = fitted["fitted"]["route.archive_cutoff"]["letter"]
    undefined = {
        **fitted,
        "fitted": {"route.archive_cutoff": {"letter": {**entry, "aurc": None, "aurc_optimal": None}}},
    }
    line = next(item for item in render_report(undefined).splitlines() if item.startswith("| letter | "))
    assert " | n/a | " in line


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
    breached = {
        **fitted,
        "ceiling_breaches": [
            {"id": "route.archive_cutoff", "class": "letter"},
            {"id": "route.judge_band", "class": "letter", "subclass": "notice"},
        ],
    }
    lines = render_report(breached).splitlines()
    assert "- `route.archive_cutoff`, class letter" in lines  # a cutoff has no subclass
    assert "- `route.judge_band`, class letter, subclass notice" in lines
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
    assert "quality bar works the same way" not in report  # said only when a band point is fitted


def test_report_says_the_judge_bar_is_also_gated_per_fold(band_fitted):
    """PR #68 adversarial review: the judge's quality bar is decided on all the fitting rows and
    then per fold on each fold's own training rows; the report header says so for a band fit."""
    assert (
        "Unscorable documents in the projections follow the final cutoff. At a judge band point the "
        "judge's quality bar works the same way: when it fails on all the fitting rows no fold "
        "judges, and when it passes each fold keeps its judge step only when its own training rows "
        "prove the bar."
    ) in render_report(band_fitted)


@pytest.fixture
def band_fitted(tmp_path: Path) -> dict:
    """A fit of cutoff and judge band rows, with the judge's quality bar at 1 (never binding)."""
    registry = tmp_path / "thresholds.yaml"
    text = (REPOSITORY_ROOT / "config" / "thresholds.yaml").read_text(encoding="utf-8")
    registry.write_text(
        text.replace(
            "judge_max_miss_rate_upper:\n    {value: 0.10,", "judge_max_miss_rate_upper:\n    {value: 1.0,"
        ),
        encoding="utf-8",
    )
    every = synthetic_rows() + synthetic_band_rows()
    rows = write_rows(tmp_path / "rows.jsonl", every)
    splits = write_fit_splits(tmp_path / "assignments.jsonl", every)
    return fit(registry, rows, splits_path=splits, inputs={"labels_manifest": "ab" * 32})


def test_report_has_a_band_table_per_class_and_subclass(band_fitted):
    """Each judge band row shows its class, subclass, basis, low and high, and the judge's miss and
    false-alarm rates; the judge's quality per class and judge calls per million are reported."""
    report = render_report(band_fitted)
    assert "## `route.judge_band` (judge band)" in report
    for name, subclasses in band_fitted["fitted"]["route.judge_band"].items():
        for subclass, band in subclasses.items():
            line = next(item for item in report.splitlines() if item.startswith(f"| {name} | {subclass} | "))
            assert f"| {band['basis']} | {band['low']!r} |" in line
    assert "Judge false alarms / judged safe = false-alarm rate" in report
    assert "| contract | 132 |" in report  # the judge quality table, per class
    assert "Judge calls per million" in report
    # PR #67 into PR #68: the band's flagged reviews, spot checks and human reviews, each named by
    # what it counts, in that order, with the total row's own figures.
    header = (
        "| Class | Documents | Scorable share "
        "| Flagged reviews per million (below Low plus judge flags, no spot checks) "
        "| QA spot checks per million | Human reviews per million (flagged plus spot checks) "
        "| Judge calls per million | Model spend per million (USD) |"
    )
    assert header in report
    total = band_fitted["projections"]["route.judge_band"]["total"]
    section = report.split("## `route.judge_band` (judge band)")[1]
    row = next(line for line in section.splitlines() if line.startswith("| all classes |"))
    assert row.split(" | ")[4:6] == [
        f"{total['spot_checks_per_million']:.4f}",
        f"{total['human_reviews_per_million']:.4f} (upper {total['human_reviews_per_million_upper']:.4f})",
    ]
    assert "band-0" not in report  # no document id
    assert render_report(band_fitted) == render_report(yaml.safe_load(dumps_fitted(band_fitted)))


def test_a_pooled_subclass_shows_the_pools_figures_as_the_pools_and_its_own_passes(band_fitted):
    """PR #68 adversarial review (P3): a pooled subclass's quality bar and AUROC are the class
    pool's, so they are labelled so, and its own share of the bar's misses and passes is shown."""
    bands = band_fitted["fitted"]["route.judge_band"]
    pooled = {**bands["contract"]["supply"], "own_gate_misses": 3, "own_gate_passes": 7}
    bands["contract"]["supply"] = pooled
    assert pooled["fitted_on"] == "class"
    row = next(
        line for line in render_report(band_fitted).splitlines() if line.startswith("| contract | supply | ")
    )
    gate = f"{pooled['gate_misses']} / {pooled['gate_passes']}, upper {pooled['gate_miss_rate_upper']:.4f}"
    assert f"| pool: {gate}; own: 3 / 7 |" in row
    assert f"| pool: {pooled['auroc']:.4f} (lower " in row
    own = next(
        line for line in render_report(band_fitted).splitlines() if line.startswith("| contract | license | ")
    )
    assert "pool:" not in own and "own:" not in own


def test_band_rates_show_their_numerators_and_denominators(band_fitted):
    """Regression (PR #68 bot review): the band table's conditional rates are per judge pass, per
    judged safe document and per archive, so each shows its count over its denominator beside
    the estimate and its bound; the sweep shows the miss-rate estimate beside its bound, its
    passes, and the scorable count its review rate is over."""
    bands = band_fitted["fitted"]["route.judge_band"]
    band = {
        **bands["letter"]["notice"],
        "archived": 30,
        "judge_passed": 10,
        "judge_misses": 1,
        "judge_miss_rate": 0.1,
        "judge_miss_rate_upper": 0.3942,
        "judged_safe": 8,
        "judge_false_alarms": 2,
        "judge_false_alarm_rate": 0.25,
        "judge_false_alarm_rate_upper": 0.5,
        "wrong": 4,
        "wrong_rate": 0.1,
        "wrong_rate_upper": 0.2,
        "missed_archives": 3,
        "missed_rate": 0.075,
        "missed_rate_upper": 0.18,
    }
    bands["letter"]["notice"] = band
    report = render_report(band_fitted)
    row = next(line for line in report.splitlines() if line.startswith("| letter | notice | "))
    assert "| 1 / 10 = 0.1000 (upper 0.3942) |" in row
    assert "| 2 / 8 = 0.2500 (upper 0.5000) |" in row
    assert "| 4 / 40 = 0.1000 (upper 0.2000) |" in row
    # PR #67 into PR #68: the missed-field rate, per archive, after the wrong rate
    assert "| 4 / 40 = 0.1000 (upper 0.2000) | 3 / 40 = 0.0750 (upper 0.1800) |" in row
    header = (
        "| Value | Class | Subclass | Basis | Low | High | n | Judge share | Review rate | "
        "Judge miss rate per pass | Missed-field rate per archive |"
    )
    assert header in report
    step = next(iter(band_fitted["sweep"]["route.judge_band"].values()))[0]
    swept = step["classes"]["letter"]["notice"]
    cell = f"{swept['judge_misses']} / {swept['judge_passed']} = "
    sweep_rows = [
        line
        for line in report.split("(judge band)", 1)[1].split("### Sweep", 1)[1].splitlines()
        if "| letter | notice |" in line
    ]
    assert sweep_rows and cell in sweep_rows[0] and f"| {swept['n']} |" in sweep_rows[0]
    missed = (
        f"| {swept['missed_archives']} / {swept['archived'] + swept['judge_passed']} = "
        f"{swept['missed_rate']:.4f} (upper {swept['missed_rate_upper']:.4f}) |"
    )
    assert missed in sweep_rows[0]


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


@pytest.mark.parametrize(
    ("low", "high", "expected"),
    [
        (0.5, None, "| 0.5 | none (archives nothing on the score) |"),
        (None, 0.7, "| none (judges nothing) | 0.7 |"),
        (None, None, "| none (review all) | none (review all) |"),
    ],
    ids=["judge-above-low", "no-judge-step", "review-all"],
)
def test_band_cutoffs_say_what_a_missing_cutoff_does(band_fitted, low, high, expected):
    """Regression (PR #68 bot review): a missing `high` with `low` set sends every score at or
    above `low` to the judge, so it must not read as review-all, in the band table or the sweep."""
    name, subclasses = sorted(band_fitted["fitted"]["route.judge_band"].items())[0]
    subclass = sorted(subclasses)[0]
    subclasses[subclass] = {**subclasses[subclass], "low": low, "high": high}
    for steps in band_fitted["sweep"].get("route.judge_band", {}).values():
        for step in steps:
            band = step["classes"][name][subclass]
            step["classes"][name][subclass] = {**band, "low": low, "high": high}
    report = render_report(band_fitted)
    head, rest = report.split("review load from subclasses with no band", 1)
    tables = head + rest.split("Per million documents", 1)[1]  # the load table shows no cutoffs
    rows = [line for line in tables.splitlines() if f"| {name} | {subclass} | " in line]
    assert rows and all(expected in line for line in rows)


def test_report_shows_the_review_load_of_subclasses_with_no_band(band_fitted):
    """Owner rule (2026-12-04): a subclass with no signal goes to human review, but its load on the
    review queue must be visible so it can be kept small: each review-all subclass is listed with
    its reviews and its share of every review at the decision point, largest first. Regression
    (PR #68 adversarial review): a review-all subclass reviews its unscorable documents too, so its
    reviews are its out-of-fold reviews plus its unscorable count (40 + 2), and the total counts
    every unscorable review at the decision point."""
    bands = band_fitted["fitted"]["route.judge_band"]
    name, subclasses = sorted(bands.items())[0]
    subclass = sorted(subclasses)[0]
    subclasses[subclass] = {
        **subclasses[subclass],
        "basis": "no_signal",
        "low": None,
        "high": None,
        "reviewed": 40,
        "unscorable": 2,
        "unscorable_reviewed": 2,
    }
    total = sum(
        band["reviewed"] + band["unscorable_reviewed"] for subs in bands.values() for band in subs.values()
    )
    report = render_report(band_fitted)
    assert "## `route.judge_band`: review load from subclasses with no band" in report
    share = f"{42 / total:.4f}"
    section = report.split("review load from subclasses with no band", 1)[1].split("\n## ", 1)[0]
    row = next(
        line for line in section.splitlines() if line.startswith(f"| {name} | {subclass} | no_signal | ")
    )
    assert row.endswith(f"| 2 | 42 | {share} |")
    assert f"Together: 42 of {total} reviews ({share})" in report


def test_the_no_band_table_lists_too_few_review_all_and_no_signal_largest_first(band_fitted):
    """PR #68 adversarial review: three review-all subclasses, one of each basis, are all listed,
    by load (out-of-fold reviews plus unscorable) from the largest; the loads are planted so that
    this order is neither the names' order nor its reverse."""
    bands = band_fitted["fitted"]["route.judge_band"]
    planted = {
        ("contract", "license"): ("too_few", 5, 1),
        ("contract", "supply"): ("review_all", 30, 0),
        ("letter", "notice"): ("no_signal", 12, 3),
    }
    for (name, subclass), (basis, reviewed, unscorable) in planted.items():
        bands[name][subclass] = {
            **bands[name][subclass],
            "basis": basis,
            "low": None,
            "high": None,
            "reviewed": reviewed,
            "unscorable": unscorable,
            "unscorable_reviewed": unscorable,
        }
    section = render_report(band_fitted).split("review load from subclasses with no band", 1)[1]
    listed = [
        line.split(" | ")[1:3] + [line.split(" | ")[5]]
        for line in section.split("Per million documents", 1)[0].splitlines()
        if line.startswith(("| contract | ", "| letter | "))
    ]
    expected = sorted(
        (
            [subclass, basis, str(reviewed + unscorable)]
            for (_, subclass), (basis, reviewed, unscorable) in planted.items()
        ),
        key=lambda item: -int(item[2]),
    )
    assert listed == expected
    assert {item[1] for item in listed} == {"too_few", "review_all", "no_signal"}


def test_the_no_band_total_is_the_projections_review_count(band_fitted):
    """Regression (PR #68 adversarial review): the table's total left out the unscorable documents
    the final bands review, so it disagreed with the projected reviews it sits beside."""
    bands = band_fitted["fitted"]["route.judge_band"]
    name, subclasses = sorted(bands.items())[0]
    subclass = sorted(subclasses)[0]
    subclasses[subclass] = {**subclasses[subclass], "low": None, "high": None}  # so the table has a row
    total = band_fitted["projections"]["route.judge_band"]["total"]
    projected = round(total["reviews_per_million"] * total["documents"] / 1_000_000)
    assert any(band["unscorable_reviewed"] for subs in bands.values() for band in subs.values())
    line = next(item for item in render_report(band_fitted).splitlines() if item.startswith("Together: "))
    assert line.split(" of ", 1)[1].startswith(f"{projected} reviews")


def test_the_no_band_table_lists_every_review_all_band_whatever_its_basis(band_fitted):
    """Regression (PR #68 adversarial review, P4b): a fitted band whose cheapest form reviews
    everything (both cutoffs absent) loads the review queue like a no-signal one, so it is listed;
    a band with a cutoff is not, whatever its basis."""
    bands = band_fitted["fitted"]["route.judge_band"]
    name, subclasses = sorted(bands.items())[0]
    first, second = sorted(subclasses)[:2]
    subclasses[first] = {**subclasses[first], "basis": "fitted", "low": None, "high": None}
    subclasses[second] = {**subclasses[second], "basis": "judge_unproven", "low": 0.7, "high": 0.7}
    section = render_report(band_fitted).split("review load from subclasses with no band", 1)[1]
    listed = [line.split(" | ")[1:3] for line in section.split("\n## ", 1)[0].splitlines()]
    assert [first, "fitted"] in listed
    assert not any(item[0] == second for item in listed if len(item) == 2)


def test_a_pooled_class_the_ceiling_helped_reads_fewer_not_negative_more(fitted):
    """Regression (PR #67 cross-thread review): a pooled class's share of the ceiling's harm can be
    negative when the move helped that class; the report says "fewer", never "-N more"."""
    item = {"id": "route.archive_cutoff", "class": "letter", "extra_wrong": -2, "extra_mean_cost": -0.375}
    report = render_report({**fitted, "ceiling_binding": [item]})
    assert (
        "- `route.archive_cutoff`, class letter: 2 fewer wrong archives, 0.3750 fewer review units" in report
    )
    assert "-0.3750" not in report and "-2 more" not in report
