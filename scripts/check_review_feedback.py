"""Check the review-feedback log and print its digest (the self-improvement loop, ADR-0023).

The log is ``docs/review-feedback/observations.jsonl``: one JSON object per line, one line
per review-bot finding, silent bot, missing CI status or agent mistake. A line identical to an
earlier one (in any key order) is refused; a real separate instance names its ``occurrence``. Its fields and
vocabularies are in ``docs/review-feedback/README.md``; the loop is
``.claude/rules/review-feedback.md``.

Run it from the repository root::

    .venv/bin/python scripts/check_review_feedback.py            # check every line
    .venv/bin/python scripts/check_review_feedback.py --digest   # check, then counts and triggers
    .venv/bin/python scripts/check_review_feedback.py --digest --since 2026-12-05
    .venv/bin/python scripts/check_review_feedback.py --digest --until 2026-12-05

``--since`` (inclusive) and ``--until`` (exclusive) narrow the digest and its triggers to a
window of ``date``s, so a round reads only what is new since the last round, and compares a
changed rule's counts before and after the change. Every line is checked either way.

Exit status: 0 clean, 1 problems found, 2 when the log is missing or a date flag is bad.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

__all__ = ["DEFAULT_LOG", "Trigger", "check_lines", "digest", "fired_triggers", "in_window", "main"]

DEFAULT_LOG = Path("docs/review-feedback/observations.jsonl")

FIELDS = ("date", "pr", "head", "source", "kind", "rule", "topic", "verdict", "fix", "note")
# Optional: absent on the first instance of a signal; 2, 3, ... on each further real instance
# (one bot comment posted on several lines), so an identical line is always a mistaken repeat.
OCCURRENCE = "occurrence"
SOURCES = frozenset(
    {
        "coderabbit",
        "codeant",
        "bugbot",
        "circleci",
        "pre-pr-reviewer",
        "adversarial-reviewer",
        "first-pass-reviewer",
        "owner",
        "agent",
    }
)
BOTS = frozenset({"coderabbit", "codeant", "bugbot"})
KINDS = frozenset({"finding", "limit", "skip", "absent", "mistake"})
SILENT_KINDS = frozenset({"limit", "skip", "absent"})
SILENT_SOURCES = BOTS | {"circleci"}
VERDICTS = frozenset(
    {"valid-fixed", "valid-deferred", "invalid", "duplicate", "owner-ruling", "unknown", "n/a"}
)
NOISE_VERDICTS = frozenset({"invalid", "owner-ruling"})
NOTE_MAX = 200

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_SHA = re.compile(r"(?:[0-9a-f]{7,12})?")
_SLUG = re.compile(r"(?:[a-z0-9][a-z0-9-]{0,59})?")
# Our own tokens only. Refused in a note: a URL scheme, a bare host with a path
# (github.com/x), a session id shape and an email address. Names and handles are the
# author's to keep out; no pattern tells them from ordinary words.
_FORBIDDEN_NOTE = re.compile(
    r"(?i)[a-z][a-z0-9+.-]*://"
    r"|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}/"
    r"|\bsession_[0-9a-z]{20,}"
    r"|[\w.+-]+@[a-z0-9-]+\.[a-z]{2,}"
)

# Trigger thresholds (.claude/rules/review-feedback.md, "Triggers"); a round may tune them.
FALSE_POSITIVE_MIN_LINES = 3
ESCAPE_MIN_LINES = 2
MISTAKE_MIN_LINES = 2
SILENT_MIN_LINES = 3
MIN_PRS = 2


@dataclass(frozen=True)
class Trigger:
    """One fired trigger: its name, the key it fired on, its line count and its PRs."""

    name: str
    key: str
    lines: int
    prs: tuple[int, ...]


def _is_date(text: str) -> bool:
    if not _DATE.fullmatch(text):
        return False
    try:
        dt.date.fromisoformat(text)
    except ValueError:
        return False
    return True


def _check_record(record: object) -> list[str]:
    """Return the problems with one parsed line (empty when it is valid)."""
    if not isinstance(record, dict):
        return ["not a JSON object"]
    problems: list[str] = []
    keys = set(record)
    missing = [f for f in FIELDS if f not in keys]
    extra = sorted(keys - set(FIELDS) - {OCCURRENCE})
    if missing:
        problems.append(f"missing fields: {', '.join(missing)}")
    if extra:
        problems.append(f"unknown fields: {', '.join(extra)}")
    if missing:
        return problems
    for field in FIELDS:
        value = record[field]
        expected = int if field == "pr" else str
        if not isinstance(value, expected) or isinstance(value, bool):
            problems.append(f"{field} must be {expected.__name__}")
    if OCCURRENCE in record:
        occurrence = record[OCCURRENCE]
        if not isinstance(occurrence, int) or isinstance(occurrence, bool) or occurrence < 2:
            problems.append("occurrence must be a whole number from 2 (leave it out on the first)")
    if problems:
        return problems
    if not _is_date(record["date"]):
        problems.append("date must be a real YYYY-MM-DD date")
    if record["pr"] < 1:
        problems.append("pr must be a positive PR number")
    for field in ("head", "fix"):
        if not _SHA.fullmatch(record[field]):
            problems.append(f"{field} must be a short lowercase sha (7 to 12 hex) or empty")
    for field in ("rule", "topic"):
        if not _SLUG.fullmatch(record[field]):
            problems.append(f"{field} must be a lowercase kebab-case token (at most 60) or empty")
    if not record["topic"]:
        problems.append("topic must not be empty")
    if record["source"] not in SOURCES:
        problems.append(f"source must be one of {sorted(SOURCES)}")
    if record["kind"] not in KINDS:
        problems.append(f"kind must be one of {sorted(KINDS)}")
    if record["verdict"] not in VERDICTS:
        problems.append(f"verdict must be one of {sorted(VERDICTS)}")
    note = record["note"]
    if len(note) > NOTE_MAX:
        problems.append(f"note is longer than {NOTE_MAX} characters")
    if _FORBIDDEN_NOTE.search(note):
        problems.append("note carries a link, session id or address")
    kind, verdict, source = record["kind"], record["verdict"], record["source"]
    if kind in SILENT_KINDS and verdict != "n/a":
        problems.append(f"a {kind} line has verdict n/a")
    if kind in SILENT_KINDS and source not in SILENT_SOURCES:
        problems.append(f"a {kind} line is only a bot or CI going silent")
    if kind == "finding" and verdict == "n/a":
        problems.append("a finding needs a verdict other than n/a")
    if kind == "mistake" and verdict == "n/a":
        problems.append("a mistake needs a verdict other than n/a")
    if kind == "mistake" and not record["rule"]:
        problems.append("a mistake line names the rule it broke")
    if kind == "mistake" and source != "agent":
        problems.append("a mistake line has source agent")
    if source == "agent" and kind != "mistake":
        problems.append("an agent line has kind mistake")
    if verdict == "valid-fixed" and not record["fix"]:
        problems.append("a valid-fixed line names the fix commit")
    return problems


class _DuplicateFieldError(ValueError):
    """A JSON object names one field twice; ``json`` would keep only the last value."""


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    seen: dict[str, object] = {}
    for key, value in pairs:
        if key in seen:
            raise _DuplicateFieldError(key)
        seen[key] = value
    return seen


def check_lines(lines: Sequence[str]) -> tuple[list[dict[str, object]], list[str]]:
    """Parse and check the log's lines; return the valid records and the problems found."""
    records: list[dict[str, object]] = []
    problems: list[str] = []
    first_seen: dict[str, int] = {}
    for number, raw in enumerate(lines, start=1):
        if not raw.strip():
            problems.append(f"line {number}: blank line")
            continue
        try:
            record = json.loads(raw, object_pairs_hook=_no_duplicates)
        except _DuplicateFieldError as exc:
            problems.append(f"line {number}: duplicate field: {exc}")
            continue
        except json.JSONDecodeError as exc:
            problems.append(f"line {number}: not JSON ({exc.msg})")
            continue
        except (ValueError, RecursionError):
            problems.append(f"line {number}: not JSON (too large or too deeply nested)")
            continue
        canonical = json.dumps(record, sort_keys=True, separators=(",", ":"))
        if canonical in first_seen:
            problems.append(f"line {number}: repeats line {first_seen[canonical]}")
            continue
        first_seen[canonical] = number
        found = _check_record(record)
        if found:
            problems.extend(f"line {number}: {p}" for p in found)
        else:
            records.append(record)
    return records, problems


