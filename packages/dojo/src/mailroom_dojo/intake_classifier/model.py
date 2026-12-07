"""A small bag-of-words classifier of document class or subclass, for offline checks only.

TF-IDF over the first ``max_chars`` characters, then a softmax regression trained by plain
gradient descent, then one temperature fitted on out-of-fold logits so the reported
confidence means what it says. Every setting comes from ``config/intake-classifier.yaml``
(:class:`ClassifierSettings`). It runs on CPU and makes no model call. It is a diagnostic beside
the sorter (issue #79), never an input to a prompt.

Class weights: ``class_weight`` names, per level (``class`` or ``subclass``), how the training
rows are weighted in the gradient. ``none`` weights every row alike (the fit is bit for bit the
unweighted one); ``balanced`` gives each row the weight ``n / (k * n_c)`` of its label ``c``, the
scikit-learn formula, over the rows of that one fit (``n`` rows, ``k`` labels present, ``n_c``
rows of ``c``), so each out-of-fold fit takes its weights from its own training rows, never from
the fold it scores. The trainer picks the value for the level of its labels, and the model file
records only that value under its level. The temperature fit and every metric stay unweighted:
the confidence is calibrated on the real label distribution.

Everything is a pure function of its inputs and the settings: the fold assignment is a
SHA-256 order of ``settings.seed`` and each document's index, so it does not depend on numpy's
random streams; there is no clock, no environment variable and no file access here. The one
limit: floating-point results (weights, logits, the fitted temperature) can differ in their last
digits across numpy and BLAS builds, so a model's content hash is reproducible on one build.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from typing import Any

import numpy as np

from mailroom_common.hashing import hash_obj

from ..fit import TOKEN
from ..statistics.bootstrap import wilson_ci

__all__ = [
    "CLASS_WEIGHTS",
    "LEVELS",
    "TRAINING_INPUTS",
    "ClassifierSettings",
    "IntakeClassifier",
    "Prediction",
    "SUBCLASS_VALUE",
    "tokenize",
    "train_classifier",
]


#: The inputs whose hashes a trained model records (``IntakeClassifier.training_inputs``).
TRAINING_INPUTS = ("docs", "settings", "splits")
#: A published subclass value: capitals and spaces allowed, punctuation and prose refused, at
#: most 64 characters (``inputs`` checks documents against it; a model's labels are checked too).
SUBCLASS_VALUE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_ -]{0,63}")
#: The levels a classifier is trained at: class tokens, or ``class/subclass`` labels.
LEVELS = ("class", "subclass")
#: The class weightings ``class_weight`` may name for a level (module docstring).
CLASS_WEIGHTS = ("none", "balanced")
#: The model file's schema id. v2 added ``settings.class_weight``: a v1 file, trained before
#: class weights, is refused by its schema.
_MODEL_SCHEMA = "mailroom-dojo/intake-classifier/v2"


def _finite(value: Any) -> float | None:
    """``value`` as a finite float, or ``None`` when it is not a number (a bool is not), is NaN
    or infinite, or is an integer too large for a float (``float`` raises ``OverflowError`` on
    it, which no caller expects)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


