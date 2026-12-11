# Roadmap trackers: read them first, claim live work, record what shipped

Tracker issues are the roadmap of this repository's work, and the place where the owner and
the sandbox maintainers see progress. Their bodies are the source of truth for status; the
wiki's status pages summarise them and point at them. As of 2026-12-04:

| Tracker | What it tracks |
|:--|:--|
| **#21** Core extraction schemas | Every schema version and rollout step: the roadmap, the round log, where each version lives (pinned links), pending owner defaults |
| **#25** Label repair and revision | Label repair, silver gaps and gold gate rounds: the roadmap, pending owner rulings |
| **#52** Scoring engine (Dojo) refactor | The Dojo's refactor steps, one feature issue each |
| **#37** Mailroom MCP gateway | The gateway and stage contract phases, one issue each |
| **#75** Launcher CLI and TUI | The `mailroom` command surface (ADR-0025) and the live-run launcher (ADR-0029): steps C1 to C6 |
| **#70** Agent development loop | The plan, build and review loop of the agents that develop this repository (not the production pipeline): steps A0 to A6 |
| **#45** Evidence map | Not a roadmap: one row per piece of shipped work with its PR and squash commit, and per piece of open work with its owner |

A new roadmap tracker is added to this table in the pull request that first points agents at
it. Each roadmap tracker carries a table headed **"Live work: in progress, do not start"**:
one row per step an active thread owns (work, branch and head, PR, and state with its own
UTC time in the row).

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
starts it too. An issue body edit replaces the whole body and is not conditional, so two
agents editing at once can erase each other's rows; the steps below narrow that window and
catch a lost claim, they do not make it impossible.

1. Claim on **one** tracker: the one whose roadmap lists the step (a step listed on two
   names the other tracker in its row there). Read the body **immediately** before you
   write it, then add your row (work, branch, state `claimed` with the UTC time in the row)
   and write the body at once. Do this before you write any code or docs for the step. The
   branch need not exist yet.
2. Read the body back. If another row claims the same step, the earlier UTC time wins: if
   that is not yours, remove your row and coordinate with its owner ("Before you start",
   item 2). If your row is missing, another write erased it: claim again from step 1.
3. Check that your row is still there before your first commit and again at your first
   push; claim again if it is gone. At the push check, apply step 2's rule again: if
   another row now claims the same step with an earlier UTC time, do not push; coordinate
   with its owner. A write from a stale read can still erase a row after its owner's last
   check; that residual race is accepted, and the open-PR check in
   `.claude/rules/parallel-work.md` is what catches it before a second PR opens.
4. Keep the row's branch, head, PR and state current when you first push or open the PR,
   and when the scope changes.
5. A claim does not expire on its own. A row that looks stale (no commits on its branch for
   a long time) is still owned: tell the owner, who alone may release it.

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
   Add the same shipped work as a row on the evidence map, #45.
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
  cloud session gets a tool footer appended, so write a tracker only at these points, each
  batching everything due then: the claim, the first push or PR opening, a scope change,
  the merge, and the end of work that does not merge (a PR closed unmerged, work stopped
  halfway, or a gate round finished). After each write, name the issue in your reply as carrying a footer, so the
  owner can keep their list of footers to remove by hand; then follow `.claude/rules/pr-flow.md`, step 0, fallback: ask the owner to delete
  the footer by hand, or, when the write is refused, give the owner the new text to paste.
- When a tracker's own "How this issue is kept current" section and this rule differ on
  claiming or recording, this rule wins; bring that part in line at your next write. Keep
  the tracker's extra instructions that this rule does not cover, such as adding a row to
  the evidence map #45 when work ships.
- Keep the tracker public-safe: counts, ids, hashes, paths and commands only; no document
  text, names, tokens, local paths or session links.
- The wiki follows the tracker: update `knowledge/synthesis/syn-core-extraction-schemas.md`
  and `syn-work-in-progress.md` as `.claude/rules/wiki-upkeep.md` says.
