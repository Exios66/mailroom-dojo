"""The review-feedback log checker and digest (ADR-0022), and the committed log itself."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from check_review_feedback import check_lines, fired_triggers, main

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "docs" / "review-feedback" / "observations.jsonl"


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


@pytest.mark.parametrize(
    ("overrides", "problem"),
    [
        ({"note": "see https://example.org/x"}, "link"),
        ({"note": "from session_01abc"}, "session id"),
        ({"note": "x" * 201}, "longer than 200"),
        ({"source": "copilot"}, "source must be one of"),
        ({"kind": "limit", "verdict": "invalid"}, "has verdict n/a"),
        ({"kind": "finding", "verdict": "n/a"}, "needs a verdict"),
        ({"verdict": "valid-fixed", "fix": ""}, "names the fix commit"),
        ({"source": "agent", "kind": "finding"}, "kind mistake"),
        ({"kind": "mistake", "verdict": "valid-fixed", "fix": "abc1234"}, "source agent"),
        ({"date": "04/12/2026"}, "YYYY-MM-DD"),
        ({"pr": True}, "pr must be int"),
        ({"head": "ABC1234"}, "short lowercase sha"),
        ({"topic": ""}, "topic must not be empty"),
        ({"rule": "Has Spaces"}, "kebab-case"),
        ({"extra": "x"}, "unknown fields: extra"),
    ],
    ids=lambda v: v if isinstance(v, str) else None,
)
def test_bad_line_is_refused_with_its_reason(overrides: dict[str, object], problem: str) -> None:
    """Each schema rule refuses the line it guards and says why, with the line number."""
    _, problems = check_lines([json.dumps(line()), json.dumps(line(**overrides))])
    assert len(problems) >= 1
    assert all(p.startswith("line 2:") for p in problems)
    assert any(problem in p for p in problems), problems


def test_missing_field_and_bad_json_are_refused() -> None:
    record = line()
    del record["note"]
    _, problems = check_lines([json.dumps(record), "{not json", ""])
    assert problems == [
        "line 1: missing fields: note",
        "line 2: not JSON (Expecting property name enclosed in double quotes)",
        "line 3: blank line",
    ]


def test_false_positive_trigger_needs_three_lines_across_two_prs() -> None:
    """Noise on one PR is not a pattern; the same rule's noise on two PRs is."""
    one_pr = records(line(pr=1), line(pr=1), line(pr=1))
    assert fired_triggers(one_pr) == []
    two_prs = records(line(pr=1), line(pr=1), line(pr=2, verdict="owner-ruling"))
    (trigger,) = fired_triggers(two_prs)
    assert (trigger.name, trigger.key, trigger.lines, trigger.prs) == (
        "recurring-false-positive",
        "codeant/public-repository-hygiene",
        3,
        (1, 2),
    )


def test_valid_findings_never_count_as_false_positives() -> None:
    fixed = records(*(line(pr=n, verdict="valid-fixed", fix="abc1234") for n in (1, 2, 3)))
    assert [t.name for t in fired_triggers(fixed)] == ["recurring-escape"]


def test_finding_without_a_rule_id_is_grouped_by_topic() -> None:
    items = records(line(pr=1, rule=""), line(pr=2, rule=""), line(pr=2, rule=""))
    assert [t.key for t in fired_triggers(items)] == ["codeant/topic:footer-exemption"]


def test_silent_bot_and_repeated_agent_mistake_fire() -> None:
    silent = [line(pr=n, kind="skip", verdict="n/a", rule="") for n in (1, 2, 3)]
    mistakes = [
        line(pr=n, source="agent", kind="mistake", rule="pr-flow", verdict="valid-fixed", fix="abc1234")
        for n in (4, 4)
    ]
    names = {(t.name, t.key) for t in fired_triggers(records(*silent, *mistakes))}
    assert names == {("bot-not-reviewing", "codeant"), ("recurring-agent-mistake", "pr-flow")}


def test_main_exit_codes_and_digest(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    log = tmp_path / "observations.jsonl"
    assert main(["--log", str(log)]) == 2
    log.write_text(json.dumps(line(source="nobody")) + "\n", encoding="utf-8")
    assert main(["--log", str(log)]) == 1
    log.write_text(
        "".join(json.dumps(line(pr=n)) + "\n" for n in (1, 2, 3)), encoding="utf-8"
    )
    capsys.readouterr()
    assert main(["--log", str(log), "--digest"]) == 0
    out = capsys.readouterr().out
    assert "3 observations over 3 PRs" in out
    assert "recurring-false-positive: codeant/public-repository-hygiene (3 lines; #1, #2, #3)" in out
