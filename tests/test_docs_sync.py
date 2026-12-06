"""The docs-sync check (scripts/docs_sync.py): the wiki, the changelog and repeated facts in step."""

from __future__ import annotations

import dataclasses
import json
import os
import subprocess
from pathlib import Path

import pytest

from docs_sync import (
    CLAIMS,
    POLICY,
    ROOT,
    Claim,
    OpenPr,
    Report,
    SyncError,
    check_changelog_coverage,
    check_changelog_format,
    check_claims,
    check_wiki_ingest,
    check_wiki_wip,
    cut_release,
    load_claims,
    main,
)
from suggest_release import Policy, load_policy

URL = "https://example.invalid/r"


@pytest.fixture(scope="module")
def policy() -> Policy:
    return dataclasses.replace(load_policy(ROOT / POLICY), repository_url=URL)


# --- the committed tree: what CI holds every pull request to ------------------------------


def test_the_committed_docs_state_every_claim_as_its_source_does() -> None:
    """Guards the facts in config/docs-sync/claims.json: a bump in one file fails until all agree."""
    assert check_claims(ROOT, load_claims(ROOT / CLAIMS), fix=False) == []


def test_the_committed_changelog_is_well_formed() -> None:
    """Sections newest first and link references in step. A ``#PR`` placeholder is allowed here:
    a branch carries one until its PR has a number (pr-flow step 2); make docs-sync reports it."""
    found = check_changelog_format(ROOT, load_policy(ROOT / POLICY), fix=False, pr=None)
    assert [f.message for f in found if "#PR" not in f.message] == []


# --- claims ------------------------------------------------------------------------------


def write_claims(
    root: Path, mentions: list[dict[str, str]], source: str = "^version: (\\d+)$"
) -> list[Claim]:
    (root / "src.yaml").write_text("version: 5\n", encoding="utf-8")
    path = root / "claims.json"
    path.write_text(
        json.dumps({
            "schema": "mailroom.docs-sync-claims/v1",
            "claims": [{"id": "table-version", "what": "x", "source": {"path": "src.yaml", "pattern": source},
                        "mentions": mentions}],
        }),
        encoding="utf-8",
    )  # fmt: skip
    return load_claims(path)


def test_a_stale_mention_is_found_and_fix_rewrites_it_to_the_source(tmp_path: Path) -> None:
    (tmp_path / "doc.md").write_text("Table version 4 here; table version 5 there.\n", encoding="utf-8")
    claims = write_claims(tmp_path, [{"path": "doc.md", "pattern": "[Tt]able version (\\d+)"}])
    found = check_claims(tmp_path, claims, fix=False)
    assert [f.message for f in found] == ["table-version: doc.md says 4, src.yaml says 5"]
    assert check_claims(tmp_path, claims, fix=True)[0].fixed
    assert (tmp_path / "doc.md").read_text(
        encoding="utf-8"
    ) == "Table version 5 here; table version 5 there.\n"
    assert check_claims(tmp_path, claims, fix=False) == []


def test_a_reworded_mention_is_a_finding_not_a_silent_pass(tmp_path: Path) -> None:
    (tmp_path / "doc.md").write_text("The table is at v5.\n", encoding="utf-8")
    claims = write_claims(tmp_path, [{"path": "doc.md", "pattern": "table version (\\d+)"}])
    (finding,) = check_claims(tmp_path, claims, fix=True)
    assert "pattern lost" in finding.message and not finding.fixed


def test_a_source_that_matches_twice_is_refused_not_guessed(tmp_path: Path) -> None:
    (tmp_path / "doc.md").write_text("version: 5\n", encoding="utf-8")
    claims = write_claims(tmp_path, [{"path": "doc.md", "pattern": "^version: (\\d+)$"}], source="(\\w+)")
    (finding,) = check_claims(tmp_path, claims, fix=False)
    assert "matches 2 times" in finding.message


@pytest.mark.parametrize(
    "mention",
    [
        {"path": "doc.md", "pattern": "no group"},
        {"path": "doc.md", "pattern": "(two) (groups)"},
        {"path": "doc.md"},
        {"path": "doc.md", "pattern": "(unclosed"},
    ],
    ids=["no-group", "two-groups", "no-pattern", "bad-regex"],
)
def test_the_registry_refuses_a_pattern_without_exactly_one_value_group(
    tmp_path: Path, mention: dict[str, str]
) -> None:
    with pytest.raises(SyncError):
        write_claims(tmp_path, [mention])


# --- the changelog -----------------------------------------------------------------------

CHANGELOG = f"""# Changelog

## [Unreleased]

### Fixed

- **ci:** A fix. ([#PR]({URL}/pull/PR))

## [0.1.0] - 2026-12-05

- **dojo:** Scoring. ([#4]({URL}/pull/4))

[Unreleased]: {URL}/compare/v0.0.9...HEAD
"""


