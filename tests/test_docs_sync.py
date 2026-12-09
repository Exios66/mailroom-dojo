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
    fetch_open_prs,
    load_claims,
    main,
    merged_prs,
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
        {"path": "../outside.md", "pattern": "(x)"},
        {"path": "/etc/outside.md", "pattern": "(x)"},
    ],
    ids=["no-group", "two-groups", "no-pattern", "bad-regex", "parent-path", "absolute-path"],
)
def test_the_registry_refuses_a_mention_without_one_value_group_or_inside_the_root(
    tmp_path: Path, mention: dict[str, str]
) -> None:
    with pytest.raises(SyncError):
        write_claims(tmp_path, [mention])


@pytest.mark.parametrize("cid", ["Table_Version", "dup"], ids=["not-kebab", "duplicate"])
def test_the_registry_refuses_a_bad_or_repeated_claim_id(tmp_path: Path, cid: str) -> None:
    one = {
        "id": cid,
        "what": "x",
        "source": {"path": "a", "pattern": "(x)"},
        "mentions": [{"path": "b", "pattern": "(x)"}],
    }
    claims = [one, dict(one)] if cid == "dup" else [one]
    path = tmp_path / "claims.json"
    path.write_text(
        json.dumps({"schema": "mailroom.docs-sync-claims/v1", "claims": claims}), encoding="utf-8"
    )
    with pytest.raises(SyncError, match="kebab-case|duplicate"):
        load_claims(path)  # fmt: skip


# --- the changelog -----------------------------------------------------------------------

CHANGELOG = f"""# Changelog

## [Unreleased]

### Fixed

- **ci:** A fix. ([#PR]({URL}/pull/PR))

## [0.1.0] - 2026-12-05

- **dojo:** Scoring. ([#4]({URL}/pull/4))

[Unreleased]: {URL}/compare/v0.0.9...HEAD
"""


FILLED = CHANGELOG.replace("#PR", "#5").replace("/PR", "/5")
LINKS = f"[Unreleased]: {URL}/compare/v0.1.0...HEAD\n[0.1.0]: {URL}/releases/tag/v0.1.0\n"


BODY = FILLED.split("[Unreleased]: ")[0]
OLDER = "## [0.0.1] - 2026-12-01\n\n- x.\n\n"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            BODY.replace("## [0.1.0]", OLDER + "## [0.1.0]")
            + LINKS.replace("v0.1.0\n", f"v0.1.0\n[0.0.1]: {URL}/releases/tag/v0.0.1\n"),
            ["version sections are not newest first", "the link references at the bottom"],
        ),
        (BODY.replace("## [Unreleased]", "## Next") + LINKS, ["no ## [Unreleased] section"]),
        (BODY + LINKS.replace("v0.1.0...HEAD", "v0.0.9...HEAD"), ["the link references at the bottom"]),
        (
            BODY.replace("Scoring. ([#4]", "Scoring. ([#PR]") + LINKS,
            ["1 line(s) in a released section carry"],
        ),
        (BODY + LINKS, []),
    ],
    ids=["out-of-order", "no-unreleased", "stale-links", "released-placeholder", "in-step"],
)
def test_format_names_each_malformed_changelog(
    tmp_path: Path, policy: Policy, text: str, expected: list[str]
) -> None:
    (tmp_path / "CHANGELOG.md").write_text(text, encoding="utf-8")
    messages = [f.message for f in check_changelog_format(tmp_path, policy, fix=False, pr=None)]
    assert len(messages) == len(expected), messages
    assert all(m.startswith(x) for m, x in zip(messages, expected, strict=True)), messages  # fmt: skip


def test_a_fenced_example_is_not_a_section_a_link_or_a_placeholder(tmp_path: Path, policy: Policy) -> None:
    """Regression (pre-PR review): a fenced heading became a version and --fix linked a missing tag."""
    example = "```text\n## [9.9.9] - 2027-01-01\n- ([#PR](x/pull/PR))\n[9.9.9]: x\n```\n\n"
    text = FILLED.split("[Unreleased]: ")[0].replace("### Fixed\n", example + "### Fixed\n") + LINKS
    (tmp_path / "CHANGELOG.md").write_text(text, encoding="utf-8")
    assert check_changelog_format(tmp_path, policy, fix=True, pr=None) == []
    assert (tmp_path / "CHANGELOG.md").read_text(encoding="utf-8") == text


