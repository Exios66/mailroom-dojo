"""The promotion path check (ADR-0021): which branch a pull request into main or staging may come from."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from check_promotion_path import (
    PullRequest,
    _from_circleci,
    main,
    pipeline_active,
    problems,
    read_pull_request,
)

REPO = "example-owner/mailroom-dojo"
FORK = "someone/mailroom-dojo"

# (base, head, labels, head_repo, active, allowed)
CASES = [
    ("main", "staging", (), REPO, True, True),
    ("main", "develop", (), REPO, True, False),
    ("main", "claude/feature", (), REPO, True, False),
    ("main", "claude/feature", ("hotfix",), REPO, True, True),
    ("main", "claude/feature", ("bug",), REPO, True, False),
    ("main", "staging", (), FORK, True, False),
    ("staging", "develop", (), REPO, True, True),
    ("staging", "main", (), REPO, True, True),
    ("staging", "claude/feature", (), REPO, True, False),
    ("staging", "claude/feature", ("hotfix",), REPO, True, False),
    ("staging", "develop", (), FORK, True, False),
    ("develop", "claude/feature", (), FORK, True, True),
    ("develop", "main", (), REPO, True, True),
    ("claude/base", "claude/stacked", (), REPO, True, True),
    ("main", "claude/feature", (), REPO, False, True),
]


def case_id(case: tuple[str, str, tuple[str, ...], str, bool, bool]) -> str:
    base, head, labels, head_repo, active, _ = case
    extras = [*labels, *(["fork"] if head_repo == FORK else []), *([] if active else ["precutover"])]
    return f"{head}->{base}" + "".join(f"-{x}" for x in extras)


@pytest.mark.parametrize(
    ("base", "head", "labels", "head_repo", "active", "allowed"),
    CASES,
    ids=[case_id(c) for c in CASES],
)
def test_promotion_path_allows_only_the_documented_heads(
    base: str, head: str, labels: tuple[str, ...], head_repo: str, active: bool, allowed: bool
) -> None:
    pr = PullRequest(base, head, frozenset(labels), REPO, head_repo)
    assert (problems(pr, active=active) == []) is allowed


def api_json(base: str, head: str, labels: list[str], head_repo: str = REPO) -> dict[str, object]:
    return {
        "base": {"ref": base, "repo": {"full_name": REPO}},
        "head": {"ref": head, "repo": {"full_name": head_repo}},
        "labels": [{"name": n} for n in labels],
    }


def test_reads_base_head_labels_and_repositories_from_the_api_json() -> None:
    pr = read_pull_request(api_json("main", "staging", ["hotfix"], FORK))
    assert pr == PullRequest("main", "staging", frozenset({"hotfix"}), REPO, FORK)


def test_a_deleted_fork_reads_as_a_foreign_head_not_as_this_repository() -> None:
    data = api_json("main", "staging", [])
    data["head"] = {"ref": "staging", "repo": None}
    assert problems(read_pull_request(data), active=True) != []


def _side(ref: object, repo: object = None) -> dict[str, object]:
    return {"ref": ref, "repo": repo if repo is not None else {"full_name": REPO}}


# Regression (audit of #63): empty sides, null or empty refs and odd label shapes read as an
# allowed promotion (or raised TypeError) instead of failing closed.
MALFORMED: list[tuple[str, object]] = [
    ("list", []),
    ("str-base", {"base": "main"}),
    ("no-head", {"base": {}, "head": None}),
    ("empty-sides", {"base": {}, "head": {}, "labels": []}),
    ("null-refs", {"base": {"ref": None}, "head": {"ref": None}, "labels": []}),
    ("empty-ref", {"base": _side(""), "head": _side("staging"), "labels": []}),
    ("int-ref", {"base": _side("main"), "head": _side(7), "labels": []}),
    ("int-labels", {"base": _side("main"), "head": _side("staging"), "labels": 7}),
    ("label-not-object", {"base": _side("main"), "head": _side("claude/x"), "labels": ["hotfix"]}),
    ("label-without-name", {"base": _side("main"), "head": _side("claude/x"), "labels": [{}]}),
    ("repo-not-object", {"base": _side("main", "x"), "head": _side("staging"), "labels": []}),
    ("repo-empty-name", {"base": _side("main", {"full_name": ""}), "head": _side("staging"), "labels": []}),
    ("blank-ref", {"base": _side(" "), "head": _side("staging"), "labels": []}),
    ("padded-ref", {"base": _side(" main"), "head": _side("claude/x"), "labels": []}),
]


@pytest.mark.parametrize("data", [d for _, d in MALFORMED], ids=[i for i, _ in MALFORMED])
def test_malformed_api_json_is_refused(data: object) -> None:
    with pytest.raises(ValueError):
        read_pull_request(data)


@pytest.mark.parametrize("labels", [None, "absent"], ids=["null", "absent"])
def test_labels_absent_or_null_read_as_none(labels: object) -> None:
    data = api_json("main", "staging", [])
    if labels == "absent":
        del data["labels"]
    else:
        data["labels"] = labels
    assert read_pull_request(data).labels == frozenset()


def test_a_truncated_api_response_is_an_unreadable_pull_request() -> None:
    """Regression (review of #63): http.client errors are not OSError, so a truncated response
    escaped as a traceback (exit 1, 'breaks the path') instead of an unreadable pull request."""
    import http.client

    def truncated(url: str) -> object:
        raise http.client.IncompleteRead(b"")

    assert run_circleci({"CIRCLE_PULL_REQUEST": PR_URL, "GITHUB_TOKEN": "t"}, truncated)[0] == 2
    assert run_circleci({"CIRCLE_PULL_REQUEST": PR_URL}, truncated)[0] == 0


def test_malformed_metadata_fails_the_build_when_a_token_is_set() -> None:
    """Regression (audit of #63): with the pipeline active and a token set, a pull request
    whose sides are empty exited 0 as 'ok ( -> )'; it is now an unreadable pull request."""
    malformed: dict[str, object] = {"base": {}, "head": {}, "labels": []}
    status, lines = run_circleci({"CIRCLE_PULL_REQUEST": PR_URL, "GITHUB_TOKEN": "t"}, lambda url: malformed)
    assert status == 2
    assert not any(line.startswith("ok:") for line in lines)


def test_pipeline_is_active_only_when_ls_remote_lists_exactly_develop() -> None:
    assert pipeline_active(lambda cmd: "abc123\trefs/heads/develop\n") is True
    assert pipeline_active(lambda cmd: "") is False
    # Regression: ls-remote matches by tail, so feature/develop must not start the pipeline.
    assert pipeline_active(lambda cmd: "abc123\trefs/heads/feature/develop\n") is False


def run_circleci(
    env: dict[str, str], fetch: Callable[[str], object], active: Callable[[], bool] = lambda: True
) -> tuple[int, list[str]]:
    lines: list[str] = []
    return _from_circleci(env, fetch, active, lines.append), lines


PR_URL = f"https://github.com/{REPO}/pull/7"


def test_circleci_mode_fails_a_feature_branch_into_main_and_reads_the_right_api_url() -> None:
    seen: list[str] = []

    def fetch(url: str) -> object:
        seen.append(url)
        return api_json("main", "claude/feature", [])

    status, lines = run_circleci({"CIRCLE_PULL_REQUEST": PR_URL}, fetch)
    assert status == 1
    assert seen == [f"https://api.github.com/repos/{REPO}/pulls/7"]
    assert lines[0].startswith("error:")


def test_circleci_mode_checks_every_listed_pull_request() -> None:
    other = f"https://github.com/{REPO}/pull/8"
    replies = {"7": api_json("main", "staging", []), "8": api_json("staging", "claude/x", [])}
    status, _ = run_circleci(
        {"CIRCLE_PULL_REQUESTS": f"{PR_URL}, {other}", "CIRCLE_PULL_REQUEST": PR_URL},
        lambda url: replies[url.rsplit("/", 1)[1]],
    )
    assert status == 1


def test_an_empty_pull_requests_list_falls_back_to_the_single_pull_request() -> None:
    env = {"CIRCLE_PULL_REQUESTS": "", "CIRCLE_PULL_REQUEST": PR_URL}
    assert run_circleci(env, lambda url: api_json("main", "claude/feature", []))[0] == 1


def test_circleci_mode_passes_everything_before_the_cutover() -> None:
    status, lines = run_circleci(
        {"CIRCLE_PULL_REQUEST": PR_URL}, lambda url: api_json("main", "x", []), lambda: False
    )
    assert (status, lines[0].startswith("note:")) == (0, True)


def test_circleci_mode_with_no_pull_request_checks_nothing() -> None:
    assert run_circleci({}, lambda url: pytest.fail("fetched without a pull request"))[0] == 0


def raise_os_error(url: str) -> object:
    raise OSError("unreachable")


def test_an_unreadable_pull_request_fails_only_when_a_token_is_set() -> None:
    assert run_circleci({"CIRCLE_PULL_REQUEST": PR_URL, "GITHUB_TOKEN": "t"}, raise_os_error)[0] == 2
    status, lines = run_circleci({"CIRCLE_PULL_REQUEST": PR_URL}, raise_os_error)
    assert (status, lines[0].startswith("warning:")) == (0, True)


def test_a_remote_that_cannot_be_listed_is_a_failed_check_not_a_pass() -> None:
    def broken() -> bool:
        raise OSError("git ls-remote exited 128")

    assert run_circleci({"CIRCLE_PULL_REQUEST": PR_URL}, lambda url: {}, broken)[0] == 2


def test_a_promotion_with_no_repository_names_is_refused_not_trusted() -> None:
    # Regression: empty base and head repositories compared equal, so a fork's staging passed.
    assert problems(PullRequest("main", "staging"), active=True) != []
    assert main(["--base", "main", "--head", "staging", "--pipeline-active"]) == 1


def test_command_line_exit_codes() -> None:
    repos = ["--base-repo", REPO, "--head-repo", REPO]
    assert main(["--base", "main", "--head", "staging", *repos, "--pipeline-active"]) == 0
    assert main(["--base", "main", "--head", "develop", "--pipeline-active"]) == 1
    assert main(["--base", "main", "--head", "develop"]) == 0
