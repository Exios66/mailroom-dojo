"""mailroom_labels.eda.data: loading a revision with held-out refused, and the valued test.

Guards: documents of an excluded set never reach a row and are refused by id; a request for an
excluded set is refused (before any label is read, for a committed revision); an empty
exclusion is refused; the excluded sets
are the evidence rules' ``pooled_exclude_sets``; a set the split lacks, or a document with no set,
is a configuration error; a cell is valued exactly as the field evidence report counts it; an
overlay snapshot is read on top of the committed Hub snapshot.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import pytest

from labels_testkit import profile as synthetic_profile
from labels_testkit import standard_set
from mailroom_labels.eda.data import (
    EdaData,
    HeldOutRefused,
    client_paths,
    load_revision,
    resolve_revision,
    rows_from_documents,
)
from mailroom_labels.errors import ConfigError
from mailroom_labels.evidence_rules import load_evidence_rules
from mailroom_labels.labelset import load_label_set
from mailroom_labels.models import DocumentLabels, FieldLabel
from mailroom_labels.profile import ClientProfile
from mailroom_labels.splits import SplitAssignments

ROOT = Path(__file__).resolve().parents[3]
PATHS = client_paths(ROOT)


def _split(retired: dict[str, str] | None = None) -> SplitAssignments:
    by_id = {"D1": "dev", "D2": "heldout", "D3": "dev", "D4": "pool"}
    return SplitAssignments("synthetic", "0" * 64, ("dev", "heldout", "pool"), by_id, retired or {})


def _rows(tmp_path: Path, profile: ClientProfile, **kwargs: Any) -> EdaData:
    loaded = load_label_set(standard_set(tmp_path), profile)
    kwargs.setdefault("split", _split())
    split = kwargs.pop("split")
    return rows_from_documents(loaded.documents(), profile, split, **kwargs)


def test_held_out_documents_never_reach_a_row_and_are_refused_by_id(
    tmp_path: Path, profile: ClientProfile
) -> None:
    data = _rows(tmp_path, profile, exclude_sets=["heldout"])
    assert [r.document_id for r in data.rows] == ["D1", "D3", "D4"]
    assert data.excluded_documents == 1 and data.excluded_sets == ("heldout",)
    assert "heldout" not in data.sets
    with pytest.raises(HeldOutRefused):
        data.row("D2")
    assert data.row("D1").set_name == "dev"


def test_a_retired_member_counts_in_its_retired_bucket_and_can_be_excluded(
    tmp_path: Path, profile: ClientProfile
) -> None:
    split = _split(retired={"D4": "pool"})
    kept = _rows(tmp_path / "a", profile, split=split, exclude_sets=["heldout"])
    assert kept.row("D4").set_name == "pool-retired" and "pool-retired" in kept.sets
    dropped = _rows(tmp_path / "b", profile, split=split, exclude_sets=["heldout", "pool-retired"])
    with pytest.raises(HeldOutRefused):
        dropped.row("D4")


@pytest.mark.parametrize("sets", [["heldout"], ["dev", "heldout"]], ids=["alone", "with-dev"])
def test_a_request_for_an_excluded_set_is_refused(
    tmp_path: Path, profile: ClientProfile, sets: list[str]
) -> None:
    with pytest.raises(HeldOutRefused):
        _rows(tmp_path, profile, exclude_sets=["heldout"], sets=sets)


@pytest.mark.parametrize(
    ("kwargs", "split_ids"),
    [
        ({"exclude_sets": []}, None),  # an empty exclusion would count held-out documents
        ({"exclude_sets": ["held_out"]}, None),  # a misspelt excluded set never silently excludes nothing
        ({"exclude_sets": ["heldout"], "sets": ["test"]}, None),
        ({"exclude_sets": ["heldout"]}, {"D1": "dev", "D2": "heldout", "D3": "dev"}),  # D4 has no set
    ],
    ids=["empty-exclusion", "unknown-excluded-set", "unknown-counted-set", "document-without-set"],
)
def test_configuration_errors(
    tmp_path: Path, profile: ClientProfile, kwargs: dict[str, Any], split_ids: dict[str, str] | None
) -> None:
    if split_ids is not None:
        kwargs["split"] = SplitAssignments("synthetic", "0" * 64, ("dev", "heldout"), split_ids, {})
    with pytest.raises(ConfigError):
        _rows(tmp_path, profile, **kwargs)


def test_a_documented_absence_is_labelled_not_valued(tmp_path: Path, profile: ClientProfile) -> None:
    split = SplitAssignments(
        "synthetic", "0" * 64, ("dev", "heldout"), {f"D{i}": "dev" for i in range(1, 5)}, {}
    )
    d2 = _rows(tmp_path, profile, split=split, exclude_sets=["heldout"]).row("D2")
    assert d2.cells["action_items"].presence != "populated"  # the review's documented absence wins
    assert "action_items" in d2.labelled and "action_items" not in d2.valued
    assert "sender" in d2.valued


@pytest.mark.parametrize(
    ("presence", "value", "valued"),
    [
        ("populated", "x", True),
        ("populated", ["x"], True),
        ("populated", 0, True),
        ("populated", "", False),
        ("populated", "  ", False),
        ("populated", [], False),
        ("populated", {}, False),
        ("schema_documented_absence", None, False),
    ],
    ids=["text", "list", "zero", "empty-text", "blank-text", "empty-list", "empty-object", "absence"],
)
def test_valued_means_populated_and_not_empty(presence: str, value: Any, valued: bool) -> None:
    """The field evidence report's valued test: an empty value marked populated is labelled, not valued."""
    label = FieldLabel(
        value=value,
        status="hub",
        tier="ground_truth",
        presence=presence,
        source="s",
        rank="hub",
        layers_seen=(),
    )
    doc = DocumentLabels(
        document_id="D1",
        doc_class="letter",
        subclass="email",
        verified=True,
        fields={"sender": label},
        scorable_fields=frozenset({"sender"}),
    )
    split = SplitAssignments("synthetic", "0" * 64, ("dev", "heldout"), {"D1": "dev"}, {})
    row = rows_from_documents([doc], synthetic_profile(), split, exclude_sets=["heldout"]).row("D1")
    assert ("sender" in row.labelled, "sender" in row.valued) == (True, valued)


