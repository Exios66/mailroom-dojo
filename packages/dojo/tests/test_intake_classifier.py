"""The offline intake classifier, its diagnostics and the sorter disagreement check (issue #79).

Every document here is synthetic: made-up words per class, never dataset text.
"""

from __future__ import annotations

import json
import math
import os
import random
import re
import stat
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import yaml

from mailroom_common.errors import ConfigError
from mailroom_common.hashing import sha256_file
from mailroom_dojo import cli
from mailroom_dojo import fit as fitting
from mailroom_dojo.intake_classifier import (
    ClassifierSettings,
    IntakeClassifier,
    Prediction,
    diagnose,
    disagreement_report,
    train_classifier,
)
from mailroom_dojo.intake_classifier import command as intake_command
from mailroom_dojo.intake_classifier import model as intake_model
from mailroom_dojo.intake_classifier.disagreement import class_vote
from mailroom_dojo.intake_classifier.inputs import (
    Document,
    read_documents,
    read_settings,
    read_sorter_answers,
    refuse_held_out_ids,
    select,
)
from mailroom_dojo.intake_classifier.model import (
    _fit,
    _fit_temperature,
    _fold_assignment,
    _out_of_fold_logits,
    tokenize,
)
from mailroom_dojo.statistics.bootstrap import wilson_ci

CONFIG = Path(__file__).resolve().parents[3] / "config" / "intake-classifier.yaml"
ASSIGNMENTS = CONFIG.parent / "clients" / "mailroom-dataset" / "splits" / "runbook-v2" / "assignments.jsonl"
COMMITTED, COMMITTED_FLOOR = read_settings(CONFIG)


def _settings(**changes: object) -> ClassifierSettings:
    """The committed settings with ``changes``: tests train small models quickly."""
    return replace(COMMITTED, **changes)


FAST = _settings(min_doc_freq=1, steps=200, folds=3)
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
    hashes = (("docs", "1" * 64), ("settings", "2" * 64), ("splits", "3" * 64))
    first = replace(first, splits_sha256="3" * 64, training_inputs=hashes)
    reread = IntakeClassifier.from_dict(json.loads(json.dumps(first.to_dict())))
    assert reread == first and reread.content_hash == first.content_hash
    assert reread.training_inputs == hashes
    probe, _ = _corpus(9, seed=4)
    assert reread.predict(probe) == first.predict(probe)


def test_settings_and_model_are_hashable_and_their_class_weight_cannot_change() -> None:
    """Regression (#103 review): ``class_weight`` was a dict inside frozen dataclasses, so the
    settings and the model were unhashable and the weighting could change in place. A mapping
    given on construction is stored as sorted ``(level, value)`` pairs, a later change to that
    mapping does not reach them, and the model file still holds a plain ``{level: value}`` map."""
    given = {"subclass": "balanced", "class": "none"}
    settings = replace(FAST, class_weight=given)
    given["class"] = "balanced"
    assert settings.class_weight == (("class", "none"), ("subclass", "balanced"))
    assert settings.class_weight_for("class") == "none" and settings.class_weight_for("document") is None
    with pytest.raises(TypeError):
        settings.class_weight["class"] = "balanced"  # type: ignore[index]
    texts, labels = _corpus(30, seed=6)
    model = train_classifier(texts, labels, settings)
    assert hash(settings) == hash(replace(settings)) and hash(model) == hash(replace(model))
    assert model.to_dict()["settings"]["class_weight"] == {"class": "none"}


def test_temperature_is_fitted_out_of_fold_so_noise_labels_give_low_confidence() -> None:
    """Labels unrelated to the text: a temperature fitted on in-sample logits would keep the
    model confident; fitted out of fold it must pull confidence towards a coin flip."""
    rng = random.Random(5)
    vocabulary = [f"w{a}{b}" for a in "abcdefghij" for b in "klmnopqrst"]  # 100 made-up words
    texts = [" ".join(rng.choice(vocabulary) for _ in range(30)) for _ in range(80)]
    labels = [rng.choice(["a", "b"]) for _ in texts]
    model = train_classifier(texts, labels, _settings(min_doc_freq=1, steps=400, folds=4))
    probe = [" ".join(rng.choice(vocabulary) for _ in range(30)) for _ in range(40)]
    mean_confidence = sum(p.confidence for p in model.predict(probe)) / len(probe)
    assert mean_confidence < 0.7


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d.update(schema="other"), "not an intake classifier"),
        # A model file from before class weights (schema v1, no class_weight) is refused by its
        # schema, not as malformed settings.
        (
            lambda d: (
                d.update(schema="mailroom-dojo/intake-classifier/v1"),
                d["settings"].pop("class_weight"),
            ),
            "not an intake classifier",
        ),
        (lambda d: d.update(bias=d["bias"][:-1]), "shapes"),
        (lambda d: d["weights"][0].pop(), "shapes"),
        (lambda d: d.update(labels=[d["labels"][0]] * len(d["labels"])), "distinct"),
        (lambda d: d.update(temperature=0.0), "temperature"),
        (lambda d: d.pop("idf"), "missing"),
        (lambda d: d.update(labels="ab"), "labels"),
        (lambda d: d["labels"].__setitem__(0, None), "labels"),
        (lambda d: d["weights"][0].__setitem__(0, "licensor"), "weights"),
        (lambda d: d["idf"].__setitem__(0, True), "idf"),
        (lambda d: d.update(out_of_fold_correct=d["training_documents"] + 1), "out_of_fold_correct"),
        (lambda d: d.update(out_of_fold_correct=True), "out_of_fold_correct"),
        (lambda d: d["settings"].pop("min_word_length"), "settings"),
        (lambda d: d["vocabulary"].__setitem__(1, d["vocabulary"][0]), "vocabulary"),
        (lambda d: d.update(splits_sha256=5), "splits_sha256"),
        (lambda d: d.update(training_inputs={"docs": 5, "settings": "a", "splits": "b"}), "training_inputs"),
        (lambda d: d.update(training_inputs={"docs": "a", "settings": "b", "other": "c"}), "training_inputs"),
        (lambda d: d.update(training_inputs=["docs"]), "training_inputs"),
        # Regression (#88 CodeRabbit): a model mixing class and subclass labels read as a
        # subclass model, so its class predictions were scored wrong against subclass truths.
        (lambda d: d["labels"].__setitem__(0, d["labels"][0] + "/lease"), "mix class and subclass"),
        (lambda d: d["labels"].__setitem__(0, "Licensor Terms"), "labels"),
        (
            lambda d: d.update(
                labels=[f"{x}/ok" for x in d["labels"][:-1]] + [d["labels"][-1] + "/a, licensor"]
            ),
            "labels",
        ),
        (lambda d: d.update(labels=[f"{x}/ok/licensor" for x in d["labels"]]), "labels"),
        # Regression (#88 CodeRabbit, third pass): an integer too large for a float raised
        # OverflowError, which the command does not catch, so a traceback replaced exit 2.
        (lambda d: d.update(bias=[10**400] * len(d["bias"])), "bias"),
        (lambda d: d["settings"].update(l2=10**400), "l2"),
        # A model says how it was trained: the class weighting of its own level, one of two values.
        (lambda d: d["settings"].pop("class_weight"), "settings"),
        (lambda d: d["settings"].update(class_weight={"class": "licensor"}), "class_weight"),
        (lambda d: d["settings"].update(class_weight="balanced"), "class_weight"),
        (lambda d: d["settings"].update(class_weight={"subclass": "none"}), "class_weight"),
        (lambda d: d["settings"]["class_weight"].update(subclass="none"), "class_weight"),
    ],
    ids=[
        "schema",
        "schema-v1",
        "bias",
        "weights-row",
        "duplicate-labels",
        "temperature",
        "missing-field",
        "labels-string",
        "labels-null",
        "weight-text",
        "idf-bool",
        "correct-above-documents",
        "correct-bool",
        "settings-missing-key",
        "duplicate-vocabulary",
        "splits-hash-number",
        "training-inputs-number",
        "training-inputs-unknown-key",
        "training-inputs-list",
        "labels-mixed-levels",
        "labels-class-syntax",
        "labels-subclass-syntax",
        "labels-two-separators",
        "bias-huge-int",
        "settings-huge-int",
        "class-weight-missing",
        "class-weight-unknown-value",
        "class-weight-not-a-map",
        "class-weight-other-level",
        "class-weight-both-levels",
    ],
)
def test_refuses_a_model_file_that_does_not_fit(change, message) -> None:
    texts, labels = _corpus(30, seed=6)
    data = train_classifier(texts, labels, FAST).to_dict()
    change(data)
    with pytest.raises(ValueError, match=message) as refused:
        IntakeClassifier.from_dict(data)
    assert "licensor" not in str(refused.value)  # names the field, never its value


@pytest.mark.parametrize(
    ("texts", "labels", "settings", "message"),
    [
        (["a b"] * 6, ["x"] * 6, FAST, "two or more distinct labels"),
        (["a b"] * 6, ["x", "y"] * 2, FAST, "same length"),
        (["a b", "c d"], ["x", "y"], FAST, "as many documents as folds"),
        # Regression (#88 audit): a diverging fit surfaced only as "an input value is outside
        # its domain" when its NaN weights reached the JSON writer.
        (*_corpus(30, seed=6), replace(FAST, learning_rate=1e300), "training diverged"),
        # Regression (#88 CodeRabbit): a subnormal grid overflowed every candidate's loss and the
        # fit returned 1.0, a temperature outside the grid that was never evaluated.
        (
            *_corpus(30, seed=6),
            replace(FAST, temperature_low=1e-320, temperature_high=2e-320),
            "no temperature",
        ),
        # Regression (#88 CodeRabbit, second pass): the trainer kept mixed class and subclass
        # labels, and wrote a model its own reader refuses.
        (
            _corpus(30, seed=6)[0],
            ["contract/lease" if label == "contract" else label for label in _corpus(30, seed=6)[1]],
            FAST,
            "mix class and subclass",
        ),
        # The level of the labels picks the class weighting; a level the setting leaves out is
        # refused, never trained unweighted by default.
        (*_corpus(30, seed=6), replace(FAST, class_weight={"subclass": "balanced"}), "class level"),
    ],
    ids=[
        "one-label",
        "lengths",
        "too-few",
        "diverges",
        "no-finite-temperature",
        "mixed-levels",
        "class-weight-level-unset",
    ],
)
def test_refuses_training_it_cannot_do(texts, labels, settings, message) -> None:
    with pytest.raises(ValueError, match=message) as refused:
        train_classifier(texts, labels, settings)
    assert "licensor" not in str(refused.value)  # names the fault, never a value


