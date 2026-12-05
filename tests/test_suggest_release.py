"""The release suggestion and changelog check (ADR-0024): scripts/suggest_release.py."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from suggest_release import (
    POLICY,
    Commit,
    Policy,
    ReleaseError,
    bump,
    classify,
    load_policy,
    main,
    suggest,
    tally,
)


@pytest.fixture(scope="module")
def policy() -> Policy:
    return load_policy(POLICY)


@pytest.mark.parametrize(
    ("subject", "body", "kind"),
    [
        ("feat(dojo): score per tier (#53)", "", "minor"),
        ("fix(wiki): drop relative links (#36)", "", "patch"),
        ("docs(plans): design the gateway (#44)", "", "other"),
        ("feat(record)!: drop the v0 segment format", "", "breaking"),
        (
            "refactor(labels): split the resolver",
            "Why: x\n\nBREAKING CHANGE: the CLI renames --strict",
            "breaking",
        ),
        ("Initial commit", "", "unclassified"),
        ("wip(engine): something", "", "unclassified"),
    ],
    ids=["feat", "fix", "docs", "bang", "breaking-footer", "not-conventional", "unknown-type"],
)
def test_classify_reads_the_conventional_commit_type(
    policy: Policy, subject: str, body: str, kind: str
) -> None:
    assert classify(Commit("0" * 40, subject, body), policy) == kind


@pytest.mark.parametrize(
    ("current", "level", "expected"),
    [
        ((0, 0, 1), "major", (0, 1, 0)),
        ((1, 4, 2), "major", (2, 0, 0)),
        ((0, 3, 7), "minor", (0, 4, 0)),
        ((0, 3, 7), "patch", (0, 3, 8)),
    ],
    ids=["breaking-while-zero-moves-minor", "breaking-after-one", "minor-resets-patch", "patch"],
)
def test_bump_follows_semver_with_the_zero_major_rule(
    current: tuple[int, int, int], level: str, expected: tuple[int, int, int]
) -> None:
    assert bump(current, level) == expected


def commits(*subjects: str) -> list[Commit]:
    return [Commit(f"{i:040d}", s) for i, s in enumerate(subjects)]


def test_suggest_waits_below_every_threshold_and_names_the_gap(policy: Policy) -> None:
    result = suggest((0, 0, 1), tally(commits("feat(a): x", "docs(b): y"), policy), policy)
    assert not result.due
    assert result.next_version == (0, 1, 0)
    assert f"1 of {policy.features_at_least} features" in result.waiting


def test_suggest_fires_at_the_feature_threshold(policy: Policy) -> None:
    feats = [f"feat(a): change {i}" for i in range(policy.features_at_least)]
    result = suggest((0, 0, 1), tally(commits(*feats), policy), policy)
    assert result.due and result.level == "minor" and result.next_version == (0, 1, 0)


def test_suggest_fires_at_the_total_threshold_with_a_patch_bump_for_docs_alone(policy: Policy) -> None:
    docs = [f"docs(a): page {i}" for i in range(policy.changes_at_least)]
    result = suggest((0, 2, 0), tally(commits(*docs), policy), policy)
    assert result.due and result.level == "patch" and result.next_version == (0, 2, 1)


def test_suggest_fires_on_one_breaking_change(policy: Policy) -> None:
    result = suggest((0, 2, 3), tally(commits("feat(record)!: new format"), policy), policy)
    assert result.due and result.next_version == (0, 3, 0)


def test_first_release_is_the_initial_version_and_no_changes_is_never_due(policy: Policy) -> None:
    first = suggest(None, tally(commits("docs(a): x"), policy), policy)
    assert first.due and first.next_version == policy.initial_version
    assert not suggest((0, 0, 1), tally([], policy), policy).due


def write_policy(tmp_path: Path, **changes: object) -> Path:
    data = json.loads(POLICY.read_text(encoding="utf-8"))
    for key, value in changes.items():
        section, _, leaf = key.partition("__")
        if leaf:
            data[section][leaf] = value
        else:
            data[section] = value
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "changes",
    [
        {"commit_types__other": ["docs", "feat"]},
        {"suggest_when__features_at_least": 0},
        {"initial_version": "0.1"},
        {"schema": "mailroom.release-policy/v0"},
    ],
    ids=["type-under-two-levels", "zero-threshold", "bad-initial-version", "wrong-schema"],
)
def test_load_policy_refuses_a_malformed_policy(tmp_path: Path, changes: dict[str, object]) -> None:
    with pytest.raises(ReleaseError):
        load_policy(write_policy(tmp_path, **changes))


# A throwaway repository: signing is off only inside it, never for the workspace's commits.
GIT = [
    "git",
    "-c",
    "user.name=t",
    "-c",
    "user.email=t@example.invalid",
    "-c",
    "commit.gpgsign=false",
    "-c",
    "tag.gpgsign=false",
]


def git(repo: Path, *args: str) -> None:
    subprocess.run([*GIT, *args], cwd=repo, check=True, capture_output=True)


def commit(repo: Path, subject: str) -> None:
    git(repo, "commit", "--allow-empty", "-q", "-m", subject)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "-q")
    commit(path, "feat(record): the record (#2)")
    git(path, "tag", "v0.9.0")
    commit(path, "fix(labels): a fix (#3)")
    git(path, "tag", "v0.10.0")
    git(path, "tag", "release-candidate")
    commit(path, "feat(dojo): scoring (#4)")
    commit(path, "docs(plans): a plan (#5)")
    return path


CHANGELOG = """# Changelog