def _group(
    records: Sequence[dict[str, object]],
    key_fields: tuple[str, ...],
    keep: Callable[[dict[str, object]], bool],
) -> dict[str, list[dict[str, object]]]:
    groups: dict[str, list[dict[str, object]]] = defaultdict(list)
    for record in records:
        if keep(record):
            parts = [str(record[f]) for f in key_fields]
            if key_fields == ("source", "rule") and not record["rule"]:
                parts[1] = f"topic:{record['topic']}"
            groups["/".join(parts)].append(record)
    return groups


def fired_triggers(records: Sequence[dict[str, object]]) -> list[Trigger]:
    """Every trigger of the loop that the records fire, in a stable order."""
    rules: tuple[tuple[str, tuple[str, ...], Callable[[dict[str, object]], bool], int, int], ...] = (
        (
            "recurring-false-positive",
            ("source", "rule"),
            lambda r: r["source"] in BOTS and r["verdict"] in NOISE_VERDICTS,
            FALSE_POSITIVE_MIN_LINES,
            MIN_PRS,
        ),
        (
            "recurring-escape",
            ("topic",),
            lambda r: r["source"] in BOTS | {"owner"} and r["verdict"] == "valid-fixed",
            ESCAPE_MIN_LINES,
            MIN_PRS,
        ),
        (
            "recurring-agent-mistake",
            ("rule",),
            lambda r: r["kind"] == "mistake",
            MISTAKE_MIN_LINES,
            1,
        ),
        (
            "bot-not-reviewing",
            ("source",),
            lambda r: r["kind"] in SILENT_KINDS,
            SILENT_MIN_LINES,
            SILENT_MIN_LINES,
        ),
    )
    fired: list[Trigger] = []
    for name, fields, keep, min_lines, min_prs in rules:
        for key, group in sorted(_group(records, fields, keep).items()):
            prs = tuple(sorted({int(str(r["pr"])) for r in group}))
            if len(group) >= min_lines and len(prs) >= min_prs:
                fired.append(Trigger(name, key, len(group), prs))
    return fired


