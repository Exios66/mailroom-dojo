# Promotion flow: develop, then staging, then main

Changes land on `develop`, are promoted to `staging` as a release candidate, and reach
`main` (production) only after the merged whole has been checked and the owner agrees
(ADR-0021). This rule binds every agent that opens, merges or promotes a pull request. It
adds to `.claude/rules/pr-flow.md` and loosens nothing there.

## Is the pipeline live?

The pipeline starts at the cutover, when the owner has created `develop`:

```bash
git ls-remote origin refs/heads/develop   # prints that ref: live. Prints nothing: not yet.
```

Before the cutover, everything stays as `pr-flow.md` describes, with `main` as the base.
After it, read every `origin/main` in `pr-flow.md`, `parallel-work.md` and the evidence
commands as `origin/develop` for feature work, except where this file says otherwise.

## The branches

| Branch | Holds | Takes pull requests from | Merged with |
|:--|:--|:--|:--|
| `develop` | Integration: every landed change | feature, fix and docs branches; `main` (hotfix back-merge) | squash (feature PRs); merge commit (back-merge) |
| `staging` | The release candidate | `develop`; `main` (hotfix back-merge) | merge commit |
| `main` | Production: what stored runs, reports and downstream users read | `staging`; a PR with the owner's `hotfix` label | merge commit (promotion); squash (hotfix) |

The CircleCI job `promotion-path` (`scripts/check_promotion_path.py`) fails a PR that breaks
the "takes pull requests from" column. It sees only the PRs that exist when the build runs,
and CircleCI does not rebuild when a PR is opened later (unless the project builds pull
requests only), nor when its base or labels change. So for every PR into `staging` or
`main`, after the last base or label change, re-run the job on the head, or run and quote:

```bash
python3 scripts/check_promotion_path.py --pipeline-active --base <base> --head <head> \
  --base-repo <owner>/<repo> --head-repo <owner>/<repo> [--label hotfix]
```

Never push to `develop`, `staging` or `main` directly, and never delete or force-push them.
The one exception: GitHub's "Automatically delete head branches" setting deletes a promotion
PR's source branch when it merges (seen 2026-12-07: `develop` with #115, `staging` with #116).
Until the owner turns it off, the orchestrator that merged the promotion runs
`git ls-remote origin refs/heads/develop refs/heads/staging` right after the merge and
recreates a deleted branch by pushing a commit that branch already held, at once, before
anything else lands: its last head, or the promotion's merge commit, which contains it (on
2026-12-07 both were recreated at the release merge commit `47e5f17`, so all three branches
started level). Nothing else may be pushed to these branches directly.

## Gate the merged result, not only the source

A promotion is a merge commit, so what lands is the source merged into the target, not the
source alone: a clean automatic merge can still fail a gate that both branches pass (two
changes that each pass, broken together). Every promotion, into `staging` and into `main`, is
gated on the prospective merge, and the merge happens only while both heads are the ones
gated:

```bash
git fetch origin +refs/heads/<source>:refs/remotes/origin/<source> +refs/heads/<target>:refs/remotes/origin/<target>
S=$(git rev-parse origin/<source>) T=$(git rev-parse origin/<target>)   # record both
git worktree add --detach <scratch-dir> "$T" && cd <scratch-dir>         # leaves your own checkout alone
git merge --no-ff --no-edit "$S" || { git merge --abort; echo "conflict: stop"; }
git diff --quiet "$S" HEAD && echo "merged tree equals the source tree" || echo "trees differ: gate this merge"
```

- If the merged tree equals the source tree (the usual case: the target's only extra
  commits are earlier promotion and back-merge commits whose content the source already
  has), the gate on `S` is the gate on the result. Otherwise run the whole gate on this
  detached prospective merge and quote it with both shas. If the merge conflicts, stop: the
  source needs the target merged in first, by a merge-commit PR from the target into the
  source, as for a hotfix back-merge (never a squash, which would split the shared history).
- Never push the prospective merge; it only proves what the merge commit will hold.
- Immediately before merging, fetch again. If the target is no longer `T` or the PR head is
  no longer `S`, the evidence is stale: rebuild the prospective merge and gate it again. Pin
  the merge to `S` (`expectedHeadSha`, or `--match-head-commit`). GitHub cannot pin the
  target, so the target can still move in the moment before the merge.
- Right after the merge, check that it holds the tree that was gated:
  `git fetch origin <target>` and `test "$(git rev-parse origin/<target>^{tree})" = "$(git -C <scratch-dir> rev-parse HEAD^{tree})"`.
  If it differs, gate the new head before anything else is promoted, and tell the owner.

## Feature work (agents, every day)

1. Branch from `origin/develop` (`git fetch origin develop`), not from `main`.
2. Follow `pr-flow.md` steps 0 to 6 unchanged, with `develop` as the PR's base and
   `origin/develop` in the diff and guard commands.
3. Merge per `pr-flow.md` step 7: squash, hand-written message, pinned head, owner's
   go-ahead unless the owner has durably said otherwise.

## Promoting develop to staging (release candidate)

Who: the orchestrator of a thread the owner asked to cut a release candidate.

1. Check that no PR into `develop` is mid-merge and that `develop`'s head is green in CI.
   Cut the version first (ADR-0024), with a normal PR into `develop`: run
   `git fetch origin --tags` and `python3 scripts/suggest_release.py --check-changelog`, add
   any line it reports missing, and move `CHANGELOG.md`'s `[Unreleased]` lines under
   `## [X.Y.Z] - YYYY-MM-DD` with the version it suggests (or the one the owner picks) and a
   short summary. If an earlier candidate's version section never reached `main`, fold its
   lines into the new section instead of leaving an untagged version behind.
