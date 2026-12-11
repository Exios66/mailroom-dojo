"""Keep the knowledge wiki, ``CHANGELOG.md`` and facts repeated across the docs in step.

Three records drift apart silently when an agent updates one and forgets the others: the wiki
(``knowledge/``, re-ingested from ``main`` and its work-in-progress page kept by hand), the
changelog (ADR-0024: one line per merged pull request, releases cut from ``[Unreleased]``) and
facts that more than one file states, such as the metric table's version. This script checks
all three in one run, applies the fixes that are mechanical, and says how to make the rest.
The procedure around it is the ``docs-sync`` skill (``.claude/skills/docs-sync/SKILL.md``).

Checks (``--only`` takes a comma-separated subset):

- ``claims``: every fact in ``config/docs-sync/claims.json`` reads the same wherever it is
  stated. Each claim names one source (a file and a pattern that matches there exactly once)
  and the mentions that must repeat its value. A mention whose pattern no longer matches is a
  finding too, so rewording a sentence cannot quietly drop it from the check. ``--fix``
  rewrites every mention to the source's value.
- ``changelog-format``: the version sections run newest first, the link references at the
  bottom match them, and no line still carries a placeholder pull request link (``#PR``).
  ``--fix`` rebuilds the link references; ``--fix --pr N`` also fills, with pull request N,
  the placeholders under ``[Unreleased]`` on lines this branch added (``git diff`` against
  ``--main``). One already on ``main``, an earlier pull request's, or in a released section is
  reported and fixed by hand. Fenced code blocks are skipped, so a quoted example is not read
  as a section, group, link or placeholder.
- ``changelog-coverage``: every pull request squash-merged since the last version tag has a
  line in an unreleased section (``scripts/suggest_release.py``'s check). ``--fix`` adds the
  draft line under its group, to be reworded by hand. Also prints the release suggestion. Both
  read ``HEAD``, as ``make release-check`` does: on a feature branch the suggestion counts the
  branch's own commits, so put it to the owner from ``main`` after a merge.
- ``wiki-ingest``: the wiki's last ingest (``knowledge/_meta/log.md``) is from a ``main``
  that has not changed outside ``knowledge/`` since.
- ``wiki-wip``: no row of ``knowledge/synthesis/syn-work-in-progress.md``'s open pull request
  table names a pull request that has merged into ``main``. With ``--github`` (or
  ``--open-prs FILE``, the JSON of GitHub's open pull request list) it also names open pull
  requests the page lacks, rows for pull requests that are no longer open, and rows whose head
  sha differs from GitHub's.

The wiki checks are never fixed here: an ingest is ``make wiki`` on a branch with ``main``
merged in, and a work-in-progress row is prose (``knowledge/_meta/SCHEMA.md``).

``cut-release VERSION --summary TEXT`` moves the ``[Unreleased]`` lines under
``## [VERSION] - DATE`` with the summary and rebuilds the link references (ADR-0024; tag only
after the merge, with the owner's go-ahead). It refuses a version not above the newest section,
an empty summary, a date that is not a calendar date, an empty ``[Unreleased]`` and one that
still holds a ``#PR`` placeholder.

Run it:

    python3 scripts/docs_sync.py                         # every check, offline; exit 1 on drift
    python3 scripts/docs_sync.py --github                # and the open pull requests from GitHub
    python3 scripts/docs_sync.py --fix [--pr N]          # apply the mechanical fixes, then re-check
    python3 scripts/docs_sync.py cut-release 0.1.0 --summary "Two lines on what the release holds."

Exit status: 0 in sync, 1 drift found (after ``--fix``, drift that remains), 2 a usage, git,
GitHub or input error. Standard library only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import textwrap
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import suggest_release
from suggest_release import (
    Commit,
    Policy,
    ReleaseError,
    draft_line,
    format_version,
    last_release,
    load_policy,
    parse_version,
    read_commits,
    suggest,
    tally,
    unreleased_refs,
)

ROOT = Path(__file__).resolve().parent.parent
CLAIMS = Path("config/docs-sync/claims.json")
POLICY = Path("config/release/policy.json")
CHANGELOG = Path("CHANGELOG.md")
WIKI_LOG = Path("knowledge/_meta/log.md")
WIP_PAGE = Path("knowledge/synthesis/syn-work-in-progress.md")
CHECKS = ("claims", "changelog-format", "changelog-coverage", "wiki-ingest", "wiki-wip")
CLAIMS_SCHEMA = "mailroom.docs-sync-claims/v1"
#: Keep a Changelog's groups, in its order.
GROUPS = ("Added", "Changed", "Deprecated", "Removed", "Fixed", "Security")

_SECTION = re.compile(r"^## \[(?P<name>[^\]]+)\](?P<rest>.*)$", re.M)
_LINK_REF = re.compile(r"^\[(?P<name>Unreleased|\d+\.\d+\.\d+)\]: \S+[ \t]*\n?", re.M)
_PLACEHOLDER = re.compile(r"\[#PR\]|/pull/PR\)")
_PR_SUBJECT = re.compile(r"\(#(?P<number>\d+)\)\s*$")
_INGEST_HEADING = re.compile(r"^## \[[^\]]+\] ingest \|", re.M)
_INGEST_REF = re.compile(r"^- Ref `main` at `(?P<sha>[0-9a-f]{7,40})`", re.M)
_WIP_ROW = re.compile(r"^\| #(?P<number>\d+)\b[^|]*\|(?P<branch>[^|]*)\|", re.M)
_SHA = re.compile(r"`(?P<sha>[0-9a-f]{7,40})`")


class SyncError(Exception):
    """An input this script cannot read: a broken claims file, a git or GitHub failure."""


@dataclass(frozen=True)
class Finding:
    """One way the records disagree, and how to repair it."""

    check: str
    message: str
    repair: str
    fixed: bool = False


@dataclass(frozen=True)
class Place:
    path: str
    pattern: re.Pattern[str]


@dataclass(frozen=True)
class Claim:
    id: str
    source: Place
    mentions: tuple[Place, ...]


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)


# --- claims ------------------------------------------------------------------------------


def _place(raw: object, where: str) -> Place:
    if not isinstance(raw, dict) or set(raw) != {"path", "pattern"}:
        raise SyncError(f"{where}: needs exactly the keys path and pattern")
    path, pattern = raw["path"], raw["pattern"]
    if not isinstance(path, str) or not path or not isinstance(pattern, str) or not pattern:
        raise SyncError(f"{where}: path and pattern must be non-empty strings")
    if Path(path).is_absolute() or ".." in Path(path).parts:
        raise SyncError(f"{where}: path must be relative to the checkout, without '..'")
    try:
        compiled = re.compile(pattern, re.M)
    except re.error as exc:
        raise SyncError(f"{where}: pattern does not compile: {exc}") from exc
    if compiled.groups != 1:
        raise SyncError(f"{where}: pattern must have exactly one group, the value")
    return Place(path, compiled)


def load_claims(path: Path) -> list[Claim]:
    """The claims registry, validated: unique ids, one source and at least one mention each."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SyncError(f"cannot read {path}: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema") != CLAIMS_SCHEMA:
        raise SyncError(f"{path}: schema must be {CLAIMS_SCHEMA!r}")
    raw_claims = data.get("claims")
    if not isinstance(raw_claims, list) or not raw_claims:
        raise SyncError(f"{path}: claims must be a non-empty list")
    claims: list[Claim] = []
    for i, raw in enumerate(raw_claims):
        if not isinstance(raw, dict) or set(raw) != {"id", "what", "source", "mentions"}:
            raise SyncError(f"{path}: claim {i} needs exactly the keys id, what, source, mentions")
        cid, mentions = raw["id"], raw["mentions"]
        if not isinstance(cid, str) or not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", cid):
            raise SyncError(f"{path}: claim {i}: id must be kebab-case")
        if any(c.id == cid for c in claims):
            raise SyncError(f"{path}: duplicate claim id {cid!r}")
        if not isinstance(raw["what"], str) or not raw["what"].strip():
            raise SyncError(f"{path}: claim {cid}: what must say what the fact is")
        if not isinstance(mentions, list) or not mentions:
            raise SyncError(f"{path}: claim {cid}: mentions must be a non-empty list")
        claims.append(
            Claim(
                cid,
                _place(raw["source"], f"claim {cid} source"),
                tuple(_place(m, f"claim {cid} mention {j}") for j, m in enumerate(mentions)),
            )
        )
    return claims