def test_refuses_a_fold_whose_training_documents_keep_no_word() -> None:
    """Each fold builds its own vocabulary, so a word frequent enough over every document can
    still fall short in a fold; that fold has no features and training is refused."""
    with pytest.raises(ValueError, match="in a fold's training documents"):
        train_classifier(["ab cd"] * 4, ["x", "y", "x", "y"], _settings(min_doc_freq=4, folds=2, steps=10))


def test_every_fold_holds_documents_so_the_temperature_is_never_fitted_on_zeros() -> None:
    """Regression: folds drawn at random could all land in one fold, leaving the out-of-fold
    logits at zero and the temperature at the grid floor (the most overconfident value). Every
    document gets an out-of-fold score, and the temperature stays above the floor of a grid set
    here (#88 CodeRabbit, third pass: the committed grid could be tuned below a fixed bar)."""
    texts, _ = _corpus(4, seed=1)
    labels = ["a", "b", "a", "b"]
    grid = {"temperature_low": 0.05, "temperature_high": 20.0, "temperature_points": 200}
    for seed in range(12):
        settings = _settings(min_doc_freq=1, steps=50, folds=2, seed=seed, **grid)
        tokens = [tokenize(text, settings.max_chars, settings.min_word_length) for text in texts]
        logits = _out_of_fold_logits(tokens, np.array([0, 1, 0, 1]), 2, settings, "none")
        assert np.abs(logits).sum(axis=1).all(), seed  # no document left at zero
        model = train_classifier(texts, labels, settings)
        assert model.temperature > settings.temperatures()[0], seed


def test_folds_are_a_balanced_sha256_order_of_the_seed_and_index() -> None:
    """Regression (#88 audit): folds came from numpy's seeded permutation, whose stream numpy
    does not promise across versions. Pinned for one seed (by hand: indices sorted by the
    SHA-256 of "0:<index>", dealt round-robin), balanced, and moved by the seed."""
    first = _fold_assignment(10, 3, seed=0)
    assert first.tolist() == [1, 0, 2, 0, 1, 2, 0, 0, 1, 2]
    assert sorted(Counter(first.tolist()).values()) == [3, 3, 4]
    assert _fold_assignment(10, 3, seed=1).tolist() != first.tolist()


@pytest.mark.parametrize("class_weight", ["none", "balanced"])
def test_a_document_never_shapes_the_features_of_its_own_out_of_fold_score(class_weight) -> None:
    """Regression (#88 review): the vocabulary and IDF were built from every training text, so a
    document's own words entered the features its out-of-fold model scored it with. Built per
    fold, a word only that document holds cannot change its out-of-fold logits, and only the
    documents outside its fold (as dealt by ``_fold_assignment``) shape its score. Balanced class
    weights too come from the fold's training rows: a held document's own label never moves its
    fold's weights, so flipping it leaves the fold's logits alone."""
    texts, labels = _corpus(45, seed=3)
    names = sorted(set(labels))
    y = np.array([names.index(label) for label in labels])
    settings = _settings(min_doc_freq=1, steps=100, folds=3)
    tokens = [tokenize(text, settings.max_chars, settings.min_word_length) for text in texts]
    before = _out_of_fold_logits(tokens, y, len(names), settings, class_weight)
    changed = [*tokens[:-1], [*tokens[-1], "zzyzx", "zzyzx", "qwerty"]]  # words in no other document
    after = _out_of_fold_logits(changed, y, len(names), settings, class_weight)
    assert np.allclose(after[-1], before[-1])
    # The folds are the ones _fold_assignment deals: flipping the label of a document in the
    # first document's fold leaves its out-of-fold score alone; any other document moves it.
    fold = _fold_assignment(len(tokens), settings.folds, settings.seed)
    for other in range(1, 10):
        flipped = y.copy()
        flipped[other] = (y[other] + 1) % len(names)
        logits = _out_of_fold_logits(tokens, flipped, len(names), settings, class_weight)
        unchanged = np.allclose(logits[0], before[0])
        assert unchanged == (fold[other] == fold[0]), other


def _imbalanced_corpus(level: str) -> tuple[list[str], list[str], list[str]]:
    """36 contract and 6 correspondence documents (as ``class/x`` labels at the subclass level),
    and 10 correspondence probes: a minority label for class weights to lift."""
    rng = random.Random(8)
    classes = ["contract"] * 36 + ["correspondence"] * 6
    texts = [_text(doc_class, rng) for doc_class in classes]
    labels = classes if level == "class" else [f"{doc_class}/x" for doc_class in classes]
    return texts, labels, [_text("correspondence", rng) for _ in range(10)]


def _unweighted_fit(x, y, classes, settings, row_weights):
    """The gradient descent as it was before class weights (#88): every row counts once, and
    ``row_weights`` is ignored."""
    weights = np.zeros((x.shape[1], classes))
    bias = np.zeros(classes)
    target = np.eye(classes)[y]
    for _ in range(settings.steps):
        gradient = (intake_model._softmax(x @ weights + bias) - target) / len(x)
        weights -= settings.learning_rate * (x.T @ gradient + settings.l2 * weights)
        bias -= settings.learning_rate * gradient.sum(axis=0)
    return weights, bias


@pytest.mark.parametrize("level", ["class", "subclass"])
def test_class_weight_none_trains_bit_for_bit_as_the_unweighted_fit(monkeypatch, level) -> None:
    """``none`` keeps today's model: on an imbalanced corpus, where balanced weights would move
    it, training with ``none`` for the labels' level (and ``balanced`` for the other level) gives
    the same weights, bias, temperature, out-of-fold count and predictions, exactly, as the
    trainer running the pre-weighting gradient descent in every fit."""
    texts, labels, probe = _imbalanced_corpus(level)
    other = "subclass" if level == "class" else "class"
    settings = replace(FAST, class_weight={level: "none", other: "balanced"})
    weighted = train_classifier(texts, labels, settings)
    monkeypatch.setattr(intake_model, "_fit", _unweighted_fit)
    unweighted = train_classifier(texts, labels, settings)
    assert weighted == unweighted and weighted.predict(probe) == unweighted.predict(probe)
    assert dict(weighted.settings.class_weight) == {level: "none"}


@pytest.mark.parametrize("level", ["class", "subclass"])
def test_balanced_class_weight_lifts_the_minority_label_at_the_level_it_is_set_for(level) -> None:
    """``balanced`` set for the labels' level gives the minority label (6 of 42 documents) a
    higher bias and a higher raw logit margin on minority probes than ``none`` does, and each
    model records the weighting it trained with; the other level's value is never used."""
    texts, labels, probe = _imbalanced_corpus(level)
    other = "subclass" if level == "class" else "class"
    minority = labels[-1]

    def lift(scheme: str) -> tuple[float, float]:
        flipped = "none" if scheme == "balanced" else "balanced"
        model = train_classifier(texts, labels, replace(FAST, class_weight={level: scheme, other: flipped}))
        assert dict(model.settings.class_weight) == {level: scheme}
        j = model.labels.index(minority)
        logits = model._logits(probe)
        margin = float((logits[:, j] - np.delete(logits, j, axis=1).max(axis=1)).mean())
        return model.bias[j], margin

    (bias_none, margin_none), (bias_balanced, margin_balanced) = lift("none"), lift("balanced")
    assert bias_balanced > bias_none and margin_balanced > margin_none


def test_row_weights_follow_the_scikit_learn_formula_and_weigh_as_repeated_rows() -> None:
    """``n / (k * n_c)`` over the rows given: six rows, labels 0, 0, 0, 0, 1, 2 of four (label 3
    absent, so k = 3) weigh 6 / (3 * 4) and 6 / (3 * 1); ``none`` is no weights at all, and a
    balanced fit of a balanced corpus is the unweighted fit (every weight is exactly 1).

    Row weights scale each row's pull in the weight matrix and the bias alike: integer weights
    fit as the unweighted fit of each row repeated that many times. The weighted gradient divides
    by the ``n`` rows given and the repeated one by ``sum(w)`` rows, and ``l2`` enters both
    unscaled, so the two updates are the same step exactly when ``sum(w) == n``: the weights here
    sum to the 8 rows."""
    weights = intake_model._row_weights(np.array([0, 0, 0, 0, 1, 2]), 4, "balanced")
    assert weights is not None and weights.tolist() == [0.5, 0.5, 0.5, 0.5, 2.0, 2.0]
    assert intake_model._row_weights(np.array([0, 1]), 2, "none") is None
    x = np.eye(4)
    y = np.array([0, 1, 0, 1])
    balanced = _fit(x, y, 2, FAST, intake_model._row_weights(y, 2, "balanced"))
    assert all(np.array_equal(a, b) for a, b in zip(balanced, _fit(x, y, 2, FAST, None), strict=True))
    rng = np.random.default_rng(9)
    x = rng.random((8, 5))
    y = np.array([0, 1, 2, 0, 1, 2, 0, 1])
    counts = np.array([3, 1, 0, 2, 1, 1, 0, 0])
    assert counts.sum() == len(x) and FAST.l2 > 0
    weighted = _fit(x, y, 3, FAST, counts.astype(float))
    repeated = _fit(np.repeat(x, counts, axis=0), np.repeat(y, counts), 3, FAST, None)
    for fitted, expected in zip(weighted, repeated, strict=True):
        assert np.allclose(fitted, expected, rtol=1e-9, atol=1e-12)
    assert not np.allclose(weighted[0], _fit(x, y, 3, FAST, None)[0])  # the weights moved the matrix


