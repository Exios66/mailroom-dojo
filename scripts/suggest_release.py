"""Suggest the next release: count the changes since the last version tag, and check the changelog.

ADR-0024 sets the versioning: releases are semantic versions (``vMAJOR.MINOR.PATCH`` tags on
``main``) and ``CHANGELOG.md`` records every change under ``## [Unreleased]`` until a release
moves it under its version. This script reads the commits since the newest version tag on
``HEAD``, classifies each by its conventional-commit type, and says whether a release is due
under the thresholds in ``config/release/policy.json`` and which bump it would be:

- a breaking change (``type!:`` or a ``BREAKING CHANGE:`` line) is a major bump, a minor
  bump while the major version is 0 (semantic versioning, item 4: 0.y.z may change anything);
- a ``feat`` is a minor bump;
- a ``fix``, ``perf``, ``refactor`` or ``revert`` is a patch bump, and so is a release made
  of documentation, tests and chores alone.

A release is due when any ``suggest_when`` threshold is met: enough breaking changes, enough
features, or enough changes of any kind. With no version tag yet, the first release is
``initial_version``. Version 1.0.0 is never suggested from 0.y.z: that is the owner's call.

With ``--check-changelog`` it also checks that every pull request merged since the tag
(``(#N)`` at the end of a squash subject) is named in a changelog section not yet released
(``[Unreleased]``, or a version newer than the tag), prints a draft line for each one that is
missing, and exits 1 if any is. Standard library only, so CI needs no install.

Run it:

    python3 scripts/suggest_release.py                    # the suggestion (always exits 0)
    python3 scripts/suggest_release.py --check-changelog  # and the changelog check
    python3 scripts/suggest_release.py --json             # machine-readable

Exit status: 0 done, 1 the changelog misses a merged pull request (``--check-changelog``
only), 2 a usage, git or policy error.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / "config" / "release" / "policy.json"
CHANGELOG = ROOT / "CHANGELOG.md"
POLICY_SCHEMA = "mailroom.release-policy/v1"

Version = tuple[int, int, int]
KINDS = ("breaking", "minor", "patch", "other", "unclassified")

_SUBJECT = re.compile(r"^(?P<type>[a-z]+)(?:\([^)]*\))?(?P<bang>!)?: (?P<summary>.+)$")
_SCOPE = re.compile(r"^[a-z]+\((?P<scope>[^)]*)\)")
_PR = re.compile(r"\(#(?P<number>\d+)\)\s*$")
_BREAKING = re.compile(r"^BREAKING[ -]CHANGE: ", re.MULTILINE)
_SECTION = re.compile(r"^## \[(?P<name>[^\]]+)\]", re.MULTILINE)
_CHANGELOG_REF = re.compile(r"\[#(?P<number>\d+)\]")


class ReleaseError(Exception):
    """A git, policy or changelog problem that stops the script (exit 2)."""


@dataclass(frozen=True)
class Policy:
    tag_prefix: str
    initial_version: Version
    minor_types: frozenset[str]
    patch_types: frozenset[str]
    other_types: frozenset[str]
    breaking_at_least: int
    features_at_least: int
    changes_at_least: int
    repository_url: str


@dataclass(frozen=True)
class Commit:
    sha: str
    subject: str
    body: str = ""

    @property
    def pr(self) -> int | None:
        match = _PR.search(self.subject)
        return int(match["number"]) if match else None


@dataclass
class Tally:
    breaking: list[Commit] = field(default_factory=list)
    minor: list[Commit] = field(default_factory=list)
    patch: list[Commit] = field(default_factory=list)
    other: list[Commit] = field(default_factory=list)
    unclassified: list[Commit] = field(default_factory=list)

    @property
    def total(self) -> int:
        return sum(
            len(group) for group in (self.breaking, self.minor, self.patch, self.other, self.unclassified)
        )


@dataclass(frozen=True)
class Suggestion:
    current: Version | None
    level: str | None
    next_version: Version | None
    due: bool
    reasons: tuple[str, ...]
    waiting: tuple[str, ...]


def parse_version(text: str, prefix: str) -> Version | None:
    """``v1.2.3`` (with ``prefix`` ``v``) as ``(1, 2, 3)``; anything else is not a release tag."""
    match = re.fullmatch(re.escape(prefix) + r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", text)
    return (int(match[1]), int(match[2]), int(match[3])) if match else None


def format_version(version: Version) -> str:
    return ".".join(str(part) for part in version)


def load_policy(path: Path) -> Policy:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReleaseError(f"cannot read the release policy {path.name}: {exc}") from exc
    if data.get("schema") != POLICY_SCHEMA:
        raise ReleaseError(f"{path.name}: schema must be {POLICY_SCHEMA}")
    try:
        prefix = str(data["tag_prefix"])
        initial = parse_version(prefix + str(data["initial_version"]), prefix)
        if initial is None:
            raise ReleaseError(f"{path.name}: initial_version must be MAJOR.MINOR.PATCH")
        types = data["commit_types"]
        when = data["suggest_when"]
        policy = Policy(
            tag_prefix=prefix,
            initial_version=initial,
            minor_types=frozenset(types["minor"]),
            patch_types=frozenset(types["patch"]),
            other_types=frozenset(types["other"]),
            breaking_at_least=int(when["breaking_at_least"]),
            features_at_least=int(when["features_at_least"]),
            changes_at_least=int(when["changes_at_least"]),
            repository_url=str(data["repository_url"]).rstrip("/"),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ReleaseError(f"{path.name}: missing or malformed key: {exc}") from exc
    groups = (policy.minor_types, policy.patch_types, policy.other_types)
    if any(a & b for i, a in enumerate(groups) for b in groups[i + 1 :]):
        raise ReleaseError(f"{path.name}: a commit type is listed under two levels")
    if min(policy.breaking_at_least, policy.features_at_least, policy.changes_at_least) < 1:
        raise ReleaseError(f"{path.name}: every suggest_when threshold must be at least 1")
    return policy


def classify(commit: Commit, policy: Policy) -> str:
    """One of ``breaking``, ``minor``, ``patch``, ``other`` or ``unclassified``."""
    match = _SUBJECT.match(commit.subject)
    if match is None:
        return "unclassified"
    if match["bang"] or _BREAKING.search(commit.body):
        return "breaking"
    kind = match["type"]
    if kind in policy.minor_types:
        return "minor"
    if kind in policy.patch_types:
        return "patch"
    if kind in policy.other_types:
        return "other"
    return "unclassified"


def tally(commits: Sequence[Commit], policy: Policy) -> Tally:
    result = Tally()
    for commit in commits:
        getattr(result, classify(commit, policy)).append(commit)
    return result


def bump(current: Version, level: str) -> Version:
    """The next version for a ``level`` bump; while the major is 0 a major bump moves the minor."""
    major, minor, patch = current
    if level == "major" and major == 0:
        level = "minor"
    if level == "major":
        return (major + 1, 0, 0)
    if level == "minor":
        return (major, minor + 1, 0)
    return (major, minor, patch + 1)


def suggest(current: Version | None, counts: Tally, policy: Policy) -> Suggestion:
    if counts.total == 0:
        return Suggestion(current, None, None, False, (), ("no changes since the last release",))
    if counts.breaking:
        level = "major"
    elif counts.minor:
        level = "minor"
    else:
        level = "patch"
    if current is None:
        return Suggestion(
            None, level, policy.initial_version, True,
            (f"no version tag yet: the first release is {format_version(policy.initial_version)}",), (),
        )  # fmt: skip
    checks = (
        ("breaking changes", len(counts.breaking), policy.breaking_at_least),
        ("features", len(counts.minor), policy.features_at_least),
        ("changes in all", counts.total, policy.changes_at_least),
    )
    reasons = tuple(f"{n} {name} (threshold {limit})" for name, n, limit in checks if n >= limit)
    waiting = tuple(f"{n} of {limit} {name}" for name, n, limit in checks if n < limit)
    return Suggestion(current, level, bump(current, level), bool(reasons), reasons, waiting)


def _git(repo: Path, *args: str) -> str:
    try:
        done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = getattr(exc, "stderr", "") or str(exc)
        raise ReleaseError(f"git {' '.join(args)} failed: {detail.strip()}") from exc
    return done.stdout


def last_release(repo: Path, policy: Policy) -> tuple[str, Version] | None:
    """The highest version tag that ``HEAD`` contains, or ``None`` before the first release."""
    tags = _git(repo, "tag", "--merged", "HEAD", "--list", f"{policy.tag_prefix}*").split()
    versions = [(tag, v) for tag in tags if (v := parse_version(tag, policy.tag_prefix)) is not None]
    return max(versions, key=lambda item: item[1]) if versions else None


def read_commits(repo: Path, since_tag: str | None) -> list[Commit]:
    """Non-merge commits after ``since_tag`` (all of them before the first release), oldest first."""
    revision = f"{since_tag}..HEAD" if since_tag else "HEAD"
    out = _git(repo, "log", "--no-merges", "--reverse", "--format=%H%x1f%s%x1f%b%x1e", revision)
    commits = []
    for record in out.split("\x1e"):
        parts = record.strip("\n").split("\x1f")
        if len(parts) == 3:
            commits.append(Commit(sha=parts[0], subject=parts[1], body=parts[2]))
    return commits


def unreleased_refs(changelog: str, last: Version | None, prefix: str) -> set[int]:
    """Pull request numbers named in ``[Unreleased]`` and in every version newer than ``last``."""
    matches = list(_SECTION.finditer(changelog))
    refs: set[int] = set()
    for i, match in enumerate(matches):
        name = match["name"].strip()
        version = parse_version(prefix + name, prefix)
        pending = name.lower() == "unreleased" or (version is not None and (last is None or version > last))
        if pending:
            end = matches[i + 1].start() if i + 1 < len(matches) else len(changelog)
            refs.update(int(m["number"]) for m in _CHANGELOG_REF.finditer(changelog, match.end(), end))
    return refs


def draft_line(commit: Commit, policy: Policy) -> str:
    """A changelog line for a merged pull request, from its squash subject, to edit before use."""
    match = _SUBJECT.match(commit.subject)
    summary = _PR.sub("", match["summary"] if match else commit.subject).strip()
    scope_match = _SCOPE.match(commit.subject)
    scope = f"**{scope_match['scope']}:** " if scope_match else ""
    heading = {"breaking": "Changed (breaking)", "minor": "Added", "patch": "Fixed"}.get(
        classify(commit, policy), "Changed"
    )
    link = f"[#{commit.pr}]({policy.repository_url}/pull/{commit.pr})"
    return f"[{heading}] - {scope}{summary[:1].upper()}{summary[1:]} ({link})"


def run(repo: Path, policy_path: Path, changelog_path: Path, check_changelog: bool, as_json: bool) -> int:
    policy = load_policy(policy_path)
    release = last_release(repo, policy)
    tag, current = release if release else (None, None)
    commits = read_commits(repo, tag)
    counts = tally(commits, policy)
    result = suggest(current, counts, policy)

    missing: list[Commit] = []
    if check_changelog:
        try:
            text = changelog_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise ReleaseError(f"cannot read {changelog_path.name}: {exc}") from exc
        named = unreleased_refs(text, current, policy.tag_prefix)
        missing = [c for c in commits if c.pr is not None and c.pr not in named]

    if as_json:
        print(json.dumps({
            "last_tag": tag,
            "counts": {k: len(getattr(counts, k)) for k in KINDS},
            "total": counts.total,
            "level": result.level,
            "next_version": format_version(result.next_version) if result.next_version else None,
            "due": result.due,
            "reasons": list(result.reasons),
            "waiting": list(result.waiting),
            "changelog_missing": [c.pr for c in missing] if check_changelog else None,
        }, indent=2))  # fmt: skip
    else:
        print(f"last release: {tag or 'none yet'}; {counts.total} changes since")
        print(
            f"  breaking {len(counts.breaking)}, features {len(counts.minor)}, fixes {len(counts.patch)}, "
            f"docs/tests/chores {len(counts.other)}, unclassified {len(counts.unclassified)}"
        )
        if result.due and result.next_version:
            target = f"{policy.tag_prefix}{format_version(result.next_version)}"
            kind = "first release" if current is None else f"{result.level} bump"
            print(f"RELEASE SUGGESTED: {target} ({kind}): {'; '.join(result.reasons)}")
        elif result.next_version:
            target = f"{policy.tag_prefix}{format_version(result.next_version)}"
            print(f"no release due yet (next would be {target}, {result.level}): {'; '.join(result.waiting)}")
        else:
            print("no release due: no changes since the last release")
        if check_changelog:
            if missing:
                print(f"CHANGELOG.md misses {len(missing)} merged pull request(s); draft lines to edit:")
                for commit in missing:
                    print(f"  {draft_line(commit, policy)}")
            else:
                print("CHANGELOG.md names every pull request merged since the last release")
    return 1 if missing else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("--repo", type=Path, default=ROOT, help="the git checkout (default: this workspace)")
    parser.add_argument("--policy", type=Path, default=POLICY, help="the release policy JSON")
    parser.add_argument("--changelog", type=Path, default=CHANGELOG, help="the changelog to check")
    parser.add_argument("--check-changelog", action="store_true", help="fail when a merged PR is missing")
    parser.add_argument("--json", action="store_true", help="print JSON instead of the digest")
    args = parser.parse_args(argv)
    try:
        return run(args.repo, args.policy, args.changelog, args.check_changelog, args.json)
    except ReleaseError as exc:
        print(f"suggest_release: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