## [Unreleased]

### Added

- **dojo:** Scoring. ([#4](https://example.invalid/pull/4))

## [0.10.0] - 2026-12-01

- **docs:** A plan that shipped earlier. ([#5](https://example.invalid/pull/5))
- **labels:** A fix. ([#3](https://example.invalid/pull/3))
"""


def run_main(repo: Path, changelog: str, capsys: pytest.CaptureFixture[str], *flags: str) -> tuple[int, str]:
    path = repo / "CHANGELOG.md"
    path.write_text(changelog, encoding="utf-8")
    code = main(["--repo", str(repo), "--changelog", str(path), *flags])
    return code, capsys.readouterr().out


def test_counts_from_the_highest_semver_tag_and_flags_a_pr_only_listed_under_a_released_version(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = run_main(repo, CHANGELOG, capsys, "--check-changelog")
    assert code == 1
    assert "last release: v0.10.0; 2 changes since" in out
    assert "no release due yet (next would be v0.11.0, minor)" in out
    assert "misses 1 merged pull request" in out
    assert "[Changed] - **plans:** A plan ([#5](https://github.com/Exios66/mailroom-dojo/pull/5))" in out
    assert "#4](" not in out.split("draft lines")[1]


def test_check_passes_when_unreleased_names_every_merged_pr(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fixed = CHANGELOG.replace(
        "### Added\n", "### Added\n\n- **plans:** A plan. ([#5](https://example.invalid/pull/5))"
    )
    code, out = run_main(repo, fixed, capsys, "--check-changelog")
    assert code == 0
    assert "names every pull request merged since the last release" in out


def test_a_version_section_not_yet_tagged_counts_as_unreleased(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cut = CHANGELOG.replace(
        "## [Unreleased]\n", "## [Unreleased]\n\n## [0.11.0] - 2026-12-05\n\n- x ([#5](u))\n"
    )
    code, _ = run_main(repo, cut, capsys, "--check-changelog")
    assert code == 0


def test_json_output_and_exit_zero_without_the_check(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run_main(repo, CHANGELOG, capsys, "--json")
    data = json.loads(out)
    assert code == 0
    assert data["last_tag"] == "v0.10.0" and data["counts"]["minor"] == 1 and data["counts"]["other"] == 1
    assert data["next_version"] == "0.11.0" and data["due"] is False and data["changelog_missing"] is None


def test_a_git_failure_exits_two(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--repo", str(tmp_path)]) == 2
    assert "git tag" in capsys.readouterr().err