@dataclass(frozen=True)
class ClassifierSettings:
    """What the classifier reads and how it is trained. Every value comes from
    ``config/intake-classifier.yaml`` (``inputs.read_settings``); there are no defaults in code.
    Written into each model file, so a model says how it was trained."""

    max_chars: int
    min_word_length: int
    min_doc_freq: int
    vocab_size: int
    steps: int
    learning_rate: float
    l2: float
    folds: int
    seed: int
    temperature_low: float
    temperature_high: float
    temperature_points: int
    #: The class weighting per level, as sorted ``(level, "none" | "balanced")`` pairs: both
    #: levels in the config (``inputs.read_settings``), only the level it was trained at in a
    #: model. A ``{level: value}`` mapping is accepted on construction and stored as such pairs,
    #: so the settings stay hashable and the caller's mapping cannot change them later;
    #: :meth:`to_dict` writes the mapping back.
    class_weight: tuple[tuple[str, str], ...]

    def __post_init__(self) -> None:
        whole_numbers = (
            "max_chars",
            "min_word_length",
            "min_doc_freq",
            "vocab_size",
            "steps",
            "folds",
            "temperature_points",
        )
        for name in whole_numbers:
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int) or self.seed < 0:
            raise ValueError("seed must be a whole number, zero or more")
        if self.min_word_length > self.max_chars:
            raise ValueError("min_word_length must be no larger than max_chars")
        try:
            _word_pattern(self.min_word_length)
        except OverflowError as error:  # above the regex engine's repeat limit
            raise ValueError("min_word_length is too large for the word pattern") from error
        if self.folds < 2:
            raise ValueError("folds must be at least 2")
        if self.temperature_points < 2:
            raise ValueError("temperature_points must be at least 2")
        for name in ("learning_rate", "l2", "temperature_low", "temperature_high"):
            if _finite(getattr(self, name)) is None or getattr(self, name) < 0:
                raise ValueError(f"{name} must be a finite number, zero or more")
        if self.learning_rate == 0:
            raise ValueError("learning_rate must be above zero")
        if not 0 < self.temperature_low < self.temperature_high:
            raise ValueError("the temperature grid needs 0 < temperature_low < temperature_high")
        weighting: object = self.class_weight
        pairs: list[tuple[object, object]] = []
        if isinstance(weighting, Mapping):  # the config and the model file
            pairs = list(weighting.items())
        elif isinstance(weighting, tuple) and all(isinstance(p, tuple) and len(p) == 2 for p in weighting):
            pairs = list(weighting)  # the stored form, as ``dataclasses.replace`` passes it on
        levels = [level for level, _ in pairs]
        if (
            not pairs
            or len(set(levels)) != len(levels)
            or not set(levels) <= set(LEVELS)
            or not all(isinstance(value, str) and value in CLASS_WEIGHTS for _, value in pairs)
        ):
            raise ValueError("class_weight must map class or subclass to none or balanced")
        stored = tuple(sorted((str(level), str(value)) for level, value in pairs))  # checked above
        object.__setattr__(self, "class_weight", stored)

    def class_weight_for(self, level: str) -> str | None:
        """The class weighting set for ``level``, or ``None`` when the settings leave it out."""
        return dict(self.class_weight).get(level)

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready form, ``class_weight`` as a plain ``{level: value}`` mapping (the
        config's and the model file's form)."""
        return {**asdict(self), "class_weight": dict(self.class_weight)}

    def temperatures(self) -> tuple[float, ...]:
        """The temperatures tried when fitting: ``temperature_points`` log-spaced values from
        ``temperature_low`` to ``temperature_high``, both included (a fixed grid keeps the fit
        deterministic)."""
        low, high = math.log(self.temperature_low), math.log(self.temperature_high)
        last = self.temperature_points - 1
        return tuple(math.exp(low + (high - low) * i / last) for i in range(self.temperature_points))


@dataclass(frozen=True)
class Prediction:
    """One document's prediction: the top label, its calibrated and raw probability, and the
    ranked labels (best first) with calibrated probabilities."""

    label: str
    confidence: float
    raw_confidence: float
    ranked: tuple[tuple[str, float], ...]

    def in_top(self, label: str, k: int) -> bool:
        """Whether ``label`` is among the ``k`` best-ranked labels."""
        return any(name == label for name, _ in self.ranked[:k])


def _word_pattern(min_word_length: int) -> re.Pattern[str]:
    """The pattern of a word of at least ``min_word_length`` letters. A length above the regex
    engine's repeat limit raises ``OverflowError``; :class:`ClassifierSettings` refuses it first."""
    return re.compile(f"[a-z]{{{min_word_length},}}")


def tokenize(text: str, max_chars: int, min_word_length: int) -> list[str]:
    """The lowercase words of at least ``min_word_length`` letters in the first ``max_chars``
    characters."""
    return _word_pattern(min_word_length).findall(text[:max_chars].lower())


def _softmax(scores: np.ndarray) -> np.ndarray:
    shifted = scores - scores.max(axis=1, keepdims=True)
    exp = np.exp(shifted)
    result: np.ndarray = exp / exp.sum(axis=1, keepdims=True)
    return result


def _matrix(tokens: Sequence[Sequence[str]], vocabulary: Sequence[str], idf: np.ndarray) -> np.ndarray:
    column = {word: j for j, word in enumerate(vocabulary)}
    counts = np.zeros((len(tokens), len(vocabulary)))
    for row, words in enumerate(tokens):
        for word in words:
            j = column.get(word)
            if j is not None:
                counts[row, j] += 1
    weighted = np.log1p(counts) * idf
    # Scale each row by its largest value before the norm: a finite but huge IDF would square to
    # an infinite norm and erase the row. A row with no vocabulary word stays all zeros.
    largest = np.abs(weighted).max(axis=1, keepdims=True, initial=0.0)
    scaled = weighted / np.where(largest > 0, largest, 1.0)
    norms = np.linalg.norm(scaled, axis=1, keepdims=True).clip(min=1e-12)
    result: np.ndarray = scaled / norms
    return result