def test_out_of_fold_accuracy_carries_its_wilson_interval_and_count() -> None:
    texts, labels = _corpus(45, seed=3)
    data = train_classifier(texts, labels, FAST).to_dict()
    low, high = data["out_of_fold_ci"]
    assert data["out_of_fold_accuracy"] == pytest.approx(data["out_of_fold_correct"] / 45, abs=1e-6)
    expected = wilson_ci(data["out_of_fold_correct"] / 45, 45)  # over the training documents
    assert expected is not None and (low, high) == (expected.lo, expected.hi)


def test_min_word_length_from_the_settings_decides_the_vocabulary() -> None:
    texts, labels = _corpus(45, seed=3)
    short = train_classifier(texts, labels, _settings(min_doc_freq=1, steps=50, folds=3, min_word_length=2))
    long = train_classifier(texts, labels, _settings(min_doc_freq=1, steps=50, folds=3, min_word_length=5))
    assert {"of", "and", "the"} <= set(short.vocabulary)
    assert long.vocabulary and min(len(word) for word in long.vocabulary) >= 5


def test_the_temperature_grid_comes_from_the_settings() -> None:
    grid = _settings(temperature_low=0.5, temperature_high=8.0, temperature_points=5).temperatures()
    assert grid == pytest.approx((0.5, 1.0, 2.0, 4.0, 8.0))
    texts, labels = _corpus(30, seed=6)
    narrow = _settings(min_doc_freq=1, steps=50, folds=3, temperature_low=3.0, temperature_high=3.5)
    assert 3.0 <= train_classifier(texts, labels, narrow).temperature <= 3.5


def test_temperature_ties_go_to_the_first_lowest_grid_value() -> None:
    """Zero logits fit every temperature equally well; the documented tie rule keeps the first."""
    assert _fit_temperature(np.zeros((4, 2)), np.array([0, 1, 0, 1]), (0.5, 1.0, 2.0)) == 0.5


def test_temperature_fit_compares_the_true_log_loss_not_a_clipped_one() -> None:
    """Regression (#88 CodeRabbit, second pass): the true-label probability was clipped at
    1e-12, so two temperatures whose probabilities both fell below it tied, and the first won
    though the other had the lower negative log-likelihood (here 100 against 200)."""
    assert _fit_temperature(np.array([[0.0, -100.0]]), np.array([1]), (0.5, 1.0)) == 1.0


def test_the_temperature_never_overflows_the_final_model_s_scores_on_its_own_training_documents() -> None:
    """Regression (#88 CodeRabbit, fourth pass): a tiny ``temperature_low`` gave finite
    out-of-fold losses, so the fit chose it, but the final model's larger training logits
    overflowed at it, and train saved a model that predict refused on its own training documents.
    Grid temperatures that make those logits non-finite are left out; a grid of only such
    temperatures is refused. On this corpus the out-of-fold logits stay below about 4.9 and the
    final model's reach about 5.0, so 2.7e-308 and 2.8e-308 sit between the two overflow points."""
    texts, labels = _corpus(12, seed=6)
    fit = {"min_doc_freq": 1, "steps": 400, "folds": 2, "learning_rate": 5.0, "temperature_points": 2}
    model = train_classifier(texts, labels, _settings(**fit, temperature_low=2.7e-308, temperature_high=1.0))
    assert model.temperature == pytest.approx(1.0)
    assert [p.label for p in model.predict(texts)] == labels
    with pytest.raises(ValueError, match="no temperature in the grid keeps"):
        train_classifier(texts, labels, _settings(**fit, temperature_low=2.7e-308, temperature_high=2.8e-308))


def test_features_survive_an_idf_whose_squares_overflow_and_an_empty_document_stays_valid() -> None:
    """Regression (#88 CodeRabbit): a finite IDF of 1e200 squared to an infinite row norm, which
    erased every feature and left bias-only predictions. Row normalisation is scale-free, so
    scaling every IDF must leave the predictions as they were."""
    texts, labels = _corpus(30, seed=6)
    model = train_classifier(texts, labels, FAST)
    scaled = replace(model, idf=tuple(value * 1e200 for value in model.idf))
    for plain, large in zip(model.predict([*texts[:6], ""]), scaled.predict([*texts[:6], ""]), strict=True):
        assert large.label == plain.label
        assert large.confidence == pytest.approx(plain.confidence, rel=1e-9)
    bias_only = model.predict([""])[0]  # no word of the vocabulary: the bias alone decides
    assert bias_only.label == model.labels[int(np.argmax(model.bias))]


def test_predict_scores_from_the_model_s_own_idf_weights_bias_and_temperature() -> None:
    """One document scored by hand from the model's fields: log-scaled counts times IDF,
    L2-normalised, times the weights plus the bias; calibrated at the model's temperature and
    raw at temperature 1."""
    texts, labels = _corpus(45, seed=3)
    model = replace(train_classifier(texts, labels, FAST), temperature=2.5)
    assert len(set(model.idf)) > 1  # the IDF weights differ, so ignoring them moves the score
    counts = Counter(re.findall("[a-z]{2,}", texts[0].lower()))
    weighted = [math.log1p(counts[word]) * idf for word, idf in zip(model.vocabulary, model.idf, strict=True)]
    norm = math.sqrt(sum(value * value for value in weighted))
    logits = [
        sum(value / norm * row[c] for value, row in zip(weighted, model.weights, strict=True)) + model.bias[c]
        for c in range(len(model.labels))
    ]

    def softmax(scores: list[float]) -> list[float]:
        top = max(scores)
        exp = [math.exp(score - top) for score in scores]
        return [value / sum(exp) for value in exp]

    calibrated = softmax([logit / 2.5 for logit in logits])
    raw = softmax(logits)
    best = max(range(len(logits)), key=lambda c: calibrated[c])
    prediction = model.predict([texts[0]])[0]
    assert prediction.label == model.labels[best]
    assert prediction.confidence == pytest.approx(calibrated[best], rel=1e-9)
    assert prediction.raw_confidence == pytest.approx(raw[best], rel=1e-9)
    expected = dict(zip(model.labels, calibrated, strict=True))
    assert dict(prediction.ranked) == pytest.approx(expected, rel=1e-9)


def test_predict_refuses_scores_that_overflow_before_softmax_but_keeps_underflowing_probabilities() -> None:
    """Regression (#88 CodeRabbit, third pass): finiteness was checked after the softmax, so
    scaled scores of ``[0, -inf, -inf]`` (bias ``[0, -2, -2]`` at temperature 1e-308) came out
    as the finite ``[1, 0, 0]`` and diagnose published them. Finite scores whose probabilities
    round to zero are still a valid prediction."""
    texts, labels = _corpus(30, seed=6)
    model = train_classifier(texts, labels, FAST)
    zero = tuple(tuple(0.0 for _ in row) for row in model.weights)
    overflowing = replace(model, weights=zero, bias=(0.0, -2.0, -2.0), temperature=1e-308)
    with pytest.raises(ValueError, match="non-finite scores"):
        overflowing.predict(texts[:1])
    underflowing = replace(model, weights=zero, bias=(0.0, -2000.0, -2000.0), temperature=1.0)
    prediction = underflowing.predict(texts[:1])[0]
    assert prediction.label == model.labels[0] and prediction.confidence == 1.0
    assert [probability for _, probability in prediction.ranked[1:]] == [0.0, 0.0]


@pytest.mark.parametrize(
    "change",
    [{"max_chars": 60}, {"vocab_size": 4}, {"l2": 0.5}, {"steps": 20}],
    ids=["max_chars", "vocab_size", "l2", "steps"],
)
def test_each_training_setting_changes_the_trained_model(change) -> None:
    """A setting the code ignored would leave the model the same; each one must move it. The
    baseline sets every changed setting itself (#88 CodeRabbit, third pass): inherited from the
    committed config, a tuned value could equal its change and the case would fit twice alike."""
    texts, labels = _corpus(45, seed=3)
    base = _settings(min_doc_freq=1, steps=50, folds=3, max_chars=8000, vocab_size=5000, l2=0.0001)
    assert all(getattr(base, name) != value for name, value in change.items())

    def fitted(settings: ClassifierSettings) -> tuple[object, ...]:
        model = train_classifier(texts, labels, settings)
        return (model.vocabulary, model.idf, model.weights, model.bias)

    assert fitted(replace(base, **change)) != fitted(base)


# --- the settings file -------------------------------------------------------------------------


def test_the_committed_config_sets_every_setting_and_flags_every_disagreement() -> None:
    assert COMMITTED.temperatures()[0] == pytest.approx(COMMITTED.temperature_low)
    assert COMMITTED.temperatures()[-1] == pytest.approx(COMMITTED.temperature_high)
    assert COMMITTED_FLOOR == 0.0


def _config_edit(change: Callable[[dict], object]) -> Callable[[str], str]:
    """An edit of the config's parsed keys, so a case stays valid whatever the tuned values are."""

    def edit(text: str) -> str:
        data = yaml.safe_load(text)
        change(data)
        return yaml.safe_dump(data, sort_keys=False)

    return edit


