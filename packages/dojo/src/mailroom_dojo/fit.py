"""The threshold fit: from the registry and a rows file to ``config/thresholds-fitted.yaml``.

Threshold method design, section 3, with the predecessor lessons design's L3 (the signal check,
the review ceiling and projections per million documents). :func:`fit` reads the costs, the
method values and the review ceiling from the registry (``config/thresholds.yaml``), reads one
:class:`~mailroom_dojo.statistics.cost.FitRow` per document and decision point from a JSON
Lines file, and returns the fitted document:

- ``inputs``: the sha256 of the registry file, of the rows (canonical: the rows sorted by
  decision point and document id, so the file's order does not matter), of the split files the
  rows were checked against (``splits``), of the fit code, and any hashes the caller adds (such
  as ``labels_manifest``);
- ``costs``, ``method`` and ``policy``: the values used, each with its ``provisional`` flag,
  and ``provisional``, the ids of every provisional entry the fit used;
- ``fitted``: per fitted id and class, the :class:`~mailroom_dojo.statistics.cost.ClassFit`;
  ``unfitted``: the fitted ids the rows hold nothing for;
- ``projections``: per fitted id, per class and in total, over every row (unscorable ones
  included, since they still pass the decision point and cost spend): ``documents``,
  ``scorable_share``, projected reviews per million (the scorable rows' out-of-fold reviews
  plus the unscorable rows the final cutoff reviews, over every row, with a Clopper-Pearson
  upper bound on that count) and model spend per million (mean spend times a million, with a
  seeded percentile-bootstrap upper bound, ``method.spend_bootstrap_resamples`` draws), and QA
  spot checks per million (archived documents times ``policy.desk.sample.rate``) with human
  reviews per million (flagged reviews plus spot checks, bounded). ``reviews_per_million``
  counts flagged reviews only, never spot checks. ``human_review`` says whether a point's reviews
  go to a person: always at a band point (below ``low``, or flagged by the judge), and at a
  cutoff point only when it is in ``HUMAN_REVIEW_POINTS``; where they do not (a cutoff point whose
  documents below the cutoff go on to a next step), ``reviews_per_million`` counts documents
  below the cutoff and the spot-check and human-review figures are null. Each figure is per
  decision point, over that point's rows: a document with rows at two points is counted at each,
  so two points' figures are never summed (``projection_overlap``). They are projections, not
  measurements: one document mix, one set of prices, no queueing;
- ``ceiling_binding``: every fitted id and class whose cutoff the review ceiling moved, with
  the extra wrong archives and extra mean cost (review units per document) it caused on the
  fitting rows; ``ceiling_breaches``: every fitted id and class whose out-of-fold review rate
  is above the ceiling;
- ``sweep``: per fitted id and provisional cost, each sweep value's per-class cutoff, basis,
  rates and cost;
- ``projection_overlap`` (only when two or more ids are fitted): the fitted ids and how many
  documents have rows at more than one of them, whose projected reviews each of those ids
  counts; the ids' projections are therefore never added up;
- ``rows_by_tier``: per fitted id and class, how many ``gold`` and ``ground_truth`` rows the
  numbers rest on (the label-work rule: every count names its tiers).

A fitted entry with ``per: subclass`` and ``fit: cost_min_band`` (``route.judge_band``) is fitted
as a judge band (:mod:`~mailroom_dojo.statistics.band`; judge band design, 2026-12-04): its
``fitted``, ``rows_by_tier`` and sweep go one level deeper (class, then subclass), its rows must
carry ``doc_subclass``, ``judge_pass`` and ``judge_spend_usd``, its projections add judge calls
per million, ``judge_quality`` gives the judge's miss and false-alarm rates per class, and it
reads ``policy.judge_band_class_pool`` and ``policy.judge_max_miss_rate_upper``. Those two
entries and ``judge_quality`` appear only when a band decision point has rows.

The fit reads gold and ground-truth rows only (ADR-0011) and calibration rows only (owner
ruling Q3, 2026-12-03, confirmed 2026-12-04: the calibration set feeds the fit; dev stays for
admissions and held-out for release). A row labelled silver, or whose own ``split`` is not
``calibration``, is refused with the count. Each row's document is
then checked against the committed split assignments (``splits_path``, by default
``config/clients/mailroom-dataset/splits/runbook-v2/assignments.jsonl``, and every
``<set>-retired.ids`` beside it): a document they put in any set but calibration (dev and held-out included),
leave out, or list as retired is refused, naming the first such row's number, never its id. So
no held-out document's row is fitted, whatever its ``split`` says; the fit reads the assignments
file, which lists held-out ids, only to refuse them. A row's ``label_tier`` is trusted as the
rows file gives it: no label snapshot is checked against yet, and ``--labels-manifest`` only
hashes the manifest into the inputs. Every registry value the fit reads is checked against its domain (a
cost or sweep value at least 0, ``dollars_per_review`` above 0, ``folds`` at least 2,
``confidence`` at least 0.5 and below 1, the ceiling and the AUROC floor inside [0, 1]), and a value
outside it is a :class:`ConfigError` naming the entry. :func:`write_fitted` writes canonical
YAML (sorted keys) with the sha256 of its own body (``body_sha256``), so the same inputs give
the same bytes; :func:`check` names each input whose hash has moved since a file was written, and
``fitted_body`` when the file was edited after it was written. The command line is ``mailroom-dojo fit``
(:mod:`mailroom_dojo.cli`).
"""

from __future__ import annotations

import dataclasses
import math
import numbers
import operator
import os
import random
import re
import stat
import tempfile
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Any

import yaml

import mailroom_common
from mailroom_common.errors import ConfigError, IntegrityError
from mailroom_common.hashing import hash_obj, sha256_hex
from mailroom_common.jsonl import iter_jsonl
from mailroom_common.thresholds import Registry, load_registry, registry_sha256
from mailroom_common.yamlio import load_yaml, loads_yaml

from .statistics.band import Action, BandFit, cross_fit_band_with_actions, judge_quality, sweep_band
from .statistics.bootstrap import percentile_indices, resample_means
from .statistics.calibration import clopper_pearson_upper
from .statistics.cost import ClassFit, Costs, FitRow, cross_fit_by_class, sweep

