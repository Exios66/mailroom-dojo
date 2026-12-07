# First production release (v0.1.0) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Get the work that is on `staging` onto `main` (production) as the tagged pre-release `v0.1.0`, then finish the ADR-0021 cutover so later work follows one documented path.

**Architecture:** No new code. A changelog version cut lands on `staging` by a normal pull request; the release candidate checks run on `staging`'s head; a promotion pull request from `staging` into `main` is gated on the merged result and merged with a merge commit; the merge commit is tagged. The owner then creates `develop` and the trackers, wiki and project memory are brought up to date.

**Tech Stack:** git, `gh api` (REST only), CircleCI (not reporting yet), `make`, Python 3.11 or later.

**Spec:** `docs/adr/0021-development-staging-main-promotion.md` (the branches and the owner's cutover actions), `docs/adr/0024-semantic-versioning-and-a-changelog.md` (versions and the changelog), `.claude/rules/promotion-flow.md` (the procedure, binding), `.claude/rules/pr-flow.md` (step 0 and the merge gate).

**Decision records:** none of its own; it carries out ADR-0021 and ADR-0024, with one departure from the pre-cutover release path that the owner approved ("Departure from the pre-cutover release path", below).

## Where things stand (checked 2026-12-07 at `main` `94be7f7`, `staging` `e69dd93`)

| Fact | Evidence |
|:--|:--|
| `staging` exists and is 10 commits ahead of `main`; `main` has nothing `staging` lacks | `git log --oneline origin/main..origin/staging` lists #107, #86, #103, #106 (with #110), #108, #104, #105, #109, #111 (carrying #80), #112; `git rev-list --count origin/staging..origin/main` prints `0` |
| `develop` does not exist: the cutover is half done | `git ls-remote origin refs/heads/develop` prints nothing |
| Feature PRs were squash-merged straight into `staging`; ADR-0021's table lets `staging` take PRs only from `develop` or `main` | closed PR list (base `staging`); `promotion-path` passed them because it is inactive without `develop` |
| A release is due: `v0.1.0` | `python3 scripts/suggest_release.py --check-changelog` on `staging`: `RELEASE SUGGESTED: v0.1.0 (minor bump): 11 features (threshold 5); 22 changes in all (threshold 12)` |
| The changelog misses #112 | the same command: `CHANGELOG.md misses 1 merged pull request(s)` |
| CircleCI still reports nothing | `commits/<sha>/status` `total_count` 0 on both heads; the one check run on `main` is `update-pip-graph`, not a CircleCI job: the interim merge gate applies (`AGENTS.md`, section 12) |
| `main`'s ruleset **requires linear history** | `gh api repos/Exios66/mailroom-dojo/rulesets --jq '.[].id'` lists one ruleset, `28712359`; `rulesets/28712359`: rules `deletion`, `required_linear_history`, `pull_request` on `~DEFAULT_BRANCH`. ADR-0021 owner action 4 says not to: it would refuse the promotion's merge commit |
| `staging` is unprotected; rebase merging is on; GitHub's default messages are a `MERGE_MESSAGE` title with a `PR_TITLE` body for merge commits and a `COMMIT_MESSAGES` body for squashes (the branch's commit messages concatenated, the risk ADR-0021 action 5 addresses); there is no `hotfix` label | `branches/staging` `protected: false`; repo settings; `labels/hotfix` 404. ADR-0021 owner actions 4 and 5 |
| Open PRs: #113 (draft into `main`: if it merges there first, `main` stops being an ancestor of `staging`), #101 (waits on three owner sampler decisions), #82 (its own description recommends closing), #80 (carried into `staging` by #111), #17 (not for merge) | open-PR list; `knowledge/synthesis/syn-work-in-progress.md` |

## Outcome (2026-12-07)

v0.1.0 was released on 2026-12-07 by a different route from Tasks 1 to 5 as first written. At the owner's direction, `develop` was created **before** the release, from `staging`'s head `e69dd93`, not from `main` after it (D2).

