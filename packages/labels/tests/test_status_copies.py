"""The status words and layer kinds are copied into other packages' data and prose. Each copy
must name exactly what ``mailroom_labels.models`` defines, so adding a status or a layer
(``staged``, ADR-0011) cannot leave a stale list behind. The files are read by their
repository path: the labels package imports none of those packages."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from mailroom_labels.models import LAYERS, STATUS_WORDS

ROOT = Path(__file__).resolve().parents[3]
DICTIONARIES = ROOT / "packages/dictionaries/src/mailroom_dictionaries/data"


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z_]+", text))


def test_the_label_statuses_dictionary_has_exactly_the_status_words() -> None:
    data = yaml.safe_load((DICTIONARIES / "label_statuses.yaml").read_text(encoding="utf-8"))
    assert sorted(e["key"] for e in data["entries"]) == sorted(STATUS_WORDS)


def _ranked_statuses() -> list[str]:
    """The status words in the label_statuses dictionary's rank order (rank 1 first)."""
    data = yaml.safe_load((DICTIONARIES / "label_statuses.yaml").read_text(encoding="utf-8"))
    return [e["key"] for e in sorted(data["entries"], key=lambda e: e["rank"])]


def _listed(phrase: str) -> list[str]:
    """``a, b, c or d`` as ``[a, b, c, d]``: every item must be one bare word."""
    items = re.split(r",\s*|\s+or\s+", phrase.strip())
    assert all(re.fullmatch(r"[a-z_]+", item) for item in items), items
    return items


def test_the_glossary_label_status_lists_every_status_word_in_rank_order() -> None:
    """The definition's own list (``with its source: gold, staged, ...``) is parsed and must be
    the status words in rank order: a word dropped from the list fails even when it appears
    elsewhere in the text."""
    terms = yaml.safe_load((DICTIONARIES / "glossary.yaml").read_text(encoding="utf-8"))["terms"]
    (entry,) = [t for t in terms if t["term"] == "Label status"]
    (phrase,) = re.findall(r"with its source: ([a-z_, ]+?)\.", entry["definition"])
    listed = _listed(phrase)
    assert sorted(listed) == sorted(STATUS_WORDS)
    assert listed == _ranked_statuses()


def test_the_dojo_label_status_docstring_names_every_status_word() -> None:
    text = (ROOT / "packages/dojo/src/mailroom_dojo/labels_interface/__init__.py").read_text(encoding="utf-8")
    (doc,) = re.findall(r"def status\(self\) -> str:\s*\"\"\"(.*?)\"\"\"", text, flags=re.S)
    assert _words(doc) == set(STATUS_WORDS) | {"or"}


def test_the_dojo_readme_names_every_layer_kind() -> None:
    text = (ROOT / "packages/dojo/README.md").read_text(encoding="utf-8")
    (kinds,) = re.findall(r"package's layer kinds (.*?), or `derived_gold`", text, flags=re.S)
    assert set(re.findall(r"`([a-z_]+)`", kinds)) == set(LAYERS)
