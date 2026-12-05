"""Check that a pull request follows the development -> staging -> main promotion path.

ADR-0021 sets the path: work lands on ``develop``; ``develop`` is promoted to ``staging``
(the release candidate); ``staging`` is promoted to ``main`` (production). GitHub's branch
protection cannot say which branch a pull request may come from, so this check does.

Allowed, once the pipeline is active (the ``develop`` branch exists on the remote):

- into ``main``: from ``staging`` of this repository, or from any branch when the pull
  request carries the ``hotfix`` label (only the owner applies it);
- into ``staging``: from ``develop`` or ``main`` (a back-merge after a hotfix), of this
  repository;
- into any other base (``develop``, or a stacked pull request's base branch): anything.

Before the cutover (no ``develop`` on the remote) every pull request passes with a note,
so this check can merge before the owner creates the branches.

Run it two ways:

    python scripts/check_promotion_path.py --base main --head staging [--label hotfix] \
        --base-repo <owner>/<repo> --head-repo <owner>/<repo> [--pipeline-active]
    python scripts/check_promotion_path.py --from-circleci

``--from-circleci`` reads every pull request in ``CIRCLE_PULL_REQUESTS`` (or
``CIRCLE_PULL_REQUEST``) from the GitHub API, and decides whether the pipeline is active
with ``git ls-remote origin refs/heads/develop`` (the exact ref). Like the session-link guard, it sends
``GITHUB_TOKEN`` in a request header when set: with a token, a pull request that cannot be
read fails the check; without one, it only warns.

Exit status: 0 allowed (or nothing to check), 1 a pull request breaks the path, 2 a pull
request could not be read with ``GITHUB_TOKEN`` set, or the remote could not be listed.

Limit: CircleCI sees only the pull requests that exist when the build runs, and does not
rebuild when a PR is opened later (unless the project builds pull requests only), when its
base changes or when a label changes. Re-run the job after any of those, or run the
explicit form above locally and quote it (``.claude/rules/promotion-flow.md``).
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import subprocess
import sys
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass

__all__ = ["PullRequest", "main", "pipeline_active", "problems", "read_pull_request"]

DEVELOP = "develop"
STAGING = "staging"
MAIN = "main"
HOTFIX_LABEL = "hotfix"

# Which heads each protected base accepts. A head listed here must come from the base's
# own repository, so a fork's branch named "staging" is not a promotion.
_ALLOWED_HEADS: dict[str, frozenset[str]] = {
    MAIN: frozenset({STAGING}),
    STAGING: frozenset({DEVELOP, MAIN}),
}


@dataclass(frozen=True)
class PullRequest:
    """The parts of a pull request the promotion path depends on."""

    base: str
    head: str
    labels: frozenset[str] = frozenset()
    base_repo: str = ""
    head_repo: str = ""


def problems(pr: PullRequest, *, active: bool) -> list[str]:
    """Return why ``pr`` breaks the promotion path; an empty list means it is allowed."""
    if not active or pr.base not in _ALLOWED_HEADS:
        return []
    if pr.base == MAIN and HOTFIX_LABEL in pr.labels:
        return []
    allowed = _ALLOWED_HEADS[pr.base]
    if pr.head not in allowed:
        names = " or ".join(sorted(allowed))
        hint = f", or carry the '{HOTFIX_LABEL}' label (owner only)" if pr.base == MAIN else ""
        return [f"a pull request into '{pr.base}' must come from {names}{hint}; this one is from '{pr.head}'"]
    if not pr.base_repo or pr.head_repo != pr.base_repo:  # unknown repositories are not trusted
        return [f"only this repository's '{pr.head}', not a fork's, may be promoted into '{pr.base}'"]
    return []


def read_pull_request(data: object) -> PullRequest:
    """Build a :class:`PullRequest` from the GitHub API's JSON for one pull request.

    Fails closed: a shape the API does not give raises ``ValueError`` (an unreadable pull
    request), never a default that could pass the check. Each side needs a non-empty string
    ``ref``; its ``repo`` is an object with a non-empty string ``full_name``, or ``null`` (a
    deleted fork, read as an unknown repository); ``labels`` is a list of objects with a
    non-empty string ``name``, or absent.

    With ``GITHUB_TOKEN`` unset, the CircleCI path only warns about an unreadable pull request,
    so a malformed response fails the build only once the token is configured (ADR-0021).
    """
    if not isinstance(data, dict):
        raise ValueError("pull request JSON is not an object")
    base, head = data.get("base"), data.get("head")
    if not isinstance(base, dict) or not isinstance(head, dict):
        raise ValueError("pull request JSON has no base or head")

    def text(value: object, what: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"pull request JSON has no {what}")
        if value != value.strip():  # git refs and repository names never carry spaces
            raise ValueError(f"pull request JSON has a padded {what}")
        return value

    def repo_name(side: dict[str, object], which: str) -> str:
        repo = side.get("repo")
        if repo is None:
            return ""
        if not isinstance(repo, dict):
            raise ValueError(f"pull request JSON's {which} repository is not an object")
        return text(repo.get("full_name"), f"{which} repository name")

    labels = data.get("labels")
    if labels is None:
        labels = []
    if not isinstance(labels, list):
        raise ValueError("pull request JSON's labels are not a list")
    names: set[str] = set()
    for label in labels:
        if not isinstance(label, dict):
            raise ValueError("pull request JSON has a label that is not an object")
        names.add(text(label.get("name"), "label name"))
    return PullRequest(
        base=text(base.get("ref"), "base ref"),
        head=text(head.get("ref"), "head ref"),
        labels=frozenset(names),
        base_repo=repo_name(base, "base"),
        head_repo=repo_name(head, "head"),
    )


def pipeline_active(run: Callable[[list[str]], str] | None = None) -> bool:
    """True when ``develop`` exists on ``origin``; raises ``OSError`` if git cannot list it.

    ``git ls-remote`` matches a pattern by its tail, so the exact ref is asked for and
    checked: a branch such as ``feature/develop`` must not start the pipeline.
    """
    runner = run or _git_output
    ref = f"refs/heads/{DEVELOP}"
    listed = runner(["git", "ls-remote", "origin", ref])
    return any(line.split("\t")[-1].strip() == ref for line in listed.splitlines())


def _git_output(cmd: list[str]) -> str:
    done = subprocess.run(cmd, capture_output=True, text=True, check=False)  # noqa: S603
    if done.returncode != 0:
        raise OSError(f"{' '.join(cmd)} exited {done.returncode}")
    return done.stdout


def _fetch_json(url: str) -> object:
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json"})  # noqa: S310
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
        return json.load(response)


def _api_url(pr_url: str) -> str:
    path = pr_url.strip().removeprefix("https://github.com/").replace("/pull/", "/pulls/", 1)
    return f"https://api.github.com/repos/{path}"


def _from_circleci(
    env: dict[str, str],
    fetch: Callable[[str], object],
    active: Callable[[], bool],
    out: Callable[[str], None],
) -> int:
    listed = env.get("CIRCLE_PULL_REQUESTS") or env.get("CIRCLE_PULL_REQUEST", "")
    urls = [u.strip() for u in listed.split(",")]
    urls = [u for u in urls if u]
    if not urls:
        out("note: no pull request for this build yet; promotion path not checked")
        return 0
    try:
        is_active = active()
    except OSError as exc:
        out(f"error: cannot tell whether '{DEVELOP}' exists on origin ({exc}); promotion path not checked")
        return 2
    if not is_active:
        out(f"note: no '{DEVELOP}' branch on origin yet (before the ADR-0021 cutover); every base is allowed")
        return 0
    status = 0
    for url in urls:
        try:
            pr = read_pull_request(fetch(_api_url(url)))
        except (OSError, ValueError, http.client.HTTPException) as exc:  # HTTPException: a truncated reply
            if env.get("GITHUB_TOKEN"):
                out(f"error: could not read {url} with GITHUB_TOKEN set ({type(exc).__name__}); not checked")
                status = max(status, 2)
            else:
                out(f"warning: could not read {url} (no GITHUB_TOKEN set); not checked")
            continue
        found = problems(pr, active=True)
        for problem in found:
            out(f"error: {url}: {problem}")
        if found:
            status = max(status, 1)
        else:
            out(f"ok: {url} ({pr.head} -> {pr.base}) follows the promotion path")
    return status


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--from-circleci", action="store_true", help="read the build's pull requests")
    parser.add_argument("--base", help="the pull request's base branch")
    parser.add_argument("--head", help="the pull request's head branch")
    parser.add_argument("--label", action="append", default=[], help="a label on the pull request")
    parser.add_argument("--base-repo", default="", help="owner/name of the base repository")
    parser.add_argument("--head-repo", default="", help="owner/name of the head repository")
    parser.add_argument("--pipeline-active", action="store_true", help="treat develop as existing")
    args = parser.parse_args(argv)

    if args.from_circleci:
        return _from_circleci(dict(os.environ), _fetch_json, pipeline_active, print)
    if not args.base or not args.head:
        parser.error("--base and --head are required without --from-circleci")
    pr = PullRequest(args.base, args.head, frozenset(args.label), args.base_repo, args.head_repo)
    found = problems(pr, active=args.pipeline_active)
    for problem in found:
        print(f"error: {problem}")
    if not found:
        print(f"ok: {pr.head} -> {pr.base} follows the promotion path")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