def _read(root: Path, rel: str) -> str:
    try:
        return (root / rel).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise SyncError(f"cannot read {rel}: {exc}") from exc


def check_claims(
    root: Path, claims: Sequence[Claim], fix: bool, findings: list[Finding] | None = None
) -> list[Finding]:
    """Check every claim; append each finding to ``findings`` (a new list by default) as it is
    made, so a repair already written stays reported when a later mention cannot be read."""
    findings = findings if findings is not None else []
    for claim in claims:
        source_text = _read(root, claim.source.path)
        found = list(claim.source.pattern.finditer(source_text))
        if len(found) != 1:
            findings.append(
                Finding(
                    "claims",
                    f"{claim.id}: the source pattern matches {len(found)} times in {claim.source.path}, "
                    "not once",
                    f"fix the source pattern of {claim.id} in {CLAIMS}",
                )
            )
            continue
        value = found[0].group(1)
        for mention in claim.mentions:
            text = _read(root, mention.path)
            matches = list(mention.pattern.finditer(text))
            if not matches:
                findings.append(
                    Finding(
                        "claims",
                        f"{claim.id}: {mention.path} no longer states it (pattern lost)",
                        f"restore the statement, or update or drop the mention in {CLAIMS}",
                    )
                )
                continue
            wrong = [m for m in matches if m.group(1) != value]
            if not wrong:
                continue
            seen = ", ".join(sorted({m.group(1) for m in wrong}))
            if fix:
                for m in reversed(wrong):
                    text = text[: m.start(1)] + value + text[m.end(1) :]
                (root / mention.path).write_text(text, encoding="utf-8")
            findings.append(
                Finding(
                    "claims",
                    f"{claim.id}: {mention.path} says {seen}, {claim.source.path} says {value}",
                    "docs_sync.py --fix rewrites it to the source's value",
                    fixed=fix,
                )
            )
    return findings