def _config_with(tmp_path: Path, name: str, change: Callable[[dict], object]) -> Path:
    """A copy of the committed config with ``change`` applied to its parsed keys."""
    path = tmp_path / name
    path.write_text(_config_edit(change)(CONFIG.read_text(encoding="utf-8")), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (_config_edit(lambda d: d.update(schema="other")), "not an intake classifier"),
        (_config_edit(lambda d: d["training"].update(extra=1)), "training must set exactly"),
        (_config_edit(lambda d: d["training"].pop("seed")), "training must set exactly"),
        (_config_edit(lambda d: d.update(other=1)), "exactly schema, training and check"),
        (_config_edit(lambda d: d["training"].update(folds=1)), "folds"),
        (
            _config_edit(
                lambda d: d["training"].update(temperature_low=d["training"]["temperature_high"] * 2)
            ),
            "temperature grid",
        ),
        (_config_edit(lambda d: d["check"].update(min_confidence=1.5)), "min_confidence"),
        (_config_edit(lambda d: d["check"].update(min_confidence=True)), "min_confidence"),
        # Regression (#88 CodeRabbit): the YAML loader's text, which quotes the bad value, reached
        # the error; the refusal names the file and line only.
        (lambda c: re.sub(r"min_confidence: .*", "min_confidence: !!int notanumber", c), "not valid YAML"),
        # Regression (#88 CodeRabbit, third pass): an integer too large for a float raised
        # OverflowError from the range check and the settings validator, a traceback, not exit 2.
        (_config_edit(lambda d: d["check"].update(min_confidence=10**400)), "min_confidence"),
        (_config_edit(lambda d: d["check"].update(min_confidence=math.nan)), "min_confidence"),
        (_config_edit(lambda d: d["training"].update(learning_rate=10**400)), "learning_rate"),
        # Regression (#88 CodeRabbit, fourth pass): a huge min_word_length passed validation, then
        # the word pattern raised OverflowError in training, a traceback, not exit 2. A word
        # longer than the text read is refused, and so is one above the regex repeat limit.
        (
            _config_edit(lambda d: d["training"].update(min_word_length=d["training"]["max_chars"] + 1)),
            "min_word_length",
        ),
        (
            _config_edit(lambda d: d["training"].update(max_chars=4294967295, min_word_length=4294967295)),
            "min_word_length",
        ),
        # The class weighting is set per level, both levels, one of two values each.
        (_config_edit(lambda d: d["training"]["class_weight"].pop("class")), "class_weight"),
        (_config_edit(lambda d: d["training"]["class_weight"].update(subclass="inverse")), "class_weight"),
        (_config_edit(lambda d: d["training"]["class_weight"].update(document="none")), "class_weight"),
        (_config_edit(lambda d: d["training"].update(class_weight="balanced")), "class_weight"),
        # Regression (#103 CodeAnt): class_weight became a required key, so the config's shape
        # changed and its schema id moved to v2; a config of the old shape (v1, no class_weight)
        # is refused by its schema, not read as a v1 file missing a key.
        (
            _config_edit(
                lambda d: (
                    d.update(schema="mailroom-dojo/intake-classifier-config/v1"),
                    d["training"].pop("class_weight"),
                )
            ),
            "schema",
        ),
    ],
    ids=[
        "schema",
        "unknown-key",
        "missing-key",
        "top-level",
        "folds",
        "grid",
        "floor",
        "floor-bool",
        "yaml",
        "floor-huge-int",
        "floor-nan",
        "setting-huge-int",
        "word-longer-than-read",
        "word-over-pattern-limit",
        "class-weight-missing-level",
        "class-weight-unknown-value",
        "class-weight-unknown-level",
        "class-weight-not-a-map",
        "old-v1-shape",
    ],
)
def test_the_config_refuses_a_missing_unknown_or_bad_value(tmp_path, edit, message) -> None:
    original = CONFIG.read_text(encoding="utf-8")
    changed = edit(original)
    assert changed != original
    path = tmp_path / "intake-classifier.yaml"
    path.write_text(changed, encoding="utf-8")
    with pytest.raises(ConfigError, match=message) as refused:
        read_settings(path)
    assert "notanumber" not in str(refused.value)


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
    assert report.unseen_label_documents == 1 and report.seen_label_documents == 5
    assert report.accuracy_on_seen_labels == pytest.approx(3 / 5)
    low, high = report.accuracy_on_seen_labels_ci
    seen = wilson_ci(3 / 5, 5)  # the five documents whose label was trained, not all six
    assert seen is not None and (low, high) == (seen.lo, seen.hi)
    assert low <= 3 / 5 <= high and report.to_dict()["accuracy_on_seen_labels_ci"] == [low, high]
    assert [(g.group, g.correct, g.total) for g in report.by_group] == [("c", 1, 4), ("e", 2, 2)]
    assert [(g.group, g.correct, g.total) for g in report.by_label][:2] == [("c/new", 0, 1), ("c/x", 1, 2)]
    assert report.confusions == (("c/new", "c/x", 1), ("c/x", "c/y", 1), ("c/y", "c/x", 1))
    capped = diagnose(predictions, truths, ["c/x", "c/y", "e/m"], top_k=2, confusions=2)
    assert capped.confusions == report.confusions[:2]
    # Brier on the calibrated confidences: (0.1² + 0.6² + 0.7² + 0.5² + 0.2² + 0.1²) / 6.
    assert report.brier_calibrated == pytest.approx(1.16 / 6, abs=1e-6)
    # Regression (#88 CodeRabbit): only the calibrated Brier was reported. Raw confidences:
    # (0.01² + 0.8² + 0.9² + 0.6² + 0.05² + 0.03²) / 6.
    assert report.brier_raw == pytest.approx(1.8135 / 6, abs=1e-6) != report.brier_calibrated
    assert report.to_dict()["brier_raw"] == report.brier_raw
    assert report.ece_raw is not None and report.ece_calibrated is not None
    assert report.ece_calibrated < report.ece_raw  # the raw confidences here are the overconfident ones
    assert report.accuracy_ci is not None and report.accuracy_ci[0] < 0.5 < report.accuracy_ci[1]
    # Regression (#88 CodeRabbit): a prediction equal to a truth the classifier never trained on
    # was credited as a top-1 and a top-k hit, though an unseen truth counts as wrong.
    unseen = diagnose([_prediction("contract", 0.9, 0.9, "x")], ["contract"], ["correspondence", "x"])
    assert (unseen.correct, unseen.top_k_correct, unseen.unseen_label_documents) == (0, 0, 1)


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
    # By hand: 5 labelled, 3 sorter errors (d1, d2, d4), so 2 right (d3, d5); d1 caught, d3 a
    # false alarm among the right answers, d4 a silent miss among all labelled documents.
    assert labelled["n"] == 5
    assert {name: (block["count"], block["n"]) for name, block in labelled.items() if name != "n"} == {
        "sorter_accuracy": (2, 5),
        "errors_caught": (1, 3),
        "false_alarms": (1, 2),
        "flag_precision": (1, 2),
        "silent_misses": (1, 5),
    }
    assert labelled["errors_caught"]["rate"] == pytest.approx(1 / 3)
    assert labelled["false_alarms"]["rate"] == pytest.approx(0.5)


def test_disagreement_refuses_unpaired_documents_unless_allowed_and_needs_every_label() -> None:
    classifier = {"d1": _prediction("contract", 0.9), "d2": _prediction("contract", 0.9)}
    with pytest.raises(ValueError, match="only one of"):
        disagreement_report(classifier, {"d1": "contract"}, min_confidence=0.0)
    report = disagreement_report(classifier, {"d1": "contract"}, min_confidence=0.0, allow_unpaired=True)
    assert (report.n, report.unpaired, report.labelled) == (1, 1, None)
    with pytest.raises(ValueError, match="no label"):
        disagreement_report(classifier, {"d1": "contract", "d2": "x"}, {"d1": "contract"}, min_confidence=0.0)
    with pytest.raises(ValueError, match="min_confidence"):
        disagreement_report(classifier, {"d1": "contract", "d2": "x"}, min_confidence=1.5)
    with pytest.raises(TypeError, match="min_confidence"):  # no floor in code: the caller names one
        disagreement_report(classifier, {"d1": "contract", "d2": "x"})  # type: ignore[call-arg]


def test_disagreement_reads_a_subclass_model_by_its_class_mass_not_its_top_subclass() -> None:
    """Two subclasses of one class split the mass: the class is near certain even though no
    single subclass clears the floor (regression: the top subclass's own share was used)."""
    split = Prediction(
        "contract/lease",
        0.48,
        0.48,
        (("contract/lease", 0.48), ("contract/nda", 0.47), ("correspondence/memo", 0.05)),
    )
    report = disagreement_report({"d1": split}, {"d1": "correspondence"}, min_confidence=0.9)
    assert report.flagged_ids == ("d1",)
    leaning = Prediction(
        "correspondence/memo",
        0.40,
        0.40,
        (("correspondence/memo", 0.40), ("contract/lease", 0.35), ("contract/nda", 0.25)),
    )
    report = disagreement_report({"d1": leaning}, {"d1": "correspondence"}, min_confidence=0.0)
    assert (report.agreed, report.flagged_ids) == (0, ("d1",))  # contract holds 0.60 of the mass
    tied = Prediction("b/x", 0.4, 0.4, (("b/x", 0.4), ("a/y", 0.4), ("c/z", 0.2)))
    assert class_vote(tied) == ("b", 0.4)  # a tie goes to the class of the higher-ranked label


def test_disagreement_floor_is_inclusive_and_unpaired_counts_both_sides() -> None:
    at_floor = {"d1": _prediction("contract", 0.5), "d2": _prediction("contract", 0.9)}
    report = disagreement_report(
        at_floor, {"d1": "correspondence", "d3": "x"}, min_confidence=0.5, allow_unpaired=True
    )
    assert report.flagged_ids == ("d1",)
    assert report.unpaired == 2  # d2 only in the classifier, d3 only in the sorter


# --- held-out stays out ------------------------------------------------------------------------


DOC_ROW = {"document_id": "DOC-0001", "doc_class": "contract", "doc_subclass": "t", "doc_text": "x"}
SORTER_ROW = {"document_id": "DOC-0001", "doc_class": "contract"}