| Step | What happened | Evidence |
|:--|:--|:--|
| Task 1 | #114 cut v0.1.0. It was opened into `staging`, retargeted to `develop` and squash-merged there as `feb613b` | squash `feb613b`; one pre-PR review (11 findings, all fixed); CodeAnt raised one finding, valid and deferred (fixed in Task 2, step 3 below) |
| Task 2 | The whole gate ran on `feb613b`, the tree both promotions carried. A fresh read of the combined diff found nothing blocking | `make check` exit 0, `6897 passed, 18 skipped`; `make typecheck`, the governance tests (236), `make wiki-check` (31), the guard and `make release-check`, all exit 0 |
| `develop` to `staging` | #115, merge commit `e1f0d6a` | merged tree `5b4c429` equals the gated tree |
| Tasks 3 and 4 | #116, `staging` into `main`, merge commit `47e5f17` (O1 done by the owner first). The owner pushed the `v0.1.0` tag on `47e5f17`, because this session's proxy refused the tag push (HTTP 403) | `main`'s tree equals `5b4c429`; the guard on `47e5f17` exit 0 |
| Task 5 | The records PR into `develop`: the wiki ingest at `47e5f17`, the work-in-progress page, the project memory, the documentation gaps the combined review found, this section | its own PR |

What the plan did not foresee: the repository setting "Automatically delete head branches" deleted `develop` when #115 merged and `staging` when #116 merged. Both were recreated at `47e5f17`, so all three branches now start level. Until the owner turns that setting off, check both branches right after every promotion merge (`.claude/rules/promotion-flow.md`).

Still open: a GitHub release for `v0.1.0` (marked pre-release); ADR-0021 owner actions still open: 1 (CircleCI reports on commits, with a read-only `GITHUB_TOKEN`), 3 (`develop` the default branch), 4 (protect `main`, `staging` and `develop`: today ruleset `28712359` covers only `~DEFAULT_BRANCH`, so retarget it to the three branches by name before step 3), 5 (rebase merging off, default merge messages, the `hotfix` label) and 6 (CircleCI "Only build pull requests"); action 2 (create `develop` and `staging`) is done. Also outside ADR-0021: turn off "Automatically delete head branches".

## Departure from the pre-cutover release path

ADR-0024 (decision 5), `promotion-flow.md` ("Releasing before the cutover") and the `docs-sync` skill ("Cutting a release", steps 1 and 5) say that until `develop` exists a release is cut by a normal PR into `main`, and the tag goes on its squash commit. That path assumes the unreleased work is on `main`. Here it is not: every unreleased change is on `staging`, which `main` does not have, so a cut on `main` would version an `[Unreleased]` section that holds none of it. This plan therefore uses the post-cutover shape for this one release: the version is cut by a PR into `staging` (Task 1), `staging` is promoted to `main` by a merge commit (Tasks 3 and 4), and the tag goes on that merge commit, as `promotion-flow.md` ("Promoting staging to main", step 6) says. The owner approved this by approving Task 1. Once `develop` exists (Task 5), the documented post-cutover path applies and no further departure is needed.

## Global Constraints

- Promotions into `main` use a **merge commit** with a hand-written title `release: <date> (#N)` and a body listing the PRs; never squash, never GitHub's default message (ADR-0021; `promotion-flow.md`).
- Pin every merge to the verified head (`expectedHeadSha` or `--match-head-commit`).
- Gate the merged result, not only the source (`promotion-flow.md`, "Gate the merged result").
- While the version is 0.y.z a feature bumps the minor version; releases are marked pre-release on GitHub; `1.0.0` is the owner's call (ADR-0024).
- A pushed tag is never moved or deleted without the owner (`promotion-flow.md`).
- The owner's go-ahead is needed for the release merge, the tag, and the GitHub release. While CircleCI reports nothing, that go-ahead must name the interim-gate exception (`AGENTS.md`, section 12).
- No session links, trailers or footers written by an agent anywhere; PR bodies from a scratch file, read back after each write (`pr-flow.md`, step 0).
- Agents never push to `develop`, `staging` or `main` directly, never apply the `hotfix` label, and never change repository settings: those are owner actions.

## Review Focus