# --- the changelog -----------------------------------------------------------------------


def _masked(text: str) -> str:
    """``text`` with every fenced code block's characters turned to spaces, newlines kept, so
    offsets still index ``text`` and a quoted heading, link or placeholder is not read as one."""
    out: list[str] = []
    fence = ""  # the opening fence while inside a block
    for line in text.splitlines(keepends=True):
        match = suggest_release._FENCE.match(line)
        inside = bool(fence)
        if match and not fence:
            fence, inside = match["fence"], True
        elif (
            match
            and match["fence"][0] == fence[0]
            and len(match["fence"]) >= len(fence)
            and not match["rest"]
        ):
            fence = ""
        out.append(re.sub(r"[^\n]", " ", line) if inside else line)
    return "".join(out)


def _sections(text: str) -> list[re.Match[str]]:
    return list(_SECTION.finditer(_masked(text)))


def _versions(text: str) -> list[str]:
    return [m["name"] for m in _sections(text) if re.fullmatch(r"\d+\.\d+\.\d+", m["name"])]


def _link_block(versions: Sequence[str], policy: Policy) -> str:
    url, prefix = policy.repository_url, policy.tag_prefix
    head = (
        f"[Unreleased]: {url}/compare/{prefix}{versions[0]}...HEAD"
        if versions
        else (f"[Unreleased]: {url}/commits/HEAD")
    )
    return "\n".join([head, *(f"[{v}]: {url}/releases/tag/{prefix}{v}" for v in versions)]) + "\n"


def _link_refs(text: str) -> list[re.Match[str]]:
    return list(_LINK_REF.finditer(_masked(text)))


def _with_links(text: str, policy: Policy) -> str:
    body = text
    for m in reversed(_link_refs(text)):
        body = body[: m.start()] + body[m.end() :]
    return body.rstrip("\n") + "\n\n" + _link_block(_versions(text), policy)


def _unreleased_span(text: str) -> tuple[int, int] | None:
    sections = _sections(text)
    for i, m in enumerate(sections):
        if m["name"] == "Unreleased":
            end = sections[i + 1].start() if i + 1 < len(sections) else len(text)
            refs = _LINK_REF.search(_masked(text), m.end(), end)
            return m.end(), (refs.start() if refs else end)
    return None