def _vocabulary(
    tokens: Sequence[Sequence[str]], settings: ClassifierSettings
) -> tuple[tuple[str, ...], np.ndarray]:
    doc_freq = Counter(word for words in tokens for word in set(words))
    kept = sorted(
        (w for w, n in doc_freq.items() if n >= settings.min_doc_freq), key=lambda w: (-doc_freq[w], w)
    )
    vocabulary = tuple(kept[: settings.vocab_size])
    idf = np.log((1 + len(tokens)) / (1 + np.array([doc_freq[w] for w in vocabulary], dtype=float))) + 1
    return vocabulary, idf


def _level(labels: Sequence[str]) -> str:
    """The level of labels :func:`_refuse_labels` accepted: ``subclass`` when they hold ``/``."""
    return "subclass" if any("/" in label for label in labels) else "class"


def _row_weights(y: np.ndarray, classes: int, class_weight: str) -> np.ndarray | None:
    """Each row's weight in one fit, from that fit's own labels ``y``: ``None`` for ``none``
    (every row alike, the unweighted fit), and ``n / (k * n_c)`` of the row's label for
    ``balanced`` (``n`` rows, ``k`` labels present among them, ``n_c`` rows of label ``c``)."""
    if class_weight == "none":
        return None
    if class_weight != "balanced":
        raise ValueError("class_weight must be none or balanced")
    counts = np.bincount(y, minlength=classes)
    present = int((counts > 0).sum())
    result: np.ndarray = len(y) / (present * counts[y].astype(float))
    return result


def _fit(
    x: np.ndarray,
    y: np.ndarray,
    classes: int,
    settings: ClassifierSettings,
    row_weights: np.ndarray | None,
) -> tuple[np.ndarray, np.ndarray]:
    """Softmax regression by gradient descent. With ``row_weights`` each row's error
    ``softmax - target`` is scaled by its weight before the mean over the ``n`` rows, in the
    weight and the bias gradient alike; without, every row counts once (the unweighted fit)."""
    weights = np.zeros((x.shape[1], classes))
    bias = np.zeros(classes)
    target = np.eye(classes)[y]
    scale = None if row_weights is None else row_weights[:, None]
    for _ in range(settings.steps):
        error = _softmax(x @ weights + bias) - target
        gradient = (error if scale is None else error * scale) / len(x)
        weights -= settings.learning_rate * (x.T @ gradient + settings.l2 * weights)
        bias -= settings.learning_rate * gradient.sum(axis=0)
    return weights, bias


def _fold_assignment(documents: int, folds: int, seed: int) -> np.ndarray:
    """Each document's fold: the indices ordered by the SHA-256 of ``"<seed>:<index>"``, then
    dealt round-robin, so fold sizes differ by at most one and the order is the same on every
    numpy version (numpy does not promise its random streams across versions)."""
    order = sorted(range(documents), key=lambda i: hashlib.sha256(f"{seed}:{i}".encode()).hexdigest())
    fold = np.empty(documents, dtype=int)
    fold[order] = np.arange(documents) % folds
    return fold


def _out_of_fold_logits(
    tokens: Sequence[Sequence[str]],
    y: np.ndarray,
    classes: int,
    settings: ClassifierSettings,
    class_weight: str,
) -> np.ndarray:
    """Each document's logits from a model fitted without its fold: the fold model's vocabulary,
    IDF, class weights (``class_weight``, from the fold's training rows) and weights all come
    from the other folds' documents, so no document shapes the features or the fit it is scored
    with."""
    # Dealt round-robin: every fold holds documents, so no logit is left at zero.
    fold = _fold_assignment(len(tokens), settings.folds, settings.seed)
    out_of_fold = np.zeros((len(tokens), classes))
    for k in range(settings.folds):
        held = fold == k
        training = [words for words, in_fold in zip(tokens, held, strict=True) if not in_fold]
        vocabulary, idf = _vocabulary(training, settings)
        if not vocabulary:
            raise ValueError("no word reaches the minimum document frequency in a fold's training documents")
        x = _matrix(tokens, vocabulary, idf)
        row_weights = _row_weights(y[~held], classes, class_weight)
        weights_k, bias_k = _fit(x[~held], y[~held], classes, settings, row_weights)
        out_of_fold[held] = x[held] @ weights_k + bias_k
    return out_of_fold


