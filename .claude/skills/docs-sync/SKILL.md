---
name: docs-sync
description: Keep the knowledge wiki, CHANGELOG.md and facts repeated across the docs in step, and cut a release from the changelog. Use after a pull request merges, before opening or marking ready a pull request, before a release candidate or release, when bumping a version or a fact that more than one file states (the metric table's version, the minimum Python), and in the weekly wiki check. Runs scripts/docs_sync.py, applies its mechanical fixes and does the rest by the named workflow.
---

# docs-sync: the wiki, the changelog and the docs, in step

Three records fall out of step when an agent updates one and forgets the others:

| Record | Kept current by | Drifts when |
|:--|:--|:--|
| The wiki (`knowledge/`) | `make wiki` from `main`, and the work-in-progress page by hand (`.claude/rules/wiki-upkeep.md`) | a PR merges and nobody re-ingests; a PR opens, merges or closes and its row is not updated |
| `CHANGELOG.md` | one line per PR under `[Unreleased]`, versions cut from it (ADR-0024) | a PR lands without its line; a `#PR` placeholder stays; a version section and its link references disagree |
| Facts stated in more than one file | the source file named in `config/docs-sync/claims.json` | one file is bumped and the others are not |

`scripts/docs_sync.py` checks all three in one run (`make docs-sync`). This skill is the
procedure around it. It changes no rule: `pr-flow.md`, `wiki-upkeep.md`, `promotion-flow.md`
and ADR-0024 still say what must be done; this says how to see that it was.

## What runs where

- **In every CI build** (`make test`): `tests/test_docs_sync.py` holds the committed tree to
  the `claims` and `changelog-format` checks. A bump in one file that misses another, or a
  version section whose link references disagree, fails the build.
- **On demand** (this skill): `changelog-coverage`, `wiki-ingest`, `wiki-wip` and the `#PR`
  placeholder part of `changelog-format`. They depend on what merged since or on a PR number
  that does not exist before the PR opens, so they would fail CI or the local gate at the
  wrong moment; you run them at the moments below and repair what they find. A placeholder
  that reached `main` shows up in the next run after a merge: fill it in your next PR.

## When to run it

| Moment | Command | Then |
|:--|:--|:--|
| Starting a task that will open a PR (the wiki-upkeep regular check) | `git fetch origin`, then `make docs-sync DOCS_SYNC_ARGS=--github` | Repair the wiki findings in your PR (below) |
| Your PR is open and has its number | `make docs-sync DOCS_SYNC_ARGS="--fix --pr <N> --only changelog-format"` | Commit; this is the "add the PR link" commit `pr-flow.md` step 2 asks for |
| Before the final gate run of a PR | `make docs-sync DOCS_SYNC_ARGS=--github` | Every finding your PR caused is gone; say which remain and why in the PR's "Not verified" |
| You bumped a version or a repeated fact | `make docs-sync DOCS_SYNC_ARGS="--fix --only claims"` | Read the diff; every rewritten line must still read true |
| After a merge (pr-flow step 7) | `git fetch origin --tags`, then `make docs-sync DOCS_SYNC_ARGS=--github` | Coverage gaps and a RELEASE SUGGESTED notice go to the owner; wiki findings go in your next PR |
| Cutting a release (below) | `python3 scripts/docs_sync.py cut-release <X.Y.Z> --summary "<text>"` | Only with the owner's go-ahead |

Exit 0 means in sync; 1, drift remains (each finding printed with its repair); 2, a broken
input or a failed git or GitHub call. Never call a check done on exit 2.

## Repairs, check by check

- **`claims`.** `--fix` rewrites each mention to the source's value. A frozen fixture that
  carries its own hash (the metric table's `table_identity.json`) is not a mention: refresh it
  by hand with its hash, as its test says. When the finding says
  "pattern lost", someone reworded the sentence: restore the fact, or update the mention's
  pattern in `config/docs-sync/claims.json` in the same PR. Never delete a mention to get
  green. When a source "matches N times", tighten its pattern.
- **`changelog-format`.** `--fix` rebuilds the link references at the foot from the version
  sections; `--fix --pr N` fills the `#PR` placeholders on lines your branch added under
  `[Unreleased]` (`--pr` needs `--fix`; added means not on `--main`, `origin/main` by default,
  so fetch it first). A placeholder already on `main` belongs to an earlier PR: find that PR
  (`git log -S` on the line) and fill it by hand, as for one in a released section. A line of
  `main`'s that your branch moved still counts as `main`'s, and one you filled by hand is
  accounted for; when your own placeholder lines have the same text as the moved one (a
  wrapped link-only line), it reports them all rather than guess. If your branch reworded or deleted one of `main`'s placeholder lines, the
  check cannot tell your placeholder lines from a rewording of it, so it fills none and reports
  them ("could not tell which this branch added"): fill yours by hand. Sections out
  of order are fixed by hand. Fenced code blocks are skipped.
- **`changelog-coverage`.** `--fix` adds a draft line for each merged PR the changelog misses,
  under its group. Reword each one for a reader who did not see the PR, then commit. This
  writes into `[Unreleased]`, so do it in a PR of your own or the one you are on; never on
  `main`, `develop` or `staging` directly.
- **`wiki-ingest`.** Merge `origin/main` into your branch, run `make wiki`, add the ingest
  entry to `knowledge/_meta/log.md` (SCHEMA, workflow 1), and check `make wiki-check` and a
  clean `git status --short` after a second `make wiki`. Never hand-edit a generated page.
- **`wiki-wip`.** Edit `knowledge/synthesis/syn-work-in-progress.md` by hand from GitHub's open
  list: drop merged and closed rows (and their lines under "What changes in the wiki when each
  merges", once the ingest carries them), add a row for each open PR, and update each head sha. Only `--github` or `--open-prs` sees
  GitHub; offline, the check sees only rows for PRs that merged. The row of the PR that carries
  the page's edit names no head, since a commit cannot name its own sha (SCHEMA, "Keeping the
  wiki current"); the check prints a notice for every open PR whose row names no head instead of
  comparing it, so read those notices.

After repairs, re-run the same command and quote its last line and exit code in the PR's
evidence: `docs-sync: 0 drift finding(s), …`, exit 0.

## The bump: a version or a repeated fact

1. Change the source file named in `claims.json` (for example the metric table's `version:`).
2. `make docs-sync DOCS_SYNC_ARGS="--fix --only claims"` rewrites every mention.
3. Read the diff. A mention that now reads wrong (a test-strategy sentence about what the old
   version held) is fixed by hand.
4. When the bump is a new fact that more than one file states, add a claim to
   `config/docs-sync/claims.json` in the same PR: one source pattern that matches exactly once,
   and one mention per other file, each with exactly one capturing group. The committed-tree
   test then holds it in every build.

## Cutting a release

A release is the owner's decision (ADR-0024, `.claude/rules/promotion-flow.md`). The tool
prints `RELEASE SUGGESTED` with the version and the reason when the policy's thresholds are
met: put that to the owner in one message, and go on only with their go-ahead. It counts
`HEAD`, as `make release-check` does, so on a feature branch it includes the branch's own
commits: quote it from an up-to-date `main` after a merge, not from a branch.

1. Before the cutover (no `develop`): a normal PR into `main`. After it: a normal PR into
   `develop` before the release-candidate promotion.
2. `make docs-sync DOCS_SYNC_ARGS="--fix --only changelog-coverage"`, reword the draft lines.
3. `python3 scripts/docs_sync.py cut-release <X.Y.Z> --summary "<two lines>"`. It refuses a
   version that is not above the newest section, an empty summary, a date that is not a calendar
   date, an empty `[Unreleased]` (a fenced example is not a line) and one that still holds a
   `#PR` placeholder.
4. `make docs-sync DOCS_SYNC_ARGS="--only changelog-format,changelog-coverage"` exits 0.
5. Tag `vX.Y.Z` only with the owner's go-ahead, and publish its GitHub release from that
   section (`promotion-flow.md`). Before the cutover, tag the squash commit of the PR from
   step 1. After it, that PR only cuts the version on `develop`: the release still goes through
   both promotions, and the tag goes on the recorded `staging`-to-`main` release merge commit.
   Never move a pushed tag.

## Limits

- The claims registry checks only the facts it lists. A fact repeated in prose that no claim
  names is still the author's to keep true (`pr-flow.md` step 2: "counts, versions, paths and
  commands named in prose are still true").
- `wiki-ingest` compares `main` with the last ingest in the log; it does not run `make wiki`.
  `make wiki-check` remains the check of the wiki's own pages.
- `--github` reads the open PR list with `gh api`; it writes nothing to GitHub. Tracker issues
  (#21, #25, #52, #37, #45) are not checked; record shipped work there by
  `.claude/rules/roadmap-trackers.md`.
