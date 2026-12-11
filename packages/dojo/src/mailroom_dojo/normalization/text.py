"""Text normalization and string similarity used by the field scorers.

These are the English-language rules of the scoring engine (punctuation, corporate
suffixes, containment stopwords). Changing any of them changes scores, so a change
belongs in the score changelog, not in a client profile.
"""

from __future__ import annotations

import heapq
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher

import jellyfish

__all__ = [
    "CONTAINMENT_STOPWORDS",
    "CORPORATE_SUFFIXES",
    "PhraseLimits",
    "compact_label",
    "containment_tokens",
    "jaro_winkler",
    "normalize_text",
    "phrase_support",
    "phrase_support_in_tokens",
    "sequence_ratio",
    "token_f1",
    "token_set_ratio",
    "tokenize",
]

#: Corporate and honorific suffixes dropped from names before matching
#: ("Global Technologies, Ltd" and "Global Technologies Ltd" are one entity).
CORPORATE_SUFFIXES: frozenset[str] = frozenset(
    {
        "INC",
        "INCORPORATED",
        "LLC",
        "LTD",
        "LIMITED",
        "CORP",
        "CORPORATION",
        "CO",
        "COMPANY",
        "PLC",
        "LLP",
        "LP",
        "PLLC",
        "PC",
        "PA",
        "ESQ",
        "ESQUIRE",
        "GMBH",
        "AG",
        "NV",
        "SA",
        "SARL",
        "BV",
        "PTY",
        "GROUP",
        "HOLDINGS",
        "TRUST",
    }
)

#: Function words left out of containment token sets only: clause labels ("the laws
#: of the State of Delaware") carry them, and counting them would make short
#: paraphrases look like misses.
CONTAINMENT_STOPWORDS: frozenset[str] = frozenset(
    {
        "the",
        "a",
        "an",
        "of",
        "and",
        "or",
        "for",
        "to",
        "in",
        "on",
        "by",
        "as",
        "is",
        "be",
        "are",
        "with",
        "its",
        "their",
        "his",
        "her",
        "such",
        "hereof",
        "hereunder",
        "shall",
        "any",
        "all",
        "this",
        "that",
        "these",
        "those",
        "from",
        "between",
        "into",
        "upon",
        "under",
        "over",
    }
)

_PUNCTUATION = re.compile(r"[,.;:'\"()\[\]{}!?@#$%^&*+=|\\/<>~`_-]")
_NOT_LOWER_ALPHANUMERIC = re.compile(r"[^a-z0-9]")


def normalize_text(text: object) -> str:
    """Return the canonical form used by exact and fuzzy matching.

    The text (``str()`` of any non-string) is uppercased, punctuation becomes a
    space, tokens in :data:`CORPORATE_SUFFIXES` are dropped and the rest are joined
    with single spaces.
    """
    if not isinstance(text, str):
        text = str(text)
    tokens = _PUNCTUATION.sub(" ", text.upper()).split()
    return " ".join(token for token in tokens if token not in CORPORATE_SUFFIXES)


def tokenize(text: object) -> list[str]:
    """Return the lowercase tokens of ``text`` with punctuation treated as a separator."""
    if not isinstance(text, str):
        text = str(text)
    return _PUNCTUATION.sub(" ", text.lower()).split()


def containment_tokens(text: object) -> set[str]:
    """Return the token set of ``text`` without :data:`CONTAINMENT_STOPWORDS`."""
    return {token for token in tokenize(text) if token not in CONTAINMENT_STOPWORDS}


def compact_label(value: object) -> str:
    """Return the label comparison key: lowercase letters and digits only.

    A falsy value (``None``, ``""``, ``0``, ``False``) gives ``""``.
    """
    return _NOT_LOWER_ALPHANUMERIC.sub("", str(value or "").lower())


def sequence_ratio(first: str, second: str) -> float:
    """Return difflib's similarity ratio; two empty strings match, one empty string does not."""
    if not first and not second:
        return 1.0
    if not first or not second:
        return 0.0
    return SequenceMatcher(None, first, second).ratio()


def token_set_ratio(first: str, second: str) -> float:
    """Return a token-set similarity in ``[0, 1]`` over the tokens of both strings.

    Equal token sets score 1.0 and an empty side scores 0.0 (both empty: 1.0).
    Otherwise the score is the larger of two sequence ratios: shared tokens against
    the first string's tokens, and the first string's leftover tokens against the
    second's, each joined in sorted order.
    """
    first_tokens, second_tokens = set(tokenize(first)), set(tokenize(second))
    if not first_tokens and not second_tokens:
        return 1.0
    if not first_tokens or not second_tokens:
        return 0.0
    shared = first_tokens & second_tokens
    if shared == first_tokens and shared == second_tokens:
        return 1.0
    base = sequence_ratio(" ".join(sorted(shared)), " ".join(sorted(first_tokens)))
    leftovers = sequence_ratio(
        " ".join(sorted(first_tokens - second_tokens)),
        " ".join(sorted(second_tokens - first_tokens)),
    )
    return max(base, leftovers)


def token_f1(predicted: str, expected: str) -> float:
    """Return the token-level F1 of ``predicted`` against ``expected`` over token multisets.

    An empty expected text scores 1.0 against an empty prediction and 0.0 otherwise;
    an empty prediction against a non-empty expectation scores 0.0.
    """
    predicted_tokens, expected_tokens = tokenize(predicted), tokenize(expected)
    if not expected_tokens:
        return 1.0 if not predicted_tokens else 0.0
    if not predicted_tokens:
        return 0.0
    true_positives = sum((Counter(expected_tokens) & Counter(predicted_tokens)).values())
    if true_positives == 0:
        return 0.0
    precision = true_positives / len(predicted_tokens)
    recall = true_positives / len(expected_tokens)
    return 2 * precision * recall / (precision + recall)


