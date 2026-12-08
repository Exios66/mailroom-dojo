# ADR-0021: Changes land on develop, are promoted to staging, then to main

**Status:** Accepted; amended by [ADR-0024](0024-semantic-versioning-and-a-changelog.md)
(releases are tagged `vMAJOR.MINOR.PATCH`, not by date). The cutover began on 2026-12-07:
`develop` and `staging` exist, and v0.1.0 was the first release through them (`47e5f17`). The
remaining owner settings are listed at the end.
**Date:** 2026-12-04
**Deciders:** JJB (owner decisions of 2026-12-04: the pipeline itself, merge commits for
promotion pull requests only, and the PR-description footer exemption)
**Design:** none; this record is the design, and `.claude/rules/promotion-flow.md` is its process
**Related:** [the master design](../specs/2026-11-18-lean-rewrite-design.md) (R9 layout and the CI it names); `AGENTS.md` sections 8 and 12

## Context

Every pull request went straight to `main`, often several in parallel from different agent
threads. Each one was gated on its own, but nothing gated the combination: two PRs that pass
alone can still break each other, the wiki and the trackers, once both have landed. A release
had no point at which the merged whole was checked, reviewed and only then made the version
everything else reads. On top of that, CircleCI's config existed but no job reported on
`main`, so nothing on GitHub enforced any check.

Two smaller frictions belonged to the same problem. The squash-only rule cannot carry a
long-lived branch structure: squashing a promotion rewrites its commits, so the source and
target branches stop sharing history and conflict on the next promotion. And the cloud
GitHub tools append a fixed footer to every PR description they write, which the full
session-link guard rejects; once CI runs that guard, every PR an agent opens would fail
until a person deleted the footer by hand.

## Decision

1. **Three long-lived branches.** `develop` is the integration branch: every feature, fix
   and docs PR targets it and is squash-merged there as before. `staging` is the release
   candidate. `main` is production: the version stored runs, reports and downstream users
   read.
2. **Promotion by pull request.** `develop` is promoted to `staging`, and `staging` to
   `main`, each by a pull request from the promotion template
   (`.github/PULL_REQUEST_TEMPLATE/promotion.md`). Promotion PRs and hotfix back-merges (decision 4),
   and only they, are merged with a **merge commit** (owner's choice of 2026-12-04), so the
   three branches keep one history. Feature PRs, and the hotfix PR into `main` itself, stay
   squash-only.
3. **What each promotion checks.** Into `staging`: CI green on the head, the combined diff
   since the last promotion read once, and the whole local gate (`make check`, the governance
   tests, `make wiki-check`, the full session-link guard) on the merged result. Into `main`:
   the same on the merged result of `staging` into `main`, any stage gate the release carries run on stored runs, and
   the owner's go-ahead. A tag marks each release on `main`, with the owner's go-ahead
   (a semantic version since ADR-0024, which replaced the date tag first planned here).
4. **Hotfixes.** A production fix may go straight to `main` only when the owner applies the
   `hotfix` label to its PR. It is then merged back from `main` into `staging` and
   `develop` by merge-commit PRs.
5. **CI enforces the path.** `scripts/check_promotion_path.py`, run by the CircleCI job
   `promotion-path`, fails a PR into `main` that does not come from `staging` (or carry
   `hotfix`), and a PR into `staging` that does not come from `develop` or `main`. GitHub's
   branch protection cannot express "from which branch", so this job does. Before the
   cutover (no `develop` on the remote) it passes everything. It sees only the pull
   requests that exist when a build runs, and CircleCI does not rebuild on a later PR
   open (unless the project builds pull requests only), base change or label change, so
   the merge gate re-runs it, or runs the script locally, after the last such change.
6. **CI runs the full guard and the governance tests** (most of the wiring follow-up of
   `AGENTS.md` section 12): `no-session-links` runs `.circleci/check_no_session_links.sh`,
   and the `lint` job runs `tools/governance/tests`. `-n auto` for the package suites stays
   a follow-up.
7. **One footer is exempt in PR descriptions** (owner's choice of 2026-12-04). The guard
   skips a PR-description line that is exactly the cloud GitHub tools' footer (the
   one-line credit to the tool, linking the product's code page, which carries no
   session id). The same footer in a PR title, a commit or a tracked file still fails, as
   does any other footer form or any session link, on that line or another. Squash and merge
   messages are written by hand (`pr-flow.md`, step 7), so a description never reaches
   history.

## Options weighed

- **Keep merging to `main` directly** (the status quo). Cheapest, but it is the problem.
- **Two branches (`develop` and `main`).** Gates the combination, but leaves no place where
  a release candidate waits for its stage gate and the owner while new work keeps landing.
- **Squash promotions.** Keeps the one squash rule, but `staging` and `main` would hold
  different commits for the same change, every promotion would conflict, and the branches
  would need a reset after each release.
- **Fast-forward promotions by script.** Identical commits on all three branches, but
  GitHub's merge button cannot fast-forward, so every promotion would need a protection
  bypass and would skip the PR record.
- **Delete the footer by hand on every PR** (the rule until now). Keeps the guard strict,
  but needs a person on every agent PR, which the pipeline would multiply.

## Consequences

- Agents base new branches on `origin/develop` and open PRs against `develop` once the
  cutover is done; until then nothing changes. `.claude/rules/promotion-flow.md` holds the
  steps for agents and the owner.
- `main` gains a merge commit per release. The guard already checks a merge commit on
  `main` and every commit it brought in.
- `develop` shows as "behind" `main` by the promotion merge commits. That is expected and
  harmless; merge `main` back into `develop` only after a hotfix.
- The wiki keeps ingesting `main`, so it describes the released state; landed but
  unreleased work stays on the work-in-progress page until its release. Teaching the wiki
  about `develop` is a follow-up.
- The guard's footer exemption is one exact line, matched after trimming trailing spaces
  and carriage returns. A future change to the tool's footer text needs a new owner ruling,
  not a looser pattern.

## Owner actions for the cutover

These need repository admin rights and the CircleCI account, so the owner does them:

1. CircleCI: set up the project for this repository so jobs report on commits, and add a
   read-only `GITHUB_TOKEN` to its environment variables.
2. Create `develop` and `staging` from `main`'s head once the open PRs meant for `main`
   have landed. Then retarget every other open PR to `develop` (all of them target `main`
   today), either in the GitHub editor or, with the owner's go-ahead, by an agent with
   `gh api -X PATCH repos/<owner>/<repo>/pulls/<n> -f base=develop`. Each PR's thread then
   merges `origin/develop` into its branch and re-runs its gates.
3. Make `develop` the default branch.
4. Protect `main`, `staging` and `develop` (a branch ruleset): require a pull request,
   block force pushes and deletion, and, once CircleCI reports, require the job contexts
   it actually emits (`lint`, `no-session-links`, `promotion-path` and one `test` context
   per Python version; the exact names are unverified until the first run). Do not
   require linear history: hotfix back-merges into `develop` are merge commits.
5. Keep "Allow squash merging" and "Allow merge commits" on; turn "Allow rebase merging"
   off; set the default squash and merge commit messages to "Pull request title", so a
   merge that forgets its hand-written message never copies a description into history.
   Create the `hotfix` label.
6. CircleCI: turn on "Only build pull requests" in the project's advanced settings, so a
   pushed branch builds again once its PR exists and `promotion-path` sees it.
