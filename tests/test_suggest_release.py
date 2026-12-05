"""The release suggestion and changelog check (ADR-0024): scripts/suggest_release.py."""

from __future__ import annotations

import json
import os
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
    unreleased_refs,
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


def test_suggest_fires_on_one_breaking_change_and_names_the_bump_it_makes(policy: Policy) -> None:
    result = suggest((0, 2, 3), tally(commits("feat(record)!: new format"), policy), policy)
    assert result.due and result.level == "minor" and result.next_version == (0, 3, 0)
    after_one = suggest((1, 2, 3), tally(commits("feat(record)!: new format"), policy), policy)
    assert after_one.level == "major" and after_one.next_version == (2, 0, 0)


def test_first_release_is_the_initial_version_and_no_changes_is_never_due(policy: Policy) -> None:
    first = suggest(None, tally(commits("docs(a): x"), policy), policy)
    assert first.due and first.level == "initial" and first.next_version == policy.initial_version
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
        {"commit_types__minor": "feat"},
        {"suggest_when__changes_at_least": True},
    ],
    ids=[
        "type-under-two-levels",
        "zero-threshold",
        "bad-initial-version",
        "wrong-schema",
        "string-types",
        "bool",
    ],
)
def test_load_policy_refuses_a_malformed_policy(tmp_path: Path, changes: dict[str, object]) -> None:
    with pytest.raises(ReleaseError):
        load_policy(write_policy(tmp_path, **changes))


def test_load_policy_refuses_a_policy_that_is_not_an_object(tmp_path: Path) -> None:
    path = tmp_path / "policy.json"
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(ReleaseError):
        load_policy(path)


def test_a_fenced_heading_inside_a_released_section_is_not_a_section() -> None:
    text = "## [Unreleased]\n\n## [0.1.0] - 2026-12-01\n\n```text\n## [Unreleased]\n```\n- x ([#7](u))\n"
    assert unreleased_refs(text, (0, 1, 0), "v") == set()


# A throwaway repository, cut off from the caller's git settings and any GIT_* variables (so a
# GIT_DIR set by a hook cannot point it at the workspace); signing is off only inside it.
def git_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_AUTHOR_NAME="t",
        GIT_AUTHOR_EMAIL="t@example.invalid",
        GIT_COMMITTER_NAME="t",
        GIT_COMMITTER_EMAIL="t@example.invalid",
    )
    return env


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, env=git_env())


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
    path = repo.parent / "CHANGELOG.md"
    path.write_text(changelog, encoding="utf-8")
    with pytest.MonkeyPatch.context() as mp:
        for key in [k for k in os.environ if k.startswith("GIT_")]:
            mp.delenv(key)
        for key, value in git_env().items():
            mp.setenv(key, value)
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
    assert (
        "under Changed: - **plans:** A plan. ([#5](https://github.com/Exios66/mailroom-dojo/pull/5))" in out
    )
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
    assert main(["--repo", str(tmp_path / "not-a-checkout")]) == 2
    assert "git tag could not run" in capsys.readouterr().err


def test_before_the_first_tag_every_version_section_counts_as_unreleased(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "-q")
    commit(path, "feat(record): the record (#2)")
    first = "# Changelog\n\n## [Unreleased]\n\n## [0.0.1] - 2026-12-05\n\n- **record:** It. ([#2](u))\n"
    code, out = run_main(path, first, capsys, "--check-changelog")
    assert code == 0
    assert "RELEASE SUGGESTED: v0.0.1 (first release)" in out


def test_merge_commits_are_neither_counted_nor_flagged(
    repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    git(repo, "switch", "-q", "-c", "side")
    commit(repo, "fix(dojo): on the side (#6)")
    git(repo, "switch", "-q", "-")
    git(repo, "merge", "-q", "--no-ff", "-m", "release-candidate: 2026-12-05 (#7)", "side")
    changelog = CHANGELOG.replace("### Added\n", "### Added\n\n- p ([#5](u))\n- s ([#6](u))")
    code, out = run_main(repo, changelog, capsys, "--check-changelog")
    assert code == 0
    assert "3 changes since" in out


def test_a_release_tagged_off_this_branch_still_starts_the_count(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """After the cutover the tag sits on main's merge commit, which develop never contains."""
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    commit(path, "feat(record): the record (#2)")
    git(path, "tag", "v0.0.1")
    git(path, "switch", "-q", "-c", "develop")
    for n in range(3, 8):
        commit(path, f"feat(dojo): feature (#{n})")
    git(path, "switch", "-q", "main")
    git(path, "merge", "-q", "--no-ff", "-m", "release: 2026-12-06 (#8)", "develop")
    git(path, "tag", "v0.1.0")
    git(path, "switch", "-q", "develop")
    commit(path, "feat(dojo): after the release (#9)")
    code, out = run_main(path, "## [Unreleased]\n\n- x ([#9](u))\n", capsys, "--check-changelog")
    assert code == 0
    assert "last release: v0.1.0; 1 changes since" in out


def test_an_inherited_git_dir_does_not_redirect_the_count(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    other = tmp_path / "other"
    other.mkdir()
    git(other, "init", "-q")
    commit(other, "feat(x): elsewhere (#99)")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    path = repo.parent / "CHANGELOG.md"
    path.write_text(CHANGELOG, encoding="utf-8")
    assert main(["--repo", str(repo), "--changelog", str(path)]) == 0
    assert "last release: v0.10.0; 2 changes since" in capsys.readouterr().out


def test_a_shorter_fence_inside_a_longer_one_does_not_close_it() -> None:
    quoted = "````md\n```\n## [Unreleased]\n```\n````\n"
    text = f"## [Unreleased]\n\n## [0.1.0] - 2026-12-01\n\n{quoted}- x ([#7](u))\n"
    assert unreleased_refs(text, (0, 1, 0), "v") == set()