@pytest.mark.parametrize(
    ("reader", "rows", "message", "hidden"),
    [
        ("docs", [DOC_ROW, DOC_ROW], "given twice", "DOC-0001"),
        ("sorter", [SORTER_ROW, SORTER_ROW], "given twice", "DOC-0001"),
        # Regression (#88 review): a class named with ``/`` would make a class-level model read
        # as a subclass model, so its checks would score labels it never trained on.
        ("docs", [{**DOC_ROW, "doc_class": "a/b"}], "separator", "a/b"),
        # Regression (#88 audit): ids and labels were only checked to be strings, so free text
        # reached the reports.
        ("docs", [{**DOC_ROW, "document_id": "jane.doe@example.com"}], "not an id", "jane.doe"),
        ("docs", [{**DOC_ROW, "doc_class": "Lease Agreement"}], "class token", "Lease"),
        ("docs", [{**DOC_ROW, "doc_subclass": "jane.doe@example.com"}], "subclass value", "jane.doe"),
        ("docs", [{**DOC_ROW, "doc_subclass": "Call me, please."}], "subclass value", "please"),
        ("docs", [{**DOC_ROW, "doc_subclass": "Lease " * 11}], "subclass value", "Lease"),
        ("sorter", [{**SORTER_ROW, "document_id": "DOC 0001 jane"}], "not an id", "jane"),
        ("sorter", [{**SORTER_ROW, "doc_class": "Lease Agreement"}], "class token", "Lease"),
        # Regression (#88 audit): a class/subclass sorter answer was cut to its class while
        # --docs refused the same field.
        ("sorter", [{**SORTER_ROW, "doc_class": "contract/lease"}], "separator", "lease"),
    ],
    ids=[
        "docs-duplicate-id",
        "sorter-duplicate-id",
        "docs-class-separator",
        "docs-id-email",
        "docs-class-capitals",
        "docs-subclass-email",
        "docs-subclass-sentence",
        "docs-subclass-too-long",
        "sorter-id-spaces",
        "sorter-class-capitals",
        "sorter-class-separator",
    ],
)
def test_an_input_row_that_does_not_fit_is_refused_by_row_never_by_value(
    tmp_path, reader, rows, message, hidden
) -> None:
    path = tmp_path / "rows.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    with pytest.raises(ConfigError, match=message) as refused:
        if reader == "docs":
            read_documents(path, {"DOC-0001": "pool"}, frozenset())
        else:
            read_sorter_answers(path)
    assert refused.value.context["row"] == len(rows)
    assert hidden not in str(refused.value)


def test_published_subclass_values_with_capitals_and_spaces_are_read(tmp_path) -> None:
    """Subclasses are published Hub values: capitals, spaces and '_' are kept as they are, and
    every subclass value outside the held-out split in the committed assignments is accepted
    (only that field is read; the values go to a temporary file and are never printed)."""
    committed = {
        row["subclass"]
        for row in map(json.loads, ASSIGNMENTS.read_text(encoding="utf-8").splitlines())
        if row["set"] != "heldout"
    }
    values = sorted(committed | {"Lease Agreement", "IP", "non_disclosure", "Form 10-K"})
    rows = [{**DOC_ROW, "document_id": f"DOC-{i:04d}", "doc_subclass": v} for i, v in enumerate(values)]
    path = tmp_path / "docs.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    documents = read_documents(path, {row["document_id"]: "pool" for row in rows}, frozenset())
    assert [d.doc_subclass for d in documents] == values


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


@pytest.fixture(autouse=True)
def _committed_splits_by_absolute_path(monkeypatch) -> None:
    """The command checks every ``--splits`` against the committed assignments, found through
    the CLI's default path; pin it to the absolute path so no test depends on the working
    directory."""
    monkeypatch.setattr(cli, "DEFAULT_SPLITS", str(ASSIGNMENTS))


