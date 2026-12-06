"""The intake classifier: an offline second opinion beside the sorter (issue #79).

A small TF-IDF and softmax-regression classifier of document class or subclass
(:mod:`.model`), its diagnostics on a labelled split (:mod:`.diagnostics`), the class-level
disagreement check against a sorter run (:mod:`.disagreement`) and the input files with the
split rule that keeps held-out documents out (:mod:`.inputs`). It makes no model call and is
never an input to a prompt: the step-1 evaluation found it would anchor the sorter on wrong
subclasses. Run it with ``mailroom-dojo intake-classifier``.
"""

from .diagnostics import Diagnostics, GroupScore, class_of, diagnose
from .disagreement import DisagreementReport, disagreement_report
from .model import ClassifierSettings, IntakeClassifier, Prediction, tokenize, train_classifier

__all__ = [
    "ClassifierSettings",
    "Diagnostics",
    "DisagreementReport",
    "GroupScore",
    "IntakeClassifier",
    "Prediction",
    "class_of",
    "diagnose",
    "disagreement_report",
    "tokenize",
    "train_classifier",
]
