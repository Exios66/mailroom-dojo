"""Text, date and money normalization: behaviour, the clock, hostile input and hard dependencies."""

from __future__ import annotations

import datetime as real_datetime
import subprocess
import sys
import time
import types

import pytest
from hypothesis import given
from hypothesis import strategies as st

from mailroom_dojo.field_scoring.scalar_scorers import score_date_field
from mailroom_dojo.normalization import dates, money, text
from mailroom_dojo.normalization.dates import DateParts, parse_date, parse_date_parts
from mailroom_dojo.normalization.text import PhraseLimits, tokenize
from mailroom_dojo.normalization.text import phrase_support as _phrase_support

#: The mailroom profile's phrase search limits (its audit section); test_profile_loading.py checks the
#: committed profile reads them, and the tests below that need other limits pass their own.
LIMITS = PhraseLimits(max_tokens=32, max_chars=256, candidates=64, run_slack=1)


def phrase_support(value: object, text: object, limits: PhraseLimits = LIMITS) -> float:
    """phrase_support under the mailroom profile's limits unless a test passes its own."""
    return _phrase_support(value, text, limits)


MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]

date_like_text = st.one_of(
    st.builds(
        lambda year, month, day, form: [
            f"{year:04d}-{month:02d}-{day:02d}",
            f"{month}/{day}/{year % 100:02d}",
            f"{MONTHS[month - 1]} {day}, {year}",
            f"{day} {MONTHS[month - 1]}",
            f"{MONTHS[month - 1]} {year}",
            f"{day}th day of {MONTHS[month - 1]}",
            f"Monday {MONTHS[month - 1]} {day}",
            f"{year}",
        ][form],
        st.integers(1900, 2099),
        st.integers(1, 12),
        st.integers(1, 28),
        st.integers(0, 7),
    ),
    st.text(max_size=30),
)


@pytest.fixture
def freeze_clock(monkeypatch):
    """Pin every clock dateutil could read: its ``datetime.now`` and ``time.localtime``/``time.time``."""
    from dateutil.parser import _parser

    def freeze(year: int) -> None:
        """Make "now" a fixed instant in ``year``."""

        class FrozenDatetime(real_datetime.datetime):
            """A datetime whose ``now()`` and ``today()`` are pinned."""

            @classmethod
            def now(cls, tz=None):
                """Return mid-July of the pinned year."""
                return cls(year, 7, 15, 12, 0, 0)

            @classmethod
            def today(cls):
                """Return mid-July of the pinned year."""
                return cls(year, 7, 15, 12, 0, 0)

        fake = types.SimpleNamespace(**vars(real_datetime))
        fake.datetime = FrozenDatetime
        monkeypatch.setattr(_parser, "datetime", fake)
        pinned = time.struct_time((year, 7, 15, 12, 0, 0, 0, 196, 0))
        monkeypatch.setattr(time, "localtime", lambda *args: pinned)
        monkeypatch.setattr(time, "time", lambda: real_datetime.datetime(year, 7, 15).timestamp())

    return freeze


@pytest.mark.parametrize(
    ("text_value", "parts"),
    [
        ("2014-08-18", (2014, 8, 18)),
        ("18th day of August", (None, 8, 18)),
        ("August 2014", (2014, 8, None)),
        ("Monday August 2014", (2014, 8, None)),
        ("August 1-3, 2014", (2014, 8, 1)),
        ("1-3 August 2014", (2014, 8, 1)),
        ("March 12,1999", (1999, 3, 12)),
        ("16 day of August. 2012", (2012, 8, 16)),
        ("1st day of April, 2007 (", (2007, 4, 1)),
        ("February 29", (None, 2, 29)),
    ],
)
def test_parse_date_parts_states_only_what_the_text_states(text_value, parts):
    """A component the text does not state is None, never filled from a default or the clock."""
    assert tuple(parse_date_parts(text_value)) == parts


@pytest.mark.parametrize(
    "text_value", ["", "   ", "12", "Tuesday", "10:30", "garbage", None, 2014, ["2014-08-18"]]
)
def test_non_dates_parse_to_none(text_value):
    """Blanks, bare numbers, weekdays, times, garbage and non-strings are not dates."""
    assert parse_date_parts(text_value) is None
    assert parse_date(text_value) is None


def test_parse_date_needs_a_full_date():
    """A full date gives a calendar date; a partial one gives None."""
    assert parse_date("August 18, 2014") == real_datetime.date(2014, 8, 18)
    assert parse_date("August 18") is None
    assert parse_date("August 2014") is None