2. Open a PR from `develop` into `staging` with `.github/PULL_REQUEST_TEMPLATE/promotion.md`.
   List every PR it carries (`git log --oneline origin/staging..origin/develop`), each
   PR's cross-repo impact and any stage gate or owner decision it depends on.
3. On the prospective merge of `develop`'s head into `staging` ("Gate the merged result",
   above), run the whole local gate and quote each exit code with both shas: `make check`,
   the governance tests, `make wiki-check`, and
   `CIRCLE_PULL_REQUEST=<the PR's URL> bash .circleci/check_no_session_links.sh`.
4. Read the combined diff once. First check `git rev-list --count origin/develop..origin/staging`:
   if it is not `0` (a hotfix back-merge reached `staging` first), read the two-dot
   `git diff origin/staging origin/develop --stat` too, so changes only on `staging` are not
   left out. Then read `git diff origin/staging...origin/develop --stat` and the files it flags, looking for what the single PRs could not show: two changes that
   contradict each other, a doc that one PR updated and another made false, a count or
   version stated twice. A defect found here is fixed by a normal PR into `develop`, and
   the promotion PR then picks it up; never commit on `develop` or `staging` directly.
5. Fetch again and confirm both heads are still the ones gated (re-gate if either moved).
   Merge with a **merge commit** (never squash or rebase), pinned to the verified head,
   with a hand-written title `release-candidate: <date> (#N)` and a body listing the PRs it
   carries. The owner's go-ahead is needed unless the owner has durably said otherwise.
   With the MCP `merge_pull_request`: `merge_method: "merge"`, `expectedHeadSha`,
   `commit_title` and `commit_message`. With `gh`:
   `gh pr merge <n> --merge --match-head-commit <sha> --subject <title> --body <message>`.
   Never accept GitHub's default message: it can carry the description's footer into
   history, where the guard finds it only after the merge.

## Promoting staging to main (release)

1. `staging` has had its candidate checks (above) on its current head, and nothing has
   landed on it since.
2. Open a PR from `staging` into `main` from the promotion template.
3. Run any stage gate the release carries on stored runs (`CLAUDE.md`, "Verification
   gates"); numbers come from the gate script, with method, sample size and commit.
4. Re-run the local gate on the prospective merge of `staging`'s head into `main`, as in
   the candidate step ("Gate the merged result", above).
5. **Ask the owner** (one decision card or message). A release always needs the owner's
   go-ahead.
6. Fetch again and confirm both heads are still the ones gated (re-gate if either moved).
   Merge with a **merge commit**, title `release: <date> (#N)`, body listing the PRs, by
   the same command as for a candidate.
   Record the sha of that merge commit. Then, with the owner's go-ahead, tag that sha (not
   whatever `main`'s head is by then, which a hotfix may have moved) `vX.Y.Z`, the version of
   `CHANGELOG.md`'s newest section (ADR-0024; a GitHub release from that section, marked
   pre-release while the major version is 0), and run `CIRCLE_BRANCH=main bash .circleci/check_no_session_links.sh`
   on it.
7. After the release: update the trackers (#21, #25) for what reached `main`, re-ingest the
   wiki from `main` (`.claude/rules/wiki-upkeep.md`), and move released rows off the
   work-in-progress page.

## Releasing before the cutover

Until `develop` exists (ADR-0024, decision 5), a release is cut on `main` itself: when
`make release-check` prints `RELEASE SUGGESTED` (or the owner asks), open a normal PR into
`main` that adds any changelog line the check reports missing and moves the
`[Unreleased]` lines under the new version; after its squash-merge, and with the owner's
go-ahead, tag that squash commit `vX.Y.Z` and publish its GitHub release from that section.
A pushed tag is never moved or deleted without the owner; a bad release is followed by a
new patch release.

## Hotfixes

Only for a defect in production that cannot wait for the next release.

1. Ask the owner. Only the owner applies the `hotfix` label; an agent never does.
2. Branch from `origin/main`, open the PR into `main`, and follow `pr-flow.md` in full
   (squash, the one review, the owner's go-ahead).
3. A hotfix is a patch release (ADR-0024, decision 6). It is the one exception to the
   `[Unreleased]` rule in `pr-flow.md`: its PR writes its changelog line straight under a
   new `## [X.Y.Z] - YYYY-MM-DD` section, placed above the newest released version on
   `main`. Pick X.Y.Z as the next patch above the highest version anywhere: every tag
   (`git fetch origin --tags`) and every version section on `develop` or `staging` not yet
   tagged. If a pending candidate already holds that version, the candidate is re-cut to a
   new version on `develop` and gated again before it is promoted; a version is never used
   twice. After the merge, with the owner's go-ahead, tag the squash commit `vX.Y.Z` and
   publish a GitHub release from that section, marked pre-release while the major version
   is 0. The back-merges below carry that section to `develop` and `staging`.
4. After it merges, open merge-commit PRs from `main` into `develop` and into `staging`
   (the back-merges, merged by the candidate step's command, and gated on the merged result
   like any promotion, "Gate the merged result" above) so the fix is not lost at the
   next promotion. If the back-merge into `staging` conflicts, do not resolve it on another
   branch (`promotion-path` refuses that head): close it, back-merge into `develop`, resolve
   there, and promote `develop` to `staging` as usual.

## The PR-description footer

The cloud GitHub tools append one fixed footer line to every PR description they write. The
guard skips that exact line in a PR description (ADR-0021, the owner's ruling of
2026-12-04), so it no longer has to be deleted by hand. Everything else in `pr-flow.md`,
step 0, still holds: never write any footer or link yourself, keep the body in a scratch
file, and write the squash or merge message by hand so the description never reaches
history. A footer in any other form, in a title, or with anything else on its line, still
fails the guard.