1. **The release merge is refused by `main`'s linear-history rule.** Expected: the owner turns the rule off (owner action O1) before Task 4; Task 3 confirms it with a read of the ruleset, and does not fall back to squash.
2. **`promotion-path` passes everything** while `develop` is missing, so its CircleCI result proves nothing. Expected: Task 3 runs the explicit form with `--pipeline-active` and quotes it.
3. **A head moves between the gate and the merge** (a late PR into `staging`, a hotfix on `main`). Expected: Task 4 fetches again and re-gates if either sha changed; Task 2 asks the owner to freeze `staging` until the merge.
4. **The tag lands on the wrong commit** (whatever `main`'s head is by tag time). Expected: Task 4 tags the recorded merge-commit sha.
5. **GitHub's merge message carries the PR body's footer into history.** Expected: Task 4 passes `commit_title` and `commit_message`, then runs the session-link guard on `main`'s new head.

---

## Owner decisions and actions (before Task 1; ask once, in one message)

| Id | Needed by | What | Recommendation |
|:--|:--|:--|:--|
| D1 | Task 1 | Cut `v0.1.0` (the suggested version) | Yes: 11 features since `v0.0.1`, no breaking change |
| D2 | Task 5 | How to finish the half-done cutover | Create `develop` from `main` right after the release merge and make it the default branch (ADR-0021 action 2 and 3). Then the rules match the tree again, and no new ADR is needed. The alternative is an ADR amendment that makes `staging` the integration branch. It would add a fourth branch state that the rules and `promotion-path` do not describe |
| D3 | Task 2 | Close #80 (carried by #111) and #82 (superseded); hold #101 and #17 out of this release; retarget #113 to `staging` or hold it until after the release, so nothing lands on `main` before the promotion | Yes |
| O1 | Task 4 | Turn off "Require linear history" on `main`'s ruleset | **Blocking.** Without it the merge commit is refused |
| O2 | Task 4 | Freeze `staging`: no merge into it between Task 2 and Task 4 | Yes |
| O3 | Task 5 | ADR-0021 actions 4 to 6: protect `main`, `staging` and `develop`, rebase merging off, default merge messages to "Pull request title", create the `hotfix` label, CircleCI "Only build pull requests" | Yes, right after the release. Retarget ruleset `28712359` from `~DEFAULT_BRANCH` to explicit `refs/heads/main`, `refs/heads/staging` and `refs/heads/develop` **before** `develop` becomes the default branch; otherwise `main` loses its `deletion` and `pull_request` rules at that moment |
| O4 | later | ADR-0021 action 1: set up CircleCI so jobs report, which ends the interim gate | Not blocking this release; every later release is cheaper once it is done |

---

### Task 1: Cut v0.1.0 in the changelog on `staging`

**Files:**
- Modify: `CHANGELOG.md` (the `[Unreleased]` section, a new `## [0.1.0] - <date>` section, the links at the bottom)

**Interfaces:**
- Consumes: D1.
- Produces: `staging` head whose `CHANGELOG.md` newest section is `## [0.1.0] - <date>` and whose `[Unreleased]` section is empty; that head's sha (`S`) for Task 2.

- [ ] **Step 1: Base the branch on `origin/staging`** (not `main`: `staging` holds the 21 lines being versioned). Either branch from it, or merge `origin/staging` into the working branch, as the branch carrying this plan did.
- [ ] **Step 2: Show the gap.** Run `python3 scripts/suggest_release.py --check-changelog`. Expected: `CHANGELOG.md misses 1 merged pull request(s)` naming #112.
- [ ] **Step 3: Add the #112 line** under `### Changed`, rewritten for a reader who did not see the PR (the tool's draft line is a starting point, not the text).
- [ ] **Step 4: Move every `[Unreleased]` line** under `## [0.1.0] - <date>` with a two-line summary in the shape of `[0.0.1]`'s. Leave `## [Unreleased]` empty. Bottom links: `[Unreleased]: …/compare/v0.1.0...HEAD`, `[0.1.0]: …/releases/tag/v0.1.0`, `[0.0.1]` unchanged.
- [ ] **Step 5: Verify.** `python3 scripts/suggest_release.py --check-changelog` prints `CHANGELOG.md names every pull request merged since the last release`; `make docs-sync` exit 0; `make spell` exit 0; `bash .circleci/check_no_session_links.sh` exit 0.
- [ ] **Step 6: Commit, review, PR into `staging`.** One commit `docs(release): cut v0.1.0 in the changelog`. One fresh `pre-pr-reviewer` (`pr-flow.md`, step 3). Push and open the PR **into `staging`**, the base every PR since the branch was cut has used. Overwrite and read back the body, squash-merge with the owner's go-ahead (`pr-flow.md`, steps 4 and 7).

### Task 2: Release candidate checks on `staging`'s head

**Files:** none changed. Evidence goes in the Task 3 PR body.

**Interfaces:**
- Consumes: `S` (from Task 1), D3, O2.
- Produces: `S`, `T` (`main`'s head, `94be7f7` unless it moved) and the gate table, for Task 3.

- [ ] **Step 1: Freeze and record the heads.** Ask the owner for O2 in the decision message. Close #80 and #82 without a comment (D3). Then `git fetch origin +refs/heads/staging:refs/remotes/origin/staging +refs/heads/main:refs/remotes/origin/main` and record `S=$(git rev-parse origin/staging)` and `T=$(git rev-parse origin/main)`.
- [ ] **Step 2: Run the whole gate on `S` in a detached worktree**, in one script that prints the command, exit code and last line of each (code mode): `make install`, `make check`, `PYTHONDONTWRITEBYTECODE=1 python -m pytest tools/governance/tests -q --import-mode=importlib -p no:cacheprovider`, `make wiki-check`, `bash .circleci/check_no_session_links.sh`, `make release-check`. Expected: every exit 0. `make check`'s last line is near the `3cbc0d0` run (6897 passed, 18 skipped); name every skip.
- [ ] **Step 3: Read the combined diff once.** First check that `git rev-list --count origin/staging..origin/main` prints `0`; if it does not, read the two-dot `git diff origin/main origin/staging --stat` too, so changes only on `main` are not left out. Then run `git diff origin/main...origin/staging --stat` and read the files it flags. Look for what single PRs could not show: two changes that contradict each other, a count or version stated twice, a doc one PR made false. Likely spots: `README.md` ("What is running today" omits `score_run` from #106), `knowledge/synthesis/syn-work-in-progress.md`, `docs/adr/README.md` (ADR-0027 and ADR-0028). A defect goes in a fix PR into `staging`, and that fix restarts Task 2.
- [ ] **Step 4: Stage gates.** List any stage gate the PRs in `git log origin/main..origin/staging` carry (from each PR body). Expected: none. No PR here runs a model or changes a fitted threshold. If one does, it is run by its gate script on stored runs, never by hand.

### Task 3: Open the promotion PR `staging` → `main`

**Files:** none in the repository. The PR body is kept in a scratch file outside it.

**Interfaces:**
- Consumes: `S`, `T`, the Task 2 gate table, O1.
- Produces: PR number `N`, its body read back clean, and the promotion-path and guard outputs, for Task 4.

- [ ] **Step 1: Prospective merge.** In a scratch worktree at `T`, run `git merge --no-ff --no-edit "$S"`, then `git diff --quiet "$S" HEAD && echo "merged tree equals the source tree"`. Expected: equal, because `main` is an ancestor of `staging`. So the Task 2 gate on `S` is the gate on the result. If the trees differ (something landed on `main`, such as #113), run the whole Task 2 gate in this worktree on the detached merge and quote it with both shas; if the merge conflicts, stop: `main` is merged into `staging` first by a merge-commit PR (`promotion-flow.md`). Record the gated tree: `G=$(git -C <scratch-dir> rev-parse HEAD^{tree})`.
- [ ] **Step 2: Fill `.github/PULL_REQUEST_TEMPLATE/promotion.md`.** One row per PR from `git log --oneline origin/main..origin/staging`, with its cross-repo impact (from each PR body). The combined review from Task 2, step 3. The gate table, with the CircleCI row reading "not reporting; interim gate" and the stage-gate row from Task 2, step 4.
- [ ] **Step 3: Open the PR** (head `staging`, base `main`, as a draft unless the owner asks otherwise). Apply step 0 at once: overwrite from the scratch file, read the title and body back.
- [ ] **Step 4: Run the checks CircleCI cannot.** First `python3 scripts/check_promotion_path.py --pipeline-active --base main --head staging --base-repo Exios66/mailroom-dojo --head-repo Exios66/mailroom-dojo`: exit 0. Then `CIRCLE_PULL_REQUEST=https://github.com/Exios66/mailroom-dojo/pull/<N> bash .circleci/check_no_session_links.sh`: exit 0, or the one exempt footer line only. Quote both in the body; overwrite and read back.
- [ ] **Step 5: Confirm O1.** Run `gh api repos/Exios66/mailroom-dojo/rulesets/28712359 --jq '[.rules[].type]'` (list the ids first with `gh api repos/Exios66/mailroom-dojo/rulesets --jq '.[].id'` in case the owner replaced it). Expected: no `required_linear_history`. If it is still there, stop and ask the owner; do not squash instead.
- [ ] **Step 6: Ask the owner for the release go-ahead** in one message: the version, every PR in `git log origin/main..origin/staging`, the gate table, and the interim-gate exception named.

### Task 4: Merge, tag, publish

**Interfaces:**
- Consumes: `N`, `S`, `T`, the owner's go-ahead.
- Produces: `M`, the merge commit on `main`; the tag `v0.1.0` on `M`; the GitHub release.

- [ ] **Step 1: Re-fetch both heads.** Expected: `staging` is still `S` and `main` is still `T`. If either moved, return to Task 2.
- [ ] **Step 2: Merge.** `merge_method: "merge"`, `expectedHeadSha: S`, `commit_title: "release: <date> (#N)"`, and a `commit_message` that lists every PR in `git log origin/main..origin/staging` by number and title, nothing else.
- [ ] **Step 3: Verify the merge.** `git fetch origin main`, then `M=$(git rev-parse origin/main)`. Check `test "$(git rev-parse "$M^{tree}")" = "$G"` (the tree gated in Task 3, step 1): exit 0. The guard and the release check read the local `HEAD`, so check out `M` first: `git worktree add --detach <release-dir> "$M" && cd <release-dir>`, then `CIRCLE_BRANCH=main bash .circleci/check_no_session_links.sh`: exit 0. If either fails, stop and tell the owner; never force-push `main`.
- [ ] **Step 4: Tag and publish** (owner's go-ahead). `git tag -a v0.1.0 "$M" -m "v0.1.0"`, then `git push origin v0.1.0`. Create a GitHub release from the `[0.1.0]` section, marked pre-release.
- [ ] **Step 5: Verify the release.** In `<release-dir>` (at `M`): `git fetch origin --tags && make release-check`. Expected: `last release: v0.1.0; 0 changes since`.

### Task 5: Finish the cutover and bring the records current

**Files:**
- Modify: `.claude/project-memory.md` ("Last updated"; "In flight" still says PR #63 is not merged and the cutover has not happened)
- Modify: `knowledge/synthesis/syn-work-in-progress.md` (move the "On `staging`, not on `main` yet" rows to merged, with `M`)
- Modify: `knowledge/_meta/log.md` and the generated pages via `make wiki` (an ingest from `main` at `M`)

**Interfaces:**
- Consumes: `M`, D2, O3.
- Produces: `develop` exists (owner); the trackers, #45, wiki and memory name `M`.

- [ ] **Step 1: Owner cutover (D2, O3).** The owner retargets the ruleset to explicit branch refs (O3), creates `develop` from `M`, makes it the default branch, applies the rest of O3, and retargets #101 and #17 to `develop`. Verify: `git ls-remote origin refs/heads/develop` prints `M`, then read the repository settings back.
- [ ] **Step 2: Trackers and #45, one batched body write each** (`roadmap-trackers.md`). For each PR in `git log T..M` (the release PR included), find its tracker from its body with one script (code mode; do not guess). Then tick the step, add the dated entry with `M`, pinned `blob/<12-char sha>/<path>` links and the Task 2 gates, and drop its live-work row. Name each issue in the reply as carrying a footer.
- [ ] **Step 3: Records PR into `develop`.** Ingest: `git fetch origin main && make wiki`, commit, then a second `make wiki` leaves `git status --short` empty. Update the wiki work-in-progress page and the project memory. Gates: `make wiki-check`, `make docs-sync`, the governance tests, and the guard, each exit 0. Then the normal PR flow with base `develop`. This PR is the first to exercise the live pipeline: confirm with `python3 scripts/check_promotion_path.py --pipeline-active --base develop --head <branch> …` (exit 0).

---

## Not in this release (named so nobody waits on it)

The product is not production-ready in the sense of running a calibrated pipeline end to end. The engine (E2 onward), the launcher, the desk's human-review node and CLI, the first gold gate round (#101), the field risk routing study (Part B, #91) and the MCP gateway (#37) are all open on their trackers. This plan ships what exists. Those steps keep their own plans and trackers (#21, #25, #52, #37, #54, #70).