def test_date_parts_report_their_stated_components():
    """``is_full`` and ``stated`` describe exactly the stated components."""
    assert DateParts(2014, 8, 18).is_full and DateParts(2014, 8, 18).stated == {0, 1, 2}
    assert not DateParts(None, 8, 18).is_full and DateParts(None, 8, 18).stated == {1, 2}


@pytest.mark.parametrize(
    ("text_value", "year"),
    [
        ("1/1/77", 1977),
        ("1/1/50", 2050),
        ("1/1/68", 2068),
        ("1/1/69", 1969),
        ("1/1/00", 2000),
        ("March 3, 99", 1999),
        ("1/1/1877", 1877),
    ],
)
@pytest.mark.parametrize("today", [2014, 2026, 2031, 2080])
def test_two_digit_years_use_a_fixed_pivot_not_the_clock(freeze_clock, text_value, year, today):
    """A two-digit year maps to the same century in any year the scorer runs, even with a parser built
    then."""
    freeze_clock(today)
    assert parse_date_parts(text_value).year == year
    rebuilt = dates._FixedPivotParserInfo()
    from dateutil import parser

    parsed = parser.parse(text_value, parserinfo=rebuilt, default=real_datetime.datetime(2000, 1, 1))
    assert parsed.year == year


@given(date_like_text, date_like_text)
def test_parsing_and_date_scores_do_not_depend_on_the_clock(first, second):
    """Under two very different fake clocks, parsing and scoring give the same answers."""
    import pytest as _pytest

    results = []
    for year in (1987, 2063):
        with _pytest.MonkeyPatch.context() as patch:
            from dateutil.parser import _parser

            class FrozenDatetime(real_datetime.datetime):
                """A datetime pinned to the chosen year."""

                @classmethod
                def now(cls, tz=None, _year=year):
                    """Return a fixed instant in the pinned year."""
                    return cls(_year, 2, 2, 2, 2, 2)

            fake = types.SimpleNamespace(**vars(real_datetime))
            fake.datetime = FrozenDatetime
            patch.setattr(_parser, "datetime", fake)
            pinned = time.struct_time((year, 2, 2, 2, 2, 2, 0, 33, 0))
            patch.setattr(time, "localtime", lambda *args, _pinned=pinned: _pinned)
            results.append((parse_date_parts(first), parse_date(second), score_date_field(first, second)))
    assert results[0] == results[1]


def test_dateutil_is_never_asked_for_the_current_time(monkeypatch):
    """The parser never calls ``datetime.now``: a clock that explodes is never touched."""
    from dateutil.parser import _parser

    class ExplodingDatetime(real_datetime.datetime):
        """A datetime whose ``now()`` fails the test."""

        @classmethod
        def now(cls, tz=None):
            """Fail: the scorer must not read the clock."""
            raise AssertionError("the clock was read")

    fake = types.SimpleNamespace(**vars(real_datetime))
    fake.datetime = ExplodingDatetime
    monkeypatch.setattr(_parser, "datetime", fake)
    for value in ("August 18", "2014", "18th day of August", "Monday", "1/1/77", "August 18, 2014"):
        parse_date_parts(value)
        score_date_field(value, "August 18, 2014")


@pytest.mark.parametrize(
    ("value", "amount"),
    [
        ("$1,234.56", 1234.56),
        ("1.2M USD", 1.2e6),
        ("USD 1.2M", 1.2e6),
        ("€500", 500.0),
        ("1k", 1000.0),
        ("2B", 2e9),
        ("12 dollars", 12.0),
        (12, 12.0),
        (True, 1.0),
        ("", None),
        ("$", None),
        ("M", None),
        ("twelve", None),
        (None, None),
        ([5], None),
    ],
)
def test_parse_money(value, amount):
    """Currency symbols, words and magnitude suffixes are read; everything else is None."""
    assert money.parse_money(value) == amount


@given(st.one_of(st.text(), st.integers(), st.floats(), st.none(), st.lists(st.integers())))
def test_parse_money_never_raises(value):
    """Any input gives a float or None."""
    result = money.parse_money(value)
    assert result is None or isinstance(result, float)


@given(st.text())
def test_normalize_text_is_idempotent_uppercase_and_punctuation_free(value):
    """Normalizing twice changes nothing, and the result has no lowercase-able ASCII letters or
    punctuation."""
    once = text.normalize_text(value)
    assert text.normalize_text(once) == once
    assert not any(character in once for character in ",.;:'\"()[]{}!?@#$%^&*+=|\\/<>~`_-")
    assert not set(once.split()) & text.CORPORATE_SUFFIXES