__all__ = [
    "FIT_SPLIT",
    "FIT_TIERS",
    "SCHEMA",
    "check",
    "fit",
    "read_fit_rows",
    "read_splits",
    "rows_sha256",
    "split_files",
    "write_fitted",
    "write_text_atomic",
]

#: v2 since the judge band (PR #68): a band point holds ``low`` and ``high`` per class and
#: subclass where a cutoff point holds one ``cutoff`` per class. v3 since the field risk routing
#: design (stage 1): every class and band fit also holds ``aurc`` and ``aurc_optimal``, the
#: risk-coverage measures of its signal check's rows (report only; no cutoff changes).
SCHEMA = "mailroom.thresholds_fitted/v3"
#: The fitted file's key for the sha256 of its own body (every other key, as parsed back), so
#: ``--check`` can tell a hand-edited file from the one the fit wrote.
BODY_KEY = "body_sha256"
LABEL_TIERS = ("gold", "ground_truth", "silver")
#: The label tiers a fit may read (ADR-0011): silver never sets a cutoff.
FIT_TIERS = ("gold", "ground_truth")
#: The one split a fit reads: calibration (design integration, owner ruling Q3; it replaces the
#: threshold method design's "cross-fitting on dev", owner decision 4).
FIT_SPLIT = "calibration"
#: The name pattern of a set's retired list beside the split assignments
#: (``mailroom_labels.splits``: ``<set>-retired.ids``). A retired document was already read by a
#: tuning decision, so the fit never reads it.
RETIRED_GLOB = "*-retired.ids"
PER_MILLION = 1_000_000
ROW_FIELDS = tuple(field.name for field in dataclasses.fields(FitRow))
#: The keys a judge band row adds (judge band design): optional in a rows file, required at a
#: decision point the registry fits as a band, ignored by a cutoff.
JUDGE_FIELDS = ("doc_subclass", "judge_pass", "judge_spend_usd")
REQUIRED_FIELDS = tuple(name for name in ROW_FIELDS if name not in JUDGE_FIELDS)
COST_IDS = ("wrong_archive", "missed_key_field", "dollars_per_review")
METHOD_IDS = (
    "folds",
    "seed",
    "confidence",
    "min_documents",
    "signal_min_auroc_lower",
    "spend_bootstrap_resamples",
)
POLICY_IDS = ("review_ceiling_share", "desk.sample.rate")
#: The policy a band decision point also reads; read, and listed in the fitted document, only
#: when a band decision point has rows, so a cutoff-only fit differs from one made before the
#: band only in its schema line, its code and registry hashes and its body hash.
BAND_POLICY_IDS = ("judge_band_class_pool", "judge_max_miss_rate_upper")
#: How each pairing of a fitted entry's ``per`` and ``fit`` is fitted; any other is refused.
FIT_KINDS: Mapping[tuple[str, str], str] = MappingProxyType(
    {("class", "cost_min"): "cutoff", ("subclass", "cost_min_band"): "band"}
)
#: The cutoff decision points (fitted ids without ``fitted.``) whose documents below the cutoff go
#: to a person. At any other point fitted as a cutoff, those documents go on to a next step (as
#: ``route.judge_band`` did while it was fitted as one cutoff, below which the judge decided), so
#: they are not human reviews: its projections carry no spot checks or human reviews, and the
#: report names that column by what it counts. A point fitted as a band is not listed: the judge
#: is its middle zone, so its reviews (below ``low``, or flagged by the judge) always go to a
#: person, and its projections always carry spot checks and human reviews.
HUMAN_REVIEW_POINTS = ("route.archive_cutoff",)
#: The modules whose code decides the fitted values, as ``<package>/<path>``; their bytes are
#: hashed into ``inputs``. Every workspace module the fit reaches through its imports is listed
#: (a test walks the imports and fails on one left out); package ``__init__`` files only
#: re-export and are left out.
CODE_FILES = (
    "mailroom_common/config.py",
    "mailroom_common/errors.py",
    "mailroom_common/hashing.py",
    "mailroom_common/jsonl.py",
    "mailroom_common/logging.py",
    "mailroom_common/thresholds.py",
    "mailroom_common/yamlio.py",
    "mailroom_dojo/fit.py",
    "mailroom_dojo/statistics/_checks.py",
    "mailroom_dojo/statistics/band.py",
    "mailroom_dojo/statistics/bootstrap.py",
    "mailroom_dojo/statistics/calibration.py",
    "mailroom_dojo/statistics/cost.py",
    "mailroom_dojo/statistics/risk_coverage.py",
    "mailroom_dojo/statistics/signal_check.py",
    "mailroom_dojo/values/summation.py",
)
#: Where each package in ``CODE_FILES`` is read from, looked up at call time.
CODE_ROOTS: Mapping[str, Path] = MappingProxyType(
    {
        "mailroom_dojo": Path(__file__).resolve().parent,
        "mailroom_common": Path(mailroom_common.__file__).resolve().parent,
    }
)
#: The shape of a class id, split name or decision point: the ids ``config/`` uses all match it,
#: and it keeps free text (a pipe, a newline) out of the report's tables and error messages.
TOKEN = re.compile(r"[a-z0-9][a-z0-9_.-]*")
HEADER = (
    "# Written by `mailroom-dojo fit` (mailroom_dojo.fit); never edit by hand. Rerun the fit to\n"
    "# change it, and `mailroom-dojo fit --check` to see whether an input has moved.\n"
)
SWEEP_FIELDS = (
    "archived",
    "basis",
    "cutoff",
    "mean_cost",
    "missed_rate",
    "missed_rate_upper",
    "n",
    "review_rate",
    "review_rate_upper",
    "wrong_rate",
    "wrong_rate_upper",
)
BAND_SWEEP_FIELDS = (
    "archived",
    "basis",
    "high",
    "judge_misses",
    "judge_miss_rate",
    "judge_miss_rate_upper",
    "judge_passed",
    "judge_share",
    "low",
    "mean_cost",
    "missed_archives",
    "missed_rate",
    "missed_rate_upper",
    "n",
    "review_rate",
    "review_rate_upper",
    "wrong_rate",
    "wrong_rate_upper",
)


