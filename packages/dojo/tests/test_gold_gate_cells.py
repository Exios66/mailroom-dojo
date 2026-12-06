"""Gate cells: dev only, held-out refused, hashes not values, deterministic serialisation (G6)."""

from __future__ import annotations

import random

import pytest

from gold_gate_testkit import (
    QUEUE_HEADER,
    ROUND,
    SELECT_HEADER,
    queue_row,
    value_for,
    write_csv,
    write_decisions,
    write_split_dir,
)
from mailroom_dojo.gold_gate import (
    Candidate,
    GateInputError,
    build_cell_list,
    build_cells,
    candidate_hash,
    load_assignments,
    load_existing_gold,
    read_cells,
    read_queue,
    read_selection,
    refuse_outside_split,
    write_cells,
)


def candidate(document_id: str, field: str = "f_a", set_name: str = "dev", **extra: str) -> Candidate:
    """A synthetic dev candidate; ``extra`` overrides any other Candidate field."""
    data = {
        "document_id": document_id,
        "doc_class": "cls_a",
        "subclass": "sub_a",
        "field": field,
        "set_name": set_name,
        "value": value_for(document_id, field),
        "reason": "near_gold_reviewed",
        "schema_id": "cls_a/sub_a@v1",
    }
    return Candidate(**{**data, **extra})


def build(candidates, assignments, **kwargs):
    split, round_id = kwargs.pop("split", "dev"), kwargs.pop("round_id", ROUND)
    return build_cells(candidates, assignments, split=split, round_id=round_id, **kwargs)


@pytest.mark.parametrize("split", ["heldout", "heldout-retired", "calibration", "pool"])
def test_a_round_draws_from_dev_only(split):
    """Any split but dev is refused before a candidate is read."""
    with pytest.raises(GateInputError, match="dev only"):
        build([candidate("DOC-1", set_name=split)], {"DOC-1": split}, split=split)


@pytest.mark.parametrize(
    ("assigned", "row_set"),
    [("heldout", "dev"), ("heldout-retired", "dev"), ("heldout", "heldout"), ("dev", "heldout")],
)
def test_a_held_out_document_is_refused_whatever_its_row_says(assigned, row_set):
    """A candidate on a held-out or retired document is refused, never silently dropped."""
    with pytest.raises(GateInputError, match="held-out"):
        build(
            [candidate("DOC-ok"), candidate("DOC-h", set_name=row_set)], {"DOC-ok": "dev", "DOC-h": assigned}
        )


def test_a_row_whose_set_differs_from_its_assignment_is_refused():
    """The queue's set must agree with the committed split assignment."""
    with pytest.raises(GateInputError, match="differs from its committed assignment"):
        build([candidate("DOC-1", set_name="dev")], {"DOC-1": "calibration"})


def test_a_document_without_an_assignment_is_refused():
    """A document missing from the split list is refused, never assumed dev."""
    with pytest.raises(GateInputError, match="no split assignment"):
        build([candidate("DOC-1")], {})


def test_other_splits_and_existing_gold_are_left_out():
    """Calibration and pool candidates and already-gold cells give no cell; dev ones do."""
    candidates = [
        candidate("DOC-dev"),
        candidate("DOC-dev", field="f_gold"),
        candidate("DOC-cal", set_name="calibration"),
        candidate("DOC-pool", set_name="pool"),
    ]
    assignments = {"DOC-dev": "dev", "DOC-cal": "calibration", "DOC-pool": "pool"}
    cells = build(candidates, assignments, existing_gold={("DOC-dev", "f_gold")})
    assert [cell.key for cell in cells] == [("DOC-dev", "f_a")]