@given(st.text(), st.text())
def test_similarities_are_bounded_and_token_f1_is_symmetric(first, second):
    """Every similarity is in [0, 1]; token F1 does not depend on which side is predicted."""
    for value in (
        text.token_f1(first, second),
        text.token_set_ratio(first, second),
        text.jaro_winkler(first, second),
        text.sequence_ratio(first, second),
    ):
        assert 0.0 <= value <= 1.0
    if text.tokenize(first) and text.tokenize(second):
        assert text.token_f1(first, second) == pytest.approx(text.token_f1(second, first), abs=1e-12)


def test_jaro_winkler_falls_back_to_sequence_ratio_only_for_unencodable_text():
    """A lone surrogate cannot reach jellyfish; that pair is compared with difflib, as before."""
    assert text.jaro_winkler("AB\ud800C", "ABC") == text.sequence_ratio("AB\ud800C", "ABC")
    assert text.jaro_winkler("MARTHA", "MARHTA") == pytest.approx(0.9611, abs=1e-4)


@pytest.mark.parametrize("module", ["jellyfish", "dateutil", "yaml"])
def test_a_missing_required_dependency_is_an_import_error(module):
    """jellyfish, python-dateutil and PyYAML are required: without one, importing the Dojo fails loudly."""
    code = f"import sys; sys.modules[{module!r}] = None; import mailroom_dojo"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode != 0
    assert "ImportError" in result.stderr or "ModuleNotFoundError" in result.stderr
    assert module in result.stderr


#: The child process running the huge inputs, which prints the seconds the calls took.
_HUGE_INPUTS_PROGRAM = """
import time
from mailroom_dojo.field_scoring.scalar_scorers import score_date_field
from mailroom_dojo.normalization import money, text
from mailroom_dojo.normalization.dates import parse_date_parts
huge_words = "1 " + "word " * 40_000
huge_digits = "1-" * 100_000
started = time.process_time()  # CPU time: other processes' work does not count
for value in (huge_words, huge_digits, "August " * 30_000):
    parse_date_parts(value)
    score_date_field(value, "August 18, 2014")
    text.normalize_text(value)
    money.parse_money(value)
print(time.process_time() - started)
"""


def test_huge_inputs_finish_quickly():
    """A 200,000-character value does not trigger catastrophic regular-expression backtracking.

    The calls run in a child process with a deadline, so a regression fails the test instead of hanging the
    worker.
    """
    try:
        result = subprocess.run(
            [sys.executable, "-c", _HUGE_INPUTS_PROGRAM], capture_output=True, text=True, timeout=60
        )
    except subprocess.TimeoutExpired:
        pytest.fail("the huge inputs did not finish within 60 seconds")
    assert result.returncode == 0, result.stderr
    assert float(result.stdout) < 20.0


@pytest.mark.parametrize(
    ("value", "text", "low", "high"),
    [
        ("Acme Mutual Insurance Company", "claim filed with acme mutual insurance company today", 1.0, 1.0),
        ("Acme Mutual Insurance Co.", "ACME MUTUAL INSURANCE CO, the insurer", 1.0, 1.0),
        # one word of a long name swapped for a word found elsewhere: the 70% token rule accepts this
        ("Acme Mutual Fire Company", "acme mutual insurance company; the fire department", 0.0, 0.93),
        # every word present but scattered through the document
        ("Acme Mutual Insurance", "acme said that mutual aid and insurance rose", 0.0, 0.93),
        # a middle initial the document leaves out still scores high
        ("John Q. Smith", "From: John Smith", 0.9, 0.95),
        ("", "anything", 0.0, 0.0),
        ("Acme", "", 0.0, 0.0),
    ],
    ids=[
        "exact",
        "punctuation-and-case",
        "one-word-swapped",
        "scattered",
        "initial-dropped",
        "empty-value",
        "empty-text",
    ],
)
def test_phrase_support_needs_the_words_together_and_in_order(value, text, low, high):
    """phrase_support is 1 only for a contiguous phrase, and well below the audit's 0.94 cut-off for a swapped
    word or scattered words, which token coverage cannot tell apart from a real mention."""
    assert low <= phrase_support(value, text) <= high


@given(st.text(max_size=40), st.text(max_size=200))
def test_phrase_support_is_bounded_and_exact_on_its_own_text(value, text):
    """Always in [0, 1]; a value is a full phrase of any text that contains it."""
    assert 0.0 <= phrase_support(value, text) <= 1.0
    if tokenize(value):
        assert phrase_support(value, f"before {value} after") == 1.0