def _log_loss(scores: np.ndarray, y: np.ndarray) -> float:
    """The mean negative log-likelihood of ``y`` under ``scores``, by a stable log-softmax:
    unclipped, so a true label far below every floor still counts by how far it is."""
    shifted = scores - scores.max(axis=1, keepdims=True)
    log_normaliser = np.log(np.exp(shifted).sum(axis=1))
    return float((log_normaliser - shifted[np.arange(len(y)), y]).mean())


def _fit_temperature(
    logits: np.ndarray,
    y: np.ndarray,
    temperatures: Sequence[float],
    final_logits: np.ndarray | None = None,
) -> float:
    """The grid temperature with the lowest finite negative log-likelihood (ties to the first,
    lowest). With ``final_logits`` (the final model's logits on its training documents), a
    temperature that makes any of them non-finite is left out first: the out-of-fold logits can
    be smaller, so a tiny temperature could fit them and still make ``predict`` refuse the
    training documents. A grid where no temperature is left, or none gives a finite loss, is a
    ``ValueError``."""
    if final_logits is not None:
        temperatures = [t for t in temperatures if np.isfinite(final_logits / t).all()]
        if not temperatures:
            raise ValueError(
                "no temperature in the grid keeps the model's scores finite; raise temperature_low"
            )
    best_loss: float = math.inf
    best: float | None = None
    for temperature in temperatures:
        loss = _log_loss(logits / temperature, y)
        if math.isfinite(loss) and (best is None or loss < best_loss):
            best_loss, best = loss, temperature
    if best is None:
        raise ValueError("no temperature in the grid gives a finite loss; widen the temperature grid")
    return best


def _malformed(name: str) -> ValueError:
    """An error naming the field, never its value (a model file holds training words)."""
    return ValueError(f"intake classifier field missing or malformed: {name}")


def _mapping(data: dict[str, Any], name: str) -> dict[str, Any]:
    value = data.get(name)
    if not isinstance(value, dict):
        raise _malformed(name)
    return value


def _strings(data: dict[str, Any], name: str) -> list[str]:
    value = data.get(name)
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise _malformed(name)
    return value


def _refuse_labels(labels: Sequence[str]) -> None:
    """All class tokens or all ``class/subclass`` labels: a model of mixed levels would be read
    as a subclass model and score its class predictions against subclass truths."""
    if len({"/" in label for label in labels}) > 1:
        raise ValueError("intake classifier labels mix class and subclass levels")
    for label in labels:
        doc_class, separator, subclass = label.partition("/")
        if TOKEN.fullmatch(doc_class) is None or (separator and SUBCLASS_VALUE.fullmatch(subclass) is None):
            raise _malformed("labels")


def _number(value: Any, name: str) -> float:
    number = _finite(value)
    if number is None:
        raise _malformed(name)
    return number


def _numbers(data: dict[str, Any], name: str) -> list[float]:
    value = data.get(name)
    if not isinstance(value, list):
        raise _malformed(name)
    return [_number(item, name) for item in value]