def _text(value: Any, name: str, where: dict[str, Any]) -> str:
    if not isinstance(value, str) or not value:
        raise ConfigError(f"{name} must be a non-empty string", **where)
    return value


def _fits_a_float(value: int | float) -> bool:
    try:
        return math.isfinite(float(value))
    except OverflowError:  # a JSON integer past the float range
        return False


def _token(value: Any, name: str, where: dict[str, Any]) -> str:
    text = _text(value, name, where)
    if TOKEN.fullmatch(text) is None:
        raise ConfigError(f"{name} must be a token: lower-case letters, digits, '_', '.' or '-'", **where)
    return text


def _number(value: Any, name: str, where: dict[str, Any]) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not _fits_a_float(value):
        raise ConfigError(f"{name} must be a finite number", **where)
    return value


def _score(value: Any, where: dict[str, Any]) -> float:
    """A score is also a cutoff, which is a float: an integer past 2**53 would become a cutoff
    that merges it with its neighbour, so it is refused."""
    score = _number(value, "score", where)
    if float(score) != score:
        raise ConfigError("score must be a number a float holds exactly", **where)
    return score


def _flag(value: Any, name: str, where: dict[str, Any]) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"{name} must be true or false", **where)
    return value


def _row(data: Any, where: dict[str, Any]) -> FitRow:
    if not isinstance(data, dict):
        raise ConfigError("a fit row must be a JSON object", **where)
    unknown = sorted(set(data) - set(ROW_FIELDS))
    missing = sorted(set(REQUIRED_FIELDS) - set(data))
    if unknown or missing:
        # An unknown key is raw input: name it only when it is a token, else count it.
        named = [key for key in unknown if TOKEN.fullmatch(key)]
        others = {"unknown_not_tokens": len(unknown) - len(named)} if len(named) < len(unknown) else {}
        raise ConfigError(
            "a fit row has unknown or missing keys", unknown=named, missing=missing, **others, **where
        )
    missed = data["missed_key_fields"]
    if isinstance(missed, bool) or not isinstance(missed, int) or missed < 0:
        raise ConfigError("missed_key_fields must be a non-negative integer", **where)
    if not _fits_a_float(missed):
        raise ConfigError("missed_key_fields must be a finite number", **where)
    spend = _number(data["spend_usd"], "spend_usd", where)
    if spend < 0:
        raise ConfigError("spend_usd must not be negative", **where)
    tier = _text(data["label_tier"], "label_tier", where)
    if tier not in LABEL_TIERS:
        raise ConfigError(f"label_tier must be one of {', '.join(LABEL_TIERS)}", **where)
    doc_id = _text(data["doc_id"], "doc_id", where)
    try:
        doc_id.encode("utf-8")
    except UnicodeEncodeError:  # a lone surrogate: JSON allows it, UTF-8 and the rows hash do not
        raise ConfigError("doc_id must be UTF-8 text", **where) from None
    judge_spend = None
    if "judge_spend_usd" in data:
        judge_spend = _number(data["judge_spend_usd"], "judge_spend_usd", where)
        if judge_spend < 0:
            raise ConfigError("judge_spend_usd must not be negative", **where)
    return FitRow(
        doc_id=doc_id,
        doc_class=_token(data["doc_class"], "doc_class", where),
        score=_score(data["score"], where),
        archive_wrong=_flag(data["archive_wrong"], "archive_wrong", where),
        missed_key_fields=missed,
        spend_usd=spend,
        scorable=_flag(data["scorable"], "scorable", where),
        label_tier=tier,
        split=_token(data["split"], "split", where),
        decision_point=_token(data["decision_point"], "decision_point", where),
        doc_subclass=_token(data["doc_subclass"], "doc_subclass", where) if "doc_subclass" in data else None,
        judge_pass=_flag(data["judge_pass"], "judge_pass", where) if "judge_pass" in data else None,
        judge_spend_usd=judge_spend,
    )


def read_fit_rows(path: str | Path) -> list[FitRow]:
    """Every row of a fit rows file (JSON Lines, one object per row). The judge keys
    (``JUDGE_FIELDS``) are optional here; :func:`fit` requires them at a band decision point. A
    row with an unknown or missing key, a value of the wrong type, a number past the float range,
    or a document already given at its decision point is a :class:`ConfigError` naming its row
    number."""
    rows: list[FitRow] = []
    first_row: dict[tuple[str, str], int] = {}
    try:
        for number, data in enumerate(iter_jsonl(path), start=1):
            where = {"path": str(path), "row": number}
            row = _row(data, where)
            key = (row.decision_point, row.doc_id)
            if key in first_row:
                raise ConfigError(
                    "a document has more than one row at this decision point",
                    first_row=first_row[key],
                    **where,
                )
            first_row[key] = number
            rows.append(row)
    except IntegrityError as error:
        raise ConfigError("the fit rows file is not valid JSON Lines", **error.context) from error
    except RecursionError:
        raise ConfigError(
            "a fit row is nested too deeply to read", path=str(path), row=len(rows) + 1
        ) from None
    return rows


def rows_sha256(rows: Sequence[FitRow]) -> str:
    """The hash of the rows' content, independent of their order in the file. An absent judge key
    is left out, so a cutoff row hashes as it did before the judge band keys existed."""
    ordered = sorted(rows, key=lambda row: (row.decision_point, row.doc_id))
    return hash_obj(
        [
            {
                key: value
                for key, value in dataclasses.asdict(row).items()
                if not (key in JUDGE_FIELDS and value is None)
            }
            for row in ordered
        ]
    )


def code_sha256() -> str:
    """The hash of the modules that decide the fitted values (``CODE_FILES`` under ``CODE_ROOTS``)."""
    files = {}
    for name in CODE_FILES:
        package, relative = name.split("/", 1)
        files[name] = sha256_hex((CODE_ROOTS[package] / relative).read_bytes())
    return hash_obj(files)


