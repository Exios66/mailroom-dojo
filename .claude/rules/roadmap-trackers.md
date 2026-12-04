# Roadmap trackers: read them first, claim live work, record what shipped

Two GitHub issues are the roadmap of this repository's core work, and the place where the
owner and the sandbox maintainers see progress. Their bodies are the source of truth for
status; the wiki's status pages summarise them and point at them.

| Tracker | What it tracks |
|:--|:--|
| **#21** Core extraction schemas | Every schema version and rollout step: the roadmap, the round log, where each version lives (pinned links), pending owner defaults |
| **#25** Label repair and revision | Label repair, silver gaps and gold gate rounds: the roadmap, pending owner rulings |

Both carry a table headed **"Live work: in progress, do not start"**: one row per step an
active thread owns (work, branch and head, PR, state with a UTC time).

## Before you start

1. Read the tracker for your area: its roadmap, its live-work table and its pending owner
   rulings. Then do the open-PR check in `.claude/rules/parallel-work.md`.
2. **If your step is in the live-work table, do not start it.** Coordinate with its owner
   (build on their branch, or wait), and never open a parallel branch or PR for it or push
   to that branch. A row's state can be older than its branch: read the branch's newest
   commit too.
3. A pending owner ruling blocks the work that depends on it
   (`.claude/rules/label-work.md`).

## Claim the step

Claim a roadmap step **before you start work on it**, not at your first push: a claim
added later leaves a gap in which another agent reads the table, finds the step free and
starts it too.

1. Add the step's row to the live-work table (work, branch, state `claimed` with the UTC
   time) before you write any code or docs for it. The branch need not exist yet.
2. Read the tracker body back. If another row claims the same step, the earlier UTC time
   wins: if that is not yours, remove your row and coordinate with its owner
   ("Before you start", item 2).
3. Keep the row's branch, head, PR and state current when you first push, when the PR
   opens and when it changes scope.

## Record what shipped, with its evidence

Work on a roadmap step is not done until its tracker says so. When its PR merges into
`main`, in the same session, update the tracker body:

1. Tick the roadmap item if it is not ticked yet, and make its note say it is on `main`,
   with the squash sha (#21's legend ticks an item once it is built and reviewed).
2. Add a dated entry that carries the evidence of the shipped work. On #21 it is a row in
   the **Round log**, and the links in **Where the schemas are** move to the merged
   commit; on #25 it is a line in the log table under **How this issue is kept current**.
   The entry carries:
   - the PR number and the squash commit on `main` (short sha);
   - pinned links to what shipped (`blob/<12-char sha>/<path>`, each URL under about 145
     characters, so the server does not break it);
   - the gates run on the merged head, each with its command, exit code and summary line
     (`.claude/rules/evidence-contract.md`), and what was not verified;
   - for a schema version or contract, its id and hash, and what replaces what.
3. Remove the step's live-work row, and update the dated status line at the top (#21's
   **Last updated**, #25's **Status**).
4. Re-read the body and check every link and sha against `main`.

A PR that closes unmerged, or work that stops halfway, updates the row instead: its state,
or a hand-off (`.claude/rules/orchestration.md`).

## How to write it

- Only the orchestrator writes to a tracker. Subagents never edit GitHub
  (`.claude/rules/orchestration.md`, rule 6); a subagent returns the evidence in its report
  for the orchestrator to record.
- Edit the issue body; never post a comment from a cloud session. Every body write from a
  cloud session gets a tool footer appended, so batch the session's tracker edits into as
  few writes as you can (the live-work claim is the exception: it goes in before you
  start, as above), then follow `.claude/rules/pr-flow.md`, step 0, fallback: ask the owner to delete
  the footer by hand, or, when the write is refused, give the owner the new text to paste.
- When a tracker's own "How this issue is kept current" section and this rule differ, this
  rule wins; bring that section in line at your next write.
- Keep the tracker public-safe: counts, ids, hashes, paths and commands only; no document
  text, names, tokens, local paths or session links.
- The wiki follows the tracker: update `knowledge/synthesis/syn-core-extraction-schemas.md`
  and `syn-work-in-progress.md` as `.claude/rules/wiki-upkeep.md` says.