@dataclass(frozen=True)
class IntakeClassifier:
    """A trained classifier. Build it with :func:`train_classifier` or :meth:`from_dict`."""

    labels: tuple[str, ...]
    vocabulary: tuple[str, ...]
    idf: tuple[float, ...]
    weights: tuple[tuple[float, ...], ...]
    bias: tuple[float, ...]
    temperature: float
    out_of_fold_correct: int
    training_documents: int
    settings: ClassifierSettings
    #: The hash of the split files the training documents were chosen under (set by the
    #: command); the checks refuse a model trained under other assignments.
    splits_sha256: str | None = None
    #: The SHA-256 of each input the model was trained from, as sorted ``(name, hash)`` pairs
    #: for ``docs``, ``settings`` and ``splits`` (set by the command; ``None`` when unknown).
    training_inputs: tuple[tuple[str, str], ...] | None = None

    @property
    def out_of_fold_accuracy(self) -> float:
        """Out-of-fold correct over training documents (each scored by a model that never saw it)."""
        return round(self.out_of_fold_correct / self.training_documents, 6)

    @property
    def out_of_fold_ci(self) -> tuple[float, float] | None:
        """The 95% Wilson interval of :attr:`out_of_fold_accuracy`."""
        interval = wilson_ci(self.out_of_fold_correct / self.training_documents, self.training_documents)
        return None if interval is None else (interval.lo, interval.hi)

    def _logits(self, texts: Sequence[str]) -> np.ndarray:
        tokens = [tokenize(text, self.settings.max_chars, self.settings.min_word_length) for text in texts]
        x = _matrix(tokens, self.vocabulary, np.array(self.idf))
        result: np.ndarray = x @ np.array(self.weights).reshape(
            len(self.vocabulary), len(self.labels)
        ) + np.array(self.bias)
        return result

    def predict(self, texts: Sequence[str]) -> list[Prediction]:
        """One :class:`Prediction` per text, in order. A model whose scores overflow (finite but
        extreme weights or temperature) is a ``ValueError``, never a NaN probability. The scores
        are checked before the softmax, which would turn ``[0, -inf]`` into a finite ``[1, 0]``;
        finite scores whose probabilities round to zero are a valid prediction."""
        if not texts:
            return []
        with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
            logits = self._logits(texts)
            scaled = logits / self.temperature
        if not (np.isfinite(logits).all() and np.isfinite(scaled).all()):
            # Finite but extreme weights or temperature overflow: never report them as a score.
            raise ValueError("the model produced non-finite scores")
        with np.errstate(over="ignore", under="ignore"):  # -inf after the shift is a zero probability
            calibrated = _softmax(scaled)
            raw = _softmax(logits)
        predictions = []
        for row in range(len(texts)):
            order = sorted(range(len(self.labels)), key=lambda j: (-calibrated[row, j], j))
            best = order[0]
            predictions.append(
                Prediction(
                    label=self.labels[best],
                    confidence=float(calibrated[row, best]),
                    raw_confidence=float(raw[row, best]),
                    ranked=tuple((self.labels[j], float(calibrated[row, j])) for j in order),
                )
            )
        return predictions

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready form; :meth:`from_dict` reads it back exactly."""
        return {
            "schema": _MODEL_SCHEMA,
            "labels": list(self.labels),
            "vocabulary": list(self.vocabulary),
            "idf": list(self.idf),
            "weights": [list(row) for row in self.weights],
            "bias": list(self.bias),
            "temperature": self.temperature,
            "out_of_fold_correct": self.out_of_fold_correct,
            "out_of_fold_accuracy": self.out_of_fold_accuracy,
            "out_of_fold_ci": None if self.out_of_fold_ci is None else list(self.out_of_fold_ci),
            "training_documents": self.training_documents,
            "settings": self.settings.to_dict(),
            "splits_sha256": self.splits_sha256,
            "training_inputs": None if self.training_inputs is None else dict(self.training_inputs),
        }

    @property
    def content_hash(self) -> str:
        """The SHA-256 of the canonical JSON of :meth:`to_dict`."""
        return hash_obj(self.to_dict())

    @classmethod
    def from_dict(cls, data: Any) -> IntakeClassifier:
        """Read :meth:`to_dict`'s form. A wrong schema, a shape that does not fit, or labels that
        mix class and ``class/subclass`` levels or lack their level's shape is a ``ValueError``."""
        if not isinstance(data, dict) or data.get("schema") != _MODEL_SCHEMA:
            raise ValueError(f"not an intake classifier (schema {_MODEL_SCHEMA})")
        try:
            settings = ClassifierSettings(**_mapping(data, "settings"))
        except TypeError as error:
            raise ValueError("intake classifier field malformed: settings") from error
        labels = tuple(_strings(data, "labels"))
        vocabulary = tuple(_strings(data, "vocabulary"))
        idf = tuple(_numbers(data, "idf"))
        bias = tuple(_numbers(data, "bias"))
        rows = data.get("weights")
        if not isinstance(rows, list):
            raise ValueError("intake classifier field missing or malformed: weights")
        weights = tuple(tuple(_numbers({"weights": row}, "weights")) for row in rows)
        temperature = _number(data.get("temperature"), "temperature")
        documents = data.get("training_documents")
        if isinstance(documents, bool) or not isinstance(documents, int) or documents < 1:
            raise ValueError("intake classifier field missing or malformed: training_documents")
        correct = data.get("out_of_fold_correct")
        if isinstance(correct, bool) or not isinstance(correct, int) or not 0 <= correct <= documents:
            raise ValueError("intake classifier field missing or malformed: out_of_fold_correct")
        if len(set(vocabulary)) != len(vocabulary):
            raise _malformed("vocabulary")
        if len(set(labels)) != len(labels) or len(labels) < 2:
            raise ValueError("an intake classifier needs two or more distinct labels")
        _refuse_labels(labels)
        # Only the level the model was trained at.
        if [level for level, _ in settings.class_weight] != [_level(labels)]:
            raise _malformed("settings.class_weight")
        if len(idf) != len(vocabulary) or len(weights) != len(vocabulary) or len(bias) != len(labels):
            raise ValueError("intake classifier shapes do not fit its vocabulary and labels")
        if any(len(row) != len(labels) for row in weights):
            raise ValueError("intake classifier shapes do not fit its vocabulary and labels")
        if not math.isfinite(temperature) or temperature <= 0:
            raise ValueError("intake classifier temperature must be a finite number above zero")
        splits = data.get("splits_sha256")
        if splits is not None and not isinstance(splits, str):
            raise _malformed("splits_sha256")
        inputs = data.get("training_inputs")
        if inputs is not None and (
            not isinstance(inputs, dict)
            or set(inputs) != set(TRAINING_INPUTS)
            or not all(isinstance(value, str) for value in inputs.values())
        ):
            raise _malformed("training_inputs")
        return cls(
            labels,
            vocabulary,
            idf,
            weights,
            bias,
            temperature,
            correct,
            documents,
            settings,
            splits,
            None if inputs is None else tuple(sorted(inputs.items())),
        )


