# Contributing

This workspace replaces three older repositories with packages around one run record.
`CLAUDE.md` is the short version of the rules, `AGENTS.md` the manual, and
`.claude/rules/` the binding detail. This page is the pull request guidance.

## Before you open a PR

1. **Check the roadmap trackers first** (#21 schemas, #25 labels, #52 scoring, #37 MCP gateway), before you start. Do not
   start a step in a tracker's live-work table; claim yours there before you start work and
   read the table back, and when it merges, record it there with its evidence
   (`.claude/rules/roadmap-trackers.md`).
2. **One concern per PR.** A package feature, a fix, a docs change or a stage gate, not a
   mix.
3. **Commit in the `.gitmessage` shape** (at the repository root): `type(scope): imperative
   summary`, a blank line, then `Why:`, `What changed:`, `Testing: <command> -> <summary
   line>` and `Refs:`. A `Co-Authored-By` trailer is fine.
4. **Vet it for bugs.** Every behaviour change has a test; every bug fix has a test that
   fails before the fix and passes after. Tests must be able to detect failure: injected
   faults, property and stateful tests where code touches disk, processes or concurrency,
   and one deliberate mutation shown to turn a test red. Tests use `tmp_path`, never a
   shared `/tmp` path, and must pass in any order and under `pytest-xdist` (`-n auto`).
   CI currently runs them serially; a follow-up adds `-n auto`.
5. **Run the local gate on the final commit, on a clean tree**: each touched package's
   suite, `PYTHONDONTWRITEBYTECODE=1 python -m pytest tools/governance/tests -q
   --import-mode=importlib -p no:cacheprovider` (no caches in the tree until a
   `.gitignore` lands), and `bash .circleci/check_no_session_links.sh`. Never skip, loosen or disable a test to get
   green; reproduce a CI failure locally before fixing it.
6. **Keep the knowledge wiki current.** Run its regular check and update the page this
   change affects (`.claude/rules/wiki-upkeep.md`): a PR opened, merged or closed, a
   schema version finished, a doc moved.
7. **Get one independent review.** A fresh-context Opus reviewer reads the final diff and
   the draft PR description once, before the PR is pushed; that review also covers
   anything a cheaper model produced. Fixes are verified with red-then-green tests (docs fixes: the probe re-run) and
   the gates re-run, not re-reviewed (`.claude/rules/orchestration.md`).

## Writing the PR

- **Open it as a draft by default, and mark it ready when the gate is met**: every
  evidence item present and CircleCI green on the pushed commit
  (`.claude/rules/pr-flow.md`, step 4). Open it ready for review only when the owner
  asks; the merge gate applies either way.
- Use the default template, or a named one in `.github/PULL_REQUEST_TEMPLATE/`
  (`docs.md` for specs, plans and ADRs; `stage-gate.md` for a stage gate; `promotion.md` for a promotion). Add
  `?template=docs.md` to the new-PR URL to pick one.
- Write an **executive summary, never a transcript**: no direct quotes of the requester,
  no names, handles, credentials or local paths (except the one-line attribution comment,
  which carries only the login), and no document text. This repository is public.
- In the default template, fill in the Blast map (risk per area; its last row is the
  cross-repo impact, where "none" needs a reason); the named docs and stage-gate
  templates keep their own sections. Then fill in Evidence with the commit sha and raw
  output, Not verified, and the Review log (with the model and effort of each review,
  and what was done with each CodeRabbit, CodeAnt or Bugbot finding, logged in
  `docs/review-feedback/observations.jsonl`).
- **No session links, ever.** No claude.ai link, session trailer or Claude Code footer in
  a commit, PR title, PR body, comment, tag or release note. In cloud sessions the PR
  creation and comment tools append one on the server side, where no hook sees it, so
  keep the body in a scratch file, overwrite the body from it right after creating the PR
  (MCP `update_pull_request`), read it back, and do not post comments from those
  sessions. Where that tool is missing, every body write re-appends the footer; the guard
  skips that one exact line in a PR description (ADR-0021), and anything else still fails
  (`.claude/rules/pr-flow.md`, step 0). `bash .circleci/check_no_session_links.sh` checks commits, PR text and
  tracked files; CircleCI's `no-session-links` job runs it on every build (re-run it after
  editing a PR body). A local run checks PR text only when you name the PR: `CIRCLE_PULL_REQUEST=https://github.com/<owner>/<repo>/pull/<n> bash .circleci/check_no_session_links.sh`. Without it the script prints "no pull request for this build yet" and exits 0, which proves nothing about the PR title or body.

## Merging

- CircleCI is the only CI (`test` on Python 3.11 to 3.13, `lint` with the governance
  tests, `no-session-links` with the full guard, `release-suggest`, a notice that never
  fails, and `promotion-path`). GitHub Actions are not used.
- **Changelog:** every PR adds one line under `## [Unreleased]` in `CHANGELOG.md`, with
  its link; releases are semantic versions (ADR-0024, `make release-check`).
- **Base branch:** `main` until the ADR-0021 cutover, then `develop`. Promotions to
  `staging` and `main` follow `.claude/rules/promotion-flow.md` and
  `.github/PULL_REQUEST_TEMPLATE/promotion.md`, and use a merge commit; feature PRs are
  squashed.
  Lint, type and spelling gates: `make lint`, `make typecheck` (mypy strict over the packages
  in `[tool.mypy] files`) and `make spell`; quote what each printed, and claim no more.
- **Interim:** `.circleci/config.yml` is on `main`, but no job had reported on `main` as of
  2026-12-04. Until CircleCI reports a commit status or check run on the PR's head, "the
  jobs green" is replaced by the local runs of the governance suite and the full guard
  script on the verified head, with exit codes quoted in the PR, and the owner's go-ahead
  must name this exception (`AGENTS.md`, section 12).
- Merge only when every reporting job is green on the verified head, every review thread is
  handled, the one independent review has run and its fixes are verified, a final sweep
  for session links is clean, and the owner has given the go-ahead (unless the owner has durably said otherwise).
- **Squash-merge** with a hand-written title (`type(scope): summary (#N)`) and body (what
  and why, `Fixes #N`, optional `Co-Authored-By`). Never accept GitHub's concatenated
  default or the PR body as the message. End the title with `(#N)` yourself (GitHub adds
  no suffix when a title is given). Pin the verified head sha. Squash every feature PR;
  promotion PRs and hotfix back-merges use a merge commit (ADR-0021); ask the owner before
  any other merge commit.
- Never force-push or rewrite pushed history. For a stacked PR, retarget it to the base
  branch (`main`, or `develop` after the cutover) after its base merges, merge that branch
  into it and re-run the gates
  (`.claude/rules/pr-flow.md`, step 4).