def test_without_a_selection_only_selected_core_and_family_add_rows_are_kept():
    """A placeholder selection and a not_in_schema or candidate row give no cell without --select."""
    candidates = [
        candidate("DOC-1"),
        candidate("DOC-2", schema_role="family_add"),
        candidate("DOC-3", selection_status="placeholder"),
        candidate("DOC-4", schema_role="not_in_schema"),
        candidate("DOC-5", schema_role="candidate"),
    ]
    build = build_cell_list(
        candidates, {c.document_id: "dev" for c in candidates}, split="dev", round_id=ROUND
    )
    assert [cell.document_id for cell in build.cells] == ["DOC-1", "DOC-2"]
    assert (build.on_split, build.not_in_round) == (5, 3)


def test_a_queue_without_the_selection_columns_is_refused(tmp_path):
    """read_queue needs schema_role and selection_status to apply the default round filter."""
    row = {k: v for k, v in queue_row("DOC-1", "f_a").items() if k != "schema_role"}
    with pytest.raises(GateInputError, match="lacks columns"):
        read_queue(write_csv(tmp_path / "queue.csv", list(row), [row]))


def test_only_gold_cells_that_would_be_kept_are_counted_as_gold_left_out():
    """The gold count covers cells the round would have kept, not gold keys on other splits."""
    candidates = [candidate("DOC-1"), candidate("DOC-2"), candidate("DOC-cal", set_name="calibration")]
    assignments = {"DOC-1": "dev", "DOC-2": "dev", "DOC-cal": "calibration"}
    gold = {("DOC-1", "f_a"), ("DOC-cal", "f_a"), ("DOC-9", "f_a")}
    build = build_cell_list(candidates, assignments, split="dev", round_id=ROUND, existing_gold=gold)
    assert ([c.document_id for c in build.cells], build.gold_left_out) == (["DOC-2"], 1)


@pytest.mark.parametrize("round_id", ["", "../escape", "a..b", "round one", "round/1"])
def test_a_round_id_that_is_not_a_token_is_refused(round_id):
    """A round id names a folder later, so only [A-Za-z0-9_.-]+ without '..' is accepted."""
    with pytest.raises(GateInputError, match="round id"):
        build([candidate("DOC-1")], {"DOC-1": "dev"}, round_id=round_id)


@pytest.mark.parametrize("key", ["doc_class", "subclass", "field", "schema_id"])
def test_an_empty_or_odd_id_is_refused_when_the_cell_is_built(key):
    """An empty class, subclass, field or schema id is refused by cells, not later by sample."""
    with pytest.raises(GateInputError, match="token"):
        build([candidate("DOC-1", **{key: ""})], {"DOC-1": "dev"})
    with pytest.raises(GateInputError, match="token"):
        build([candidate("DOC-1", **{key: "a b"})], {"DOC-1": "dev"})


def test_a_refusal_names_the_key_and_line_never_the_value():
    """A free-text subclass is refused by key, length and line; the text itself is not in the error."""
    text = "Free text that is not an id, at 1 Example Road"
    with pytest.raises(GateInputError) as caught:
        build([candidate("DOC-1", subclass=text, line=7)], {"DOC-1": "dev"})
    assert "Example Road" not in str(caught.value)
    assert (caught.value.context["key"], caught.value.context["line"]) == ("subclass", 7)


@pytest.mark.parametrize("fault", ["short row", "long row", "field over the csv limit"])
def test_a_malformed_queue_row_is_refused_by_line(tmp_path, fault):
    """A row with fewer or more cells than the header, or one the csv module cannot read, is refused."""
    header = ",".join(QUEUE_HEADER)
    good = ",".join(queue_row("DOC-1", "f_a")[k] for k in QUEUE_HEADER)
    bad = {
        "short row": "DOC-2,cls_a,sub_a,f_a,dev",
        "long row": good.replace("DOC-1", "DOC-2") + ",extra",
        "field over the csv limit": good.replace("DOC-1", "DOC-2").replace("synthetic value", "x" * 200_000),
    }[fault]
    path = tmp_path / "queue.csv"
    path.write_text(f"{header}\n{good}\n{bad}\n", encoding="utf-8")
    with pytest.raises(GateInputError) as caught:
        read_queue(path)
    context = caught.value.context
    assert context.get("line") == 3 or context.get("after_line") == 2