def _placeholder_lines(text: str) -> set[int]:
    """0-based numbers of the lines under ``[Unreleased]`` that carry a ``#PR`` placeholder outside
    fenced examples."""
    span = _unreleased_span(text)
    if span is None:
        return set()
    return {
        text.count("\n", 0, m.start())
        for m in _PLACEHOLDER.finditer(_masked(text))
        if span[0] <= m.start() < span[1]
    }


def _unfilled(line: str) -> str:
    """The line with any pull request number in its link put back to the placeholder."""
    return re.sub(r"/pull/\d+\)", "/pull/PR)", re.sub(r"\[#\d+\]", "[#PR]", line))


def _added_lines(root: Path, main: str) -> tuple[set[int], set[int]]:
    """Lines of the working ``CHANGELOG.md`` (0-based) that this branch added, and placeholder
    lines it may not have. Every line is added when ``main`` has no changelog yet; an unknown
    ``main`` is an error. The diff is read whole, not hunk by hunk. A placeholder line ``main``
    lost is accounted for when an added line has its text: unchanged (moved, so ``main``'s and
    not added) or with a number in the placeholder (filled by hand); when more added lines have
    that text than ``main`` lost, which are ``main``'s cannot be told, so those placeholder lines
    go into the second set. If any lost placeholder line
    is left unaccounted for (reworded or deleted), the added placeholder lines cannot be told
    from a rewording of it, so they go into the second set: reported, never given this PR's
    number. Lines are split on ``\\n`` only, as git numbers them."""
    _git(root, "rev-parse", "--verify", "--quiet", f"{main}^{{commit}}")
    if not _git(root, "ls-tree", "--name-only", main, "--", str(CHANGELOG)).strip():
        return set(range(_read(root, str(CHANGELOG)).count("\n") + 1)), set()
    base = _git(root, "show", f"{main}:{CHANGELOG.as_posix()}")
    work = _read(root, str(CHANGELOG))
    out = _git(root, "diff", "--unified=0", "--no-color", main, "--", str(CHANGELOG))
    removed: set[int] = set()
    added: set[int] = set()
    for m in re.finditer(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", out, re.M):
        for first, count, into in ((m[1], m[2], removed), (m[3], m[4], added)):
            n = int(count) if count is not None else 1
            into.update(range(int(first) - 1, int(first) - 1 + n))
    base_lines, work_lines = base.split("\n"), work.split("\n")
    lost = Counter(base_lines[i] for i in removed & _placeholder_lines(base) if i < len(base_lines))
    holes = added & _placeholder_lines(work)
    candidates: dict[str, list[int]] = {}
    for i in sorted(added):
        line = work_lines[i] if i < len(work_lines) else ""
        key = line if i in holes else _unfilled(line)
        if lost[key] > 0:
            candidates.setdefault(key, []).append(i)
    moved: set[int] = set()
    tied: set[int] = set()
    for key, lines in candidates.items():
        own = {i for i in lines if i in holes}
        if len(lines) <= lost[key]:
            moved |= own  # each one is a line main lost: moved, or filled by hand
        else:
            tied |= own  # more lines than main lost share its text: no telling which are main's
        lost[key] -= min(len(lines), lost[key])
    rest = holes - moved
    unsure = rest if sum(lost.values()) else tied
    return added - moved - unsure, unsure


def check_changelog_format(
    root: Path, policy: Policy, fix: bool, pr: int | None, main: str = "origin/main"
) -> list[Finding]:
    """Section order, link references and ``#PR`` placeholders. ``--fix --pr N`` fills only the
    placeholders on lines this branch added (``git diff main``, read whole): one left on ``main``
    by an earlier pull request, moved or reworded here, is reported instead; so is a line that
    cannot be told from a reworded one (``_added_lines``)."""
    path = root / CHANGELOG
    text = original = _read(root, str(CHANGELOG))
    findings: list[Finding] = []
    versions = _versions(text)
    parsed = [parse_version(policy.tag_prefix + v, policy.tag_prefix) for v in versions]
    if any(a is not None and b is not None and a <= b for a, b in zip(parsed, parsed[1:], strict=False)):
        findings.append(
            Finding(
                "changelog-format", f"version sections are not newest first: {versions}", "reorder by hand"
            )
        )
    span = _unreleased_span(text)
    if span is None:
        findings.append(
            Finding("changelog-format", "no ## [Unreleased] section", "add one above the versions")
        )
    # Placeholders first, on the text as read, so their line numbers match git's diff.
    masked = _masked(text)
    holes = [(text.count("\n", 0, m.start()), m) for m in _PLACEHOLDER.finditer(masked)]
    inside = {n for n, m in holes if span and span[0] <= m.start() < span[1]}
    released = {n for n, _ in holes} - inside
    later: list[Finding] = []
    if released:
        later.append(
            Finding(
                "changelog-format",
                f"{len(released)} line(s) in a released section carry the placeholder link #PR",
                "replace it by hand with the pull request that added the line",
            )
        )
    if inside:
        added, unsure = _added_lines(root, main) if fix and pr is not None else (set(), set())
        fill, unsure = inside & added, inside & unsure
        if fill:
            for n, m in reversed(holes):
                if n in fill:
                    new = f"[#{pr}]" if m.group(0) == "[#PR]" else f"/pull/{pr})"
                    text = text[: m.start()] + new + text[m.end() :]
            later.append(
                Finding(
                    "changelog-format",
                    f"{len(fill)} line(s) this branch added under [Unreleased] carried #PR; now #{pr}",
                    "none",
                    fixed=True,
                )
            )
        if unsure:
            later.append(
                Finding(
                    "changelog-format",
                    f"{len(unsure)} line(s) under [Unreleased] carry #PR where a placeholder line "
                    f"of {main}'s was reworded or deleted: could not tell which this branch added",
                    "fill each by hand: this pull request's number on the lines it added, the "
                    "earlier pull request's on one reworded from it",
                )
            )
        if left := inside - fill - unsure:
            from_main = fix and pr is not None
            later.append(
                Finding(
                    "changelog-format",
                    f"{len(left)} line(s) under [Unreleased] still carry the placeholder pull "
                    "request link #PR"
                    + (f", already on {main}: an earlier pull request's" if from_main else ""),
                    "fill each by hand with the pull request that added it"
                    if from_main
                    else "once the PR is open: docs_sync.py --fix --pr <number>",
                )
            )
    present = "".join(text[m.start() : m.end()] for m in _link_refs(text)).strip()
    if present != _link_block(versions, policy).strip():
        findings.append(
            Finding(
                "changelog-format",
                "the link references at the bottom do not match the version sections",
                "docs_sync.py --fix rebuilds them",
                fixed=fix,
            )
        )
        if fix:
            text = _with_links(text, policy)
    findings += later
    if fix and text != original:
        path.write_text(text, encoding="utf-8")
    return findings


def _insert_line(text: str, heading: str, line: str) -> str:
    """``text`` with ``line`` added at the top of ``### heading`` under [Unreleased]."""
    span = _unreleased_span(text)
    if span is None:
        raise SyncError("CHANGELOG.md has no ## [Unreleased] section to add a line to")
    start, end = span
    part = _masked(text)[start:end]  # a heading inside a code fence is not a group
    group = re.search(rf"^### {re.escape(heading)}[ \t]*\n\n?", part, re.M)
    if group:
        at = start + group.end()
        return text[:at] + line + "\n" + text[at:]
    # A new group goes before the first group that follows it in Keep a Changelog's order.
    later = GROUPS[GROUPS.index(heading) + 1 :]
    for g in later:
        nxt = re.search(rf"^### {g}\b", part, re.M)
        if nxt:
            at = start + nxt.start()
            return text[:at] + f"### {heading}\n\n{line}\n\n" + text[at:]
    at = start + len(part.rstrip("\n"))
    return text[:at] + f"\n\n### {heading}\n\n{line}\n\n" + text[at:].lstrip("\n")


def _draft_entry(commit: Commit, policy: Policy) -> tuple[str, str]:
    draft = draft_line(commit, policy)  # "under <heading>: - <line>"
    heading, line = draft[len("under ") :].split(": ", 1)
    if heading == "Changed (breaking)":
        heading, line = "Changed", "- **Breaking.** " + line[2:]
    wrapped = textwrap.fill(line, width=92, subsequent_indent="  ", break_on_hyphens=False)
    return heading, wrapped


def check_changelog_coverage(root: Path, policy: Policy, fix: bool, report: Report) -> list[Finding]:
    try:
        release = last_release(root, policy)
        tag, current = release if release else (None, None)
        commits = read_commits(root, tag)
    except ReleaseError as exc:
        raise SyncError(str(exc)) from exc
    result = suggest(current, tally(commits, policy), policy)
    if result.due and result.next_version:
        report.notices.append(
            f"RELEASE SUGGESTED: {policy.tag_prefix}{format_version(result.next_version)} "
            f"({'; '.join(result.reasons)}; counted on HEAD since {tag or 'the first commit'}, so a "
            "branch's own commits count: read it on main after a merge). Ask the owner; cut it with "
            "docs_sync.py cut-release."
        )
    text = _read(root, str(CHANGELOG))
    named = unreleased_refs(text, current, policy.tag_prefix)
    missing = [c for c in commits if c.pr is not None and c.pr not in named]
    findings: list[Finding] = []
    for commit in missing:
        heading, line = _draft_entry(commit, policy)
        if fix:
            text = _insert_line(text, heading, line)
        findings.append(
            Finding(
                "changelog-coverage",
                f"#{commit.pr} merged ({commit.sha[:7]}) but has no line under [Unreleased]",
                "docs_sync.py --fix adds a draft from its squash subject; reword it for a reader",
                fixed=fix,
            )
        )
    if fix and missing:
        (root / CHANGELOG).write_text(text, encoding="utf-8")
    return findings


def cut_release(root: Path, policy: Policy, version: str, summary: str, date: str) -> str:
    """Move the [Unreleased] lines under ``## [version] - date``; return the new changelog."""
    if parse_version(policy.tag_prefix + version, policy.tag_prefix) is None:
        raise SyncError(f"{version!r} is not a version (X.Y.Z)")
    if not summary.strip():
        raise SyncError("a release needs a summary (--summary)")
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            raise ValueError(date)
        dt.date.fromisoformat(date)
    except ValueError as exc:
        raise SyncError(f"{date!r} is not a date (YYYY-MM-DD)") from exc
    text = _read(root, str(CHANGELOG))
    versions = _versions(text)
    new = parse_version(policy.tag_prefix + version, policy.tag_prefix)
    newest = parse_version(policy.tag_prefix + versions[0], policy.tag_prefix) if versions else None
    if new is not None and newest is not None and new <= newest:
        raise SyncError(f"{version} is not newer than the newest section, {versions[0]}")
    span = _unreleased_span(text)
    if span is None:
        raise SyncError("CHANGELOG.md has no ## [Unreleased] section")
    start, end = span
    body = text[start:end].strip("\n")
    if not re.search(r"^- ", _masked(text)[start:end], re.M):  # a fenced example is not a line
        raise SyncError("[Unreleased] holds no lines to release")
    if _PLACEHOLDER.search(_masked(text), start, end):
        raise SyncError("[Unreleased] still has a #PR placeholder: fill it before the release")
    summary_text = textwrap.fill(" ".join(summary.split()), width=92)
    moved = f"\n\n## [{version}] - {date}\n\n{summary_text}\n\n{body}\n\n"
    return _with_links(text[:start] + moved + text[end:].lstrip("\n"), policy)


# --- the wiki ----------------------------------------------------------------------------


def _git(root: Path, *args: str) -> str:
    """git in ``root``, with the variables that point git elsewhere (a hook's GIT_DIR) removed."""
    try:
        return suggest_release._git(root, *args)
    except ReleaseError as exc:
        raise SyncError(str(exc)) from exc


def last_ingest(log_text: str) -> str | None:
    headings = list(_INGEST_HEADING.finditer(log_text))
    if not headings:
        return None
    ref = _INGEST_REF.search(log_text, headings[-1].end())
    return ref["sha"] if ref else None


def check_wiki_ingest(root: Path, main: str) -> list[Finding]:
    sha = last_ingest(_read(root, str(WIKI_LOG)))
    if sha is None:
        return [Finding("wiki-ingest", f"no ingest entry with a Ref line in {WIKI_LOG}", "run an ingest")]
    changed = _git(root, "diff", "--name-only", f"{sha}..{main}", "--", ".", ":(exclude)knowledge").split()
    if not changed:
        return []
    count = _git(root, "rev-list", "--count", f"{sha}..{main}").strip()
    return [
        Finding(
            "wiki-ingest",
            f"the wiki was last ingested from main at {sha[:7]}; {count} commit(s) since change "
            f"{len(changed)} file(s) outside knowledge/",
            "merge origin/main into the branch, then make wiki, then a log entry (SCHEMA, workflow 1)",
        )
    ]


@dataclass(frozen=True)
class OpenPr:
    number: int
    head: str


def wip_rows(page: str) -> dict[int, str | None]:
    """PR number to the head sha the row names (None if none), from the open PR table."""
    start = page.find("\n## Open pull requests")
    if start < 0:
        raise SyncError(f"{WIP_PAGE} has no '## Open pull requests' section")
    nxt = page.find("\n## ", start + 1)
    table = page[start : nxt if nxt >= 0 else len(page)]
    rows: dict[int, str | None] = {}
    for m in _WIP_ROW.finditer(table):
        sha = _SHA.search(m["branch"])
        rows[int(m["number"])] = sha["sha"] if sha else None
    return rows


def merged_prs(root: Path, main: str) -> dict[int, str]:
    out = _git(root, "log", "--format=%h%x1f%s", main)
    merged: dict[int, str] = {}
    for line in out.splitlines():
        sha, _, subject = line.partition("\x1f")
        m = _PR_SUBJECT.search(subject)
        if m:
            merged.setdefault(int(m["number"]), sha)
    return merged


def check_wiki_wip(
    root: Path, main: str, open_prs: Sequence[OpenPr] | None, notices: list[str] | None = None
) -> list[Finding]:
    """Rows against main, and against GitHub's open list when given. An open PR whose row names
    no head (allowed only for the PR that carries the page's edit, which cannot name its own
    commit) is not compared: it goes to ``notices``, so it is never passed silently."""
    rows = wip_rows(_read(root, str(WIP_PAGE)))
    merged = merged_prs(root, main)
    repair = f"update {WIP_PAGE} by hand from GitHub's open list (SCHEMA, 'Keeping the wiki current')"
    findings = [
        Finding("wiki-wip", f"#{n} has a row but merged into main as {merged[n]}", repair)
        for n in sorted(rows)
        if n in merged
    ]
    if open_prs is not None:
        by_number = {p.number: p for p in open_prs}
        for p in sorted(open_prs, key=lambda p: p.number):
            if p.number not in rows:
                findings.append(Finding("wiki-wip", f"#{p.number} is open but has no row", repair))
            elif not (sha := rows[p.number]):
                if notices is not None:
                    notices.append(f"#{p.number}'s row names no head, so its head was not compared")
            elif not p.head.startswith(sha):
                findings.append(
                    Finding(
                        "wiki-wip", f"#{p.number}'s row names {sha}; GitHub's head is {p.head[:7]}", repair
                    )
                )
        for n in sorted(rows):
            if n not in by_number and n not in merged:
                findings.append(
                    Finding("wiki-wip", f"#{n} has a row but is not open (closed unmerged?)", repair)
                )
    return findings


def parse_open_prs(raw: object) -> list[OpenPr]:
    if not isinstance(raw, list):
        raise SyncError("the open pull request list must be a JSON array")
    prs: list[OpenPr] = []
    for item in raw:
        number = item.get("number") if isinstance(item, dict) else None
        head = item.get("head") if isinstance(item, dict) else None
        sha = head.get("sha") if isinstance(head, dict) else None
        if type(number) is not int or number < 1:
            raise SyncError(f"an open pull request entry has no positive integer number: {number!r}")
        if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{7,40}", sha):
            raise SyncError(f"open pull request #{number} has no head.sha")
        prs.append(OpenPr(number, sha))
    return prs


def fetch_open_prs(policy: Policy) -> list[OpenPr]:
    """Every open pull request, page by page (100 a page) until a short page."""
    repo = policy.repository_url.removeprefix("https://github.com/")
    listed: list[object] = []
    try:
        for page in range(1, 101):
            done = subprocess.run(
                ["gh", "api", f"repos/{repo}/pulls?state=open&per_page=100&page={page}"],
                capture_output=True,
                text=True,
                check=True,
                timeout=60,
            )
            batch = json.loads(done.stdout)
            if not isinstance(batch, list):
                return parse_open_prs(batch)  # refused there, with its message
            listed += batch
            if len(batch) < 100:
                break
        return parse_open_prs(listed)
    except (OSError, subprocess.SubprocessError, ValueError, RecursionError) as exc:
        raise SyncError(f"could not list the open pull requests with gh: {exc}") from exc


# --- the command line --------------------------------------------------------------------


def run_checks(
    root: Path,
    only: Sequence[str],
    fix: bool,
    pr: int | None,
    main: str,
    open_prs: Sequence[OpenPr] | None,
    report: Report | None = None,
) -> Report:
    """Run the checks in ``only`` into ``report`` (a new one by default), so a caller still holds
    the fixes already written when a later check raises."""
    policy = load_policy(root / POLICY)
    report = report if report is not None else Report()
    if "claims" in only:
        check_claims(root, load_claims(root / CLAIMS), fix, report.findings)
    if "changelog-coverage" in only:  # before the format check, so its new lines are checked too
        report.findings += check_changelog_coverage(root, policy, fix, report)
    if "changelog-format" in only:
        report.findings += check_changelog_format(root, policy, fix, pr, main)
    if "wiki-ingest" in only:
        report.findings += check_wiki_ingest(root, main)
    if "wiki-wip" in only:
        report.findings += check_wiki_wip(root, main, open_prs, report.notices)
    return report


def _print(report: Report) -> int:
    left = [f for f in report.findings if not f.fixed]
    for f in report.findings:
        print(f"{'fixed' if f.fixed else 'DRIFT'} [{f.check}] {f.message}")
    for repair in dict.fromkeys(f"[{f.check}] {f.repair}" for f in left):
        print(f"repair {repair}")
    for notice in report.notices:
        print(f"notice: {notice}")
    fixed = len(report.findings) - len(left)
    print(f"docs-sync: {len(left)} drift finding(s), {fixed} fixed")
    return 1 if left else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--root", type=Path, default=ROOT, help="the checkout (default: this workspace)")
    sub = parser.add_subparsers(dest="command")
    cut = sub.add_parser("cut-release", help="move [Unreleased] under a new version")
    cut.add_argument("version")
    cut.add_argument("--summary", required=True, help="the release's two-line summary")
    cut.add_argument("--date", default=dt.datetime.now(dt.UTC).date().isoformat())
    parser.add_argument(
        "--only", default=",".join(CHECKS), help=f"comma-separated subset of {', '.join(CHECKS)}"
    )
    parser.add_argument("--fix", action="store_true", help="apply the mechanical fixes")
    parser.add_argument("--pr", type=int, help="with --fix: the PR number (1 or more) for #PR placeholders")
    parser.add_argument("--main", default="origin/main", help="the ref that is main (default: origin/main)")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--github", action="store_true", help="list the open pull requests with gh")
    group.add_argument("--open-prs", type=Path, help="the open pull requests as GitHub's JSON list")
    args = parser.parse_args(argv)
    root: Path = args.root
    if args.pr is not None and (args.pr < 1 or not args.fix):
        parser.error("--pr takes a pull request number (1 or more) and needs --fix")
    report = Report()
    try:
        if args.command == "cut-release":
            policy = load_policy(root / POLICY)
            text = cut_release(root, policy, args.version, args.summary, args.date)
            (root / CHANGELOG).write_text(text, encoding="utf-8")
            print(f"CHANGELOG.md: [Unreleased] moved under [{args.version}] - {args.date}")
            print(f"next: merge this, then tag {policy.tag_prefix}{args.version} with the owner's go-ahead")
            return 0
        only = [c.strip() for c in args.only.split(",") if c.strip()]
        unknown = sorted(set(only) - set(CHECKS))
        if unknown or not only:
            parser.error(f"--only takes one or more of {', '.join(CHECKS)}")
        open_prs: list[OpenPr] | None = None
        if args.open_prs:
            open_prs = parse_open_prs(json.loads(args.open_prs.read_text(encoding="utf-8")))
        elif args.github:
            open_prs = fetch_open_prs(load_policy(root / POLICY))
        run_checks(root, only, args.fix, args.pr, args.main, open_prs, report)
    except (SyncError, ReleaseError, OSError, ValueError, RecursionError) as exc:
        for f in report.findings:
            if f.fixed:
                print(f"fixed [{f.check}] {f.message}")
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return _print(report)


if __name__ == "__main__":
    sys.exit(main())