def _admit(rows: Sequence[FitRow]) -> None:
    """Refuse every row labelled silver or with a split field other than ``FIT_SPLIT``; the split field is
    then checked against the committed assignments (:func:`_check_splits`)."""
    silver = sum(1 for row in rows if row.label_tier not in FIT_TIERS)
    if silver:
        raise ConfigError(
            "the fit reads gold and ground-truth rows only (ADR-0011); remove the silver rows",
            silver_rows=silver,
        )
    other = Counter(row.split for row in rows if row.split != FIT_SPLIT)
    if other:
        raise ConfigError(
            f"the fit reads {FIT_SPLIT} rows only: dev, pool and the test split never feed a fit and "
            "held-out is never fitted",
            rows_by_split=dict(sorted(other.items())),
        )


def split_files(splits_path: str | Path) -> list[Path]:
    """The split assignments file and every retired list beside it (``RETIRED_GLOB``), sorted:
    the files :func:`read_splits` reads and the ``splits`` input hash covers."""
    path = Path(splits_path)
    return [path, *sorted(path.parent.glob(RETIRED_GLOB))]


def read_splits(splits_path: str | Path) -> tuple[dict[str, str], frozenset[str]]:
    """The committed split assignments (``{document id: set}``, from each row's ``id`` and ``set``)
    and the retired document ids listed beside them (``#`` comments and blank lines skipped).

    A row that is not an object with a string ``id`` and a token ``set``, or an id given twice, is
    a :class:`ConfigError` naming the file and row number, never the id."""
    path = Path(splits_path)
    assignments: dict[str, str] = {}
    try:
        for number, data in enumerate(iter_jsonl(path), start=1):
            where = {"path": str(path), "row": number}
            if not isinstance(data, dict) or not isinstance(data.get("id"), str) or not data["id"]:
                raise ConfigError("a split assignment needs a string id", **where)
            set_name = _token(data.get("set"), "set", where)
            if data["id"] in assignments:
                raise ConfigError("a document has more than one split assignment", **where)
            assignments[data["id"]] = set_name
    except IntegrityError as error:
        raise ConfigError("the split assignments file is not valid JSON Lines", **error.context) from error
    retired: set[str] = set()
    for listed in split_files(path)[1:]:
        for line in listed.read_text(encoding="utf-8").splitlines():
            text = line.strip()
            if text and not text.startswith("#"):
                retired.add(text)
    return assignments, frozenset(retired)


def splits_sha256(splits_path: str | Path) -> str:
    """The hash of the split files the fit checked its rows against (:func:`split_files`)."""
    return hash_obj({path.name: sha256_hex(path.read_bytes()) for path in split_files(splits_path)})


def _check_splits(rows: Sequence[FitRow], splits_path: str | Path) -> None:
    """Refuse a row whose document the committed split assignments do not put in ``FIT_SPLIT``: assigned to
    another set (held-out included), absent from them, or retired. A row's own ``split`` field is
    not trusted alone. The error names the first such row's number and the counts, never an id."""
    assignments, retired = read_splits(splits_path)
    first: int | None = None
    absent = retired_rows = 0
    assigned: Counter[str] = Counter()
    for number, row in enumerate(rows, start=1):
        set_name = assignments.get(row.doc_id)
        if row.doc_id in retired:
            retired_rows += 1
        elif set_name is None:
            absent += 1
        elif set_name != FIT_SPLIT:
            assigned[set_name] += 1
        else:
            continue
        first = number if first is None else first
    if first is not None:
        raise ConfigError(
            f"the fit reads documents the split assignments put in {FIT_SPLIT} only; held-out and every "
            "other set, retired documents and documents absent from them are refused",
            row=first,
            absent_rows=absent,
            retired_rows=retired_rows,
            rows_by_assigned_set=dict(sorted(assigned.items())),
            splits=str(splits_path),
        )


def _entry(registry: Registry, entry_id: str) -> dict[str, Any]:
    entry = registry.owner_entries().get(entry_id)
    if entry is None:
        raise ConfigError("the fit needs this registry entry", entry=entry_id)
    value = registry.value(entry_id)
    if isinstance(value, list):
        raise ConfigError("the fit needs one number here, not a list", entry=entry_id)
    return {"value": value, "provisional": entry.provisional}


def _fit_dict(fit: ClassFit) -> dict[str, Any]:
    return {key: value for key, value in dataclasses.asdict(fit).items() if key != "doc_class"}


@dataclasses.dataclass(frozen=True)
class _SpendBound:
    """How the spend bound is drawn: the method's seed, resample count and confidence."""

    seed: int
    resamples: int
    confidence: float


def _spend_upper(spend_by_doc: Mapping[str, float], bound: _SpendBound) -> float | None:
    """The one-sided percentile-bootstrap upper bound on the mean spend per document, at
    ``bound.confidence``; ``None`` below two documents. Documents are taken in id order and
    the generator is seeded from ``method.seed``, so the same inputs give the same number."""
    if len(spend_by_doc) < 2:
        return None
    spend = [spend_by_doc[doc_id] for doc_id in sorted(spend_by_doc)]
    means = sorted(resample_means(spend, bound.resamples, random.Random(bound.seed)))
    return means[percentile_indices(bound.resamples, 2 * (1 - bound.confidence))[1]]


def _human_reviews(
    documents: int, reviewed: int, upper: float | None, sample_rate: float | None
) -> dict[str, float | None]:
    """QA spot checks and human reviews per million, from ``reviewed`` flagged reviews out of
    ``documents`` and the flagged reviews' upper bound ``upper`` (a share).

    Every document a decision point does not review is archived, so the spot checks are the
    ``documents - reviewed`` archives times ``sample_rate``; flagged reviews and spot checks never
    share a document, so human reviews are their sum. Human reviews rise with flagged reviews, so
    their bound is the one ``upper`` gives. All three are ``None`` when ``sample_rate`` is (the
    reviews do not go to a person) or there is no document.
    """
    if sample_rate is None or not documents:
        return dict.fromkeys(
            ("spot_checks_per_million", "human_reviews_per_million", "human_reviews_per_million_upper")
        )
    spot = (documents - reviewed) * sample_rate
    return {
        "spot_checks_per_million": spot / documents * PER_MILLION,
        "human_reviews_per_million": (reviewed + spot) / documents * PER_MILLION,
        "human_reviews_per_million_upper": (
            (upper + (1 - upper) * sample_rate) * PER_MILLION if upper is not None else None
        ),
    }