def jaro_winkler(first: str, second: str) -> float:
    """Return the Jaro-Winkler similarity of two strings; an empty side scores 0.0.

    Text that cannot be encoded as UTF-8 (a lone surrogate, which can arrive through
    JSON) is compared with :func:`sequence_ratio` instead. Every other error from
    ``jellyfish`` propagates.
    """
    if not first or not second:
        return 0.0
    try:
        return float(jellyfish.jaro_winkler_similarity(first, second))
    except UnicodeEncodeError:
        return sequence_ratio(first, second)


@dataclass(frozen=True)
class PhraseLimits:
    """How far :func:`phrase_support` searches for a near match. Every value changes scores, so it comes from
    the scoring profile's audit section (``phrase_max_tokens``, ``phrase_max_chars``, ``phrase_candidates``,
    ``phrase_run_slack``), hashed into the profile; the code holds no default.

    - ``max_tokens``: the longest value, in tokens, scored by near match; a longer one must be an exact
      phrase.
    - ``max_chars``: the longest value, in characters of its tokens joined by single spaces, scored by near
      match; a longer one must be an exact phrase. difflib's ratio is quadratic in characters, so this bounds
      the work on values of long tokens.
    - ``candidates``: how many runs of the document are compared character by character: the runs sharing
      the most tokens with the value. Bounds the work on long documents and common words.
    - ``run_slack``: the runs compared are as long as the value, give or take up to this many tokens.
    """

    max_tokens: int
    max_chars: int
    candidates: int
    run_slack: int

    def __post_init__(self) -> None:
        """Refuse a value that is not a whole number, or below 1 (``run_slack``: below 0)."""
        for name, low in (("max_tokens", 1), ("max_chars", 1), ("candidates", 1), ("run_slack", 0)):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < low:
                raise ValueError(
                    f"PhraseLimits.{name} must be a whole number of at least {low}, got {value!r}"
                )


def phrase_support(value: object, text: object, limits: PhraseLimits) -> float:
    """Return how well ``text`` contains ``value`` as a phrase, in ``[0, 1]``.

    1.0 when the value's tokens (:func:`tokenize`) occur in ``text`` as one contiguous run. Otherwise the
    best difflib ratio between the value and a run of ``text``'s tokens as long as the value, give or take
    up to ``limits.run_slack`` tokens, over the ``limits.candidates`` runs that share the most tokens with
    the value (ties go to the earlier run), counting only runs that share at least half of them. Unlike
    token coverage, the words must sit together and in order, so a name with one word swapped for a
    word found elsewhere in the document scores well below 1. The ratio counts characters, so on a long
    name a swapped short word (two letters) can still score above a cut-off near 0.94.

    0.0 when either side has no tokens, when no run shares half the value's tokens, and for a value of
    more than ``limits.max_tokens`` tokens or ``limits.max_chars`` characters (its tokens joined by single
    spaces) that is not an exact phrase. The work is one pass over the document's tokens per run length
    plus at most ``limits.candidates`` ratios; a run whose difflib upper bounds (``real_quick_ratio``, then
    ``quick_ratio``) cannot beat the best ratio so far is skipped, which changes no result.
    """
    return phrase_support_in_tokens(value, tokenize(text), limits)


def phrase_support_in_tokens(value: object, text_tokens: Sequence[str], limits: PhraseLimits) -> float:
    """:func:`phrase_support` against text already split by :func:`tokenize`, so a caller scoring many
    values against one document tokenizes it once."""
    value_tokens = tokenize(value)
    if not value_tokens or not text_tokens:
        return 0.0
    phrase = " ".join(value_tokens)
    if f" {phrase} " in f" {' '.join(text_tokens)} ":
        return 1.0
    size = len(value_tokens)
    if size > limits.max_tokens or len(phrase) > limits.max_chars:
        return 0.0
    wanted = Counter(value_tokens)
    slot = {token: number for number, token in enumerate(wanted)}
    limit = [wanted[token] for token in wanted]
    ids = [slot.get(token, -1) for token in text_tokens]
    needed = (size + 1) // 2
    candidates: list[tuple[int, int, int]] = []
    for length in range(max(1, size - limits.run_slack), size + limits.run_slack + 1):
        if length > len(ids):
            continue
        held = [0] * len(limit)
        shared = 0
        for end, number in enumerate(ids):
            if number >= 0:
                held[number] += 1
                shared += held[number] <= limit[number]
            start = end - length + 1
            if start > 0 and ids[start - 1] >= 0:
                gone = ids[start - 1]
                shared -= held[gone] <= limit[gone]
                held[gone] -= 1
            if start >= 0 and shared >= needed:
                candidates.append((shared, -start, length))
    if not candidates:
        return 0.0
    matcher = SequenceMatcher(None, autojunk=False)
    matcher.set_seq2(phrase)
    best = 0.0
    for _, negative_start, length in heapq.nlargest(limits.candidates, candidates):
        start = -negative_start
        matcher.set_seq1(" ".join(text_tokens[start : start + length]))
        if matcher.real_quick_ratio() <= best or matcher.quick_ratio() <= best:
            continue
        best = max(best, matcher.ratio())
    return best