def test_format_rebuilds_the_links_and_fills_placeholders_only_with_a_pr_number(
    tmp_path: Path, policy: Policy
) -> None:
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")
    found = check_changelog_format(tmp_path, policy, fix=True, pr=None)
    assert [(f.message[:24], f.fixed) for f in found] == [
        ("the link references at t", True),
        ("1 line(s) under [Unrelea", False),
    ]
    check_changelog_format(tmp_path, policy, fix=True, pr=12)
    text = (tmp_path / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"([#12]({URL}/pull/12))" in text
    assert text.endswith(f"[Unreleased]: {URL}/compare/v0.1.0...HEAD\n[0.1.0]: {URL}/releases/tag/v0.1.0\n")
    assert check_changelog_format(tmp_path, policy, fix=False, pr=None) == []


def git(repo: Path, *args: str) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    who = {"NAME": "t", "EMAIL": "t@example.invalid"}
    env.update({f"GIT_{role}_{k}": v for role in ("AUTHOR", "COMMITTER") for k, v in who.items()})
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True)


def commit(repo: Path, subject: str, rel: str = "notes.txt", text: str | None = None) -> None:
    target = repo / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    previous = target.read_text(encoding="utf-8") if target.exists() else ""
    target.write_text(text if text is not None else previous + subject + "\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", subject)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    commit(path, "feat(dojo): scoring (#4)")
    git(path, "tag", "v0.1.0")
    return path


def test_coverage_adds_a_draft_line_under_its_group_for_a_merged_pr_the_changelog_misses(
    repo: Path, policy: Policy
) -> None:
    (repo / "CHANGELOG.md").write_text(CHANGELOG.replace("#PR", "#5").replace("/PR", "/5"), encoding="utf-8")
    commit(repo, "fix(ci): a fix (#5)")
    commit(repo, "feat(labels): the label rules (#6)")
    report = Report()
    found = check_changelog_coverage(repo, policy, fix=True, report=report)
    assert [f.message.split(" ")[0] for f in found] == ["#6"]
    text = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"### Added\n\n- **labels:** The label rules. ([#6]({URL}/pull/6))\n\n### Fixed" in text
    assert check_changelog_coverage(repo, policy, fix=False, report=Report()) == []


def test_cut_release_moves_unreleased_under_the_version_and_refuses_an_older_one(
    tmp_path: Path, policy: Policy
) -> None:
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")
    text = cut_release(tmp_path, policy, "0.2.0", "The second release.", "2026-12-06")
    assert "## [Unreleased]\n\n## [0.2.0] - 2026-12-06\n\nThe second release.\n\n### Fixed\n" in text
    assert text.endswith(
        f"[Unreleased]: {URL}/compare/v0.2.0...HEAD\n[0.2.0]: {URL}/releases/tag/v0.2.0\n"
        f"[0.1.0]: {URL}/releases/tag/v0.1.0\n"
    )
    for version, summary in (("0.1.0", "x"), ("0.2.0", " "), ("v0.2", "x")):
        with pytest.raises(SyncError):
            cut_release(tmp_path, policy, version, summary, "2026-12-06")


# --- the wiki ----------------------------------------------------------------------------

WIP = """# Work in progress

## Open pull requests

| PR | Branch (head) | What it holds | Waits on |
|:--|:--|:--|:--|
| #7 (this refresh) | `b` (`abc1234`) | x | y |
| #4 | `a` | x | y |
| #9 | `c` (`def5678`, draft) | x | y |

## Branches with no pull request yet
"""


def test_wip_rows_are_checked_against_main_and_against_the_open_list(repo: Path) -> None:
    (repo / "knowledge/synthesis").mkdir(parents=True)
    (repo / "knowledge/synthesis/syn-work-in-progress.md").write_text(WIP, encoding="utf-8")
    offline = [f.message for f in check_wiki_wip(repo, "main", None)]
    assert len(offline) == 1 and offline[0].startswith("#4 has a row but merged into main")
    online = [f.message for f in check_wiki_wip(repo, "main", [OpenPr(7, "abc1234ff"), OpenPr(8, "0" * 40)])]
    assert online[1:] == ["#8 is open but has no row", "#9 has a row but is not open (closed unmerged?)"]
    moved = [f.message for f in check_wiki_wip(repo, "main", [OpenPr(7, "fff0000"), OpenPr(9, "def5678")])]
    assert moved[1:] == ["#7's row names abc1234; GitHub's head is fff0000"]


def test_the_ingest_is_stale_only_when_main_changed_outside_the_wiki(repo: Path) -> None:
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True
    ).stdout.strip()
    log = f"# Log\n\n## [2026-12-06] ingest | main\n\n- Ref `main` at `{sha[:7]}` (then `make wiki`).\n"
    commit(repo, "docs(wiki): ingest", rel="knowledge/_meta/log.md", text=log)
    assert check_wiki_ingest(repo, "main") == []
    commit(repo, "docs: a plan (#8)", rel="docs/plan.md")
    (finding,) = check_wiki_ingest(repo, "main")
    assert "2 commit(s) since change 1 file(s) outside knowledge/" in finding.message


def test_main_exits_one_on_drift_two_on_a_broken_input_and_zero_in_sync(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / "config/release").mkdir(parents=True)
    (repo / "config/release/policy.json").write_text(
        (ROOT / POLICY).read_text(encoding="utf-8"), encoding="utf-8"
    )
    (repo / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")
    assert main(["--root", str(repo), "--only", "changelog-format"]) == 1
    assert main(["--root", str(repo), "--only", "changelog-format", "--fix", "--pr", "3"]) == 0
    assert main(["--root", str(repo), "--only", "changelog-format"]) == 0
    assert main(["--root", str(repo), "--only", "claims"]) == 2  # no claims file there
    assert "error: cannot read" in capsys.readouterr().err