def _projection(
    fits: Sequence[ClassFit], rows: Sequence[FitRow], bound: _SpendBound, sample_rate: float | None
) -> dict[str, Any]:
    """Reviews and spend per million documents over ``rows`` (every row of ``fits``' classes).

    An unscorable row still passes the decision point and still costs spend: it is reviewed when
    its score is below its class's final cutoff (or the class has none), else archived. Flagged
    reviews (``reviews_per_million``, no spot checks) are the scorable rows' out-of-fold reviews
    plus those, over every row, with a Clopper-Pearson upper bound on that combined count. QA
    spot checks are the archived documents times ``sample_rate`` (``policy.desk.sample.rate``),
    and human reviews are flagged reviews plus spot checks; since they rise with flagged reviews,
    their upper bound is the one the flagged reviews' bound gives. ``sample_rate`` is ``None`` at
    a decision point whose documents below the cutoff do not go to a person
    (``HUMAN_REVIEW_POINTS``): there ``reviews_per_million`` counts documents below the cutoff, and
    the spot-check and human-review figures are ``None``. Spend per million carries a seeded
    percentile-bootstrap upper bound on the mean spend per document.
    """
    cutoffs = {fit.doc_class: fit.cutoff for fit in fits}
    documents = len(rows)
    scorable = sum(fit.n for fit in fits)
    unscorable_reviewed = sum(
        1
        for row in rows
        if not row.scorable and (cutoffs[row.doc_class] is None or row.score < cutoffs[row.doc_class])
    )
    reviewed = sum(fit.reviewed for fit in fits) + unscorable_reviewed
    spend = math.fsum(row.spend_usd for row in rows)
    upper = clopper_pearson_upper(reviewed, documents, confidence=bound.confidence)
    spend_upper = _spend_upper({row.doc_id: row.spend_usd for row in rows}, bound)
    return {
        "documents": documents,
        "scorable_share": scorable / documents if documents else None,
        "reviews_per_million": reviewed / documents * PER_MILLION if documents else None,
        "reviews_per_million_upper": upper * PER_MILLION if upper is not None else None,
        **_human_reviews(documents, reviewed, upper, sample_rate),
        "spend_per_million_usd": spend / documents * PER_MILLION if documents else None,
        "spend_per_million_usd_upper": spend_upper * PER_MILLION if spend_upper is not None else None,
    }


def _whole(value: Any, entry_id: str, *, at_least: int | None = None, at_most: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, numbers.Integral):
        raise ConfigError("the fit needs a whole number here", entry=entry_id)
    if at_least is not None and value < at_least:
        raise ConfigError(
            f"the fit needs a whole number of at least {at_least} here", entry=entry_id, value=value
        )
    if at_most is not None and value > at_most:
        raise ConfigError(
            f"the fit needs a whole number of at most {at_most} here", entry=entry_id, value=value
        )
    return int(value)


#: A guard, not a tuning value: the spend bound holds one mean per bootstrap draw in memory, so
#: a registry value past this is refused rather than allowed to exhaust it.
MAX_SPEND_RESAMPLES = 100_000

_HOLDS = MappingProxyType(
    {"at least": operator.ge, "above": operator.gt, "at most": operator.le, "below": operator.lt}
)


def _real(
    value: Any,
    entry_id: str,
    *,
    at_least: float | None = None,
    above: float | None = None,
    at_most: float | None = None,
    below: float | None = None,
) -> float:
    """A registry number checked against its domain; a value outside it is a ConfigError naming the entry."""
    if isinstance(value, bool) or not isinstance(value, numbers.Real) or not _fits_a_float(value):
        raise ConfigError("the fit needs a finite number here", entry=entry_id)
    number = float(value)
    limits = [
        (word, limit)
        for word, limit in (("at least", at_least), ("above", above), ("at most", at_most), ("below", below))
        if limit is not None
    ]
    if not all(_HOLDS[word](number, limit) for word, limit in limits):
        domain = " and ".join(f"{word} {limit:g}" for word, limit in limits)
        raise ConfigError(f"the fit needs a number {domain} here", entry=entry_id, value=number)
    return number


#: Each cost's domain: what :class:`~mailroom_dojo.statistics.cost.Costs` accepts.
COST_DOMAINS: Mapping[str, tuple[str, float]] = MappingProxyType(
    {
        "wrong_archive": ("at_least", 0.0),
        "missed_key_field": ("at_least", 0.0),
        "dollars_per_review": ("above", 0.0),
    }
)


_NOT_FINITE = (
    "a fitted value is not finite: spend_usd, judge_spend_usd or a cost is too large to compute with"
)


def _all_finite(value: Any) -> bool:
    """Whether every number in a nested structure of dicts and lists is finite."""
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, Mapping):
        return all(_all_finite(item) for item in value.values())
    if isinstance(value, list):
        return all(_all_finite(item) for item in value)
    return True


def _fit_point(
    point: str,
    point_rows: Sequence[FitRow],
    costs: Costs,
    arguments: Mapping[str, Any],
    bound: _SpendBound,
    sample_rate: float,
    sweeps: Mapping[str, Sequence[float]],
) -> dict[str, Any]:
    """One decision point's fitted classes, projections, ceiling lists and sweep."""
    human = point in HUMAN_REVIEW_POINTS
    rate = sample_rate if human else None
    fits = cross_fit_by_class(point_rows, costs, **arguments)
    swept = sweep(point_rows, costs, sweeps, **arguments)
    class_rows: dict[str, list[FitRow]] = {}
    for row in point_rows:
        class_rows.setdefault(row.doc_class, []).append(row)
    return {
        "rows_by_tier": {
            name: {tier: sum(1 for row in mine if row.label_tier == tier) for tier in FIT_TIERS}
            for name, mine in class_rows.items()
        },
        "fitted": {fit.doc_class: _fit_dict(fit) for fit in fits},
        "projections": {
            "human_review": human,
            "classes": {
                fit.doc_class: _projection([fit], class_rows[fit.doc_class], bound, rate) for fit in fits
            },
            "total": _projection(fits, point_rows, bound, rate),
        },
        "breaches": [{"id": point, "class": fit.doc_class} for fit in fits if fit.ceiling_breached],
        "binding": [
            {
                "id": point,
                "class": fit.doc_class,
                "extra_wrong": fit.ceiling_extra_wrong,
                "extra_mean_cost": fit.ceiling_extra_mean_cost,
            }
            for fit in fits
            if fit.ceiling_binds
        ],
        "sweep": {
            name: [
                {
                    "value": value,
                    "classes": {
                        fit.doc_class: {key: getattr(fit, key) for key in SWEEP_FIELDS} for fit in fits_at
                    },
                }
                for value, fits_at in values
            ]
            for name, values in swept.items()
        },
    }


