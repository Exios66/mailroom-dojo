"""The fit report: a fitted document (:func:`mailroom_dojo.fit.fit`) rendered as markdown.

What the owner reads to choose the costs and set targets (threshold method design, sections 4
and 5): a banner listing every provisional value the fit used; the inputs' hashes; per fitted
id, the gold and ground-truth row counts its numbers rest on, a table of each class's basis,
cutoff, out-of-fold rates with their upper bounds (wrong archives and archives that missed a key
field, each per archive, and reviews per document), mean cost and signal check; flagged reviews,
QA spot checks, human reviews (flagged plus spot checks) and model spend per million documents,
labelled as projections (at a decision point whose documents below the cutoff do not go to a
person, such as ``route.judge_band``, that column counts documents below the cutoff and the
spot-check and human-review columns are left out); the review ceilings that bind
(with the wrong archives and cost they forced) and those breached; and one sweep table per
provisional cost. A judge band point (judge band design) gets a band table per class and
subclass (low, high, basis, judge and review shares, the judge's out-of-fold miss and
false-alarm rates and the wrong rate, each as its count over its denominator with its bound, the
quality bar's figures, mean cost), the judge's quality
per class, and judge calls per million beside reviews and spend. It carries counts, rates,
hashes, class and subclass names only, never a document id or text. ``mailroom-dojo fit --report <path>``
writes it; the owner points it under ``docs/reports/``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

__all__ = ["render_report"]


def _number(value: Any, places: int = 4) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, int):
        return str(value)
    return f"{value:.{places}f}"


def _bounded(value: Any, bound: Any, places: int = 4, side: str = "upper") -> str:
    return f"{_number(value, places)} ({side} {_number(bound, places)})" if value is not None else "n/a"


def _aurc(item: Mapping[str, Any]) -> str:
    """The AURC of the score and, in brackets, that of a perfect ranking (both lower is better)."""
    if item["aurc"] is None:
        return "n/a"
    return f"{_number(item['aurc'])} ({_number(item['aurc_optimal'])})"


def _ratio(count: Any, total: Any, value: Any, bound: Any) -> str:
    """A conditional rate as ``count / total = rate (upper bound)``, so its denominator shows."""
    return f"{_number(count)} / {_number(total)} = {_bounded(value, bound)}"


def _cutoff(value: Any) -> str:
    return "none (review all)" if value is None else repr(float(value))


def _band_cutoffs(band: Mapping[str, Any]) -> list[str]:
    """The band's low and high, saying what a missing one does (a band is not a cutoff)."""
    low, high = band["low"], band["high"]
    if low is None and high is None:
        return [_cutoff(None), _cutoff(None)]
    return [
        "none (judges nothing)" if low is None else repr(float(low)),
        "none (archives nothing on the score)" if high is None else repr(float(high)),
    ]


def _change(value: Any, noun: str) -> str:
    """A signed difference as "N more" or "N fewer", never "-N more"."""
    word = "fewer" if value < 0 else "more"
    return f"{_number(abs(value))} {word} {noun}"


def _ceiling(fit: Mapping[str, Any]) -> str:
    states = [
        name for name, key in (("binds", "ceiling_binds"), ("breached", "ceiling_breached")) if fit[key]
    ]
    return ", ".join(states) or "held"