# --- the committed revision ---------------------------------------------------------------------


@lru_cache(maxsize=1)
def current() -> EdaData:
    return load_revision("current", root=ROOT)


def test_the_committed_exclusion_is_the_evidence_rules_and_refused_before_loading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rules = load_evidence_rules(PATHS.evidence_rules)
    data = current()
    assert data.excluded_sets == tuple(sorted(rules.pooled_exclude_sets)) == ("heldout", "heldout-retired")
    assert not {r.set_name for r in data.rows} & set(data.excluded_sets)
    assert data.header["excluded_sets"] == ["heldout", "heldout-retired"]

    def no_loading(*_a: Any, **_k: Any) -> None:
        raise AssertionError("labels were read before the request was refused")

    monkeypatch.setattr("mailroom_labels.labelset.load_label_set", no_loading)
    with pytest.raises(HeldOutRefused):
        load_revision("current", root=ROOT, sets=["heldout"])


def test_a_committed_held_out_document_is_refused() -> None:
    from mailroom_labels.splits import load_splits

    split = load_splits(PATHS.splits)
    held = split.document_ids("heldout")[0]
    with pytest.raises(HeldOutRefused):
        current().row(held)


def test_valued_counts_match_the_committed_field_evidence_report() -> None:
    """The EDA's pooled valued and labelled counts per class and field equal the field evidence
    report's (same revision, same exclusion, same valued test)."""
    import json

    from mailroom_labels.eda.digest import latest_evidence_report

    report = json.loads(latest_evidence_report(PATHS.reports).read_text(encoding="utf-8"))
    data = current()
    mismatched = []
    for cls, body in report["classes"].items():
        rows = data.rows_of(cls)
        for name, f in body["fields"].items():
            got = (sum(name in r.labelled for r in rows), sum(name in r.valued for r in rows))
            if got != (f["labelled"], f["valued"]):
                mismatched.append((cls, name, got, (f["labelled"], f["valued"])))
    assert mismatched == []


@pytest.mark.parametrize(
    ("revision", "expected"),
    [
        ("hub-ccd040f6", ["hub-ccd040f6"]),
        ("near-gold-2026-11-30-r4", ["hub-ccd040f6", "near-gold-2026-11-30-r4"]),
        ("current", None),
    ],
)
def test_a_revision_resolves_to_its_snapshots(revision: str, expected: list[str] | None) -> None:
    kind, dirs = resolve_revision(PATHS, revision)
    if expected is None:
        assert kind == "label_set" and len(dirs) == 5
    else:
        assert kind == "snapshot" and [d.name for d in dirs] == expected


def test_an_unknown_revision_is_a_configuration_error() -> None:
    with pytest.raises(ConfigError):
        resolve_revision(PATHS, "no-such-snapshot")