def train_classifier(
    texts: Sequence[str], labels: Sequence[str], settings: ClassifierSettings
) -> IntakeClassifier:
    """Train on ``texts`` with their ``labels`` (two or more distinct labels, all class tokens or
    all ``class/subclass`` labels, as :meth:`IntakeClassifier.from_dict` requires).

    The vocabulary and document frequencies come from these texts only. The temperature is
    fitted on out-of-fold logits: each document is scored by a model whose vocabulary, IDF and
    weights were all built without its fold (folds dealt from ``settings.seed``), so neither the
    confidence nor ``out_of_fold_accuracy`` rests on what that model saw.

    The rows are weighted by ``settings.class_weight`` for the level of ``labels`` (module
    docstring), which the model's settings record alone; a level the setting does not name is a
    ``ValueError``. The temperature and ``out_of_fold_accuracy`` are unweighted.
    """
    if len(texts) != len(labels):
        raise ValueError("texts and labels must have the same length")
    names = tuple(sorted(set(labels)))
    _refuse_labels(names)  # the labels the model file's reader accepts, so the file reads back
    if len(names) < 2:
        raise ValueError("training needs two or more distinct labels")
    if len(texts) < settings.folds:
        raise ValueError("training needs at least as many documents as folds")
    level = _level(names)
    class_weight = settings.class_weight_for(level)
    if class_weight is None:
        raise ValueError(f"class_weight sets nothing for the {level} level")
    index = {name: j for j, name in enumerate(names)}
    y = np.array([index[label] for label in labels])
    tokens = [tokenize(text, settings.max_chars, settings.min_word_length) for text in texts]
    vocabulary, idf = _vocabulary(tokens, settings)
    if not vocabulary:
        raise ValueError("no word reaches the minimum document frequency")
    x = _matrix(tokens, vocabulary, idf)
    with np.errstate(over="ignore", invalid="ignore"):  # a diverging fit is refused below
        out_of_fold = _out_of_fold_logits(tokens, y, len(names), settings, class_weight)
        weights, bias = _fit(x, y, len(names), settings, _row_weights(y, len(names), class_weight))
    if not (np.isfinite(out_of_fold).all() and np.isfinite(weights).all() and np.isfinite(bias).all()):
        raise ValueError("training diverged: the weights are not finite numbers; lower learning_rate")
    with np.errstate(over="ignore", invalid="ignore"):  # a grid with no finite loss is refused
        temperature = _fit_temperature(out_of_fold, y, settings.temperatures(), x @ weights + bias)
    oof_correct = int((out_of_fold.argmax(axis=1) == y).sum())
    return IntakeClassifier(
        labels=names,
        vocabulary=vocabulary,
        idf=tuple(float(value) for value in idf),
        weights=tuple(tuple(float(value) for value in row) for row in weights),
        bias=tuple(float(value) for value in bias),
        temperature=temperature,
        out_of_fold_correct=oof_correct,
        training_documents=len(texts),
        settings=replace(settings, class_weight={level: class_weight}),
    )
