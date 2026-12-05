"""The offline intake classifier, its diagnostics and the sorter disagreement check (issue #79).

Every document here is synthetic: made-up words per class, never dataset text.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from mailroom_common.errors import ConfigError
from mailroom_dojo import cli
from mailroom_dojo.intake_classifier import (
    ClassifierSettings,
    IntakeClassifier,
    Prediction,
    diagnose,
    disagreement_report,
    train_classifier,
)
from mailroom_dojo.intake_classifier.inputs import Document, refuse_held_out_ids, select

FAST = ClassifierSettings(min_doc_freq=1, steps=200, folds=3)
WORDS = {
    "contract": ["licensor", "licensee", "royalty", "term"],
    "correspondence": ["meeting", "regards", "thanks", "tomorrow"],
    "insurance_claim": ["claimant", "adjuster", "deductible", "policy"],
}
FILLER = ["the", "and", "of", "for", "with", "this"]


def _text(doc_class: str, rng: random.Random, words: int = 40) -> str:
    return " ".join(rng.choice(WORDS[doc_class] + FILLER) for _ in range(words))


def _corpus(n: int, seed: int) -> tuple[list[str], list[str]]:
    rng = random.Random(seed)
    labels = [sorted(WORDS)[i % len(WORDS)] for i in range(n)]
    return [_text(label, rng) for label in labels], labels


def _prediction(label: str, confidence: float, raw: float | None = None, *others: str) -> Prediction:
    ranked = ((label, confidence), *((other, (1 - confidence) / max(len(others), 1)) for other in others))
    return Prediction(label, confidence, confidence if raw is None else raw, ranked)


# --- the model ---------------------------------------------------------------------------------


def test_learns_separable_classes_and_ranks_best_first() -> None:
    texts, labels = _corpus(60, seed=1)
    model = train_classifier(texts, labels, FAST)
    test_texts, test_labels = _corpus(30, seed=2)
    predictions = model.predict(test_texts)
    assert [p.label for p in predictions] == test_labels
    for prediction in predictions:
        probabilities = [probability for _, probability in prediction.ranked]
        assert probabilities == sorted(probabilities, reverse=True)
        assert prediction.ranked[0] == (prediction.label, prediction.confidence)
        assert 0 < prediction.confidence <= 1 and sum(probabilities) == pytest.approx(1.0)


def test_training_is_deterministic_and_the_model_file_round_trips() -> None:
    texts, labels = _corpus(45, seed=3)
    first, second = train_classifier(texts, labels, FAST), train_classifier(texts, labels, FAST)
    assert first.content_hash == second.content_hash
    reread = IntakeClassifier.from_dict(json.loads(json.dumps(first.to_dict())))
    assert reread.content_hash == first.content_hash
    probe, _ = _corpus(9, seed=4)
    assert reread.predict(probe) == first.predict(probe)


def test_temperature_is_fitted_out_of_fold_so_noise_labels_give_low_confidence() -> None:
    """Labels unrelated to the text: a temperature fitted on in-sample logits would keep the
    model confident; fitted out of fold it must pull confidence towards a coin flip."""
    rng = random.Random(5)
    vocabulary = [f"w{a}{b}" for a in "abcdefghij" for b in "klmnopqrst"]  # 100 made-up words
    texts = [" ".join(rng.choice(vocabulary) for _ in range(30)) for _ in range(80)]
    labels = [rng.choice(["a", "b"]) for _ in texts]
    model = train_classifier(texts, labels, ClassifierSettings(min_doc_freq=1, steps=400, folds=4))
    probe = [" ".join(rng.choice(vocabulary) for _ in range(30)) for _ in range(40)]
    mean_confidence = sum(p.confidence for p in model.predict(probe)) / len(probe)
    assert mean_confidence < 0.7


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d.update(schema="other"), "not an intake classifier"),
        (lambda d: d.update(bias=d["bias"][:-1]), "shapes"),
        (lambda d: d["weights"][0].pop(), "shapes"),
        (lambda d: d.update(labels=[d["labels"][0]] * len(d["labels"])), "distinct"),
        (lambda d: d.update(temperature=0.0), "temperature"),
        (lambda d: d.pop("idf"), "missing"),
    ],
    ids=["schema", "bias", "weights-row", "duplicate-labels", "temperature", "missing-field"],
)
def test_refuses_a_model_file_that_does_not_fit(change, message) -> None:
    texts, labels = _corpus(30, seed=6)
    data = train_classifier(texts, labels, FAST).to_dict()
    change(data)
    with pytest.raises(ValueError, match=message):
        IntakeClassifier.from_dict(data)


@pytest.mark.parametrize(
    ("texts", "labels", "message"),
    [
        (["a b"] * 6, ["x"] * 6, "two or more distinct labels"),
        (["a b"] * 6, ["x", "y"] * 2, "same length"),
        (["a b", "c d"], ["x", "y"], "as many documents as folds"),
    ],
    ids=["one-label", "lengths", "too-few"],
)
def test_refuses_training_it_cannot_do(texts, labels, message) -> None:
    with pytest.raises(ValueError, match=message):
        train_classifier(texts, labels, FAST)


# --- diagnostics -------------------------------------------------------------------------------


def test_diagnostics_count_hits_unseen_labels_groups_and_confusions() -> None:
    truths = ["c/x", "c/x", "c/y", "c/new", "e/m", "e/m"]
    predictions = [
        _prediction("c/x", 0.9, 0.99, "c/y"),
        _prediction("c/y", 0.6, 0.8, "c/x"),  # wrong, truth second in rank
        _prediction("c/x", 0.7, 0.9, "c/y"),  # wrong
        _prediction("c/x", 0.5, 0.6),  # wrong, and its label was never trained
        _prediction("e/m", 0.8, 0.95),
        _prediction("e/m", 0.9, 0.97),
    ]
    report = diagnose(predictions, truths, ["c/x", "c/y", "e/m"], top_k=2)
    assert (report.n, report.correct, report.top_k_correct) == (6, 3, 5)
    assert report.unseen_label_documents == 1
    assert report.accuracy_on_seen_labels == pytest.approx(3 / 5)
    assert [(g.group, g.correct, g.total) for g in report.by_group] == [("c", 1, 4), ("e", 2, 2)]
    assert [(g.group, g.correct, g.total) for g in report.by_label][:2] == [("c/new", 0, 1), ("c/x", 1, 2)]
    assert report.confusions == (("c/new", "c/x", 1), ("c/x", "c/y", 1), ("c/y", "c/x", 1))
    assert report.ece_raw is not None and report.ece_calibrated is not None
    assert report.ece_calibrated < report.ece_raw  # the raw confidences here are the overconfident ones
    assert report.accuracy_ci is not None and report.accuracy_ci[0] < 0.5 < report.accuracy_ci[1]
    assert "text" not in json.dumps(report.to_dict())


# --- the disagreement check --------------------------------------------------------------------


def test_disagreement_flags_by_class_with_confidence_floor_and_counts_what_flags_catch() -> None:
    classifier = {
        "d1": _prediction("contract/lease", 0.9),  # sorter wrong, flagged: caught
        "d2": _prediction("contract/lease", 0.4),  # sorter wrong, below floor: not flagged
        "d3": _prediction("correspondence/memo", 0.95),  # sorter right, flagged: false alarm
        "d4": _prediction("insurance_claim/auto", 0.9),  # both wrong and agreeing: silent miss
        "d5": _prediction("contract/nda", 0.9),  # agrees with a right sorter (subclass ignored)
    }
    sorter = {
        "d1": "correspondence",
        "d2": "correspondence",
        "d3": "contract",
        "d4": "insurance_claim",
        "d5": "contract/lease",
    }
    truth = {"d1": "contract", "d2": "contract", "d3": "contract", "d4": "correspondence", "d5": "contract"}
    report = disagreement_report(classifier, sorter, truth, min_confidence=0.5)
    assert (report.n, report.agreed, report.disagreed, report.flagged) == (5, 2, 3, 2)
    assert report.flagged_ids == ("d1", "d3")
    assert (report.sorter_errors, report.errors_flagged, report.false_alarms, report.silent_misses) == (
        3,
        1,
        1,
        1,
    )
    labelled = report.to_dict()["labelled"]
    assert labelled["errors_caught"]["rate"] == pytest.approx(1 / 3)
    assert labelled["flag_precision"]["rate"] == pytest.approx(0.5)


def test_disagreement_refuses_unpaired_documents_unless_allowed_and_needs_every_label() -> None:
    classifier = {"d1": _prediction("contract", 0.9), "d2": _prediction("contract", 0.9)}
    with pytest.raises(ValueError, match="only one of"):
        disagreement_report(classifier, {"d1": "contract"})
    report = disagreement_report(classifier, {"d1": "contract"}, allow_unpaired=True)
    assert (report.n, report.unpaired, report.labelled) == (1, 1, None)
    with pytest.raises(ValueError, match="no label"):
        disagreement_report(classifier, {"d1": "contract", "d2": "x"}, {"d1": "contract"})
    with pytest.raises(ValueError, match="min_confidence"):
        disagreement_report(classifier, {"d1": "contract", "d2": "x"}, min_confidence=1.5)


# --- held-out stays out ------------------------------------------------------------------------


def test_held_out_documents_are_never_selected_or_accepted() -> None:
    documents = [Document(f"d{i}", "contract", "x", "t") for i in range(4)]
    assignments = {"d0": "pool", "d1": "heldout", "d2": "dev", "d3": "calibration"}
    retired = frozenset({"d3"})
    picked = select(documents, assignments, retired, frozenset({"pool", "calibration"}))
    assert [d.document_id for d in picked] == ["d0"]
    with pytest.raises(ConfigError, match="held-out"):
        select(documents, assignments, retired, frozenset({"heldout"}))
    with pytest.raises(ConfigError, match="2 held-out"):
        refuse_held_out_ids(["d0", "d1", "d3"], assignments, retired, "--sorter")


# --- the command line, end to end --------------------------------------------------------------


def _write_inputs(tmp_path: Path) -> tuple[Path, Path, dict[str, str]]:
    rng = random.Random(7)
    sets = ["pool", "calibration", "dev", "heldout"]
    rows, assignments = [], {}
    for i in range(160):
        doc_class = sorted(WORDS)[i % 3]
        doc_id = f"DOC-{i:04d}"
        assignments[doc_id] = sets[(i // 3) % 4]
        rows.append(
            {
                "document_id": doc_id,
                "doc_class": doc_class,
                "doc_subclass": "s",
                "doc_text": _text(doc_class, rng),
            }
        )
    docs = tmp_path / "docs.jsonl"
    docs.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    splits = tmp_path / "assignments.jsonl"
    splits.write_text(
        "".join(json.dumps({"id": k, "set": v}) + "\n" for k, v in assignments.items()), encoding="utf-8"
    )
    return docs, splits, assignments


def test_command_trains_diagnoses_and_cross_checks_without_printing_document_text(tmp_path, capsys) -> None:
    docs, splits, assignments = _write_inputs(tmp_path)
    model = tmp_path / "model.json"
    assert (
        cli.main(
            ["intake-classifier", "train", "--docs", str(docs), "--splits", str(splits), "--out", str(model)]
        )
        == 0
    )
    trained = IntakeClassifier.from_dict(json.loads(model.read_text()))
    assert trained.training_documents == sum(1 for s in assignments.values() if s in {"pool", "calibration"})

    capsys.readouterr()
    base = ["--model", str(model), "--docs", str(docs), "--splits", str(splits)]
    assert cli.main(["intake-classifier", "diagnose", *base]) == 0
    diagnosed = json.loads(capsys.readouterr().out)
    assert diagnosed["set"] == "dev" and diagnosed["diagnostics"]["n"] == sum(
        s == "dev" for s in assignments.values()
    )
    assert diagnosed["model"] == trained.content_hash

    dev_ids = [doc_id for doc_id, s in assignments.items() if s == "dev"]
    sorter = tmp_path / "sorter.jsonl"
    sorter.write_text(
        "".join(json.dumps({"document_id": i, "doc_class": "contract"}) + "\n" for i in dev_ids)
    )
    assert cli.main(["intake-classifier", "disagree", *base, "--sorter", str(sorter)]) == 0
    out = capsys.readouterr().out
    report = json.loads(out)["disagreement"]
    assert report["n"] == len(dev_ids) and report["flag_rate"]["count"] > 0
    assert "licensor" not in out and "meeting" not in out

    held = next(doc_id for doc_id, s in assignments.items() if s == "heldout")
    sorter.write_text(json.dumps({"document_id": held, "doc_class": "contract"}) + "\n")
    assert cli.main(["intake-classifier", "disagree", *base, "--sorter", str(sorter)]) == 2
    assert "held-out" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        cli.main(["intake-classifier", "diagnose", *base, "--set", "heldout"])
    assert cli.main(["intake-classifier", "diagnose", *base, "--out", str(docs)]) == 2