def _band_projection(
    rows: Sequence[FitRow],
    scorable: int,
    actions: Mapping[str, Action],
    bound: _SpendBound,
    sample_rate: float,
) -> dict[str, Any]:
    """Reviews, QA spot checks, human reviews, judge calls and spend per million documents over
    ``rows`` at a band point.

    Each row's action is out of fold when it is scorable, and by its subclass's final band when
    it is not (it still passes the decision point and costs spend). A judged row is reviewed
    when the judge flags it, and its judge spend is added to its pipeline spend. A band's
    reviews go to a person (the judge is the band's middle zone), so flagged reviews
    (``reviews_per_million``: below ``low`` plus the judge's flags, no spot checks) are human
    reviews; the archives (on the score, plus the judge's passes) draw QA spot checks at
    ``sample_rate`` (:func:`_human_reviews`).
    """
    documents = len(rows)
    judged = [row for row in rows if actions[row.doc_id] == "judge"]
    reviewed = sum(1 for row in rows if actions[row.doc_id] == "review") + sum(
        1 for row in judged if not row.judge_pass
    )
    spend = {row.doc_id: row.spend_usd for row in rows}
    for row in judged:
        spend[row.doc_id] += row.judge_spend_usd or 0.0
    review_upper = clopper_pearson_upper(reviewed, documents, confidence=bound.confidence)
    judge_upper = clopper_pearson_upper(len(judged), documents, confidence=bound.confidence)
    spend_upper = _spend_upper(spend, bound)

    def per_million(count: float, upper: float | None) -> tuple[float | None, float | None]:
        return (
            count / documents * PER_MILLION if documents else None,
            upper * PER_MILLION if upper is not None else None,
        )

    reviews, reviews_upper = per_million(reviewed, review_upper)
    calls, calls_upper = per_million(len(judged), judge_upper)
    dollars, dollars_upper = per_million(math.fsum(spend.values()), spend_upper)
    return {
        "documents": documents,
        "scorable_share": scorable / documents if documents else None,
        "reviews_per_million": reviews,
        "reviews_per_million_upper": reviews_upper,
        **_human_reviews(documents, reviewed, review_upper, sample_rate),
        "judge_calls_per_million": calls,
        "judge_calls_per_million_upper": calls_upper,
        "spend_per_million_usd": dollars,
        "spend_per_million_usd_upper": dollars_upper,
    }


def _band_dict(fit: BandFit) -> dict[str, Any]:
    return {
        key: value
        for key, value in dataclasses.asdict(fit).items()
        if key not in ("doc_class", "doc_subclass")
    }


def _nested(fits: Sequence[BandFit], value: Any) -> dict[str, dict[str, Any]]:
    """``{class: {subclass: value(fit)}}``."""
    out: dict[str, dict[str, Any]] = {}
    for item in fits:
        out.setdefault(item.doc_class, {})[item.doc_subclass] = value(item)
    return out


def _fit_band_point(
    point: str,
    point_rows: Sequence[FitRow],
    costs: Costs,
    arguments: Mapping[str, Any],
    bound: _SpendBound,
    sample_rate: float,
    sweeps: Mapping[str, Sequence[float]],
) -> dict[str, Any]:
    """One band decision point's bands per class and subclass, judge quality, projections and sweep."""
    fits, actions = cross_fit_band_with_actions(point_rows, costs, **arguments)
    swept = sweep_band(point_rows, costs, sweeps, **arguments)
    class_rows: dict[str, list[FitRow]] = {}
    tiers: dict[str, dict[str, dict[str, int]]] = {}
    for row in point_rows:
        class_rows.setdefault(row.doc_class, []).append(row)
        counts = tiers.setdefault(row.doc_class, {}).setdefault(
            str(row.doc_subclass), dict.fromkeys(FIT_TIERS, 0)
        )
        counts[row.label_tier] += 1
    quality = judge_quality(point_rows, confidence=arguments["confidence"])
    return {
        "rows_by_tier": tiers,
        "fitted": _nested(fits, _band_dict),
        "judge_quality": {
            item.doc_class: {k: v for k, v in dataclasses.asdict(item).items() if k != "doc_class"}
            for item in quality
        },
        "projections": {
            "human_review": True,
            "classes": {
                name: _band_projection(
                    mine, sum(fit.n for fit in fits if fit.doc_class == name), actions, bound, sample_rate
                )
                for name, mine in sorted(class_rows.items())
            },
            "total": _band_projection(point_rows, sum(fit.n for fit in fits), actions, bound, sample_rate),
        },
        "breaches": [
            {"id": point, "class": fit.doc_class, "subclass": fit.doc_subclass}
            for fit in fits
            if fit.ceiling_breached
        ],
        "binding": [],
        "sweep": {
            name: [
                {
                    "value": value,
                    "classes": _nested(
                        fits_at, lambda fit: {key: getattr(fit, key) for key in BAND_SWEEP_FIELDS}
                    ),
                }
                for value, fits_at in values
            ]
            for name, values in swept.items()
        },
    }


def _fit_kinds(registry: Registry) -> dict[str, str]:
    """Each fitted id (without ``fitted.``) and how it is fitted: ``cutoff`` or ``band``."""
    kinds = {}
    for point, entry in registry.fitted.items():
        kind = FIT_KINDS.get((entry.per, entry.fit))
        if kind is None:
            raise ConfigError(
                "the fit has no method for this pairing of per and fit",
                entry=f"fitted.{point}",
                per=entry.per,
                fit=entry.fit,
            )
        kinds[point] = kind
    return kinds


def _band_rows_complete(point: str, point_rows: Sequence[FitRow]) -> None:
    lacking = sum(1 for row in point_rows if any(getattr(row, name) is None for name in JUDGE_FIELDS))
    if lacking:
        raise ConfigError(
            "rows at a judge band decision point need doc_subclass, judge_pass and judge_spend_usd",
            decision_point=point,
            rows_lacking=lacking,
        )


