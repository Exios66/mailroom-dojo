"""The resolver against a hand-written oracle, its invariants under random layers, the
sandbox-parity table, and the clean synthetic set resolved by hand."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from labels_testkit import (
    hub_row,
    interim_row,
    make_snapshot,
    near_gold_row,
    profile,
    review_row,
    review_row_v2,
    staged_row,
    text_hash,
)
from mailroom_labels.layers import CURRENT_LAYER_SCHEMA, corpus_index, read_layers
from mailroom_labels.models import PRESENCES, CorpusEntry, LayerRecord
from mailroom_labels.quality import check_dirs
from mailroom_labels.resolve import resolve
from mailroom_labels.snapshot import load_snapshot_set

PROFILE = profile()

# --- the oracle ---------------------------------------------------------------------
# Written from the plan's decision 1 and 4, independently of resolve.py: a table of rank
# positions, a staleness rule and a scorability rule. It hard-codes the synthetic
# profile's precedence on purpose, so a profile-reading bug in resolve.py shows up.

ORACLE_RANK = {
    "review:gold": 0,
    "interim:correction": 1,
    "staged": 2,
    "hub": 3,
    "review:near_gold": 4,
    "interim:gap_fill": 5,
    "interim:derived": 6,
    "hub:absent": 7,
    "near_gold": 8,
}
ORACLE_STATUS = {
    "review:gold": "gold",
    "interim:correction": "interim",
    "hub": "hub",
    "interim:gap_fill": "interim",
    "interim:derived": "interim",
    "review:near_gold": "near_gold",
    "hub:absent": "hub",
    "near_gold": "near_gold",
    "staged": "staged",
}
ORACLE_TIER = {
    "gold": "gold",
    "hub": "ground_truth",
    "interim": "silver",
    "near_gold": "silver",
    "staged": "silver",
}
ORACLE_FIELDS = {
    "letter": {"sender", "recipient", "sent_on", "urgency", "action_items", "amount"},
    "filing": {"entity", "filing_id", "signers", "kind"},
}


def oracle_stale(r: LayerRecord, entry: CorpusEntry | None) -> bool:
    """A label disagrees with the index: hash not a prefix of the indexed hash, or class differs."""
    if entry is None:
        return False
    if r.content_sha256 is not None and not (entry.content_sha256 or "").startswith(r.content_sha256):
        return True
    if r.doc_class is not None and r.doc_class != entry.doc_class:
        return True
    if r.layer == "staged":  # a staged subclass is a reviewed correction
        return False
    return r.subclass is not None and r.subclass != entry.subclass


def oracle(records: list[LayerRecord], index: dict[str, CorpusEntry]) -> dict:
    out = {}
    for doc in sorted({r.document_id for r in records} | set(index)):
        mine = [r for r in records if r.document_id == doc]
        entry = index.get(doc)

        subs = {r.subclass for r in mine if r.layer == "staged" and r.subclass and not oracle_stale(r, entry)}

        def stale(r: LayerRecord, entry: CorpusEntry | None = entry, subs: set = subs) -> bool:
            if r.layer == "staged" and r.subclass and len(subs) > 1:
                return True  # staged cuts that disagree on the subclass
            return oracle_stale(r, entry)

        verified = entry is not None and entry.text_verified and not any(stale(r) for r in mine)
        doc_class = (
            entry.doc_class
            if entry
            else next(
                (
                    r.doc_class
                    for r in sorted(mine, key=lambda r: (r.snapshot_id, r.file, r.line))
                    if r.doc_class
                ),
                None,
            )
        )
        fields, untrusted = {}, set()
        for fld in sorted({r.field for r in mine}):
            truth = [r for r in mine if r.field == fld and not stale(r) and r.rank in ORACLE_RANK]
            if not truth:
                untrusted.add(fld)
                continue
            win = sorted(
                truth,
                key=lambda r: (
                    ORACLE_RANK[r.rank],
                    r.snapshot_id,
                    r.file,
                    r.line,
                    json.dumps(r.value, sort_keys=True),
                ),
            )[0]
            if win.rank in ("review:gold", "staged"):  # equal to a Hub label: the Hub label stays
                same = [
                    r
                    for r in truth
                    if r.rank in ("hub", "hub:absent")
                    and r.presence == win.presence
                    and json.dumps(r.value, sort_keys=True) == json.dumps(win.value, sort_keys=True)
                ]
                if same:
                    win = sorted(same, key=lambda r: (ORACLE_RANK[r.rank], r.snapshot_id, r.file, r.line))[0]
            status = ORACLE_STATUS[win.rank]
            fields[fld] = (win.value, status, ORACLE_TIER[status], win.rank, win.presence)
        scorable = {
            f
            for f, (_, _, _, _, presence) in fields.items()
            if verified and f in ORACLE_FIELDS.get(doc_class, set()) and presence != "not_applicable"
        }
        out[doc] = (verified, fields, untrusted, scorable)
    return out


def as_oracle_shape(docs) -> dict:
    return {
        d.document_id: (
            d.verified,
            {f: (lab.value, lab.status, lab.tier, lab.rank, lab.presence) for f, lab in d.fields.items()},
            set(d.untrusted),
            set(d.scorable_fields),
        )
        for d in docs
    }


# --- strategies ---------------------------------------------------------------------

DOCS = ("D1", "D2", "D3")
FIELDS = ("sender", "recipient", "urgency", "entity", "zzz")
RANK_CHOICES = (*ORACLE_RANK, "interim:disputed")
LAYER_OF = {"hub": "hub", "hub:absent": "hub", "near_gold": "near_gold"}


@st.composite
def layer_sets(draw):
    n = draw(st.integers(0, 14))
    records = []
    for i in range(n):
        doc = draw(st.sampled_from(DOCS))
        rank = draw(st.sampled_from(RANK_CHOICES))
        layer = LAYER_OF.get(rank, rank.split(":")[0])
        sha = draw(st.sampled_from([None, "good", "good", "bad"]))
        records.append(
            LayerRecord(
                document_id=doc,
                field=draw(st.sampled_from(FIELDS)),
                value=draw(st.sampled_from(["a", "b", None, ["x"]])),
                presence=draw(st.sampled_from(PRESENCES)),
                rank=rank,
                layer=layer,
                native_status=rank,
                source=f"src-{rank}",
                content_sha256=None if sha is None else (text_hash(doc)[:16] if sha == "good" else "0" * 16),
                doc_class=draw(st.sampled_from([None, "letter", "letter", "filing"])),
                subclass=draw(st.sampled_from([None, "email", "memo"])),
                snapshot_id=f"s{draw(st.integers(0, 2))}",
                file="rows.jsonl",
                line=i + 1,
            )
        )
    index = {}
    for doc in DOCS:
        if draw(st.booleans()) or doc == "D1":
            index[doc] = CorpusEntry(
                document_id=doc,
                doc_class="letter",
                subclass=draw(st.sampled_from(["email", None])),
                content_sha256=draw(st.sampled_from([text_hash(doc), text_hash(doc), None])),
                text_verified=draw(st.booleans()) or doc == "D1",
            )
    return records, index


@given(layer_sets())
def test_resolver_equals_the_oracle(data) -> None:
    records, index = data
    assert as_oracle_shape(resolve(records, PROFILE, index)) == oracle(records, index)


def _value_json(value: object) -> str:
    return json.dumps(value, sort_keys=True)


def _one_cell(*rows: tuple[str, object, str]) -> tuple[list[LayerRecord], dict[str, CorpusEntry]]:
    """One verified document and one field, labelled by ``rows`` of (rank, value, presence)."""
    records = [
        LayerRecord(
            document_id="D1",
            field="sender",
            value=value,
            presence=presence,
            rank=rank,
            layer=LAYER_OF.get(rank, rank.split(":")[0]),
            native_status=rank,
            source=f"src-{rank}",
            content_sha256=None,
            doc_class=None,
            subclass=None,
            snapshot_id="s0",
            file="rows.jsonl",
            line=i + 1,
        )
        for i, (rank, value, presence) in enumerate(rows)
    ]
    entry = CorpusEntry(
        document_id="D1",
        doc_class="letter",
        subclass=None,
        content_sha256=text_hash("D1"),
        text_verified=True,
    )
    return records, {"D1": entry}


_ABSENT = (None, "schema_documented_absence")


# Regression: latent since #20 (8a54d80), first seen on main at fbabda0. The Hub labels one
# cell twice (a ``hub`` and a ``hub:absent`` row, which the quality gate reports as a
# ``duplicate_label`` error), and the winning gold or staged label equals the ``hub:absent``
# row: the resolver returns that Hub label (ground truth), as its documented rule says, and
# the invariant wrongly called it a fill replacing the Hub. The last example keeps the check
# narrow: an interim correction outranks the staged confirmer, so the correction must win.
@example(
    _one_cell(("hub", "a", "populated"), ("hub:absent", *_ABSENT), ("review:gold", *_ABSENT)),
    random.Random(0),
)
@example(
    _one_cell(("hub", "a", "populated"), ("hub:absent", *_ABSENT), ("staged", *_ABSENT)), random.Random(0)
)
@example(
    _one_cell(("review:gold", "a", "populated"), ("hub:absent", "a", "populated"), ("hub", *_ABSENT)),
    random.Random(0),
)
@example(
    _one_cell(
        ("hub", "a", "populated"),
        ("hub:absent", *_ABSENT),
        ("staged", *_ABSENT),
        ("interim:correction", "b", "populated"),
    ),
    random.Random(0),
)
@given(layer_sets(), st.randoms(use_true_random=False))
def test_resolver_invariants(data, rnd) -> None:
    records, index = data
    docs = resolve(records, PROFILE, index)
    shuffled = list(records)
    rnd.shuffle(shuffled)
    assert resolve(shuffled, PROFILE, index) == docs  # input order never matters
    assert resolve(records, PROFILE, index) == docs  # resolving twice is the same
    assert [d.document_id for d in docs] == sorted(d.document_id for d in docs)
    for doc in docs:
        mine = [r for r in records if r.document_id == doc.document_id]
        if not doc.verified:
            assert doc.scorable_fields == frozenset()
            assert doc.unverified_reasons
        for name, label in doc.fields.items():
            sources = [r for r in mine if r.field == name and r.rank == label.rank and r.value == label.value]
            assert sources, "every resolved value comes from some layer"
            assert label.rank != "interim:disputed"
            fresh = {
                r.rank for r in mine if r.field == name and not oracle_stale(r, index.get(doc.document_id))
            }

            def confirmed_by(*ranks: str, name: str = name, label=label, doc=doc, mine=mine) -> bool:
                """The effective label is a Hub label that a fresh ``ranks`` label agrees with."""
                return label.rank in ("hub", "hub:absent") and any(
                    r.rank in ranks and r.value == label.value and r.presence == label.presence
                    for r in mine
                    if r.field == name and not oracle_stale(r, index.get(doc.document_id))
                )

            if "review:gold" in fresh:
                assert label.rank == "review:gold" or confirmed_by("review:gold"), (
                    "a gold decision always wins, unless it confirms the Hub label"
                )
            if "hub" in fresh:
                # A winning gold or staged label equal to a ``hub:absent`` row resolves as that
                # Hub label (ground truth), even beside a ``hub`` row of another value. Allowed
                # only when a fresh label at the top rank (gold or staged) equals it; the oracle
                # test pins which row of that rank wins.
                top = min((r for r in fresh if r in ORACLE_RANK), key=ORACLE_RANK.__getitem__)
                assert label.rank in {"hub", "review:gold", "interim:correction", "staged"} or (
                    label.rank == "hub:absent" and top in ("review:gold", "staged") and confirmed_by(top)
                ), "Hub is never replaced by a fill"
            golds = {
                (_value_json(r.value), r.presence)
                for r in mine
                if r.field == name
                and r.rank == "review:gold"
                and not oracle_stale(r, index.get(doc.document_id))
            }
            hub_equal = any(
                r.rank in ("hub", "hub:absent") and (_value_json(r.value), r.presence) in golds
                for r in mine
                if r.field == name and not oracle_stale(r, index.get(doc.document_id))
            )
            if len(golds) == 1 and hub_equal:
                assert label.rank in ("hub", "hub:absent"), (
                    "a gold decision equal to a Hub label keeps the Hub label"
                )
            if "hub:absent" in fresh:
                assert label.rank != "near_gold", "a Hub absence is never replaced by a near_gold label"
            assert len(label.layers_seen) == len([r for r in mine if r.field == name])
            assert label.tier == PROFILE.tier_of(label.status)
            assert name in doc.fields_by_tier[label.tier]
        for name, facts in doc.untrusted.items():
            assert name not in doc.fields
            assert all(f.stale or f.rank == "interim:disputed" for f in facts)


# --- worked examples ----------------------------------------------------------------


def resolve_dirs(dirs) -> dict:
    read = read_layers(load_snapshot_set(dirs))
    return {d.document_id: d for d in resolve(read.records, PROFILE, corpus_index(read.corpus))}


def test_standard_set_resolves_as_computed_by_hand(snapshot_dirs) -> None:
    docs = resolve_dirs(snapshot_dirs)
    d1, d2, d3, d4 = (docs[k] for k in ("D1", "D2", "D3", "D4"))
    assert {f: (lab.value, lab.status) for f, lab in d1.fields.items()} == {
        "sender": ("Ann", "hub"),  # Hub beats gap_fill and near_gold
        "recipient": ("Bob", "interim"),  # correction replaces the Hub's documented absence
        "sent_on": ("2020-01-03", "gold"),  # human review beats near_gold
        "urgency": ("routine", "hub"),
    }
    assert d1.fields["sent_on"].reviewer == "human:desk"
    assert [f.rank for f in d1.fields["sender"].layers_seen] == ["hub", "interim:gap_fill", "near_gold"]
    assert {f: (lab.value, lab.rank) for f, lab in d2.fields.items()} == {
        "sender": ("Cy", "interim:gap_fill"),  # Hub left it unlabelled; gap_fill beats near_gold
        "amount": (12.5, "hub"),
        "action_items": ([], "review:near_gold"),  # the audit decision beats the near_gold label
    }
    assert d2.fields["action_items"].presence == "schema_documented_absence"
    assert [f.rank for f in d2.untrusted["urgency"]] == ["interim:disputed"]
    assert {f: lab.value for f, lab in d3.fields.items()} == {
        "entity": "Acme",
        "kind": "annual",
        "signers": ["P. Q."],
    }
    assert d4.fields["sender"].status == "near_gold"
    assert all(d.verified for d in docs.values())
    assert d1.scorable_fields == frozenset({"sender", "recipient", "sent_on", "urgency"})


def test_scorable_statuses_come_from_the_profile(snapshot_dirs) -> None:
    strict = PROFILE.model_copy(update={"scorable_statuses": frozenset({"hub", "gold"})})
    read = read_layers(load_snapshot_set(snapshot_dirs))
    docs = {d.document_id: d for d in resolve(read.records, strict, corpus_index(read.corpus))}
    assert docs["D1"].scorable_fields == frozenset({"sender", "sent_on", "urgency"})
    assert docs["D4"].scorable_fields == frozenset()


def test_precedence_comes_from_the_profile(snapshot_dirs) -> None:
    near_gold_first = PROFILE.model_copy(
        update={"precedence": ("near_gold", "hub", "hub:absent", "interim:gap_fill")}
    )
    read = read_layers(load_snapshot_set(snapshot_dirs))
    docs = {d.document_id: d for d in resolve(read.records, near_gold_first, corpus_index(read.corpus))}
    assert docs["D1"].fields["sender"].value == "Ann C."
    assert (
        "recipient" in docs["D1"].fields and docs["D1"].fields["recipient"].rank == "hub:absent"
    )  # correction not ranked


# --- parity with the sandbox (interim_labels.apply_overlay, gold_labels.apply_near_gold) ---
# Restates today's rules: a populated Hub value wins over gap_fill, derived and near_gold;
# gap_fill and derived replace a Hub documented absence or not_applicable (apply_overlay
# skips only a populated Hub field) but near_gold never does (apply_near_gold treats any
# presence code as labelled); a correction replaces the Hub value; a disputed label is
# never applied; a document whose text hash does not match the overlay's is left untouched
# (here: the overlay label is never truth and the document is flagged unverified, so it is
# not scored either).

PARITY = [
    # (hub field spec or None, layer, overlay status, expected (value, rank) or None)
    ("Hub", "interim", "gap_fill", ("Hub", "hub")),
    (None, "interim", "gap_fill", ("Fill", "interim:gap_fill")),  # replaces a documented absence
    ((None, "not_applicable"), "interim", "gap_fill", ("Fill", "interim:gap_fill")),
    (("", "unlabeled"), "interim", "gap_fill", ("Fill", "interim:gap_fill")),
    ("Hub", "interim", "derived", ("Hub", "hub")),
    (None, "interim", "derived", ("Fill", "interim:derived")),
    ((None, "not_applicable"), "interim", "derived", ("Fill", "interim:derived")),
    (("", "unlabeled"), "interim", "derived", ("Fill", "interim:derived")),
    ("Hub", "interim", "correction", ("Fill", "interim:correction")),
    (None, "interim", "correction", ("Fill", "interim:correction")),
    ("Hub", "interim", "disputed", ("Hub", "hub")),
    (("", "unlabeled"), "interim", "disputed", None),
    (None, "interim", "disputed", (None, "hub:absent")),
    ("Hub", "near_gold", None, ("Hub", "hub")),
    (None, "near_gold", None, (None, "hub:absent")),  # a Hub absence blocks near_gold
    ((None, "not_applicable"), "near_gold", None, (None, "hub:absent")),
    (("", "unlabeled"), "near_gold", None, ("Fill", "near_gold")),
]


@pytest.mark.parametrize(("hub", "layer", "status", "expected"), PARITY)
def test_sandbox_parity(tmp_path: Path, hub, layer, status, expected) -> None:
    dirs = [make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": hub})])]
    if layer == "interim":
        dirs.append(make_snapshot(tmp_path, "interim", [interim_row("D1", {"sender": (status, "Fill")})]))
    else:
        dirs.append(make_snapshot(tmp_path, "near_gold", [near_gold_row("D1", {"sender": "Fill"})]))
    doc = resolve_dirs(dirs)["D1"]
    if expected is None:
        assert "sender" not in doc.fields and "sender" in doc.untrusted
    else:
        assert (doc.fields["sender"].value, doc.fields["sender"].rank) == expected
    assert doc.verified


@pytest.mark.parametrize("layer", ["interim", "near_gold"])
def test_sandbox_parity_hash_mismatch_leaves_the_document_untouched(tmp_path: Path, layer: str) -> None:
    dirs = [
        make_snapshot(
            tmp_path,
            "hub",
            [
                hub_row("D1", fields={"sender": ("", "unlabeled"), "recipient": "Hub"}),
                hub_row("D2", fields={"sender": "Other"}),
            ],
        )
    ]
    wrong = "f" * 16
    if layer == "interim":
        dirs.append(
            make_snapshot(
                tmp_path,
                "interim",
                [
                    interim_row(
                        "D1", {"sender": ("gap_fill", "Fill"), "recipient": ("correction", "Fix")}, sha=wrong
                    ),
                    interim_row("D2", {"recipient": ("gap_fill", "Ok")}),
                ],
            )
        )
    else:
        dirs.append(
            make_snapshot(
                tmp_path,
                "near_gold",
                [
                    near_gold_row("D1", {"sender": "Fill", "recipient": "Fix"}, sha=wrong),
                    near_gold_row("D2", {"recipient": "Ok"}),
                ],
            )
        )
    docs = resolve_dirs(dirs)
    d1 = docs["D1"]
    assert "sender" not in d1.fields and d1.untrusted["sender"][0].stale
    assert d1.fields["recipient"].value == "Hub"  # untouched: the stale correction is not applied
    assert (d1.verified, d1.unverified_reasons, d1.scorable_fields) == (False, ("stale_label",), frozenset())
    # the neighbour is not blocked
    assert docs["D2"].verified and docs["D2"].fields["recipient"].value == "Ok"
    assert docs["D2"].scorable_fields == frozenset({"sender", "recipient"})


def test_document_missing_from_the_index_is_resolved_but_not_scorable(tmp_path: Path) -> None:
    dirs = [
        make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Ann"})]),
        make_snapshot(tmp_path, "near_gold", [near_gold_row("GHOST", {"sender": "Boo"})]),
    ]
    docs = resolve_dirs(dirs)
    ghost = docs["GHOST"]
    assert (ghost.verified, ghost.unverified_reasons, ghost.doc_class) == (
        False,
        ("not_in_corpus_index",),
        "letter",
    )
    assert ghost.fields["sender"].value == "Boo" and ghost.scorable_fields == frozenset()
    assert docs["D1"].scorable_fields == frozenset({"sender"})


def test_not_applicable_is_resolved_but_never_scorable(tmp_path: Path) -> None:
    dirs = [
        make_snapshot(
            tmp_path, "hub", [hub_row("D1", fields={"amount": (None, "not_applicable"), "sender": "Ann"})]
        ),
        make_snapshot(tmp_path, "near_gold", [near_gold_row("D1", {"amount": "5"})]),
    ]
    d1 = resolve_dirs(dirs)["D1"]
    assert (d1.fields["amount"].rank, d1.fields["amount"].presence) == ("hub:absent", "not_applicable")
    assert d1.verified and d1.scorable_fields == frozenset({"sender"})


def test_hub_text_unverified_flags_the_document(tmp_path: Path) -> None:
    dirs = [
        make_snapshot(
            tmp_path,
            "hub",
            [hub_row("D1", fields={"sender": "Ann"}), hub_row("D2", fields={"sender": "Bo"})],
            source={"text_unverified_documents": ["D1"]},
        )
    ]
    docs = resolve_dirs(dirs)
    assert (
        docs["D1"].unverified_reasons == ("hub_text_unverified",)
        and docs["D1"].scorable_fields == frozenset()
    )
    assert docs["D2"].verified


def test_class_disagreement_makes_the_label_stale(tmp_path: Path) -> None:
    dirs = [
        make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": ("", "unlabeled")})]),
        make_snapshot(tmp_path, "near_gold", [near_gold_row("D1", {"sender": "X"}, "filing", "annual")]),
    ]
    d1 = resolve_dirs(dirs)["D1"]
    assert not d1.verified and "sender" in d1.untrusted


def test_records_order_shuffled_end_to_end(snapshot_dirs) -> None:
    read = read_layers(load_snapshot_set(snapshot_dirs))
    index = corpus_index(read.corpus)
    base = resolve(read.records, PROFILE, index)
    for seed in range(5):
        recs = list(read.records)
        random.Random(seed).shuffle(recs)
        assert resolve(recs, PROFILE, index) == base


def test_an_audit_decision_never_beats_a_hub_value_or_a_correction(tmp_path: Path) -> None:
    # the synthetic positive control for the real-data check in test_real_snapshots.py
    hub = make_snapshot(
        tmp_path,
        "hub",
        [
            hub_row("D1", fields={"sender": "Hub Ann", "recipient": (None, "schema_documented_absence")}),
            hub_row("D2", fields={"sender": (None, "schema_documented_absence")}),
        ],
    )
    interim = make_snapshot(tmp_path, "interim", [interim_row("D2", {"sender": ("correction", "Corrected")})])
    audit = make_snapshot(
        tmp_path,
        "review",
        [
            review_row("D1", "sender", "Audit"),
            review_row("D1", "recipient", "Audit R"),
            review_row("D2", "sender", "Audit"),
        ],
    )
    docs = resolve_dirs([hub, interim, audit])
    assert (docs["D1"].fields["sender"].value, docs["D1"].fields["sender"].rank) == ("Hub Ann", "hub")
    assert (docs["D2"].fields["sender"].value, docs["D2"].fields["sender"].rank) == (
        "Corrected",
        "interim:correction",
    )
    # over a Hub absence the audit decision does win
    assert (docs["D1"].fields["recipient"].value, docs["D1"].fields["recipient"].rank) == (
        "Audit R",
        "review:near_gold",
    )


# --- G1: the staged rank and tiers ----------------------------------------------------------


def _one_field(tmp_path: Path, *, staged: bool = True, extra: list[Path] = ()) -> object:
    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Hub"})])
    dirs = [hub, *extra]
    if staged:
        dirs.append(make_snapshot(tmp_path, "staged", [staged_row("D1", {"sender": "Staged"})]))
    return resolve_dirs(dirs)["D1"]


def test_a_staged_value_outranks_hub_and_is_silver(tmp_path: Path) -> None:
    doc = _one_field(tmp_path)
    label = doc.fields["sender"]
    assert (label.value, label.rank, label.status, label.tier) == ("Staged", "staged", "staged", "silver")
    assert [f.rank for f in label.layers_seen] == ["staged", "hub"]
    assert "sender" in doc.scorable_fields  # silver is still scorable
    assert doc.fields_by_tier == {
        "gold": frozenset(),
        "ground_truth": frozenset(),
        "silver": frozenset({"sender"}),
    }


def test_a_staged_value_loses_to_review_gold(tmp_path: Path) -> None:
    review = make_snapshot(
        tmp_path,
        "review",
        [review_row_v2("D1", "sender", "Gold")],
        layer_schema=CURRENT_LAYER_SCHEMA["review"],
    )
    label = _one_field(tmp_path, extra=[review]).fields["sender"]
    assert (label.value, label.rank, label.tier) == ("Gold", "review:gold", "gold")


def test_a_staged_value_loses_to_an_interim_correction(tmp_path: Path) -> None:
    interim = make_snapshot(tmp_path, "interim", [interim_row("D1", {"sender": ("correction", "Fixed")})])
    label = _one_field(tmp_path, extra=[interim]).fields["sender"]
    assert (label.value, label.rank, label.tier) == ("Fixed", "interim:correction", "silver")


def test_a_staged_value_beats_a_near_gold_review(tmp_path: Path) -> None:
    review = make_snapshot(tmp_path, "review", [review_row("D1", "sender", "Audit")])
    label = _one_field(tmp_path, extra=[review]).fields["sender"]
    assert label.rank == "staged"


def test_a_hub_value_is_ground_truth(tmp_path: Path) -> None:
    doc = _one_field(tmp_path, staged=False)
    assert doc.fields["sender"].tier == "ground_truth"
    assert doc.fields_by_tier["ground_truth"] == frozenset({"sender"})


def test_an_unsigned_duplicate_of_a_gold_decision_changes_nothing(tmp_path: Path) -> None:
    """Review focus 4 (the G1 half): an unsigned gate row over a gold cell is near_gold, so the
    gold value still wins and the unsigned row is only seen."""
    signed = make_snapshot(
        tmp_path,
        "review",
        [review_row_v2("D1", "sender", "Gold")],
        layer_schema=CURRENT_LAYER_SCHEMA["review"],
    )
    unsigned_gate = {"round_id": "round-synthetic-2", "basis": "human_decision", "signed_by": None}
    unsigned = make_snapshot(
        tmp_path,
        "review",
        [review_row_v2("D1", "sender", "Other", gate=unsigned_gate)],
        snapshot_id="review-unsigned",
        layer_schema=CURRENT_LAYER_SCHEMA["review"],
    )
    label = _one_field(tmp_path, staged=False, extra=[signed, unsigned]).fields["sender"]
    assert (label.value, label.rank, label.tier) == ("Gold", "review:gold", "gold")
    assert ("review:near_gold", "Other") in {(f.rank, f.value) for f in label.layers_seen}


# --- a gate round that confirms a Hub label leaves it ground truth (ADR-0011) ---------------

_V2 = CURRENT_LAYER_SCHEMA["review"]
_GATES = {
    "human_decision": True,
    "human_audit": True,
    "model_accept_in_passed_round": False,
}


def _gated(tmp_path: Path, basis: str, value: object, hub_fields: dict, *, staged: bool = False):
    human = _GATES[basis]
    gate = {"round_id": "round-synthetic-1", "basis": basis, "signed_by": "XY"}
    row = review_row_v2("D1", "sender", value, human=human, gate=gate, verdict="accept")
    dirs = [
        make_snapshot(tmp_path, "hub", [hub_row("D1", fields=hub_fields)]),
        make_snapshot(tmp_path, "review", [row], layer_schema=_V2),
    ]
    if staged:
        dirs.append(make_snapshot(tmp_path, "staged", [staged_row("D1", {"sender": "Staged"})]))
    return resolve_dirs(dirs)["D1"].fields["sender"]


@pytest.mark.parametrize("basis", sorted(_GATES))
def test_a_signed_gate_row_equal_to_the_hub_value_resolves_as_hub_ground_truth(
    tmp_path: Path, basis: str
) -> None:
    label = _gated(tmp_path, basis, "Hub", {"sender": "Hub"})
    assert (label.value, label.rank, label.status, label.tier) == ("Hub", "hub", "hub", "ground_truth")
    assert "review:gold" in [f.rank for f in label.layers_seen]  # the confirmation stays visible


@pytest.mark.parametrize("basis", sorted(_GATES))
def test_a_confirmed_hub_value_stays_ground_truth_over_a_staged_value(tmp_path: Path, basis: str) -> None:
    label = _gated(tmp_path, basis, "Hub", {"sender": "Hub"}, staged=True)
    assert (label.value, label.rank, label.tier) == ("Hub", "hub", "ground_truth")


def test_a_confirmed_hub_documented_absence_stays_ground_truth(tmp_path: Path) -> None:
    label = _gated(tmp_path, "human_audit", None, {"sender": None})
    assert (label.value, label.rank, label.tier) == (None, "hub:absent", "ground_truth")


@pytest.mark.parametrize("basis", sorted(_GATES))
def test_a_signed_gate_row_that_differs_from_the_hub_or_has_no_hub_value_is_gold(
    tmp_path: Path, basis: str
) -> None:
    differs = _gated(tmp_path / "a", basis, "Gate", {"sender": "Hub"})
    assert (differs.value, differs.rank, differs.tier) == ("Gate", "review:gold", "gold")
    no_hub = _gated(tmp_path / "b", basis, "Gate", {})
    assert (no_hub.value, no_hub.rank, no_hub.tier) == ("Gate", "review:gold", "gold")


# --- a staged row's subclass is the sandbox's reviewed subclass, not staleness ---------------


def test_a_staged_subclass_correction_keeps_the_document_scorable(tmp_path: Path) -> None:
    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Hub", "recipient": "R"})])
    staged = make_snapshot(tmp_path, "staged", [staged_row("D1", {"sender": "Staged"}, subclass="memo")])
    doc = resolve_dirs([hub, staged])["D1"]
    assert (doc.verified, doc.unverified_reasons) == (True, ())
    assert doc.subclass == "memo"  # the staged (reviewed) subclass is the document's subclass
    assert doc.scorable_fields == frozenset({"sender", "recipient"})
    assert doc.fields["sender"].rank == "staged"
    report, _ = check_dirs([hub, staged], profile())
    assert [f.kind for f in report.findings] == []


def test_a_staged_row_with_another_class_is_still_stale(tmp_path: Path) -> None:
    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Hub"})])
    staged = make_snapshot(
        tmp_path, "staged", [staged_row("D1", {"sender": "Staged"}, doc_class="filing", subclass="annual")]
    )
    doc = resolve_dirs([hub, staged])["D1"]
    assert (doc.verified, doc.unverified_reasons) == (False, ("stale_label",))


def test_two_staged_rows_that_disagree_on_the_subclass_make_the_document_unverified(tmp_path: Path) -> None:
    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Hub"})])
    a = make_snapshot(
        tmp_path, "staged", [staged_row("D1", {"sender": "A"}, subclass="memo")], snapshot_id="st-a"
    )
    b = make_snapshot(
        tmp_path, "staged", [staged_row("D1", {"recipient": "B"}, subclass="email")], snapshot_id="st-b"
    )
    doc = resolve_dirs([hub, a, b])["D1"]
    assert (doc.verified, doc.unverified_reasons) == (False, ("stale_label",))


def test_a_staged_subclass_the_profile_does_not_know_is_an_unknown_subclass(tmp_path: Path) -> None:
    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Hub"})])
    staged = make_snapshot(tmp_path, "staged", [staged_row("D1", {"sender": "Staged"}, subclass="fax")])
    report, _ = check_dirs([hub, staged], profile())
    assert [(f.kind, f.doc) for f in report.findings] == [("unknown_subclass", "D1")]


# --- a staged value equal to the Hub label leaves it ground truth (design section 2) ---------


def _staged_over_hub(tmp_path: Path, staged: dict, hub_fields: dict):
    dirs = [
        make_snapshot(tmp_path, "hub", [hub_row("D1", fields=hub_fields)]),
        make_snapshot(tmp_path, "staged", [staged_row("D1", staged)]),
    ]
    return resolve_dirs(dirs)["D1"]


def test_a_staged_value_equal_to_the_hub_value_resolves_as_hub_ground_truth(tmp_path: Path) -> None:
    label = _staged_over_hub(tmp_path, {"sender": "Hub"}, {"sender": "Hub"}).fields["sender"]
    assert (label.value, label.rank, label.status, label.tier) == ("Hub", "hub", "hub", "ground_truth")
    assert [f.rank for f in label.layers_seen] == ["staged", "hub"]  # the staged row stays visible


def test_a_staged_absence_equal_to_a_hub_absence_resolves_as_hub_ground_truth(tmp_path: Path) -> None:
    label = _staged_over_hub(tmp_path, {"sender": None}, {"sender": None}).fields["sender"]
    assert (label.value, label.presence, label.rank, label.tier) == (
        None,
        "schema_documented_absence",
        "hub:absent",
        "ground_truth",
    )


def test_a_staged_value_whose_presence_differs_from_the_hub_stays_staged(tmp_path: Path) -> None:
    staged = {"sender": (None, "not_applicable")}
    label = _staged_over_hub(tmp_path, staged, {"sender": None}).fields["sender"]
    assert (label.rank, label.tier) == ("staged", "silver")


def test_a_staged_value_that_differs_from_the_hub_stays_staged_silver(tmp_path: Path) -> None:
    label = _staged_over_hub(tmp_path, {"sender": "rc19"}, {"sender": "Hub"}).fields["sender"]
    assert (label.value, label.rank, label.tier) == ("rc19", "staged", "silver")


def test_a_staged_value_equal_to_a_stale_hub_label_is_not_a_confirmation(tmp_path: Path) -> None:
    """A Hub row whose hash disagrees with the index (a second Hub snapshot of the document) is
    stale and never truth, so the staged value cannot borrow its tier."""
    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"recipient": "R"})], snapshot_id="hub-a")
    stale = make_snapshot(
        tmp_path, "hub", [hub_row("D1", fields={"sender": "Hub"}, sha="0" * 64)], snapshot_id="hub-b"
    )
    staged = make_snapshot(tmp_path, "staged", [staged_row("D1", {"sender": "Hub"})])
    doc = resolve_dirs([hub, stale, staged])["D1"]
    assert [(f.rank, f.stale) for f in doc.fields["sender"].layers_seen] == [("staged", False), ("hub", True)]
    assert (doc.fields["sender"].rank, doc.fields["sender"].tier) == ("staged", "silver")


# --- where the document's subclass came from ----------------------------------------------


def test_the_subclass_source_is_the_hub_index_or_the_staged_correction(tmp_path: Path) -> None:
    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Hub"})])
    assert (resolve_dirs([hub])["D1"].subclass, resolve_dirs([hub])["D1"].subclass_source) == ("email", "hub")
    memo = make_snapshot(tmp_path, "staged", [staged_row("D1", {"sender": "S"}, subclass="memo")])
    doc = resolve_dirs([hub, memo])["D1"]
    assert (doc.subclass, doc.subclass_source) == ("memo", "staged")


def test_a_staged_row_naming_the_hub_subclass_is_still_a_staged_source(tmp_path: Path) -> None:
    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Hub"})])
    same = make_snapshot(tmp_path, "staged", [staged_row("D1", {"sender": "S"}, subclass="email")])
    doc = resolve_dirs([hub, same])["D1"]
    assert (doc.subclass, doc.subclass_source) == ("email", "staged")


def test_conflicting_staged_subclasses_leave_the_hub_subclass(tmp_path: Path) -> None:
    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Hub"})])
    a = make_snapshot(
        tmp_path, "staged", [staged_row("D1", {"sender": "A"}, subclass="memo")], snapshot_id="st-a"
    )
    b = make_snapshot(
        tmp_path, "staged", [staged_row("D1", {"recipient": "B"}, subclass="email")], snapshot_id="st-b"
    )
    doc = resolve_dirs([hub, a, b])["D1"]
    assert (doc.subclass, doc.subclass_source, doc.verified) == ("email", "hub", False)


def test_a_document_missing_from_the_index_takes_its_subclass_from_a_layer(tmp_path: Path) -> None:
    hub = make_snapshot(tmp_path, "hub", [hub_row("D1", fields={"sender": "Hub"})])
    ng = make_snapshot(tmp_path, "near_gold", [near_gold_row("D9", {"sender": "X"}, "letter", "memo")])
    doc = resolve_dirs([hub, ng])["D9"]
    assert (doc.subclass, doc.subclass_source) == ("memo", "layer")