def test_a_selection_key_off_the_split_is_counted_and_order_must_be_ascii_digits(tmp_path):
    """A selected key whose candidate is not on dev is counted, not silently dropped; a review_order
    in non-ASCII digits is refused."""
    candidates = [candidate("DOC-1"), candidate("DOC-cal", set_name="calibration")]
    assignments = {"DOC-1": "dev", "DOC-cal": "calibration"}
    selection = [("DOC-cal", "f_a"), ("DOC-1", "f_a")]
    built = build_cell_list(candidates, assignments, split="dev", round_id=ROUND, selection=selection)
    assert ([c.document_id for c in built.cells], built.selected_off_split) == (["DOC-1"], 1)
    rows = [
        {
            "review_order": "\u0663",
            "review_batch": "1",
            "round_eligible": "yes",
            "doc_id": "DOC-1",
            "field": "f_a",
        }
    ]
    with pytest.raises(GateInputError, match="ASCII digits"):
        read_selection(write_csv(tmp_path / "select.csv", SELECT_HEADER, rows))


def test_a_cell_file_with_a_non_token_id_is_refused_by_key_and_row(tmp_path):
    """A hand-made cell file whose subclass is free text is refused when read, without the text."""
    path = tmp_path / "cells.jsonl"
    write_cells(path, build([candidate("DOC-1")], {"DOC-1": "dev"}))
    path.write_text(
        path.read_text(encoding="utf-8").replace('"sub_a"', '"Free text, 1 Example Road"'), encoding="utf-8"
    )
    with pytest.raises(GateInputError) as caught:
        read_cells(path)
    assert (caught.value.context["key"], caught.value.context["row"]) == ("subclass", 1)
    assert "Example Road" not in str(caught.value)


def test_a_deeply_nested_cell_line_is_refused(tmp_path):
    """A cell file line nested past the parser's depth is a refusal, not a RecursionError."""
    path = tmp_path / "cells.jsonl"
    path.write_text("[" * 100_000 + "]" * 100_000 + "\n", encoding="utf-8")
    with pytest.raises(GateInputError, match="nests too deeply"):
        read_cells(path)


def test_a_duplicate_document_field_is_refused():
    """The same (document, field) twice is refused."""
    with pytest.raises(GateInputError, match="twice"):
        build([candidate("DOC-1"), candidate("DOC-1")], {"DOC-1": "dev"})


@pytest.mark.parametrize(
    ("reason", "rank"),
    [
        ("near_gold_reviewed", 1),
        ("near_gold_two_pass", 2),
        ("multi_source_unanimous", 3),
        ("something_else", 9),
    ],
)
def test_source_rank_follows_the_reason_and_every_cell_is_silver(reason, rank):
    """The near-gold value ranks first; an unknown reason ranks last; rc.19 cells are silver."""
    (cell,) = build([candidate("DOC-1", reason=reason)], {"DOC-1": "dev"})
    assert (cell.source_rank, cell.source_tier) == (rank, "silver")


def test_a_cell_names_its_value_by_hash_only(tmp_path):
    """candidate_hash is the sha256 of the value's UTF-8 text, and no value reaches the cell file."""
    cells = build([candidate("DOC-1")], {"DOC-1": "dev"})
    assert cells[0].candidate_hash == candidate_hash(value_for("DOC-1", "f_a"))
    assert candidate_hash("café") == "850f7dc43910ff890f8879c0ed26fe697c93a067ad93a7d50f466a7028a9bf4e"
    write_cells(tmp_path / "cells.jsonl", cells)
    assert "synthetic value" not in (tmp_path / "cells.jsonl").read_text(encoding="utf-8")