#: The input hashes the fit computes itself; a caller-given hash may not take one of these names.
OWN_INPUTS = ("registry", "rows", "splits", "code")


def _refuse_own_names(inputs: Mapping[str, str]) -> None:
    clash = sorted(set(inputs) & set(OWN_INPUTS))
    if clash:
        raise ConfigError("these input names are the fit's own", names=clash)


def fit(
    registry_path: str | Path,
    rows_path: str | Path,
    *,
    splits_path: str | Path,
    inputs: Mapping[str, str],
) -> dict[str, Any]:
    """Fit every registered decision point the rows hold, and return the fitted document.

    ``splits_path`` is the split assignments file every row's document is checked against
    (:func:`read_splits`). ``inputs`` adds caller-given hashes (for example ``labels_manifest``)
    to the document's ``inputs``; they may not reuse the names ``registry``, ``rows``, ``splits``
    or ``code``.
    """
    _refuse_own_names(inputs)
    # Hash the registry on both sides of the read, so the hash recorded is that of the bytes
    # the settings were parsed from (rows are hashed from the parsed rows themselves).
    registry_hash = registry_sha256(registry_path)
    registry = load_registry(registry_path)
    if registry_sha256(registry_path) != registry_hash:
        raise ConfigError("the registry changed while the fit read it", path=str(registry_path))
    rows = read_fit_rows(rows_path)
    _admit(rows)
    # The same for the split files: the hash recorded is that of the files the rows were checked
    # against, so a document retired later makes ``--check`` name ``splits``.
    splits_hash = splits_sha256(splits_path)
    _check_splits(rows, splits_path)
    if splits_sha256(splits_path) != splits_hash:
        raise ConfigError("the split files changed while the fit read them", splits=str(splits_path))
    costs_used = {name: _entry(registry, f"costs.{name}") for name in COST_IDS}
    method = {name: _entry(registry, f"method.{name}") for name in METHOD_IDS}
    policy = {name: _entry(registry, f"policy.{name}") for name in POLICY_IDS}
    costs = Costs(
        **{
            name: _real(entry["value"], f"costs.{name}", **dict([COST_DOMAINS[name]]))
            for name, entry in costs_used.items()
        }
    )
    arguments: dict[str, Any] = {
        "folds": _whole(method["folds"]["value"], "method.folds", at_least=2),
        "seed": _whole(method["seed"]["value"], "method.seed"),
        # At least 0.5: below it the signal check's one-sided "lower" bound sits above the AUROC.
        "confidence": _real(method["confidence"]["value"], "method.confidence", at_least=0.5, below=1.0),
        "min_documents": _whole(method["min_documents"]["value"], "method.min_documents", at_least=0),
        "signal_min_auroc_lower": _real(
            method["signal_min_auroc_lower"]["value"],
            "method.signal_min_auroc_lower",
            at_least=0.0,
            at_most=1.0,
        ),
        "review_ceiling_share": _real(
            policy["review_ceiling_share"]["value"], "policy.review_ceiling_share", at_least=0.0, at_most=1.0
        ),
    }
    bound = _SpendBound(
        seed=arguments["seed"],
        resamples=_whole(
            method["spend_bootstrap_resamples"]["value"],
            "method.spend_bootstrap_resamples",
            at_least=1,
            at_most=MAX_SPEND_RESAMPLES,
        ),
        confidence=arguments["confidence"],
    )
    sample_rate = _real(
        policy["desk.sample.rate"]["value"], "policy.desk.sample.rate", at_least=0.0, at_most=1.0
    )
    registered = [entry_id.removeprefix("fitted.") for entry_id in registry.fitted_ids()]
    kinds = _fit_kinds(registry)
    unknown = sorted({row.decision_point for row in rows} - set(registered))
    if unknown:
        raise ConfigError("rows name a decision point the registry does not hold", decision_points=unknown)
    rows_by_point: dict[str, list[FitRow]] = {}
    for row in rows:
        rows_by_point.setdefault(row.decision_point, []).append(row)
    band_points = [point for point in registered if kinds[point] == "band" and point in rows_by_point]
    for point in band_points:
        _band_rows_complete(point, rows_by_point[point])
    band_arguments: dict[str, Any] = {}
    if band_points:
        policy |= {name: _entry(registry, f"policy.{name}") for name in BAND_POLICY_IDS}
        pool = _whole(policy["judge_band_class_pool"]["value"], "policy.judge_band_class_pool", at_least=0)
        if pool > 1:
            raise ConfigError(
                "the fit needs 0 (review all) or 1 (pool within the class) here",
                entry="policy.judge_band_class_pool",
                value=pool,
            )
        band_arguments = {
            **arguments,
            "judge_max_miss_rate_upper": _real(
                policy["judge_max_miss_rate_upper"]["value"],
                "policy.judge_max_miss_rate_upper",
                at_least=0.0,
                at_most=1.0,
            ),
            "class_pool": pool == 1,
        }
    sweeps = {
        name: [
            _real(value, f"costs.{name}", **dict([COST_DOMAINS[name]]))
            for value in registry.costs.entries[name].sweep
        ]
        for name in COST_IDS
        if costs_used[name]["provisional"]
    }
    fitted: dict[str, Any] = {}
    projections: dict[str, Any] = {}
    sweep_out: dict[str, Any] = {}
    rows_by_tier: dict[str, Any] = {}
    breaches: list[dict[str, str]] = []
    binding: list[dict[str, Any]] = []
    quality: dict[str, Any] = {}
    for point in registered:
        point_rows = rows_by_point.get(point, [])
        if not point_rows:
            continue
        try:
            if kinds[point] == "band":
                part = _fit_band_point(point, point_rows, costs, band_arguments, bound, sample_rate, sweeps)
                quality[point] = part["judge_quality"]
            else:
                part = _fit_point(point, point_rows, costs, arguments, bound, sample_rate, sweeps)
        except OverflowError:  # a total past the float range, such as spend near the float maximum
            raise ConfigError(_NOT_FINITE, decision_point=point) from None
        if not _all_finite(part):
            raise ConfigError(_NOT_FINITE, decision_point=point)
        fitted[point] = part["fitted"]
        projections[point] = part["projections"]
        sweep_out[point] = part["sweep"]
        rows_by_tier[point] = part["rows_by_tier"]
        breaches += part["breaches"]
        binding += part["binding"]
    used = (
        {f"costs.{name}" for name in COST_IDS}
        | {f"method.{name}" for name in METHOD_IDS}
        | {f"policy.{name}" for name in policy}
    )
    # Only a fit with a band point carries judge_quality, and only one with two or more fitted
    # points carries projection_overlap, so a cutoff-only fit gains no key.
    extra: dict[str, Any] = {"judge_quality": quality} if quality else {}
    if len(fitted) > 1:
        extra["projection_overlap"] = _overlap(rows_by_point, sorted(fitted))
    return {
        "schema": SCHEMA,
        "inputs": {
            "registry": registry_hash,
            "rows": rows_sha256(rows),
            "splits": splits_hash,
            "code": code_sha256(),
            **dict(inputs),
        },
        "costs": costs_used,
        "method": method,
        "policy": policy,
        "provisional": [entry_id for entry_id in registry.provisional_ids() if entry_id in used],
        "fitted": fitted,
        "unfitted": [point for point in registered if point not in fitted],
        "projections": projections,
        "rows_by_tier": rows_by_tier,
        "ceiling_binding": binding,
        "ceiling_breaches": breaches,
        "sweep": sweep_out,
        **extra,
    }


