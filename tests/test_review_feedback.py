"""The review-feedback log checker and digest (ADR-0023), and the committed log itself."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from check_review_feedback import check_lines, digest, fired_triggers, in_window, main

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "docs" / "review-feedback" / "observations.jsonl"
SESSION_ID = "session_" + "0" * 4 + "1abcdefghijklmnopqrs"


def line(**overrides: object) -> dict[str, object]:
    record: dict[str, object] = {
        "date": "2026-12-04",
        "pr": 7,
        "head": "abc1234",
        "source": "codeant",
        "kind": "finding",
        "rule": "public-repository-hygiene",
        "topic": "footer-exemption",
        "verdict": "invalid",
        "fix": "",
        "note": "Flagged prose that describes the rule",
    }
    record.update(overrides)
    return record


def records(*items: dict[str, object]) -> list[dict[str, object]]:
    parsed, problems = check_lines([json.dumps(item) for item in items])
    assert problems == []
    return parsed


def test_committed_log_passes_the_check() -> None:
    """The log on this branch is valid, so `make test` (and CI) refuses a bad line."""
    assert main(["--log", str(LOG)]) == 0


REFUSALS = {
    "url scheme": ({"note": "see https://example.org/x"}, "link"),
    "bare host with path": ({"note": "see github.com/x/y/pull/3"}, "link"),
    "www host": ({"note": "see www.example.org/a"}, "link"),
    "short-link host": ({"note": "see bit.ly/abc"}, "link"),
    "two-part country host": ({"note": "see example.co.uk/x"}, "link"),
    "session id": ({"note": f"from {SESSION_ID}"}, "link"),
    "email address": ({"note": "mail a.b@example.org"}, "link"),
    "long note": ({"note": "x" * 201}, "longer than 200"),
    "unknown source": ({"source": "copilot"}, "source must be one of"),
    "silent kind with verdict": ({"kind": "limit", "verdict": "invalid"}, "has verdict n/a"),
    "finding without verdict": ({"verdict": "n/a"}, "needs a verdict"),
    "fixed without fix sha": ({"verdict": "valid-fixed", "fix": ""}, "names the fix commit"),
    "agent finding": ({"source": "agent"}, "kind mistake"),
    "bot mistake": (
        {"kind": "mistake", "verdict": "valid-fixed", "fix": "abc1234"},
        "source agent",
    ),
    "mistake with n/a verdict": (
        {"source": "agent", "kind": "mistake", "rule": "pr-flow", "verdict": "n/a"},
        "a mistake needs a verdict",
    ),
    "mistake without rule": (
        {"source": "agent", "kind": "mistake", "rule": "", "verdict": "valid-deferred"},
        "names the rule",
    ),
    "date format": ({"date": "04/12/2026"}, "real YYYY-MM-DD"),
    "impossible date": ({"date": "2026-13-45"}, "real YYYY-MM-DD"),
    "date with newline": ({"date": "2026-12-04\n"}, "real YYYY-MM-DD"),
    "bool pr": ({"pr": True}, "pr must be int"),
    "zero pr": ({"pr": 0}, "positive PR number"),
    "uppercase head": ({"head": "ABC1234"}, "head must be a short"),
    "bad fix sha": ({"fix": "not-a-sha"}, "fix must be a short"),
    "empty topic": ({"topic": ""}, "topic must not be empty"),
    "topic with newline": ({"topic": "t\n"}, "topic must be"),
    "rule with spaces": ({"rule": "Has Spaces"}, "kebab-case"),
    "extra field": ({"extra": "x"}, "unknown fields: extra"),
    "owner silence": ({"source": "owner", "kind": "absent", "verdict": "n/a"}, "only a bot or CI"),
    "reviewer silence": (
        {"source": "pre-pr-reviewer", "kind": "skip", "verdict": "n/a"},
        "only a bot or CI",
    ),
}


@pytest.mark.parametrize(("overrides", "problem"), REFUSALS.values(), ids=REFUSALS.keys())
def test_bad_line_is_refused_with_its_reason(overrides: dict[str, object], problem: str) -> None:
    """Each schema rule refuses the line it guards and says why, with the line number."""
    _, problems = check_lines([json.dumps(line()), json.dumps(line(**overrides))])
    assert problems
    assert all(p.startswith("line 2:") for p in problems)
    assert any(problem in p for p in problems), problems


@pytest.mark.parametrize(
    "note",
    [
        "Skipped the no_session_links.py hook check",
        "Used @pytest.mark.skip",
        "fixed in 1fedfaf",
        "edited .claude/rules/pr-flow.md and knowledge/_meta/index.md",
    ],
)
def test_ordinary_tokens_pass_the_note_check(note: str) -> None:
    """Negative control: file names, decorators and shas are our own tokens, not links."""
    _, problems = check_lines([json.dumps(line(note=note))])
    assert problems == []


def test_missing_field_bad_json_and_hostile_input_are_refused_per_line() -> None:
    record = line()
    del record["note"]
    _, problems = check_lines(
        [json.dumps(record), "{not json", "", '{"pr": ' + "9" * 5000 + "}", "[" * 200000]
    )
    assert problems == [
        "line 1: missing fields: note",
        "line 2: not JSON (Expecting property name enclosed in double quotes)",
        "line 3: blank line",
        "line 4: not JSON (too large or too deeply nested)",
        "line 5: not JSON (too large or too deeply nested)",
    ]


def test_an_exact_repeat_of_a_line_is_refused() -> None:
    """A union merge of the same append must not count one finding twice."""
    raw = json.dumps(line())
    _, problems = check_lines([raw, raw])
    assert problems == ["line 2: repeats an earlier line"]


def test_a_repeat_with_reordered_keys_or_spacing_is_refused() -> None:
    """Regression (PR #82, CodeAnt): the repeat check compared raw text, so the same record
    with its keys reordered or respaced passed and counted one finding twice."""
    record = line()
    reordered = json.dumps(dict(reversed(list(record.items()))), indent=None, separators=(", ", ":  "))
    _, problems = check_lines([json.dumps(record), reordered])
    assert problems == ["line 2: repeats an earlier line"]


def test_a_separate_instance_with_its_occurrence_is_kept_and_a_copy_of_it_is_refused() -> None:
    """Owner ruling (2026-12-05): identical lines are refused unless they are valid separate
    instances; a second instance carries ``occurrence`` and is kept, an identical copy of it is not."""
    first = json.dumps(line())
    second = json.dumps({**line(), "occurrence": 2})
    records, problems = check_lines([first, second, second])
    assert len(records) == 2
    assert problems == ["line 3: repeats an earlier line"]


@pytest.mark.parametrize("bad", [1, 0, "2", True, 2.0])
def test_occurrence_must_be_a_whole_number_of_two_or_more(bad: object) -> None:
    """The first instance has no ``occurrence``; anything else is refused rather than read."""
    _, problems = check_lines([json.dumps({**line(), "occurrence": bad})])
    assert problems == ["line 1: occurrence must be a whole number of 2 or more (leave it out on the first)"]


def test_duplicate_key_is_refused_so_a_hidden_link_cannot_pass() -> None:
    """Regression (PR #73, CodeAnt): json keeps the last duplicate, which hid a link in the first."""
    raw = json.dumps(line())[:-1] + ', "note": "fine"}'
    raw = raw.replace('"note": "Flagged', '"note": "see https://example.org/x Flagged', 1)
    _, problems = check_lines([raw])
    assert problems == ["line 1: duplicate field: note"]


def noise(pr: int, **overrides: object) -> dict[str, object]:
    return line(pr=pr, **overrides)


def escape(pr: int, **overrides: object) -> dict[str, object]:
    base: dict[str, object] = {"verdict": "valid-fixed", "fix": "abc1234", "rule": "", "topic": "t"}
    base.update(overrides)
    return line(pr=pr, **base)


def mistake(pr: int, **overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "source": "agent",
        "kind": "mistake",
        "rule": "pr-flow",
        "verdict": "valid-fixed",
        "fix": "abc1234",
    }
    base.update(overrides)
    return line(pr=pr, **base)


def silent(pr: int, source: str = "codeant", **overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "source": source,
        "kind": "skip",
        "verdict": "n/a",
        "rule": "",
        "topic": "large-pr-skip",
    }
    base.update(overrides)
    return line(pr=pr, **base)


BOUNDARIES = {
    "noise: 2 lines on 2 PRs": ([noise(1), noise(2)], None),
    "noise: 3 lines on 1 PR": (
        [noise(1, note="a"), noise(1, note="b"), noise(1, note="c")],
        None,
    ),
    "noise: 3 lines on 2 PRs": (
        [noise(1, note="a"), noise(1, note="b"), noise(2, verdict="owner-ruling")],
        ("recurring-false-positive", "codeant/public-repository-hygiene", (1, 2)),
    ),
    "noise from a non-bot source": (
        [noise(n, source="pre-pr-reviewer") for n in (1, 2, 3)],
        None,
    ),
    "noise without a rule groups by topic": (
        [noise(1, rule=""), noise(2, rule="", note="a"), noise(2, rule="", note="b")],
        ("recurring-false-positive", "codeant/topic:footer-exemption", (1, 2)),
    ),
    "escape: 1 line": ([escape(1)], None),
    "escape: 2 lines on 1 PR": ([escape(1, note="a"), escape(1, note="b")], None),
    "escape: 2 lines on 2 PRs": ([escape(1), escape(2)], ("recurring-escape", "t", (1, 2))),
    "escape raised by the owner": (
        [escape(1, source="owner"), escape(2, source="owner")],
        ("recurring-escape", "t", (1, 2)),
    ),
    "escape from the pre-PR reviewer": (
        [escape(1, source="pre-pr-reviewer"), escape(2, source="pre-pr-reviewer")],
        None,
    ),
    "mistake: 1 line": ([mistake(4)], None),
    "mistake: 2 lines": (
        [mistake(4, note="a"), mistake(4, note="b")],
        ("recurring-agent-mistake", "pr-flow", (4,)),
    ),
    "silent: 2 lines": ([silent(1), silent(2)], None),
    "silent: 3 lines on 1 PR": (
        [silent(1, note="a"), silent(1, note="b"), silent(1, note="c")],
        None,
    ),
    "silent: 3 lines": (
        [silent(1), silent(2), silent(3)],
        ("bot-not-reviewing", "codeant", (1, 2, 3)),
    ),
}


@pytest.mark.parametrize(("items", "expected"), BOUNDARIES.values(), ids=BOUNDARIES.keys())
def test_trigger_fires_at_its_threshold_and_not_below(
    items: list[dict[str, object]], expected: tuple[str, str, tuple[int, ...]] | None
) -> None:
    """Each trigger of the rule's table fires at its line and PR thresholds, and only there."""
    fired = [(t.name, t.key, t.prs) for t in fired_triggers(records(*items))]
    assert fired == ([] if expected is None else [expected])


def test_valid_findings_never_count_as_false_positives() -> None:
    fixed = records(*(noise(n, verdict="valid-fixed", fix="abc1234") for n in (1, 2, 3)))
    assert [t.name for t in fired_triggers(fixed)] == ["recurring-escape"]


def test_window_reads_only_its_dates_so_a_fixed_rule_stops_firing() -> None:
    """--since and --until split the log, so a refinement's before and after can be compared."""
    items = records(noise(1, date="2026-12-01"), noise(2, date="2026-12-02"), noise(3, date="2026-12-03"))
    assert len(fired_triggers(items)) == 1
    assert fired_triggers(in_window(items, since="2026-12-02")) == []
    assert [r["pr"] for r in in_window(items, until="2026-12-03")] == [1, 2]


def test_main_exit_codes_digest_and_window(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    log = tmp_path / "observations.jsonl"
    assert main(["--log", str(log)]) == 2
    log.write_bytes(b"\xff\xfe")
    assert main(["--log", str(log)]) == 1
    log.write_text(json.dumps(line(source="nobody")) + "\n", encoding="utf-8")
    assert main(["--log", str(log)]) == 1
    log.write_text(
        "".join(json.dumps(noise(n, date=f"2026-12-0{n}")) + "\n" for n in (1, 2, 3)),
        encoding="utf-8",
    )
    assert main(["--log", str(log), "--since", "2026-02-30"]) == 2
    capsys.readouterr()
    assert main(["--log", str(log), "--digest"]) == 0
    out = capsys.readouterr().out
    assert "3 observations over 3 PRs (all dates)" in out
    assert "recurring-false-positive: codeant/public-repository-hygiene (3 lines; #1, #2, #3)" in out
    assert "  codeant/public-repository-hygiene: invalid 3" in out
    assert main(["--log", str(log), "--digest", "--since", "2026-12-02"]) == 0
    out = capsys.readouterr().out
    assert "2 observations over 2 PRs (since 2026-12-02, until now)" in out
    assert "0 triggers fired" in out


def test_digest_counts_each_finding_rule_by_verdict_below_any_threshold() -> None:
    """A changed rule's invalid and valid-fixed counts show even when no trigger fires."""
    items = records(
        noise(1, verdict="valid-fixed", fix="abc1234"),
        noise(1),
        noise(2, rule="", topic="t"),
        silent(3),
    )
    out = digest(items)
    assert "2 finding rules" in out
    assert "  codeant/public-repository-hygiene: invalid 1, valid-fixed 1" in out
    assert "  codeant/topic:t: invalid 1" in out
    assert "0 triggers fired" in out


@pytest.mark.parametrize("source", ["pre-pr-reviewer", "adversarial-reviewer", "first-pass-reviewer"])
def test_each_reviewer_can_log_a_finding_and_is_not_counted_as_a_bot(source: str) -> None:
    """Reviewer findings are accepted, and their noise never fires a bot-rule trigger."""
    items = records(*(noise(n, source=source) for n in (1, 2, 3)))
    assert fired_triggers(items) == []