def test_cells_serialise_the_same_bytes_whatever_the_input_order(tmp_path):
    """Cells are sorted by (document, field) and written as canonical JSON; they read back equal."""
    candidates = [candidate(f"DOC-{index:02d}", field=f) for index in range(12) for f in ("f_a", "f_b")]
    assignments = {c.document_id: "dev" for c in candidates}
    shuffled = candidates[:]
    random.Random(7).shuffle(shuffled)
    write_cells(tmp_path / "a.jsonl", build(candidates, assignments))
    write_cells(tmp_path / "b.jsonl", build(shuffled, assignments))
    assert (tmp_path / "a.jsonl").read_bytes() == (tmp_path / "b.jsonl").read_bytes()
    assert read_cells(tmp_path / "a.jsonl") == build(candidates, assignments)


def test_a_selection_keeps_its_eligible_rows_in_review_order(tmp_path):
    """--select keeps round_eligible == yes rows only, in review_order; a key with no candidate is refused."""
    rows = [
        {
            "review_order": "3",
            "review_batch": "1",
            "round_eligible": "yes",
            "doc_id": "DOC-1",
            "field": "f_a",
        },
        {
            "review_order": "1",
            "review_batch": "1",
            "round_eligible": "yes",
            "doc_id": "DOC-2",
            "field": "f_a",
        },
        {"review_order": "2", "review_batch": "1", "round_eligible": "no", "doc_id": "DOC-3", "field": "f_a"},
    ]
    selection = read_selection(write_csv(tmp_path / "select.csv", SELECT_HEADER, rows))
    assert selection == [("DOC-2", "f_a"), ("DOC-1", "f_a")]
    candidates = [candidate("DOC-1"), candidate("DOC-2"), candidate("DOC-3")]
    assignments = {c.document_id: "dev" for c in candidates}
    assert [c.key for c in build(candidates, assignments, selection=selection)] == selection
    with pytest.raises(GateInputError, match="no candidate"):
        build(candidates, assignments, selection=[("DOC-9", "f_a")])


def test_the_retired_list_overrides_the_assignment_and_only_human_decisions_are_gold(tmp_path):
    """A retired id reads as heldout-retired; only reviewer.model == human rows are existing gold."""
    splits = write_split_dir(tmp_path / "splits", {"DOC-1": "dev", "DOC-2": "heldout"}, retired=["DOC-1"])
    assert load_assignments(splits) == {"DOC-1": "heldout-retired", "DOC-2": "heldout"}
    decisions = write_decisions(
        tmp_path / "labels" / "decisions.jsonl", [("DOC-5", "f_a")], [("DOC-6", "f_a")]
    )
    assert load_existing_gold(decisions) == {("DOC-5", "f_a")}


def test_the_queue_reader_takes_the_schema_id_from_the_lineage(tmp_path):
    """read_queue maps schema_lineage to the schema id and keeps the value text verbatim."""
    path = write_csv(tmp_path / "queue.csv", list(queue_row("DOC-1", "f_a")), [queue_row("DOC-1", "f_a")])
    (row,) = read_queue(path)
    assert (row.schema_id, row.value, row.set_name) == ("cls_a/sub_a@v1", value_for("DOC-1", "f_a"), "dev")


def test_a_hand_made_cell_file_with_a_held_out_document_is_refused():
    """A cell list carrying a held-out document is refused before a sample or packet is made."""
    (cell,) = build([candidate("DOC-1")], {"DOC-1": "dev"})
    with pytest.raises(GateInputError, match="held-out"):
        refuse_outside_split([cell], {"DOC-1": "heldout"}, split="dev")
    with pytest.raises(GateInputError, match="not on the round's split"):
        refuse_outside_split([cell], {"DOC-1": "calibration"}, split="dev")


def test_a_cell_file_carrying_a_value_is_refused(tmp_path):
    """A cell row with an extra key (a value, say) is refused when read."""
    path = tmp_path / "cells.jsonl"
    write_cells(path, build([candidate("DOC-1")], {"DOC-1": "dev"}))
    text = path.read_text(encoding="utf-8").replace('{"candidate_hash"', '{"value":"x","candidate_hash"')
    path.write_text(text, encoding="utf-8")
    with pytest.raises(GateInputError, match="exactly the cell keys"):
        read_cells(path)