def _overlap(rows_by_point: Mapping[str, Sequence[FitRow]], points: Sequence[str]) -> dict[str, Any]:
    """The fitted points and how many documents have rows at more than one of them.

    Each point's projections count its own rows, so such a document's reviews and spot checks are
    counted once at each point: the points' figures are never summed, and the report says so.
    """
    seen = Counter(doc_id for point in points for doc_id in {row.doc_id for row in rows_by_point[point]})
    return {"points": list(points), "documents_at_more_than_one": sum(1 for n in seen.values() if n > 1)}


def _dump(doc: Mapping[str, Any]) -> str:
    return yaml.safe_dump(dict(doc), sort_keys=True, default_flow_style=False, allow_unicode=True, width=4096)


def body_sha256(doc: Mapping[str, Any]) -> str:
    """The hash of a fitted document's body: every key but ``BODY_KEY``, as canonical JSON."""
    return hash_obj({key: value for key, value in doc.items() if key != BODY_KEY})


def dumps_fitted(doc: Mapping[str, Any]) -> str:
    """The fitted document as canonical YAML: a header, sorted keys, block style, and under
    ``BODY_KEY`` the hash of the body as a reader parses it back (so what :func:`check` reads
    hashes the same)."""
    body = {key: value for key, value in doc.items() if key != BODY_KEY}
    digest = body_sha256(loads_yaml(_dump(body)))
    return HEADER + _dump({**body, BODY_KEY: digest})


def write_text_atomic(text: str, path: str | Path, *, mode: int | None = None) -> None:
    """Replace ``path`` with ``text`` so a crash leaves the old file or the new one, never a torn one.

    The text goes to a temporary file in the same folder, which is flushed and fsynced, then
    moved over ``path`` with ``os.replace``; the folder is then fsynced so the rename lasts. If
    anything fails before the rename, the temporary file is removed and the old file is kept; if
    the folder sync fails after it, the error is raised, and ``path`` already holds the new text
    though the rename may not survive a crash.
    The new file keeps the old one's permission bits, or gets ``0644`` when there was none
    (``mkstemp`` alone would leave ``0600``). A caller that passes ``mode`` gets exactly that
    mode, a rewrite too (the intake classifier's private files).
    """
    target = Path(path)
    if mode is None:
        try:
            mode = stat.S_IMODE(target.stat().st_mode)
        except FileNotFoundError:
            mode = 0o644
    handle, temporary = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    try:
        # The stream owns the descriptor from here, so a failure setting the mode closes it too.
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            os.chmod(temporary, mode)
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    _fsync_folder(target.parent)


def _fsync_folder(folder: Path) -> None:
    """Sync the folder so a rename in it lasts. A platform with no ``O_DIRECTORY`` (Windows)
    cannot open a folder to sync it, so there the rename is all we have; anywhere else an error
    opening or syncing the folder is raised, never read as success."""
    if not hasattr(os, "O_DIRECTORY"):
        return
    descriptor = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write_fitted(doc: Mapping[str, Any], path: str | Path) -> None:
    """Write the fitted document atomically (:func:`write_text_atomic`)."""
    write_text_atomic(dumps_fitted(doc), path)


def check(
    path: str | Path,
    registry_path: str | Path,
    rows_path: str | Path,
    *,
    splits_path: str | Path,
    inputs: Mapping[str, str] | None = None,
) -> list[str]:
    """The names of every input whose hash differs from the fitted file's, sorted; empty when
    the file is current. An input the file records but the caller did not give (or the reverse)
    counts as moved; a caller hash named like one :func:`fit` computes (``OWN_INPUTS``) is a
    :class:`ConfigError`, as in :func:`fit`. ``fitted_body`` is named when the file's body no
    longer hashes to the ``BODY_KEY`` it records (edited by hand, or written without one). A
    missing or unreadable fitted file is ``["fitted_file"]``."""
    _refuse_own_names(inputs or {})
    try:
        stored = load_yaml(path)
    except (OSError, ConfigError):
        return ["fitted_file"]
    recorded = stored.get("inputs") if isinstance(stored, dict) else None
    if not isinstance(recorded, dict):
        return ["fitted_file"]
    current = {
        "registry": registry_sha256(registry_path),
        "rows": rows_sha256(read_fit_rows(rows_path)),
        "splits": splits_sha256(splits_path),
        "code": code_sha256(),
        **dict(inputs or {}),
    }
    moved = [name for name in set(recorded) | set(current) if recorded.get(name) != current.get(name)]
    try:
        edited = stored.get(BODY_KEY) != body_sha256(stored)
    except (TypeError, ValueError):  # a hand edit JSON cannot encode (a date, a non-string key, NaN)
        edited = True
    if edited:
        moved.append("fitted_body")
    return sorted(moved)