def in_window(
    records: Sequence[dict[str, object]], since: str | None = None, until: str | None = None
) -> list[dict[str, object]]:
    """The records dated on or after ``since`` and before ``until`` (ISO dates sort as text)."""
    return [
        r
        for r in records
        if (since is None or str(r["date"]) >= since) and (until is None or str(r["date"]) < until)
    ]


def digest(records: Sequence[dict[str, object]], window: str = "all dates") -> str:
    """The round's digest: counts per source, per finding rule and verdict, and the triggers.

    The per-rule rows let a round compare one changed rule's ``invalid`` and ``valid-fixed``
    counts before and after the change (``--until`` and ``--since``), below any threshold.
    """
    prs = len({r["pr"] for r in records})
    out = [f"{len(records)} observations over {prs} PRs ({window})"]
    by_source: dict[str, Counter[str]] = defaultdict(Counter)
    for record in records:
        by_source[str(record["source"])][f"{record['kind']}:{record['verdict']}"] += 1
    for source in sorted(by_source):
        counts = ", ".join(f"{k} {v}" for k, v in sorted(by_source[source].items()))
        out.append(f"  {source}: {counts}")
    by_rule: dict[str, Counter[str]] = defaultdict(Counter)
    for record in records:
        if record["kind"] == "finding":
            rule = str(record["rule"]) or f"topic:{record['topic']}"
            by_rule[f"{record['source']}/{rule}"][str(record["verdict"])] += 1
    out.append(f"{len(by_rule)} finding rules")
    for key in sorted(by_rule):
        counts = ", ".join(f"{k} {v}" for k, v in sorted(by_rule[key].items()))
        out.append(f"  {key}: {counts}")
    triggers = fired_triggers(records)
    out.append(f"{len(triggers)} triggers fired")
    for t in triggers:
        pr_list = ", ".join(f"#{p}" for p in t.prs)
        out.append(f"  {t.name}: {t.key} ({t.lines} lines; {pr_list})")
    return "\n".join(out)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--log", type=Path, default=DEFAULT_LOG, help="the observations file")
    parser.add_argument("--digest", action="store_true", help="print counts and triggers")
    parser.add_argument("--since", help="digest only lines dated on or after YYYY-MM-DD")
    parser.add_argument("--until", help="digest only lines dated before YYYY-MM-DD")
    args = parser.parse_args(argv)
    log: Path = args.log
    since: str | None = args.since
    until: str | None = args.until
    for flag, value in (("--since", since), ("--until", until)):
        if value is not None and not _is_date(value):
            print(f"review-feedback: {flag} must be a real YYYY-MM-DD date", file=sys.stderr)
            return 2
    if not log.is_file():
        print(f"review-feedback: {log} not found", file=sys.stderr)
        return 2
    try:
        text = log.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        print(f"{log}: not UTF-8 text", file=sys.stderr)
        print("review-feedback: 1 problems", file=sys.stderr)
        return 1
    records, problems = check_lines(text.splitlines())
    for problem in problems:
        print(f"{log}: {problem}", file=sys.stderr)
    if problems:
        print(f"review-feedback: {len(problems)} problems", file=sys.stderr)
        return 1
    print(f"review-feedback: {len(records)} lines OK")
    if args.digest:
        window = f"since {since or 'the start'}, until {until or 'now'}"
        print(digest(in_window(records, since, until), window if since or until else "all dates"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