def _table(header: list[str], rows: list[list[str]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join(":--" for _ in header) + "|"]
    return lines + ["| " + " | ".join(row) + " |" for row in rows]


def _values(title: str, entries: Mapping[str, Any]) -> list[str]:
    rows = [
        [name, _number(entry["value"]), "provisional" if entry["provisional"] else "set"]
        for name, entry in sorted(entries.items())
    ]
    return [f"## {title}", "", *_table(["Entry", "Value", "Status"], rows), ""]


def _tiers(counts: Mapping[str, Mapping[str, int]]) -> str:
    gold = sum(item["gold"] for item in counts.values())
    truth = sum(item["ground_truth"] for item in counts.values())
    per_class = ", ".join(
        f"{name} {item['gold']} and {item['ground_truth']}" for name, item in sorted(counts.items())
    )
    return (
        f"Fitted on {gold + truth} rows: {gold} gold and {truth} ground truth ({per_class}); "
        "rows labelled silver are refused."
    )


def _band_tiers(counts: Mapping[str, Mapping[str, Mapping[str, int]]]) -> str:
    flat = {
        f"{name}/{subclass}": item
        for name, subclasses in counts.items()
        for subclass, item in subclasses.items()
    }
    return _tiers(flat)


#: Added to the report's header when the fit has a judge band point.
JUDGE_BAR_NOTE = (
    " At a judge band point the judge's quality bar works the same way: when it fails on all the "
    "fitting rows no fold judges, and when it passes each fold keeps its judge step only when its "
    "own training rows prove the bar."
)


#: Added to every report's header: what the AURC column is and that it moves nothing.
AURC_NOTE = (
    " AURC is the mean risk (the share of the documents automated that were not safe to archive: "
    "a wrong archive or a missed key field) over the score's "
    "risk-coverage curve, lower is better, with a perfect ranking's in brackets; it is on the same "
    "rows and outcome as the AUROC and sets no cutoff."
)


def _no_band(band: Mapping[str, Any]) -> bool:
    """Whether a band reviews everything: both cutoffs absent, whatever its basis."""
    return band["low"] is None and band["high"] is None


def _no_band_load(point: str, bands: Mapping[str, Mapping[str, Mapping[str, Any]]]) -> list[str]:
    """How much of the review queue the subclasses with no band carry (owner rule, 2026-12-04:
    they go to human review, and their load is kept visible so it can be kept small)."""
    total = sum(
        band["reviewed"] + band["unscorable_reviewed"]
        for subclasses in bands.values()
        for band in subclasses.values()
    )
    load = sorted(
        (
            (-(band["reviewed"] + band["unscorable"]), name, subclass, band)
            for name, subclasses in bands.items()
            for subclass, band in subclasses.items()
            if _no_band(band)
        ),
        key=lambda item: item[:3],
    )
    lines = [
        f"## `{point}`: review load from subclasses with no band",
        "",
        "Subclasses whose final band reviews everything (no Low, no High), whatever the basis: no "
        "signal in the score (`no_signal`), too small even for their class pool (`too_few`), no "
        "correct document to archive (`review_all`), or a cost-optimal band that archives nothing "
        "and judges nothing. Each sends every document to human review: its reviews are its "
        "out-of-fold reviews of scorable rows plus every unscorable row. The total counts every "
        "review at the decision point, as the projections do (out of fold for scorable rows, by "
        "the final band for unscorable ones). Largest first, so the biggest load is fixed first.",
        "",
    ]
    if not load:
        return [*lines, "None.", ""]
    rows = [
        [
            name,
            subclass,
            band["basis"],
            _number(band["n"]),
            _number(band["unscorable"]),
            _number(band["reviewed"] + band["unscorable"]),
            _number((band["reviewed"] + band["unscorable"]) / total if total else None),
        ]
        for _, name, subclass, band in load
    ]
    carried = sum(band["reviewed"] + band["unscorable"] for *_, band in load)
    share = _number(carried / total if total else None)
    return [
        *lines,
        *_table(["Class", "Subclass", "Basis", "n", "Unscorable", "Reviews", "Share of all reviews"], rows),
        "",
        f"Together: {carried} of {total} reviews ({share}).",
        "",
    ]


def _pool(band: Mapping[str, Any]) -> str:
    """``"pool: "`` when a figure was measured on the class pool, not on the subclass's own rows."""
    return "pool: " if band["fitted_on"] == "class" else ""


def _gate(band: Mapping[str, Any]) -> str:
    """The quality bar's misses and passes with their bound; for a pooled subclass, labelled as
    the pool's, followed by the subclass's own share (owner decision, 2026-12-04: its own misses
    per pass above the bar take its judge step away)."""
    gate = f"{band['gate_misses']} / {band['gate_passes']}, upper {_number(band['gate_miss_rate_upper'])}"
    if band["fitted_on"] != "class":
        return gate
    return f"pool: {gate}; own: {band['own_gate_misses']} / {band['own_gate_passes']}"


def _band(point: str, fitted: Mapping[str, Any]) -> list[str]:
    """The sections of one judge band point."""
    lines = [f"## `{point}` (judge band)", "", _band_tiers(fitted["rows_by_tier"][point]), ""]
    lines += [
        "Each class and subclass archives at or above High, sends Low up to High to the judge and "
        "reviews below Low. Rates and costs are out of fold over the subclass's own rows; the "
        "quality bar (judge misses per pass, upper bound) and the AUROC are on the rows the band is "
        "fitted on, marked `pool:` for a subclass pooled within its class. A pooled subclass also "
        "shows its own share of the bar's misses and passes, and loses its judge step "
        "(`judge_unreliable`) when its own misses per pass are above the bar.",
        "",
    ]
    rows = [
        [
            name,
            subclass,
            band["basis"],
            *_band_cutoffs(band),
            _number(band["n"]),
            _bounded(band["judge_share"], band["judge_share_upper"]),
            _bounded(band["review_rate"], band["review_rate_upper"]),
            _ratio(
                band["judge_misses"],
                band["judge_passed"],
                band["judge_miss_rate"],
                band["judge_miss_rate_upper"],
            ),
            _ratio(
                band["judge_false_alarms"],
                band["judged_safe"],
                band["judge_false_alarm_rate"],
                band["judge_false_alarm_rate_upper"],
            ),
            _gate(band),
            _ratio(
                band["wrong"],
                band["archived"] + band["judge_passed"],
                band["wrong_rate"],
                band["wrong_rate_upper"],
            ),
            _ratio(
                band["missed_archives"],
                band["archived"] + band["judge_passed"],
                band["missed_rate"],
                band["missed_rate_upper"],
            ),
            _number(band["mean_cost"]),
            _pool(band) + _bounded(band["auroc"], band["auroc_lower"], side="lower"),
            _pool(band) + _aurc(band),
        ]
        for name, subclasses in sorted(fitted["fitted"][point].items())
        for subclass, band in sorted(subclasses.items())
    ]
    header = [
        "Class",
        "Subclass",
        "Basis",
        "Low",
        "High",
        "n",
        "Judge share",
        "Review share",
        "Judge misses / passes = miss rate",
        "Judge false alarms / judged safe = false-alarm rate",
        "Quality bar: misses / passes",
        "Wrong archives / archives = wrong rate",
        "Archives that missed a key field / archives = missed-field rate",
        "Mean cost",
        "AUROC (lower bound)",
        "AURC (optimal)",
    ]
    lines += [*_table(header, rows), ""]
    quality = [
        [
            name,
            _number(item["n"]),
            f"{item['misses']} / {item['passes']}",
            _bounded(item["miss_rate"], item["miss_rate_upper"]),
            f"{item['false_alarms']} / {item['safe']}",
            _bounded(item["false_alarm_rate"], item["false_alarm_rate_upper"]),
        ]
        for name, item in sorted(fitted["judge_quality"][point].items())
    ]
    lines += [
        "The judge's own quality per class, over every scorable row whatever the band (the judge is "
        "not fitted, so these are not tuned to the rows):",
        "",
        *_table(
            ["Class", "Scorable", "Misses / passes", "Miss rate", "False alarms / safe", "False-alarm rate"],
            quality,
        ),
        "",
    ]
    lines += _no_band_load(point, fitted["fitted"][point])
    projection = fitted["projections"][point]
    projected = [
        [
            name,
            _number(item["documents"]),
            _number(item["scorable_share"]),
            _bounded(item["reviews_per_million"], item["reviews_per_million_upper"]),
            _number(item["spot_checks_per_million"]),
            _bounded(item["human_reviews_per_million"], item["human_reviews_per_million_upper"]),
            _bounded(item["judge_calls_per_million"], item["judge_calls_per_million_upper"]),
            _bounded(item["spend_per_million_usd"], item["spend_per_million_usd_upper"], 2),
        ]
        for name, item in [*sorted(projection["classes"].items()), ("all classes", projection["total"])]
    ]
    lines += [
        "Per million documents: projections from the fitted rows (their document mix and prices), "
        "not measurements. Unscorable documents follow their subclass's final band; spend includes "
        "the judge's on the documents it sees. Flagged reviews are the documents below Low plus "
        "those the judge flags, all of which go to a person, and leave out the QA spot checks "
        "(archived documents, on the score or passed by the judge, times "
        "`policy.desk.sample.rate`); human reviews are flagged reviews plus spot checks. Judge "
        "calls are not reviews.",
        "",
        *_table(
            [
                "Class",
                "Documents",
                "Scorable share",
                "Flagged reviews per million (below Low plus judge flags, no spot checks)",
                "QA spot checks per million",
                "Human reviews per million (flagged plus spot checks)",
                "Judge calls per million",
                "Model spend per million (USD)",
            ],
            projected,
        ),
        "",
    ]
    for cost, values in sorted(fitted["sweep"].get(point, {}).items()):
        lines += [f"### Sweep: `costs.{cost}` (provisional)", ""]
        rows = [
            [
                _number(step["value"]),
                name,
                subclass,
                band["basis"],
                *_band_cutoffs(band),
                _number(band["n"]),
                _number(band["judge_share"]),
                _bounded(band["review_rate"], band["review_rate_upper"]),
                _ratio(
                    band["judge_misses"],
                    band["judge_passed"],
                    band["judge_miss_rate"],
                    band["judge_miss_rate_upper"],
                ),
                _ratio(
                    band["missed_archives"],
                    band["archived"] + band["judge_passed"],
                    band["missed_rate"],
                    band["missed_rate_upper"],
                ),
                _number(band["mean_cost"]),
            ]
            for step in values
            for name, subclasses in sorted(step["classes"].items())
            for subclass, band in sorted(subclasses.items())
        ]
        header = [
            "Value",
            "Class",
            "Subclass",
            "Basis",
            "Low",
            "High",
            "n",
            "Judge share",
            "Review rate",
            "Judge miss rate per pass",
            "Missed-field rate per archive",
            "Mean cost",
        ]
        lines += [*_table(header, rows), ""]
    return lines


def render_report(fitted: Mapping[str, Any]) -> str:
    """The fitted document as a markdown report; the same document always gives the same text."""
    lines = ["# Threshold fit report", ""]
    provisional = list(fitted.get("provisional", []))
    if provisional:
        lines += [
            "> **Provisional.** This fit used provisional values, so its cutoffs and rates are not "
            "final: " + ", ".join(f"`{entry_id}`" for entry_id in provisional) + ".",
            "",
        ]
    lines += [
        f"Schema `{fitted['schema']}`. Rates and costs in the class tables are out of fold; the basis, "
        "the signal check and the ceiling costs are on all the fitting rows. When that signal check "
        "fails every row is reviewed in every fold (a cautious direction, so those rates are not "
        "strictly out of fold); when it passes, each fold is also gated on its own training rows. "
        "Unscorable documents in the projections follow the final cutoff."
        + (JUDGE_BAR_NOTE if fitted.get("judge_quality") else "")
        + AURC_NOTE,
        "",
    ]
    inputs = [[name, f"`{value[:12]}`"] for name, value in sorted(fitted["inputs"].items())]
    lines += ["## Inputs", "", *_table(["Input", "sha256 (first 12)"], inputs), ""]
    lines += _values("Costs (review units)", fitted["costs"])
    lines += _values("Method", fitted["method"])
    lines += _values("Policy", fitted["policy"])
    bands = fitted.get("judge_quality", {})
    for point, classes in sorted(fitted["fitted"].items()):
        if point in bands:
            lines += _band(point, fitted)
            continue
        lines += [f"## `{point}`", "", _tiers(fitted["rows_by_tier"][point]), ""]
        rows = [
            [
                name,
                fit["basis"],
                _cutoff(fit["cutoff"]),
                _number(fit["n"]),
                _number(fit["archived"]),
                _number(fit["unscorable"]),
                _bounded(fit["wrong_rate"], fit["wrong_rate_upper"]),
                _bounded(fit["missed_rate"], fit["missed_rate_upper"]),
                _bounded(fit["review_rate"], fit["review_rate_upper"]),
                _number(fit["mean_cost"]),
                _bounded(fit["auroc"], fit["auroc_lower"], side="lower"),
                _aurc(fit),
                f"{fit['positives']} / {fit['negatives']}",
                _ceiling(fit),
            ]
            for name, fit in sorted(classes.items())
        ]
        header = [
            "Class",
            "Basis",
            "Cutoff",
            "n",
            "Archived",
            "Unscorable",
            "Wrong rate per archive",
            "Missed-field rate per archive",
            "Review rate",
            "Mean cost",
            "AUROC (lower bound)",
            "AURC (optimal)",
            "Safe / not",
            "Ceiling",
        ]
        lines += [*_table(header, rows), ""]
        projection = fitted["projections"][point]
        human = projection["human_review"]
        projected = [
            [
                name,
                _number(item["documents"]),
                _number(item["scorable_share"]),
                _bounded(item["reviews_per_million"], item["reviews_per_million_upper"]),
                *(
                    [
                        _number(item["spot_checks_per_million"]),
                        _bounded(item["human_reviews_per_million"], item["human_reviews_per_million_upper"]),
                    ]
                    if human
                    else []
                ),
                _bounded(item["spend_per_million_usd"], item["spend_per_million_usd_upper"], 2),
            ]
            for name, item in [*sorted(projection["classes"].items()), ("all classes", projection["total"])]
        ]
        counted = (
            [
                "Flagged reviews per million (no spot checks)",
                "QA spot checks per million",
                "Human reviews per million (flagged plus spot checks)",
            ]
            if human
            else ["Documents below the cutoff per million (not human reviews)"]
        )
        meaning = (
            "Flagged reviews leave out the QA spot checks (archived documents times "
            "`policy.desk.sample.rate`); human reviews are flagged reviews plus spot checks."
            if human
            else "Documents below this cutoff go on to the next step, not to a person, so none of "
            "these figures is a human review."
        )
        lines += [
            "Per million documents: projections from the fitted rows (their document mix and "
            "prices), not measurements. Unscorable documents are included: each counts as below "
            "its class's final cutoff when its score is, and at or above it otherwise. " + meaning,
            "",
            *_table(
                ["Class", "Documents", "Scorable share", *counted, "Model spend per million (USD)"], projected
            ),
            "",
        ]
        for cost, values in sorted(fitted["sweep"].get(point, {}).items()):
            lines += [f"### Sweep: `costs.{cost}` (provisional)", ""]
            rows = [
                [
                    _number(step["value"]),
                    name,
                    fit["basis"],
                    _cutoff(fit["cutoff"]),
                    _number(fit["n"]),
                    _number(fit["archived"]),
                    _bounded(fit["wrong_rate"], fit["wrong_rate_upper"]),
                    _bounded(fit["missed_rate"], fit["missed_rate_upper"]),
                    _bounded(fit["review_rate"], fit["review_rate_upper"]),
                    _number(fit["mean_cost"]),
                ]
                for step in values
                for name, fit in sorted(step["classes"].items())
            ]
            header = [
                "Value",
                "Class",
                "Basis",
                "Cutoff",
                "n",
                "Archived",
                "Wrong rate per archive",
                "Missed-field rate per archive",
                "Review rate",
                "Mean cost",
            ]
            lines += [*_table(header, rows), ""]
    overlap = fitted.get("projection_overlap")
    if overlap:
        lines += [
            "## Projections across decision points",
            "",
            "Each decision point's projections count its own rows, and its `all classes` row is "
            "its own total: the points' reviews, spot checks and spend are not added up here, and "
            "must not be added up by hand, because a document with rows at more than one point is "
            "counted at each. Fitted points: "
            + ", ".join(f"`{point}`" for point in overlap["points"])
            + f"; documents with rows at more than one of them: {overlap['documents_at_more_than_one']}.",
            "",
        ]
    binding = fitted.get("ceiling_binding", [])
    lines += [
        "## Review ceilings that bind",
        "",
        "The ceiling moved these cutoffs off the cost-optimal one; on the fitting rows, each "
        "class's change in wrong archives and in cost per document (a pooled class can come out "
        "ahead when the move helped it):",
        "",
    ]
    lines += [
        f"- `{item['id']}`, class {item['class']}: {_change(item['extra_wrong'], 'wrong archives')}, "
        f"{_change(item['extra_mean_cost'], 'review units per document')}"
        for item in binding
    ] or ["None."]
    breaches = fitted.get("ceiling_breaches", [])
    lines += ["", "## Review ceiling breaches (out-of-fold review rate above the ceiling)", ""]
    lines += [
        f"- `{item['id']}`, class {item['class']}"
        + (f", subclass {item['subclass']}" if "subclass" in item else "")
        for item in breaches
    ] or ["None."]
    unfitted = fitted.get("unfitted", [])
    lines += ["", "## Not fitted (no rows)", ""]
    lines += [f"- `{point}`" for point in unfitted] or ["None."]
    return "\n".join(lines) + "\n"
