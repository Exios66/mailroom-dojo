# Working beside other agents

Several agents work in this repository at once, each in its own thread and branch, and most
of them cannot see each other. Two agents building the same step, or two PRs editing the same
lines, waste a day of work and leave merge conflicts for the owner. This rule binds every
agent that starts work meant for a pull request.

## Before you start

1. **List what is open, from GitHub**, not from local refs:

   ```bash
   gh api 'repos/Exios66/mailroom-dojo/pulls?state=open&per_page=100' \
     --jq '.[] | "#\(.number) draft=\(.draft) \(.head.ref) \(.head.sha[0:7]) base=\(.base.ref) \(.title)"'
   ```

   Draft PRs count: a draft is someone's live work.
2. **Check who owns the step.** Read `knowledge/synthesis/syn-work-in-progress.md` and the
   live-work table on the tracker issue for your area (#25 for labels, #21 for schemas,
   #52 for scoring, #37 for the MCP gateway; `.claude/rules/roadmap-trackers.md`). The table can be newer than the wiki; the newest commit on
   the named branch is newer than both.
3. **If your step is owned**, coordinate with its owner: build on or stack over their
   branch, or wait. Do not open a parallel branch or PR for the same step, and never push
   to another thread's branch. If it is not, claim it: add its row to the tracker's
   live-work table before you start work, then read it back (`.claude/rules/roadmap-trackers.md`).
4. **If your work touches the same files as an open PR**, list them:

   ```bash
   gh api 'repos/Exios66/mailroom-dojo/pulls/<n>/files?per_page=100' --jq '.[].filename'
   ```

   Then either base your branch on that PR's branch (and say so in your PR: it is stacked,
   `.claude/rules/pr-flow.md`, step 4) or wait for it to merge. Prefer waiting when it is
   close to merging; prefer keeping your edits off its lines when it is not.

## Files that conflict most

These files are edited by almost every PR. Keep your change to them small and late, and
expect to merge `origin/main` before you push.

| File | Why it conflicts | How to resolve |
|:--|:--|:--|
| `README.md` layout map | Every new folder adds a line in the same tree | Keep both sides' lines in tree order, then `make layout` |
| `knowledge/_meta/log.md` | Append-only; every ingest and lint adds an entry | Keep every entry from both sides, in date order |
| `knowledge/synthesis/syn-work-in-progress.md` | One row per open PR | Keep both sides' rows; re-check each against GitHub |
| Generated wiki pages and `knowledge/_meta/graph/` | Re-ingested from different `main` commits | Never hand-merge: take `origin/main`'s side, then `git fetch origin main && make wiki` |
| `CLAUDE.md`, `AGENTS.md`, `.claude/rules/` | Governance PRs often run in parallel | Re-read both sides; one fact must read the same in every file that repeats it |
| `docs/plans/README.md` | Each new design adds a row and an override note | Keep both rows, newest first |
| `CHANGELOG.md` | Every PR adds a line under `[Unreleased]` (ADR-0024) | Keep both sides' lines, each in its group |

Resolve with `git merge origin/main` on your branch (no rebase, no force-push), re-run the
gates the merged files need, and say in the PR which files you merged by hand.

## While you work

- Re-check the open PR list before you push and before you open a PR. A sibling may have
  opened or merged one since you started.
- When a PR you depend on merges, merge `origin/main` into your branch and re-run the gates;
  when it is a stacked base, retarget your PR to `main` first (`pr-flow.md`, step 4).
- When you open, merge or close a PR, update its row in `syn-work-in-progress.md` and the
  tracker's live-work table (`.claude/rules/wiki-upkeep.md`); when it merges, record the
  shipped work with its evidence on the tracker (`.claude/rules/roadmap-trackers.md`).
- A thread that stops before its work is done leaves a hand-off: the branch, the head sha,
  what is verified and how, and what comes next (`.claude/rules/orchestration.md`).
