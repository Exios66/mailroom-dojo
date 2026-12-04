"""Review causes and their families: what counts as a review and what a production policy may park on.

Guards two predecessor failures (docs/plans/2026-12-04-predecessor-lessons-design.md, L1): a
provider outage counted as human review (local-mailroom-sandbox PR 585: 60 of 78 documents), and
causes that read the ground-truth labels mixed in with the causes a live pipeline can know.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from mailroom_common.errors import ConfigError
from mailroom_dictionaries import DATA_DIR, load_dictionary, load_dictionary_dir

#: Causes whose values come from the labels (llm-mailroom src/pipeline/reconsideration.py,
#: collect_review_causes; ``needs_judge_review`` from the label-scored field result).
LABEL_READING = {"class_miss", "subclass_miss", "extraction_miss", "needs_judge_review"}

#: Causes a provider or system fault produces, not a judgement about the document.
SYSTEM_FAULTS = {"transient_exhausted", "parse_error", "reviewer_unavailable", "judge_error", "chunk_failed"}


def _family(cause: str) -> dict[str, Any]:
    key = load_dictionary("review_causes").require(cause)
    entry = load_dictionary("review_cause_families").get(
        load_dictionary("review_causes").get(key).attributes["family"]  # type: ignore[union-attr]
    )
    assert entry is not None
    return {"key": entry.key, **entry.attributes}


@pytest.mark.parametrize("cause", sorted(LABEL_READING))
def test_a_label_reading_cause_can_never_route_or_count_in_production(cause: str) -> None:
    family = _family(cause)
    assert family["key"] == "oracle"
    assert family["production_route"] is False
    assert family["counts_as_review"] is False


@pytest.mark.parametrize("cause", sorted(SYSTEM_FAULTS))
def test_a_system_fault_is_an_error_not_a_review(cause: str) -> None:
    family = _family(cause)
    assert family["key"] == "operational"
    assert family["counts_as_review"] is False
    assert family["production_route"] is True


def test_only_the_oracle_family_is_barred_from_production_routes() -> None:
    families = load_dictionary("review_cause_families")
    barred = {key for key in families if not families.get(key).attributes["production_route"]}  # type: ignore[union-attr]
    assert barred == {"oracle"}
    causes = load_dictionary("review_causes")
    oracle = {key for key in causes if causes.get(key).attributes["family"] == "oracle"}  # type: ignore[union-attr]
    assert oracle == LABEL_READING


def _copy_shipped(tmp_path: Path, name: str, edit: Any) -> Path:
    for path in DATA_DIR.glob("*.yaml"):
        (tmp_path / path.name).write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    data = yaml.safe_load((DATA_DIR / f"{name}.yaml").read_text(encoding="utf-8"))
    edit(data)
    (tmp_path / f"{name}.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    return tmp_path


def _set_family(value: Any) -> Any:
    def edit(data: dict[str, Any]) -> None:
        data["entries"][0]["attributes"] = {"family": value} if value is not None else {}

    return edit


@pytest.mark.parametrize(
    ("edit", "match"),
    [
        (_set_family("guesswork"), "family 'guesswork' is not a review cause family"),
        (_set_family(None), r"attributes must have \['family'\]"),
        (_set_family(3), "family must be a review cause family key"),
    ],
    ids=["unknown-family", "no-family", "family-not-a-string"],
)
def test_a_review_cause_without_a_known_family_is_refused(tmp_path: Path, edit: Any, match: str) -> None:
    with pytest.raises(ConfigError, match=match):
        load_dictionary_dir(_copy_shipped(tmp_path, "review_causes", edit))


def test_a_family_must_say_both_flags_as_booleans(tmp_path: Path) -> None:
    def edit(data: dict[str, Any]) -> None:
        data["entries"][0]["attributes"]["counts_as_review"] = "yes"

    with pytest.raises(ConfigError, match="counts_as_review must be true or false"):
        load_dictionary_dir(_copy_shipped(tmp_path, "review_cause_families", edit))


def test_review_causes_need_the_family_dictionary(tmp_path: Path) -> None:
    def drop(data: dict[str, Any]) -> None:
        return None

    folder = _copy_shipped(tmp_path, "review_causes", drop)
    (folder / "review_cause_families.yaml").unlink()
    with pytest.raises(ConfigError, match="review_causes needs the review_cause_families dictionary"):
        load_dictionary_dir(folder)