@pytest.mark.parametrize("max_tokens", [32, 5])
def test_a_value_over_the_token_bound_must_be_an_exact_phrase(max_tokens):
    """Over limits.max_tokens tokens only an exact phrase scores; a one-word change scores 0. The bound is
    the caller's (the profile's), not a constant in code."""
    limits = PhraseLimits(max_tokens=max_tokens, max_chars=256, candidates=64, run_slack=1)
    words = [f"w{i}" for i in range(max_tokens + 1)]
    text = " ".join(words)
    assert phrase_support(text, f"x {text} y", limits) == 1.0
    assert phrase_support(" ".join([*words[:-1], "other"]), text, limits) == 0.0
    shorter = words[:max_tokens]
    near = phrase_support(" ".join([*shorter[:-1], "other"]), " ".join(shorter), limits)
    assert near > 0.5  # within the bound: scored by near match


@pytest.mark.parametrize(
    ("value", "text", "tight", "loose"),
    [
        # a run one token longer than the value is compared only with run_slack of at least 1
        ("acme mutual insurance company", "acme mutual big insurance company", {"run_slack": 0}, {}),
        # the earlier run shares as many tokens but is a worse match; one candidate compares only it
        (
            "alpha beta gamma delta",
            "alpha beta gamma qqqqqqqqqqqq x alpha beta gamma deltas",
            {"candidates": 1},
            {},
        ),
        # a value over max_chars that is not an exact phrase scores 0
        ("acmeholdings incorporated", "acmeholdings incorporatedd", {"max_chars": 10}, {}),
    ],
    ids=["run-slack", "candidates", "max-chars"],
)
def test_each_phrase_search_limit_comes_from_the_caller(value, text, tight, loose):
    """Regression (PR #113 bot review): the search limits were constants in code, outside the hashed
    profile. Each is the caller's: a tighter limit lowers the score of the same value and text."""
    base = {"max_tokens": 32, "max_chars": 256, "candidates": 64, "run_slack": 1}
    tight_score = phrase_support(value, text, PhraseLimits(**{**base, **tight}))
    loose_score = phrase_support(value, text, PhraseLimits(**{**base, **loose}))
    assert tight_score < loose_score < 1.0


@pytest.mark.parametrize(
    "limits",
    [
        {"max_tokens": 0},
        {"max_chars": 0},
        {"candidates": 0},
        {"run_slack": -1},
        {"candidates": 2.5},
        {"max_tokens": True},
    ],
    ids=["no-tokens", "no-chars", "no-candidates", "negative-slack", "fraction", "boolean"],
)
def test_phrase_limits_refuse_a_value_that_is_not_a_usable_count(limits):
    """A direct caller cannot pass a limit that would make every value exact-only or none comparable."""
    with pytest.raises(ValueError, match="whole number"):
        PhraseLimits(**{**{"max_tokens": 32, "max_chars": 256, "candidates": 64, "run_slack": 1}, **limits})


def test_phrase_support_stays_cheap_on_a_long_document_of_common_words():
    """Regression (pre-PR review): the first version compared every run around every anchor, so a 32-token
    value of common words took about two minutes of CPU on a 60,000-token document. The candidate bound
    keeps it far under a second; the margin allows for slow machines."""
    import random
    import time

    rng = random.Random(1)
    vocabulary = [f"w{i}" for i in range(3000)]
    weights = [1 / (i + 1) for i in range(3000)]
    document = " ".join(rng.choices(vocabulary, weights, k=60_000))
    started = time.process_time()
    for size in (4, 12, 32):
        phrase_support(" ".join(vocabulary[3 : 3 + size]), document)
    assert time.process_time() - started < 5.0


def test_phrase_support_stays_cheap_on_long_tokens():
    """Regression (PR #113 pre-PR review, finding 3): the ratio is quadratic in characters, so a
    3,000-character value of 100-character tokens near a phrase of the document took about 78 s of CPU.
    Over limits.max_chars characters only an exact phrase scores, and a short value beside very long
    tokens in the document stays cheap; the margin allows for slow machines."""
    import random
    import time

    rng = random.Random(7)

    def word(length: int) -> str:
        return "".join(rng.choice("abcdefghij") for _ in range(length))

    value_tokens = [word(100) for _ in range(30)]
    value = " ".join(value_tokens)
    document_tokens = list(value_tokens)
    document_tokens[15] = word(100)
    document = " ".join(document_tokens * 3)
    short_document = " ".join(["acme", word(5000), "holdings", word(5000), "corp"] * 40)
    started = time.process_time()
    near = phrase_support(value, document)
    phrase_support("acme widget holdings corp", short_document)
    assert time.process_time() - started < 1.0
    assert near == 0.0  # one token changed, over the character bound: not an exact phrase
    assert phrase_support(value, " ".join(value_tokens)) == 1.0  # an exact phrase still scores