def _write_inputs(tmp_path: Path, *, with_held_out: bool = False) -> tuple[Path, Path, dict[str, str]]:
    rng = random.Random(7)
    sets = ["pool", "calibration", "dev", "heldout"]
    rows, assignments = [], {}
    for i in range(160):
        doc_class = sorted(WORDS)[i % 3]
        doc_id = f"DOC-{i:04d}"
        assignments[doc_id] = sets[(i // 3) % 4]
        if assignments[doc_id] == "heldout" and not with_held_out:
            continue
        subclass = "s" if (i // 12) % 2 else "t"
        rows.append(
            {
                "document_id": doc_id,
                "doc_class": doc_class,
                "doc_subclass": subclass,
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


def _train(tmp_path: Path, docs: Path, splits: Path, level: str = "class") -> Path:
    model = tmp_path / f"model-{level}.json"
    argv = ["intake-classifier", "train", "--docs", str(docs), "--splits", str(splits), "--out", str(model)]
    assert cli.main([*argv, "--level", level, "--settings", str(CONFIG)]) == 0
    return model


def test_command_trains_diagnoses_and_cross_checks_without_printing_document_text(tmp_path, capsys) -> None:
    docs, splits, assignments = _write_inputs(tmp_path)
    # A sentinel planted in one training and one dev document's text: no printed summary or
    # report may carry it (the model file holds vocabulary on purpose and is not scanned).
    sentinel = "qzxsentinelwordvq"
    rows = [json.loads(line) for line in docs.read_text(encoding="utf-8").splitlines()]
    for wanted in ("pool", "dev"):
        row = next(r for r in rows if assignments[r["document_id"]] == wanted)
        row["doc_text"] = f"{sentinel} {row['doc_text']}"
    docs.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    assert sentinel in docs.read_text(encoding="utf-8")  # positive control: the scan can see it
    model = _train(tmp_path, docs, splits)
    trained = IntakeClassifier.from_dict(json.loads(model.read_text()))
    assert trained.training_documents == sum(1 for s in assignments.values() if s in {"pool", "calibration"})
    # The committed config trains a class model unweighted, and the model file says so.
    assert trained.settings == replace(COMMITTED, class_weight={"class": "none"})
    assert json.loads(model.read_text())["training_inputs"] == {
        "docs": sha256_file(docs),
        "settings": sha256_file(CONFIG),
        "splits": trained.splits_sha256,
    }
    printed = capsys.readouterr()
    assert "95% Wilson" in printed.out and f"n={trained.training_documents}" in printed.out
    assert sentinel not in printed.out + printed.err

    base = ["--model", str(model), "--docs", str(docs), "--splits", str(splits), "--settings", str(CONFIG)]
    assert cli.main(["intake-classifier", "diagnose", *base]) == 0
    printed = capsys.readouterr()
    assert sentinel not in printed.out + printed.err
    diagnosed = json.loads(printed.out)
    assert diagnosed["set"] == "dev" and diagnosed["diagnostics"]["n"] == sum(
        s == "dev" for s in assignments.values()
    )
    assert diagnosed["model"] == trained.content_hash
    assert diagnosed["labels_tier"] == "ground_truth"  # published Hub values (ADR-0011)

    dev_ids = [doc_id for doc_id, s in assignments.items() if s == "dev"]
    sorter = tmp_path / "sorter.jsonl"
    sorter.write_text(
        "".join(json.dumps({"document_id": i, "doc_class": "contract"}) + "\n" for i in dev_ids)
    )
    assert cli.main(["intake-classifier", "disagree", *base, "--sorter", str(sorter)]) == 0
    printed = capsys.readouterr()
    assert sentinel not in printed.out + printed.err
    out = printed.out
    report = json.loads(out)["disagreement"]
    assert report["n"] == len(dev_ids) and report["flag_rate"]["count"] > 0
    assert report["min_confidence"] == COMMITTED_FLOOR
    assert json.loads(out)["inputs"]["settings"] == sha256_file(CONFIG)
    assert json.loads(out)["labels_tier"] == "ground_truth"
    assert "licensor" not in out and "meeting" not in out  # the class words of the synthetic texts

    # The floor comes from the config; --min-confidence overrides it for one run.
    strict = _config_with(tmp_path, "strict.yaml", lambda d: d["check"].update(min_confidence=1.0))
    strict_base = [*base[:-1], str(strict)]
    assert cli.main(["intake-classifier", "disagree", *strict_base, "--sorter", str(sorter)]) == 0
    strict_report = json.loads(capsys.readouterr().out)["disagreement"]
    assert strict_report["min_confidence"] == 1.0
    argv = ["intake-classifier", "disagree", *strict_base, "--sorter", str(sorter), "--min-confidence", "0"]
    assert cli.main(argv) == 0
    assert json.loads(capsys.readouterr().out)["disagreement"]["min_confidence"] == 0.0


def test_command_scores_a_subclass_model_per_subclass_and_cross_checks_by_class(tmp_path, capsys) -> None:
    docs, splits, assignments = _write_inputs(tmp_path)
    model = _train(tmp_path, docs, splits, level="subclass")
    capsys.readouterr()
    # The committed config trains a subclass model with balanced weights, and the file says so.
    assert json.loads(model.read_text())["settings"]["class_weight"] == {"subclass": "balanced"}
    base = ["--model", str(model), "--docs", str(docs), "--splits", str(splits), "--settings", str(CONFIG)]
    assert cli.main(["intake-classifier", "diagnose", *base]) == 0
    diagnosed = json.loads(capsys.readouterr().out)
    assert diagnosed["level"] == "subclass"
    assert {row["group"] for row in diagnosed["diagnostics"]["by_label"]} >= {"contract/s", "contract/t"}
    assert {row["group"] for row in diagnosed["diagnostics"]["by_group"]} == set(WORDS)
    dev = [doc_id for doc_id, s in assignments.items() if s == "dev"]
    truth = {row["document_id"]: row["doc_class"] for row in map(json.loads, docs.read_text().splitlines())}
    sorter = tmp_path / "sorter.jsonl"
    sorter.write_text("".join(json.dumps({"document_id": i, "doc_class": truth[i]}) + "\n" for i in dev))
    assert cli.main(["intake-classifier", "disagree", *base, "--sorter", str(sorter)]) == 0
    report = json.loads(capsys.readouterr().out)["disagreement"]
    assert report["agreement"]["count"] == len(dev)  # classes are separable even where subclasses are not


@pytest.mark.parametrize(
    ("argv_tail", "message"),
    [
        (["diagnose", "--top-k", "0"], "--top-k"),
        (["disagree", "--min-confidence", "nan"], "--min-confidence"),
        (["disagree"], "--allow-unpaired"),
    ],
    ids=["top-k", "min-confidence", "unpaired"],
)
def test_command_names_the_bad_input(tmp_path, capsys, argv_tail, message) -> None:
    docs, splits, assignments = _write_inputs(tmp_path)
    model = _train(tmp_path, docs, splits)
    sorter = tmp_path / "sorter.jsonl"
    first_dev = next(doc_id for doc_id, s in assignments.items() if s == "dev")
    sorter.write_text(json.dumps({"document_id": first_dev, "doc_class": "contract"}) + "\n")
    argv = [
        "intake-classifier",
        argv_tail[0],
        "--model",
        str(model),
        "--docs",
        str(docs),
        "--splits",
        str(splits),
        "--settings",
        str(CONFIG),
    ]
    if argv_tail[0] == "disagree":
        argv += ["--sorter", str(sorter)]
    capsys.readouterr()
    try:
        status = cli.main(argv + argv_tail[1:])
    except SystemExit as exit_:
        status = exit_.code
    assert status == 2
    assert message in capsys.readouterr().err


def test_command_honours_out_top_k_and_allow_unpaired(tmp_path, capsys) -> None:
    """``--out`` writes exactly the printed report, ``--top-k`` sets k, and ``--allow-unpaired``
    lets a sorter run that misses documents through (plain ``disagree`` refuses it)."""
    docs, splits, assignments = _write_inputs(tmp_path)
    model = _train(tmp_path, docs, splits)
    base = ["--model", str(model), "--docs", str(docs), "--splits", str(splits), "--settings", str(CONFIG)]
    out = tmp_path / "report.json"
    capsys.readouterr()
    assert cli.main(["intake-classifier", "diagnose", *base, "--top-k", "1", "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert out.read_text(encoding="utf-8") == printed
    diagnostics = json.loads(printed)["diagnostics"]
    assert diagnostics["top_k"] == 1 and diagnostics["top_k_correct"] == diagnostics["correct"]

    dev = [doc_id for doc_id, s in assignments.items() if s == "dev"]
    sorter = tmp_path / "sorter.jsonl"
    sorter.write_text(json.dumps({"document_id": dev[0], "doc_class": "contract"}) + "\n")
    argv = ["intake-classifier", "disagree", *base, "--sorter", str(sorter), "--allow-unpaired"]
    assert cli.main(argv) == 0
    report = json.loads(capsys.readouterr().out)["disagreement"]
    assert (report["n"], report["unpaired"]) == (1, len(dev) - 1)


def test_command_refuses_held_out_documents_and_in_sample_sets(tmp_path, capsys) -> None:
    docs, splits, assignments = _write_inputs(tmp_path, with_held_out=True)
    argv = [
        "intake-classifier",
        "train",
        "--docs",
        str(docs),
        "--splits",
        str(splits),
        "--out",
        str(tmp_path / "m.json"),
        "--settings",
        str(CONFIG),
    ]
    assert cli.main(argv) == 2
    assert "held-out" in capsys.readouterr().err
    assert not (tmp_path / "m.json").exists()

    clean = tmp_path / "clean"
    clean.mkdir()
    clean_docs, _, _ = _write_inputs(clean)
    model = _train(tmp_path, clean_docs, splits)
    base = ["--model", str(model), "--docs", str(clean_docs), "--splits", str(splits)]
    base += ["--settings", str(CONFIG)]
    held = next(doc_id for doc_id, s in assignments.items() if s == "heldout")
    sorter = tmp_path / "sorter.jsonl"
    sorter.write_text(json.dumps({"document_id": held, "doc_class": "contract"}) + "\n")
    capsys.readouterr()
    assert cli.main(["intake-classifier", "disagree", *base, "--sorter", str(sorter)]) == 2
    assert "held-out" in capsys.readouterr().err
    for in_sample in ("heldout", "calibration", "pool"):
        with pytest.raises(SystemExit):
            cli.main(["intake-classifier", "diagnose", *base, "--set", in_sample])
    assert cli.main(["intake-classifier", "diagnose", *base, "--out", str(clean_docs)]) == 2
    settings_copy = tmp_path / "settings-copy.yaml"
    settings_copy.write_text(CONFIG.read_text(encoding="utf-8"), encoding="utf-8")
    copy_base = [*base[:-1], str(settings_copy)]  # never aim --out at the committed config
    assert cli.main(["intake-classifier", "diagnose", *copy_base, "--out", str(settings_copy)]) == 2
    assert settings_copy.read_text(encoding="utf-8") == CONFIG.read_text(encoding="utf-8")

    # A retired document is refused in --docs even when its assignment says dev.
    retired_id = next(doc_id for doc_id, s in assignments.items() if s == "dev")
    (tmp_path / "heldout-retired.ids").write_text(f"# retired\n{retired_id}\n", encoding="utf-8")
    capsys.readouterr()
    retrain = ["intake-classifier", "train", "--docs", str(clean_docs), "--splits", str(splits)]
    assert cli.main([*retrain, "--out", str(tmp_path / "m2.json"), "--settings", str(CONFIG)]) == 2
    assert "1 held-out" in capsys.readouterr().err
    assert cli.main(["intake-classifier", "diagnose", *base]) == 2  # the split files moved too
    assert "split assignments" in capsys.readouterr().err


def test_command_refuses_a_model_trained_under_other_split_assignments(tmp_path, capsys) -> None:
    """Regression (#88 review): a model kept only a count of its training documents, so after a
    document moved from a training set to dev, diagnose would score it in sample."""
    docs, splits, _ = _write_inputs(tmp_path)
    model = _train(tmp_path, docs, splits)
    assert json.loads(model.read_text())["splits_sha256"] is not None
    moved = tmp_path / "moved.jsonl"
    rows = [json.loads(line) for line in splits.read_text().splitlines()]
    first_pool = next(row for row in rows if row["set"] == "pool")
    first_pool["set"] = "dev"
    moved.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    capsys.readouterr()
    argv = ["intake-classifier", "diagnose", "--model", str(model), "--docs", str(docs)]
    assert cli.main([*argv, "--splits", str(moved), "--settings", str(CONFIG)]) == 2
    assert "split assignments" in capsys.readouterr().err
    assert cli.main([*argv, "--splits", str(splits), "--settings", str(CONFIG)]) == 0


def test_command_refuses_an_input_that_changes_while_it_is_read(tmp_path, capsys, monkeypatch) -> None:
    """Regression (#88 review): inputs were hashed apart from their reads, so a file replaced in
    between left a report whose hashes named other bytes than the ones it was built from."""
    docs, splits, assignments = _write_inputs(tmp_path)
    model = _train(tmp_path, docs, splits)
    dev = [doc_id for doc_id, s in assignments.items() if s == "dev"]
    sorter = tmp_path / "sorter.jsonl"
    sorter.write_text("".join(json.dumps({"document_id": i, "doc_class": "contract"}) + "\n" for i in dev))
    original = intake_command.read_sorter_answers

    def read_then_change(path):
        answers = original(path)
        sorter.write_text(sorter.read_text().replace("contract", "correspondence"))
        return answers

    monkeypatch.setattr(intake_command, "read_sorter_answers", read_then_change)
    out = tmp_path / "report.json"
    argv = [
        "intake-classifier",
        "disagree",
        "--model",
        str(model),
        "--docs",
        str(docs),
        "--splits",
        str(splits),
    ]
    capsys.readouterr()
    assert cli.main([*argv, "--settings", str(CONFIG), "--sorter", str(sorter), "--out", str(out)]) == 2
    assert "changed while" in capsys.readouterr().err
    assert not out.exists()

    # Training too: the model would carry a split hash for other bytes than it was chosen under.
    original_documents = intake_command.read_documents

    def read_documents_then_change(path, assignments, retired):
        documents = original_documents(path, assignments, retired)
        splits.write_text(splits.read_text() + "\n", encoding="utf-8")
        return documents

    monkeypatch.setattr(intake_command, "read_documents", read_documents_then_change)
    second = tmp_path / "second.json"
    train = ["intake-classifier", "train", "--docs", str(docs), "--splits", str(splits), "--out", str(second)]
    assert cli.main([*train, "--settings", str(CONFIG)]) == 2
    assert "changed while" in capsys.readouterr().err
    assert not second.exists()


def test_command_refuses_an_input_deleted_while_it_is_read(tmp_path, capsys, monkeypatch) -> None:
    """Regression (#88 review): an input removed before the final check made the re-hash raise
    FileNotFoundError, a traceback instead of the usual refusal with exit 2."""
    docs, splits, _ = _write_inputs(tmp_path)
    original_documents = intake_command.read_documents

    def read_documents_then_delete(path, assignments, retired):
        documents = original_documents(path, assignments, retired)
        docs.unlink()
        return documents

    monkeypatch.setattr(intake_command, "read_documents", read_documents_then_delete)
    out = tmp_path / "model.json"
    train = ["intake-classifier", "train", "--docs", str(docs), "--splits", str(splits), "--out", str(out)]
    capsys.readouterr()
    assert cli.main([*train, "--settings", str(CONFIG)]) == 2
    assert "changed while" in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(weights=[[1e308] * len(row) for row in d["weights"]]),
        lambda d: d.update(temperature=5e-324),
    ],
    ids=["extreme-weights", "tiny-temperature"],
)
def test_command_refuses_a_model_whose_scores_overflow(tmp_path, capsys, change) -> None:
    """Regression (#88 audit): finite but extreme values in a model file gave NaN probabilities,
    which the calibration scores skip, so diagnose exited 0 with silently wrong numbers."""
    docs, splits, _ = _write_inputs(tmp_path)
    data = json.loads(_train(tmp_path, docs, splits).read_text())
    change(data)
    model = tmp_path / "extreme.json"
    model.write_text(json.dumps(data), encoding="utf-8")
    out = tmp_path / "report.json"
    argv = ["intake-classifier", "diagnose", "--model", str(model), "--docs", str(docs), "--out", str(out)]
    capsys.readouterr()
    assert cli.main([*argv, "--splits", str(splits), "--settings", str(CONFIG)]) == 2
    captured = capsys.readouterr()
    assert "non-finite scores" in captured.err and captured.out == ""
    assert not out.exists()


def test_command_never_prints_a_key_from_a_malformed_model_file(tmp_path, capsys) -> None:
    """Regression (#88 review): a repeated JSON key's name reached the error text."""
    docs, splits, _ = _write_inputs(tmp_path)
    model = tmp_path / "bad-model.json"
    model.write_text('{"licensor": 1, "licensor": 2}', encoding="utf-8")
    argv = ["intake-classifier", "diagnose", "--model", str(model), "--docs", str(docs)]
    assert cli.main([*argv, "--splits", str(splits), "--settings", str(CONFIG)]) == 2
    err = capsys.readouterr().err
    assert "not a usable model file" in err and "licensor" not in err


def _committed_splits(directory: Path, held_out: str, retired: str) -> Path:
    """A stand-in for the committed runbook-v2 files: ``held_out`` assigned ``heldout`` and
    ``retired`` in the retired list beside it (synthetic ids, no dataset file read)."""
    directory.mkdir()
    committed = directory / "assignments.jsonl"
    rows = [{"id": held_out, "set": "heldout"}, {"id": "DOC-9999", "set": "pool"}]
    committed.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    (directory / "heldout-retired.ids").write_text(f"# retired\n{retired}\n", encoding="utf-8")
    return committed


def test_committed_held_out_documents_are_refused_whatever_splits_file_is_given(
    tmp_path, capsys, monkeypatch
) -> None:
    """Regression (#88 CodeRabbit): another ``--splits`` file was the only authority on held-out,
    so one that assigned a committed held-out document to pool trained on its text. Ids the
    committed assignments hold out, or retire, are refused in --docs and --sorter whatever
    --splits says, and an unreadable committed file is a refusal, never a pass."""
    docs, splits, assignments = _write_inputs(tmp_path)
    held_pool = next(doc_id for doc_id, s in assignments.items() if s == "pool")
    retired_dev = next(doc_id for doc_id, s in assignments.items() if s == "dev")
    committed = _committed_splits(tmp_path / "committed", held_pool, retired_dev)
    monkeypatch.setattr(cli, "DEFAULT_SPLITS", str(committed))
    out = tmp_path / "m.json"
    train = ["intake-classifier", "train", "--docs", str(docs), "--splits", str(splits), "--out", str(out)]
    capsys.readouterr()
    assert cli.main([*train, "--settings", str(CONFIG)]) == 2
    err = capsys.readouterr().err
    assert "--docs names 2 held-out" in err and held_pool not in err and retired_dev not in err
    assert not out.exists()

    clean = tmp_path / "clean.jsonl"
    rows = [json.loads(line) for line in docs.read_text(encoding="utf-8").splitlines()]
    kept = [row for row in rows if row["document_id"] not in {held_pool, retired_dev}]
    clean.write_text("".join(json.dumps(row) + "\n" for row in kept), encoding="utf-8")
    model = _train(tmp_path, clean, splits)
    trained = IntakeClassifier.from_dict(json.loads(model.read_text()))
    assert trained.training_documents == sum(
        assignments[row["document_id"]] in {"pool", "calibration"} for row in kept
    )
    sorter = tmp_path / "sorter.jsonl"
    sorter.write_text(json.dumps({"document_id": retired_dev, "doc_class": "contract"}) + "\n")
    base = ["--model", str(model), "--docs", str(clean), "--splits", str(splits), "--settings", str(CONFIG)]
    capsys.readouterr()
    assert (
        cli.main(["intake-classifier", "disagree", *base, "--sorter", str(sorter), "--allow-unpaired"]) == 2
    )
    err = capsys.readouterr().err
    assert "--sorter names 1 held-out" in err and retired_dev not in err

    monkeypatch.setattr(cli, "DEFAULT_SPLITS", str(tmp_path / "absent" / "assignments.jsonl"))
    assert cli.main(["intake-classifier", "diagnose", *base]) == 2
    assert "cannot check the committed held-out assignments" in capsys.readouterr().err


def test_a_split_file_swapped_and_restored_between_hash_and_parse_cannot_change_the_training_set(
    tmp_path, capsys, monkeypatch
) -> None:
    """Regression (#88 CodeRabbit): the split files were hashed, then read again to parse, so a
    file swapped in between and restored before the final check trained on one set of
    assignments and recorded the hash of another. One read now gives both."""
    docs, splits, assignments = _write_inputs(tmp_path)
    original_text = splits.read_text(encoding="utf-8")
    swapped = original_text.replace('"set": "dev"', '"set": "pool"')
    assert swapped != original_text
    real_read_splits = fitting.read_splits

    def read_while_swapped(path):
        splits.write_text(swapped, encoding="utf-8")
        try:
            return real_read_splits(path)
        finally:
            splits.write_text(original_text, encoding="utf-8")

    monkeypatch.setattr(fitting, "read_splits", read_while_swapped)
    model = _train(tmp_path, docs, splits)
    trained = IntakeClassifier.from_dict(json.loads(model.read_text()))
    assert trained.training_documents == sum(s in {"pool", "calibration"} for s in assignments.values())
    assert trained.splits_sha256 == fitting.splits_sha256(splits)


def test_out_is_refused_where_a_later_run_would_read_it_as_a_retired_list(tmp_path, capsys) -> None:
    """Regression (#88 CodeRabbit): only existing retired lists were guarded, so ``--out``
    could write a report beside --splits that later runs read as retired ids."""
    docs, splits, _ = _write_inputs(tmp_path)
    out = tmp_path / "report-retired.ids"
    argv = ["intake-classifier", "train", "--docs", str(docs), "--splits", str(splits), "--out", str(out)]
    capsys.readouterr()
    assert cli.main([*argv, "--settings", str(CONFIG)]) == 2
    assert "retired list" in capsys.readouterr().err
    assert not out.exists()
    elsewhere = tmp_path / "other"
    elsewhere.mkdir()
    assert cli.main([*argv[:-1], str(elsewhere / "report-retired.ids"), "--settings", str(CONFIG)]) == 0


def test_out_through_a_link_named_like_a_retired_list_is_refused(tmp_path, capsys) -> None:
    """Regression (#88 CodeRabbit, second pass): the --out guard resolved the path before it
    checked the name, so a link named like a retired list beside --splits passed, and the atomic
    write replaced the link with a file later runs read as retired ids. A folder link into the
    splits folder, and the folder of a linked --splits, are refused too."""
    docs, splits, _ = _write_inputs(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    linked_to = elsewhere / "model.json"
    linked_to.write_text("{}\n", encoding="utf-8")
    link = tmp_path / "report-retired.ids"
    link.symlink_to(linked_to)
    argv = [
        "intake-classifier",
        "train",
        "--docs",
        str(docs),
        "--splits",
        str(splits),
        "--settings",
        str(CONFIG),
    ]
    capsys.readouterr()
    assert cli.main([*argv, "--out", str(link)]) == 2
    assert "retired list" in capsys.readouterr().err
    assert link.is_symlink() and linked_to.read_text(encoding="utf-8") == "{}\n"
    alias = elsewhere / "alias"
    alias.symlink_to(tmp_path, target_is_directory=True)
    assert cli.main([*argv, "--out", str(alias / "model-retired.ids")]) == 2
    assert "retired list" in capsys.readouterr().err
    assert not (tmp_path / "model-retired.ids").exists()
    # Through a linked --splits, the lists beside the link are read too, so that folder counts.
    (elsewhere / "assignments.jsonl").symlink_to(splits)
    argv[argv.index(str(splits))] = str(elsewhere / "assignments.jsonl")
    assert cli.main([*argv, "--out", str(elsewhere / "model-retired.ids")]) == 2
    assert "retired list" in capsys.readouterr().err


@pytest.mark.parametrize("beside", ["splits", "committed"])
def test_out_is_refused_over_the_file_a_retired_list_link_points_to(
    tmp_path, capsys, monkeypatch, beside
) -> None:
    """Regression (#88 CodeRabbit, third pass): --out was checked against retired lists by name
    only, so it could name the ordinary file an existing retired-list link (beside --splits or
    beside the committed assignments) points to; the atomic write replaced that file, and the
    next run read the model or report as its retired ids."""
    docs, splits, _ = _write_inputs(tmp_path)
    if beside == "committed":
        committed_folder = tmp_path / "committed"
        committed_folder.mkdir()
        committed = committed_folder / "assignments.jsonl"
        committed.write_bytes(splits.read_bytes())
        monkeypatch.setattr(cli, "DEFAULT_SPLITS", str(committed))
        folder = committed_folder
    else:
        folder = tmp_path
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    pointed_to = elsewhere / "model.json"
    pointed_to.write_text("# retired\n", encoding="utf-8")
    (folder / "heldout-retired.ids").symlink_to(pointed_to)
    argv = [
        "intake-classifier",
        "train",
        "--docs",
        str(docs),
        "--splits",
        str(splits),
        "--settings",
        str(CONFIG),
    ]
    capsys.readouterr()
    assert cli.main([*argv, "--out", str(pointed_to)]) == 2
    assert "retired list" in capsys.readouterr().err
    assert pointed_to.read_text(encoding="utf-8") == "# retired\n"
    assert cli.main([*argv, "--out", str(elsewhere / "other.json")]) == 0


@pytest.mark.parametrize(("action", "hook"), [("train", "train_classifier"), ("diagnose", "diagnose")])
def test_out_is_refused_over_a_file_a_retired_list_link_is_retargeted_to_during_the_run(
    tmp_path, capsys, monkeypatch, action, hook
) -> None:
    """Regression (#88 CodeRabbit, fourth pass): --out was checked against the retired-list
    links once, before the inputs were read. A link retargeted mid-run to a byte-identical file
    that --out names kept every input hash, so the write replaced the file the link now reads.
    The check runs again just before the write."""
    docs, splits, _ = _write_inputs(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    first, out = elsewhere / "first.ids", elsewhere / "out.json"
    for path in (first, out):
        path.write_text("# retired\n", encoding="utf-8")
    link = tmp_path / "heldout-retired.ids"
    link.symlink_to(first)
    model = _train(tmp_path, docs, splits)  # under the split files with the link, as diagnose needs
    base = ["--docs", str(docs), "--splits", str(splits), "--settings", str(CONFIG), "--out", str(out)]
    argv = {
        "train": ["intake-classifier", "train", *base],
        "diagnose": ["intake-classifier", "diagnose", "--model", str(model), *base],
    }[action]
    real = getattr(intake_command, hook)

    def run_then_retarget(*args, **kwargs):
        result = real(*args, **kwargs)
        link.unlink()
        link.symlink_to(out)
        return result

    monkeypatch.setattr(intake_command, hook, run_then_retarget)
    capsys.readouterr()
    assert cli.main(argv) == 2
    assert "retired list" in capsys.readouterr().err
    assert out.read_text(encoding="utf-8") == "# retired\n"


def test_a_linked_splits_file_still_refuses_the_committed_retired_list(tmp_path, capsys, monkeypatch) -> None:
    """Regression (#88 CodeRabbit, second pass): a --splits that resolved to the committed file
    skipped the committed check, but its retired lists were read beside the path as given, so a
    link to the committed file from another folder dropped the committed retired list. A link
    as the committed path itself is read beside the file it resolves to."""
    committed_folder = tmp_path / "committed"
    committed_folder.mkdir()
    docs, committed, assignments = _write_inputs(committed_folder)
    retired_pool = next(doc_id for doc_id, s in assignments.items() if s == "pool")
    (committed_folder / "heldout-retired.ids").write_text(f"# retired\n{retired_pool}\n", encoding="utf-8")
    monkeypatch.setattr(cli, "DEFAULT_SPLITS", str(committed))
    linked = tmp_path / "linked"
    linked.mkdir()
    (linked / "assignments.jsonl").symlink_to(committed)
    out = tmp_path / "model.json"
    argv = ["intake-classifier", "train", "--docs", str(docs), "--splits", str(linked / "assignments.jsonl")]
    capsys.readouterr()
    assert cli.main([*argv, "--out", str(out), "--settings", str(CONFIG)]) == 2
    err = capsys.readouterr().err
    assert "--docs names 1 held-out" in err and retired_pool not in err
    assert not out.exists()
    # The committed path itself a link: its lists are read beside the file it resolves to.
    monkeypatch.setattr(cli, "DEFAULT_SPLITS", str(linked / "assignments.jsonl"))
    other = tmp_path / "other"
    other.mkdir()
    (other / "assignments.jsonl").write_bytes(committed.read_bytes())
    argv[argv.index("--splits") + 1] = str(other / "assignments.jsonl")
    assert cli.main([*argv, "--out", str(out), "--settings", str(CONFIG)]) == 2
    assert "--docs names 1 held-out" in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.parametrize(("action", "hook"), [("train", "train_classifier"), ("diagnose", "diagnose")])
def test_a_committed_retired_list_changed_during_the_run_is_refused(
    tmp_path, capsys, monkeypatch, action, hook
) -> None:
    """Regression (#88 CodeRabbit, third pass): the final unchanged check covered --splits but not
    the committed files the held-out refusal set came from, so an id the committed retired list
    gained mid-run (assigned pool or dev by another --splits) was used and the output written.
    Their hash is now recorded under ``committed_splits`` (in the report inputs, not the model's
    ``training_inputs``) and rechecked before anything is written."""
    docs, splits, assignments = _write_inputs(tmp_path)
    committed = _committed_splits(tmp_path / "committed", "DOC-9998", "DOC-9997")
    monkeypatch.setattr(cli, "DEFAULT_SPLITS", str(committed))
    model = _train(tmp_path, docs, splits)
    assert set(json.loads(model.read_text())["training_inputs"]) == {"docs", "settings", "splits"}
    report = tmp_path / "report.json"
    base = ["--docs", str(docs), "--splits", str(splits), "--settings", str(CONFIG), "--out"]
    argv = {
        "train": ["intake-classifier", "train", *base, str(tmp_path / "second.json")],
        "diagnose": ["intake-classifier", "diagnose", "--model", str(model), *base, str(report)],
    }[action]
    assert cli.main(argv) == 0
    if action == "diagnose":
        assert json.loads(report.read_text())["inputs"]["committed_splits"] == fitting.splits_sha256(
            committed
        )
        report.unlink()
    (tmp_path / "second.json").unlink(missing_ok=True)

    newly_retired = next(doc_id for doc_id, s in assignments.items() if s in {"pool", "dev"})
    real = getattr(intake_command, hook)

    def run_then_retire(*args, **kwargs):
        result = real(*args, **kwargs)
        with (committed.parent / "heldout-retired.ids").open("a", encoding="utf-8") as stream:
            stream.write(f"{newly_retired}\n")
        return result

    monkeypatch.setattr(intake_command, hook, run_then_retire)
    capsys.readouterr()
    assert cli.main(argv) == 2
    assert "changed while" in capsys.readouterr().err
    assert not report.exists() and not (tmp_path / "second.json").exists()


def test_the_committed_refusal_set_comes_from_the_bytes_its_hash_names(tmp_path, capsys, monkeypatch) -> None:
    """Regression (#88 CodeRabbit, third pass): the committed files must be parsed from the read
    their recorded hash names, or a retired list emptied while it is parsed and then restored
    would admit a retired document under a hash that still lists it."""
    docs, splits, assignments = _write_inputs(tmp_path)
    retired_pool = next(doc_id for doc_id, s in assignments.items() if s == "pool")
    committed = _committed_splits(tmp_path / "committed", "DOC-9998", retired_pool)
    monkeypatch.setattr(cli, "DEFAULT_SPLITS", str(committed))
    retired_list = committed.parent / "heldout-retired.ids"
    original = retired_list.read_bytes()
    real_read_splits = fitting.read_splits

    def read_while_emptied(path):
        retired_list.write_bytes(b"# retired\n")
        try:
            return real_read_splits(path)
        finally:
            retired_list.write_bytes(original)

    monkeypatch.setattr(fitting, "read_splits", read_while_emptied)
    out = tmp_path / "model.json"
    argv = ["intake-classifier", "train", "--docs", str(docs), "--splits", str(splits), "--out", str(out)]
    capsys.readouterr()
    assert cli.main([*argv, "--settings", str(CONFIG)]) == 2
    assert "--docs names 1 held-out" in capsys.readouterr().err
    assert not out.exists()


def _other_docs(docs: Path) -> bytes:
    rows = docs.read_text(encoding="utf-8").splitlines()
    return ("\n".join(rows[: len(rows) // 2]) + "\n").encode()


def _other_settings(settings: Path) -> bytes:
    data = yaml.safe_load(settings.read_text(encoding="utf-8"))
    data["check"]["min_confidence"] = 0.0 if data["check"]["min_confidence"] else 1.0
    return yaml.safe_dump(data).encode()


def _other_sorter(sorter: Path) -> bytes:
    return sorter.read_bytes().replace(b"contract", b"correspondence")


def _other_model(model: Path) -> bytes:
    data = json.loads(model.read_text(encoding="utf-8"))
    data["temperature"] = data["temperature"] * 3
    return json.dumps(data).encode()


@pytest.mark.parametrize(
    ("flag", "reader", "other"),
    [
        ("docs", "read_documents", _other_docs),
        ("settings", "read_settings", _other_settings),
        ("sorter", "read_sorter_answers", _other_sorter),
        ("model", "_load_model", _other_model),
    ],
    ids=["docs", "settings", "sorter", "model"],
)
def test_an_input_replaced_and_restored_around_its_parse_cannot_change_the_report(
    tmp_path, capsys, monkeypatch, flag, reader, other
) -> None:
    """Regression (#88 CodeRabbit, second pass): the non-split inputs were hashed before and
    after, but parsed from a read of their own, so a file replaced while it was parsed and then
    restored gave a report built from other bytes than the hashes it records. Each is now hashed
    and parsed from one read."""
    docs, splits, assignments = _write_inputs(tmp_path)
    model = _train(tmp_path, docs, splits)
    settings = tmp_path / "settings.yaml"
    settings.write_bytes(CONFIG.read_bytes())
    sorter = tmp_path / "sorter.jsonl"
    dev = [doc_id for doc_id, s in assignments.items() if s == "dev"]
    sorter.write_text("".join(json.dumps({"document_id": i, "doc_class": "contract"}) + "\n" for i in dev))
    paths = {"docs": docs, "settings": settings, "sorter": sorter, "model": model}
    argv = ["intake-classifier", "disagree", "--splits", str(splits), "--allow-unpaired"]
    argv += [arg for name, path in paths.items() for arg in (f"--{name}", str(path))]
    baseline = tmp_path / "baseline.json"
    assert cli.main([*argv, "--out", str(baseline)]) == 0

    target, real = paths[flag], getattr(intake_command, reader)
    original, replacement = target.read_bytes(), other(target)
    assert replacement != original

    def parse_while_replaced(*args, **kwargs):
        target.write_bytes(replacement)
        try:
            return real(*args, **kwargs)
        finally:
            target.write_bytes(original)

    monkeypatch.setattr(intake_command, reader, parse_while_replaced)
    report = tmp_path / "report.json"
    capsys.readouterr()
    assert cli.main([*argv, "--out", str(report)]) == 0
    assert json.loads(report.read_text()) == json.loads(baseline.read_text())

    # An error from parsing the private copy names the file the caller gave, never the copy.
    monkeypatch.setattr(intake_command, reader, real)
    target.write_bytes(b"[\n")
    assert cli.main(argv) == 2
    err = capsys.readouterr().err
    assert str(target) in err and "intake-inputs-" not in err


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
def test_intake_model_and_report_files_are_private_whatever_the_umask(tmp_path, capsys) -> None:
    """Regression (#88 CodeRabbit, second pass): the model (training vocabulary) and reports (ids
    and labels) were written 0644 whatever the umask. Each is written 0600, a rewrite too."""
    docs, splits, _ = _write_inputs(tmp_path)
    previous = os.umask(0o022)
    try:
        model = _train(tmp_path, docs, splits)
        report = tmp_path / "report.json"
        report.write_text("{}\n", encoding="utf-8")
        report.chmod(0o644)
        argv = ["intake-classifier", "diagnose", "--model", str(model), "--docs", str(docs)]
        argv += ["--splits", str(splits), "--settings", str(CONFIG), "--out", str(report)]
        assert cli.main(argv) == 0
    finally:
        os.umask(previous)
    assert stat.S_IMODE(model.stat().st_mode) == 0o600
    assert stat.S_IMODE(report.stat().st_mode) == 0o600
    assert json.loads(report.read_text())["labels_tier"] == "ground_truth"