def git(repo: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    who = {"NAME": "t", "EMAIL": "t@example.invalid"}
    env.update({f"GIT_{role}_{k}": v for role in ("AUTHOR", "COMMITTER") for k, v in who.items()})
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    return subprocess.run(
        ["git", *args], cwd=repo, env=env, check=True, capture_output=True, text=True
    ).stdout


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


def test_pr_fills_only_this_branchs_placeholders_and_the_links_are_rebuilt(
    repo: Path, policy: Policy
) -> None:
    """Regression (Bugbot on #108): --pr gave every placeholder under [Unreleased] this PR's number,
    including one an earlier pull request had left on main."""
    commit(repo, "docs: changelog", rel="CHANGELOG.md", text=CHANGELOG)  # main holds one placeholder
    mine = "- **docs:** Mine. ([#PR]({URL}/pull/PR))\n".replace("{URL}", URL)
    (repo / "CHANGELOG.md").write_text(
        CHANGELOG.replace("### Fixed\n\n", "### Fixed\n\n" + mine), encoding="utf-8"
    )
    found = check_changelog_format(repo, policy, fix=True, pr=12, main="main")
    assert [(f.message[:30], f.fixed) for f in found] == [
        ("the link references at the bot", True),
        ("1 line(s) this branch added un", True),
        ("1 line(s) under [Unreleased] s", False),
    ]
    text = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"Mine. ([#12]({URL}/pull/12))" in text and f"A fix. ([#PR]({URL}/pull/PR))" in text
    assert text.endswith(LINKS)
    assert "already on main" in found[2].message  # fmt: skip


_OTHER = f"- **x:** Other. ([#5]({URL}/pull/5))\n"
_FIX = f"- **ci:** A fix. ([#PR]({URL}/pull/PR))\n"
_MINE = f"- **docs:** Mine. ([#PR]({URL}/pull/PR))\n"
_LINK_ONLY = f"  ([#PR]({URL}/pull/PR))\n"
_WRAPPED_FIX = "- **ci:** A fix that wraps\n" + _LINK_ONLY
_WRAPPED_MINE = "- **docs:** Mine, wrapped too\n" + _LINK_ONLY
_TWO_GROUPS = CHANGELOG.replace("### Fixed\n\n", f"### Added\n\n{_OTHER}\n### Fixed\n\n")


_WRAPPED = _TWO_GROUPS.replace(_FIX, _WRAPPED_FIX)
_UNSURE = "could not tell which this branch added"


@pytest.mark.parametrize(
    ("base", "branch", "numbered", "message"),
    [
        pytest.param(_TWO_GROUPS, _TWO_GROUPS.replace("A fix.", "A better fix."), [], _UNSURE, id="reworded"),
        pytest.param(
            _TWO_GROUPS,
            _TWO_GROUPS.replace(_FIX, "").replace(_OTHER, _OTHER + _FIX),
            [],
            "already on main",
            id="moved",
        ),
        pytest.param(
            _TWO_GROUPS,
            _TWO_GROUPS.replace(_FIX, _MINE).replace(_OTHER, _OTHER + _FIX),
            ["Mine."],
            "already on main",
            id="moved-beside-mine",
        ),
        pytest.param(
            _TWO_GROUPS,
            "Note\u2028above.\n" + _TWO_GROUPS.replace(_FIX, _MINE).replace(_OTHER, _OTHER + _FIX),
            ["Mine."],
            "already on main",
            id="moved-beside-mine-under-a-line-separator",
        ),
        pytest.param(
            _TWO_GROUPS,
            _TWO_GROUPS.replace(_FIX, _MINE + _FIX.replace("A fix.", "A better fix.")),
            [],
            _UNSURE,
            id="reworded-beside-mine",
        ),
        pytest.param(_TWO_GROUPS, _TWO_GROUPS.replace(_FIX, _MINE), [], _UNSURE, id="deleted-beside-mine"),
        pytest.param(
            _WRAPPED,
            _WRAPPED.replace(_WRAPPED_FIX, "").replace(_OTHER, _WRAPPED_MINE + _OTHER + _WRAPPED_FIX),
            [],
            _UNSURE,
            id="moved-below-mine-with-the-same-wrapped-link-line",
        ),
        pytest.param(
            _TWO_GROUPS,
            _TWO_GROUPS.replace(_FIX, _MINE + _FIX.replace("#PR", "#7").replace("/PR", "/7")),
            ["Mine."],
            None,
            id="filled-by-hand-beside-mine",
        ),
        pytest.param(
            _TWO_GROUPS,
            _TWO_GROUPS.replace(_OTHER, _MINE + _OTHER.replace("Other.", "Other, reworded.")),
            ["Mine."],
            "already on main",
            id="numbered-line-reworded-beside-mine",
        ),
    ],
)
def test_a_placeholder_line_from_main_is_never_given_this_prs_number(
    repo: Path, policy: Policy, base: str, branch: str, numbered: list[str], message: str | None
) -> None:
    """Regression (CodeRabbit and the pre-PR reviews, after #108): a line main left with #PR that
    the branch reworded or moved looked added, so --pr N gave it this PR's number. Lines main
    lost that cannot be accounted for make the branch's own lines unsure, never main's; a line
    filled by hand, or a reworded numbered line, still lets the branch's own line be filled."""
    commit(repo, "docs: changelog", rel="CHANGELOG.md", text=base)
    (repo / "CHANGELOG.md").write_text(branch, encoding="utf-8")
    found = check_changelog_format(repo, policy, fix=True, pr=12, main="main")
    text = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    lines = text.split("\n")
    entries = [lines[i] if ":** " in lines[i] else lines[i - 1] for i, x in enumerate(lines) if "[#12]" in x]
    assert sorted(e.split(":** ")[1].split(" ([#")[0] for e in entries) == numbered
    left = [f.message for f in found if not f.fixed and "#PR" in f.message]
    assert left == [] if message is None else len(left) == 1 and message in left[0]


def test_a_draft_line_never_lands_inside_a_fenced_example(repo: Path, policy: Policy) -> None:
    """Regression (Bugbot on #108): a fenced "### Added" under [Unreleased] took the draft line."""
    example = "```text\n### Added\n\nexample\n```\n\n"
    (repo / "CHANGELOG.md").write_text(
        FILLED.replace("### Fixed\n", example + "### Fixed\n"), encoding="utf-8"
    )
    commit(repo, "feat(labels): the label rules (#6)")
    check_changelog_coverage(repo, policy, fix=True, report=Report())
    text = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    assert text.index("```text") < text.index("```\n\n### Added\n\n- **labels:**")
    assert check_changelog_coverage(repo, policy, fix=False, report=Report()) == []  # fmt: skip


def test_coverage_adds_a_draft_line_under_its_group_for_a_merged_pr_the_changelog_misses(
    repo: Path, policy: Policy
) -> None:
    (repo / "CHANGELOG.md").write_text(CHANGELOG.replace("#PR", "#5").replace("/PR", "/5"), encoding="utf-8")
    commit(repo, "fix(ci): a fix (#5)")
    commit(repo, "feat(labels): the label rules (#6)")
    commit(repo, "feat(record)!: a new chain format (#7)")
    report = Report()
    found = check_changelog_coverage(repo, policy, fix=True, report=report)
    assert [f.message.split(" ")[0] for f in found] == ["#6", "#7"]
    text = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"### Added\n\n- **labels:** The label rules. ([#6]({URL}/pull/6))\n\n### Changed" in text
    assert "### Changed\n\n- **Breaking.** **record:** A new chain format." in text
    # Keep a Changelog's group order
    assert text.index("### Added") < text.index("### Changed") < text.index("### Fixed")
    assert [n.split(":")[0] for n in report.notices] == ["RELEASE SUGGESTED"]  # a breaking change
    assert check_changelog_coverage(repo, policy, fix=False, report=Report()) == []


def test_cut_release_moves_unreleased_under_the_version_and_refuses_an_older_one(
    tmp_path: Path, policy: Policy
) -> None:
    (tmp_path / "CHANGELOG.md").write_text(FILLED, encoding="utf-8")
    text = cut_release(tmp_path, policy, "0.2.0", "The second release.", "2026-12-06")
    assert "## [Unreleased]\n\n## [0.2.0] - 2026-12-06\n\nThe second release.\n\n### Fixed\n" in text
    assert text.endswith(
        f"[Unreleased]: {URL}/compare/v0.2.0...HEAD\n[0.2.0]: {URL}/releases/tag/v0.2.0\n"
        f"[0.1.0]: {URL}/releases/tag/v0.1.0\n"
    )
    refusals = [
        ("0.1.0", "x", "2026-12-06", "not newer"),
        ("0.2.0", " ", "2026-12-06", "summary"),
        ("v0.2", "x", "2026-12-06", "not a version"),
        ("0.2.0", "x", "2026-13-45", "not a date"),
    ]
    for version, summary, date, why in refusals:
        with pytest.raises(SyncError, match=why):
            cut_release(tmp_path, policy, version, summary, date)
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")  # fmt: skip
    with pytest.raises(SyncError, match="placeholder"):
        cut_release(tmp_path, policy, "0.2.0", "x", "2026-12-06")
    (tmp_path / "CHANGELOG.md").write_text(
        FILLED.replace("- **ci:** A fix. ([#5]", "([#5]").replace("### Fixed\n\n", ""), encoding="utf-8"
    )
    with pytest.raises(SyncError, match="no lines"):
        cut_release(tmp_path, policy, "0.2.0", "x", "2026-12-06")  # fmt: skip
    (tmp_path / "CHANGELOG.md").write_text(  # regression (CodeRabbit on #108): a fenced bullet only
        FILLED.replace(f"- **ci:** A fix. ([#5]({URL}/pull/5))", "```text\n- **ci:** An example.\n```"),
        encoding="utf-8",
    )
    with pytest.raises(SyncError, match="no lines"):
        cut_release(tmp_path, policy, "0.2.0", "x", "2026-12-06")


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


def test_an_open_pr_whose_row_names_no_head_is_a_notice_not_a_silent_pass(repo: Path) -> None:
    """Regression (CodeRabbit on #108): a row with no head for an open PR passed with no word."""
    (repo / "knowledge/synthesis").mkdir(parents=True)
    page = WIP.replace("| #4 | `a` |", "| #10 | `a` |")
    (repo / "knowledge/synthesis/syn-work-in-progress.md").write_text(page, encoding="utf-8")
    notices: list[str] = []
    listed = [OpenPr(7, "abc1234"), OpenPr(9, "def5678"), OpenPr(10, "1234567")]
    assert check_wiki_wip(repo, "main", listed, notices) == []
    assert notices == ["#10's row names no head, so its head was not compared"]


def test_github_lists_every_page_of_open_prs(
    tmp_path: Path, policy: Policy, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression (CodeRabbit on #108): one page of 100 dropped every later open PR."""
    first = [{"number": n, "head": {"sha": f"{n:07x}"}} for n in range(1, 101)]
    (tmp_path / "1.json").write_text(json.dumps(first), encoding="utf-8")
    last = [{"number": 101, "head": {"sha": "abcdef0"}}]
    (tmp_path / "2.json").write_text(json.dumps(last), encoding="utf-8")
    gh = tmp_path / "gh"
    gh.write_text(
        '#!/bin/sh\ncase "$*" in\n'
        f'  *"&page=1") cat "{tmp_path}/1.json" ;;\n'
        f'  *"&page=2") cat "{tmp_path}/2.json" ;;\n'
        "  *) echo '[]' ;;\nesac\n",
        encoding="utf-8",
    )
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    assert [p.number for p in fetch_open_prs(policy)] == list(range(1, 102))


def test_open_prs_from_a_file_are_read_through_main_and_a_malformed_list_is_an_input_error(
    repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (repo / "config/release").mkdir(parents=True)
    (repo / "config/release/policy.json").write_text(
        (ROOT / POLICY).read_text(encoding="utf-8"), encoding="utf-8"
    )
    (repo / "knowledge/synthesis").mkdir(parents=True)
    (repo / "knowledge/synthesis/syn-work-in-progress.md").write_text(WIP, encoding="utf-8")
    listed = tmp_path / "open.json"
    args = ["--root", str(repo), "--main", "main", "--only", "wiki-wip", "--open-prs", str(listed)]
    good = [{"number": 7, "head": {"sha": "abc1234" + "0" * 33}}, {"number": 9, "head": {"sha": "def5678"}}]
    listed.write_text(json.dumps(good), encoding="utf-8")
    assert main(args) == 1  # only #4's merged row
    assert "#4 has a row but merged" in capsys.readouterr().out
    bad = [
        '{"number": 7}',
        '[{"number": true, "head": {"sha": "abc1234"}}]',
        '[{"number": 1e999, "head": {}}]',
        '[{"number": 7, "head": {"sha": null}}]',
        "[" * 100000,
        "{}",
    ]
    for raw in bad:
        listed.write_text(raw, encoding="utf-8")
        assert main(args) == 2, raw[:40]
    assert "error:" in capsys.readouterr().err  # fmt: skip


def test_git_runs_in_the_root_even_under_a_hook_that_sets_git_dir(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression (pre-PR review): an inherited GIT_DIR pointed the wiki checks at another repo."""
    monkeypatch.setenv("GIT_DIR", str(ROOT / ".git"))
    assert set(merged_prs(repo, "HEAD")) == {4}


def test_the_ingest_is_stale_only_when_main_changed_outside_the_wiki(repo: Path) -> None:
    sha = git(repo, "rev-parse", "HEAD").strip()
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
    assert (
        main(["--root", str(repo), "--main", "main", "--only", "changelog-format", "--fix", "--pr", "3"]) == 0
    )
    assert main(["--root", str(repo), "--only", "changelog-format"]) == 0
    assert main(["--root", str(repo), "--only", "claims"]) == 2  # no claims file there
    assert "error: cannot read" in capsys.readouterr().err
    for usage in (["--only", ","], ["--only", "wiki"], ["--fix", "--pr", "0"], ["--pr", "3"]):
        with pytest.raises(SystemExit) as exit_info:
            main(["--root", str(repo), *usage])
        assert exit_info.value.code == 2, usage


@pytest.mark.parametrize(
    ("mentions", "only"),
    [
        (["doc.md"], "claims,changelog-format"),  # a later check fails (no CHANGELOG.md)
        (["doc.md", "gone.md"], "claims"),  # a later mention of the same claim cannot be read
    ],
    ids=["later-check", "later-mention"],
)
def test_fixes_already_written_are_reported_when_a_later_check_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mentions: list[str], only: str
) -> None:
    """Regression (pre-PR review, then CodeRabbit on #108): --fix rewrote a mention, then exited 2
    without saying so."""
    (tmp_path / "doc.md").write_text("table version 4\n", encoding="utf-8")
    claims = write_claims(tmp_path, [{"path": m, "pattern": "table version (\\d+)"} for m in mentions])
    assert claims
    (tmp_path / "config/docs-sync").mkdir(parents=True)
    (tmp_path / "claims.json").rename(tmp_path / CLAIMS)
    (tmp_path / "config/release").mkdir(parents=True)
    (tmp_path / "config/release/policy.json").write_text(
        (ROOT / POLICY).read_text(encoding="utf-8"), encoding="utf-8"
    )
    assert main(["--root", str(tmp_path), "--fix", "--only", only]) == 2
    assert "fixed [claims] table-version: doc.md says 4" in capsys.readouterr().out  # fmt: skip
