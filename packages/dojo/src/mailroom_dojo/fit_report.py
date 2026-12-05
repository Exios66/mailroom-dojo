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
provisional cost. It carries counts, rates, hashes and class names only, never a document id
or text. ``mailroom-dojo fit --report <path>``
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


def _cutoff(value: Any) -> str:
    return "none (review all)" if value is None else repr(float(value))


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
        "Unscorable documents in the projections follow the final cutoff.",
        "",
    ]
    inputs = [[name, f"`{value[:12]}`"] for name, value in sorted(fitted["inputs"].items())]
    lines += ["## Inputs", "", *_table(["Input", "sha256 (first 12)"], inputs), ""]
    lines += _values("Costs (review units)", fitted["costs"])
    lines += _values("Method", fitted["method"])
    lines += _values("Policy", fitted["policy"])
    for point, classes in sorted(fitted["fitted"].items()):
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
    lines += [f"- `{item['id']}`, class {item['class']}" for item in breaches] or ["None."]
    unfitted = fitted.get("unfitted", [])
    lines += ["", "## Not fitted (no rows)", ""]
    lines += [f"- `{point}`" for point in unfitted] or ["None."]
    return "\n".join(lines) + "\n"
