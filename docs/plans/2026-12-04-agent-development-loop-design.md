# The agent development loop: plan, build, review, learn

**Decision records:** none yet. ADR-0022 is proposed in section 12 for the review-tier change;
it is written with step A2, not in this pull request. This design amends no current design. Once
its steps land it amends the agent rules (`.claude/rules/orchestration.md`, `pr-flow.md`) and
`AGENTS.md`, section 9; section 9 below lists every file and when it changes.

Status: **draft, for the owner to iterate on.** Nothing is built. Roadmap tracker: #70 (steps A0
to A6). The decisions needed are consolidated in section 12.

## Intent and why

The owner asked for an improvement loop for the agents and subagents that build this repository:
the plan, build and review stages should hand work to each other cleanly, review findings should
flow back into the plan and into the prompts, the loop should be written into the core agent
instruction files, and a graph of the subagent work process should let an agent find its own
bottlenecks from its own runs.

This is the **construction layer**. It is deliberately separate from the production
document-triage loop:

| | This design (agent development loop) | The production improvement loop |
|:--|:--|:--|
| What improves | Agents, subagents, their prompts, tiers and rules | The document-triage pipeline: policies, thresholds, prompts that score documents |
| Measured by | Pull requests, reviews, review findings, fix rounds, tokens and cost per step | The Dojo over run records (scores per tier, review volume, cost per document) |
| Where it lives | `.claude/`, `CLAUDE.md`, `AGENTS.md`, `tools/agent_loop/` (planned), `docs/reports/agent-loop/` (planned) | `packages/`, `config/`, `labels/`, tracker #54 and the threshold method |
| Data | Repository metadata and agent telemetry; never document text or label values | Run records |

The two share no code, config or data. Nothing here touches a run record, a label, a score or the
engine, and no step here makes a model call in a test.

The aim, in one line each:

1. **Clear hand-offs.** Each stage hands the next a short card with fixed fields (section 2).
2. **Findings go back to their cause.** A design gap goes back to the plan, a brief gap to the
   brief, a defect to the build, a missed check to the reviewer's prompt (section 3).
3. **Reviewers learn from their misses.** The Sonnet first-pass reviewer learns from what Opus
   found and it missed; the Opus reviewer learns from what the bots found after it (section 4).
4. **Every step is measured.** Role, model, effort, tokens, time, outcome and rework, per step
   and per pull request (section 5).
5. **The process is a graph agents can read.** Nodes are roles and steps, edges are hand-offs,
   annotated with counts, rework, rejections and cost, plus computed bottleneck signals
   (section 6).
6. **Lower cost for the same or better quality.** Routine work on Haiku 5.5 or Sonnet 5.5, Opus
   for judgement, Opus review weight above Sonnet's (sections 4 and 10).

## 1. Evidence: what today's pull requests show

Read on 2026-12-04 at about 21:40 UTC from GitHub, for 13 of this repository's pull requests
(#16, #18, #34, #35, #44, #53, #60, #61, #63, #65, #67, #68, #69: the feature, design and rule
PRs active on 2026-12-03 and 2026-12-04, leaving out wiki refreshes, #62 and #64; #44 had no review
thread and is left out of the table). The command is under
"How it was measured". These are counts of what bots and threads show, not
judgements of validity: a bot comment is a claim until someone verifies it.

| PR | State | Review threads | Resolved | Resolved with the commented line unchanged | Bot comments by flagged severity |
|:--|:--|--:|--:|--:|:--|
| #16 | merged | 47 | 47 | 9 | CodeRabbit 24 Major, CodeAnt 9 orange, Bugbot 1 Medium |
| #18 | merged | 17 | 17 | 7 | CodeRabbit 1 Major, Bugbot 2 Medium |
| #34 | merged | 6 | 6 | 1 | CodeAnt 1 orange |
| #35 | merged | 7 | 7 | 2 | Bugbot 1 High and 1 Medium, CodeRabbit 2 Major, CodeAnt 1 orange |
| #53 | merged | 7 | 7 | 6 | CodeAnt 5 Major and 1 orange, Bugbot 1 Medium |
| #60 | merged | 1 | 0 | 0 | CodeAnt 1 Major (thread open at merge) |
| #65 | merged | 4 | 4 | 1 | CodeAnt 3 orange, Bugbot 1 Medium |
| #61 | open | 3 | 3 | 1 | CodeAnt 1 orange |
| #63 | open | 12 | 12 | 10 | CodeAnt 9 Major and 3 orange |
| #67 | open | 15 | 15 | 12 | CodeAnt 7 Major and 7 orange, Bugbot 1 Medium |
| #68 | open | 6 | 6 | 2 | CodeAnt 4 Major and 1 orange, Bugbot 1 Medium |
| #69 | open | 2 | 2 | 0 | CodeAnt 2 Major |
| **Total** | | **127** | **126** | **51** | |

What this says, and what it does not:

- **Bots keep raising findings after the Opus pre-PR review.** The rule gives every pull request
  one Opus review before its first push (`.claude/rules/pr-flow.md`, step 3; whether each of
  these had one was not checked), and 12 of the 13 read (all but #44, which drew no inline bot
  comment) still drew bot comments flagged Major, High, Medium or orange. Some were real: PR #15 exists
  only to fix "five hardening fixes from late bot findings", and the coordinator reports real
  bugs caught by Bugbot, CodeRabbit and CodeAnt today. How many of the 127 were valid is **not
  measured**; step A3 measures it.
- **51 of 126 resolved threads (40%) were resolved with the commented line unchanged.** That is
  a proxy, not proof of an unfixed finding: a valid rebuttal, or a fix made elsewhere, also
  leaves the line unchanged. It is the population a resolution check has to look at, and today
  nothing records which of the 51 were rebuttals. The coordinator reports cases where a finding
  marked resolved was not fixed.
- **Duplicate fix rounds happened.** On #18, an agent outside this project pushed fixes for each
  bot review within 5 to 10 minutes, twice, while a project thread fixed the same findings
  locally; both local rounds were wasted (project notes, 2026-12-04).
- **A third kind of reviewer now writes into pull request bodies.** #62 and #63 carry a "Review
  checkpoint" section from a non-Claude model reviewer, with reproduced probes. Its findings are
  a review source the loop must read as well.
- **No per-step cost data exists.** Nothing records which subagent ran on which model, for how
  many tokens, or how often a step was redone. The Review log in the PR template records the
  review's tier and verdict only.

How it was measured (scratch script, not committed): for each PR, `gh api
repos/Exios66/mailroom-dojo/pulls/<n>/comments` for bot comments, matched on the bots' severity
markers; `gh api repos/Exios66/mailroom-dojo/pulls/<n>/ccr/review_threads` for `resolved` and
`outdated` (a resolved thread that is not outdated is counted as "line unchanged"). Step A3 turns
this into a tested script.

## 2. The loop: stages, roles and hand-off cards

```mermaid
flowchart LR
  P[Plan<br/>orchestrator, Opus] -->|brief card| B[Build<br/>implementer Opus /<br/>scoped-worker Sonnet /<br/>runner Haiku]
  B -->|review packet| R1[First pass<br/>Sonnet reviewer]
  R1 -->|findings| F[Fix and verify<br/>orchestrator]
  F -->|review packet| R2[Required review<br/>Opus]
  R2 -->|findings| F
  F -->|push| R3[Bots and external<br/>reviewers]
  R3 -->|triaged findings| F
  F -->|merge packet| M[Merge gate<br/>owner go-ahead]
  M -->|loop record| L[Learn<br/>retro and ledgers]
  L -.->|prompt lines| R1
  L -.->|prompt lines| R2
  L -.->|rule or tier change| P
  F -.->|plan gap| P
  F -.->|brief gap| B
```

Solid edges are hand-offs; dotted edges are feedback. The stages map onto today's roles in
`.claude/rules/orchestration.md` without new authority: subagents still never push, comment,
merge or spend.

| Stage | Who | Model and effort | Produces |
|:--|:--|:--|:--|
| Plan | Orchestrator | Opus | A design or plan when the change needs one, then one brief card per subagent |
| Build | `implementer`, `scoped-worker`, `runner` | Opus medium or higher; Sonnet high; Haiku high | Commits and a build report |
| First-pass review | `first-pass-reviewer` (new, A2) | Sonnet high | Findings, with a probe each |
| Fix and verify | Orchestrator, or an `implementer` for a hard fix | Opus | Fix commits, red-then-green tests, re-run gates |
| Required review | `pre-pr-reviewer` or `adversarial-reviewer` (decision D2) | Opus high | Verdict and findings |
| Bot triage | `runner` sorts, orchestrator verifies | Haiku high, then Opus | Each bot finding classified and dispositioned |
| Merge gate | Orchestrator, owner's go-ahead | Opus | The pinned squash merge |
| Learn | Orchestrator at merge; the weekly retro | Opus for proposals; Haiku runs the scripts | A loop record; ledger lines; at most three proposed changes |

### Hand-off cards

Each card is short, plain text with fixed fields, so the receiving stage starts warm and the
harvester (A3) can read it. Cards carry ids, paths, shas, counts and commands, never document
text, names, tokens or links.

| Card | From → to | Fields | Where it lives |
|:--|:--|:--|:--|
| Brief card | Plan → Build | goal (the owner's ask, summarised), slice owned, context it cannot find cheaply (files, decisions, wiki pages), boundaries, acceptance check, return format, tier and effort chosen and why, loop id | The Agent call's prompt (today's brief, `orchestration.md`, "Writing a brief", plus three fields: tier reason, loop id, acceptance check as a command) |
| Build report | Build → Review | paths changed, commits, commands with exit codes, what it could not verify, open questions, **"was the brief right?"** (yes, or the missing piece) | The subagent's final message; its digest goes into the loop record |
| Review packet | Build → Review | the request summary, base and range, branch, draft PR description without its Review log, gates with exit codes | Fixed by `pr-flow.md`, step 3 (unchanged) |
| Findings | Review → Fix | the reviewer's existing return format, plus a **root-cause stage** per finding (section 3) | The reviewer's final message |
| Review responses | Fix → Merge | one row per finding and per review thread: fixed in `<sha>` with its test or probe, or not valid with the reason, or out of scope with the follow-up | A new "Review responses" table in the PR body (A1) |
| Loop record | Merge → Learn | the PR's steps as rows (stage, role, model, effort, tokens, minutes, outcome) and its findings by source, severity and stage | A new "Loop record" block in the Review log (A1); the harvester reads it |

The build report's "was the brief right?" line is the cheapest feedback edge in the loop: a
subagent that had to discover a fact the orchestrator knew is a brief gap, and briefs improve
from those answers (section 3).

## 3. Feedback: every finding goes back to its cause

### The finding taxonomy

Every finding, from any reviewer, bot or the owner, gets four tags. The first three are set by
whoever triages it; the disposition by the orchestrator.

| Tag | Values |
|:--|:--|
| Source | `first-pass` (Sonnet), `required` (Opus), `adversarial`, `bot:coderabbit`, `bot:codeant`, `bot:bugbot`, `external` (a non-Claude checkpoint reviewer), `owner`, `ci` |
| Severity | The reviewer's own: BLOCKING, MAJOR, MINOR; bots mapped (Critical or High → BLOCKING, Major, Medium or orange → MAJOR, the rest → MINOR) |
| Root-cause stage | `plan` (the design or plan was wrong or silent), `brief` (the subagent lacked a fact or boundary), `build` (a defect in the code or docs), `test` (a test that could not fail, or none), `docs-drift` (prose no longer matches the code), `governance` (a rule or guard gap), `review-miss` (a reviewer saw the code and missed it) |
| Disposition | `fixed:<sha>`, `rebutted:<reason>`, `deferred:<issue>`, `duplicate:<finding>` |

### Where each kind goes back

| Root-cause stage | The fix goes to | Learning edge |
|:--|:--|:--|
| `plan` | Amend the design or plan in the same PR, or open a follow-up and say so | Counted per design; a design that draws three or more plan findings gets a review before its next step starts |
| `brief` | The fix itself, plus one line in the brief checklist if it would recur | The build report's "was the brief right?" answers feed the same list |
| `build` | A fix commit with a red-then-green test (today's rule) | None beyond the count, unless a reviewer missed it |
| `test` | A test that can fail, shown with a mutation (R8, today's rule) | Counted per package for the test-suite review (`test-suite-upkeep.md`) |
| `docs-drift` | The docs fix and the probe that shows it | Counted; a spike suggests a docs check worth automating |
| `governance` | A rule or guard change in its own PR, with the adversarial review | Always reported to the owner |
| `review-miss` | The finding is fixed as above, and the miss is recorded against each reviewer that saw that head | Becomes a ledger line (section 4) |

A **review miss** is precise: a finding confirmed valid on head *H* is a miss for every
earlier reviewer that reviewed a head containing the same defect. The harvester (A3) computes it
from the review shas and the finding's line history; until A3 lands, the orchestrator records it
by hand in the loop record.

### Resolution integrity

Today 51 of 126 resolved threads had their line unchanged and no record of why (section 1). The
fix is a rule plus a check:

- A review thread is resolved only after its row in "Review responses" says `fixed:<sha>` or
  `rebutted:<reason>`. Resolving without a row is a red merge gate item.
- The harvester flags a resolved thread whose line is unchanged on the merge head and whose row
  is missing or says `fixed` with a sha that does not touch the file. The flag is a merge gate
  check (A3), not a comment.

### No duplicate fix rounds

From the #18 lesson:

- Before fixing review findings on a pull request, the fixer takes a **fix lease**: its branch
  and the UTC time in the tracker's live-work row (the row already exists for roadmap work; A1
  adds a "fixing" state). A lease older than 60 minutes with no new commit lapses.
- On a pull request another agent wrote, wait about 15 minutes after a bot review and fetch
  the branch before fixing anything (the project's standing lesson, written into
  `parallel-work.md` in A1). If that agent pushed, verify its commits instead of redoing them.
- The harvester counts duplicate rounds: two authors' commits touching the same thread's lines
  within 60 minutes.

## 4. Tiered review, and prompts that learn from misses

### The tiers

The owner's standing preferences are: routine steps on Haiku 5.5 or Sonnet 5.5; Sonnet as the
first-pass reviewer with its prompt refined over time from Opus findings; Opus reviews weigh more
than Sonnet's and an Opus review is required before merge. Today's rule is one Opus review per
PR. The proposal:

1. **First pass, Sonnet 5.5, effort high**, before the first push, on every PR over about 40
   changed lines (decision D1). A new `first-pass-reviewer` agent works through the same
   checklist as `pre-pr-reviewer` plus its own lessons ledger. Its job is to catch the cheap,
   mechanical findings (paths that do not exist, stale counts, tests on shared `/tmp` paths,
   missing evidence) so the Opus pass spends its tokens on judgement.
2. **The required Opus review, effort high**, after the first-pass fixes, on the final head.
   Exactly one per PR, as today; a second only under today's rule (the fixes changed the design
   or added more than about 150 lines). Which Opus agent runs it is decision D2.
3. **Bots and external reviewers** after the push, triaged as in section 3.

Weighting rules, so the cheaper pass never weakens the gate:

- A Sonnet READY never satisfies the merge gate; only the Opus review does.
- Where Sonnet and Opus disagree on a finding, Opus's call stands unless the orchestrator
  reproduces Sonnet's probe; the reproduced output decides, not the tier.
- A Sonnet BLOCKING finding is acted on only after the orchestrator reproduces its probe,
  because Sonnet's precision is not measured yet (section 6 measures it).
- The review cap becomes: at most one Sonnet pass and at most two Opus reviews per PR.

### The lessons ledgers

Two ledgers, each a section of its reviewer's agent file, each line with provenance:

| Ledger | Learns from | Line format |
|:--|:--|:--|
| First-pass (Sonnet) | Opus findings, confirmed valid, that the Sonnet pass missed on the same head | `- <check to make>. (L-S<nn>; from #<pr>, <stage>; hits <n>)` |
| Required (Opus), today's "Lessons from bot reviews" | Bot, external or owner findings, confirmed valid, that the Opus review missed | `- <check to make>. (L-O<nn>; from #<pr>, <source>; hits <n>)` |

Rules that keep the ledgers short and useful:

- **Promote** a miss to a line when the same kind of miss happens on two PRs, or once at
  BLOCKING. One line per pattern, written as a check to make, not as a story.
- **Count hits.** When a review cites a ledger line for a finding, its `hits` goes up (the
  harvester counts citations of the line's id in review output recorded in the loop record).
- **Retire** a line with zero hits over the last 20 reviewed PRs, or fold it into the checklist
  when it hits on most PRs. Cap each ledger at 25 lines.
- **Graduate down.** A line that Sonnet now catches reliably (it hits in the first pass and Opus
  finds no misses of it for 10 PRs) is removed from the Opus ledger, so Opus does not pay for it.
- **Test before shipping a prompt change** (A6): a reviewer prompt change runs on a small replay
  set of past PR heads with known confirmed findings, and ships only if it finds at least what
  the old prompt found. The set is at most five PRs, run once per change, so the check costs a
  handful of Sonnet reviews.

## 5. Telemetry: what to log and where

### Two sources

| Source | What it gives | How |
|:--|:--|:--|
| **GitHub, harvested** (A3) | PRs, commits and their authors, review threads with `resolved` and `outdated`, bot and external review comments with severity, the PR body's Review log, loop record and review responses, timestamps | A read-only script over `gh api`; deterministic; reproducible by anyone with read access; no hooks needed |
| **Agent side** (A4) | Per subagent step: agent type, model, effort, start and end time, tokens in, out and cached, tool-call count, outcome | A `SubagentStop` hook writes one JSON line per step to a local, gitignored log; the orchestrator pastes a digest into the PR's loop record |

The GitHub half carries most of the graph (every review, finding and fix round), costs nothing to
collect, and works for agents in other tools too. The agent half adds cost and tier data. Hook
input carries the agent's type and id (the hooks reference); where tokens come from is **not
verified**: the reference page read for this design shows no token fields in hook input, so A4
starts with a spike to find the cheapest reliable source (the subagent's transcript, or Claude
Code's OpenTelemetry export) before anything is wired.

### The event

One schema for both sources, versioned like every other contract here:

```yaml
# agent-loop event, v1 (proposed)
event: step | finding | thread | commit | review
loop_id: <random id per task, set in the brief card; never a session id>
pr: <number or null>
head: <short sha or null>
stage: plan | build | first_pass | required_review | bot | external | fix | merge | learn
role: orchestrator | implementer | scoped-worker | runner | first-pass-reviewer | pre-pr-reviewer | adversarial-reviewer | bot:<name> | external | owner
model: opus-5.5 | sonnet-5.5 | haiku-5.5 | <bot> | null
effort: low | medium | high | xhigh | max | null
started_utc / ended_utc: <ISO times>
tokens: {input, output, cache_read, cache_write}   # step events only; null when unknown
cost_usd_est: <from a committed price table; null when tokens are null>
outcome: ok | rework | rejected | escalated | abandoned
rework_of: <event id of the step this one redoes, or null>
finding: {source, severity, root_cause_stage, disposition, ledger_line}   # finding events only
```

### Where it lives

| What | Where | Committed? |
|:--|:--|:--|
| Raw step events | `.agent-loop/events.jsonl` in the working tree | No: gitignored (A4). In cloud threads, copied to the project's shared files at the end of the task, because the container does not outlive it |
| Per-PR digest | The PR body: Review log's "Loop record" and "Review responses" | Public PR text: counts, ids, shas and models only |
| Harvested events | Rebuilt on demand from GitHub by the harvester | No: derived |
| Weekly report and graph | `docs/reports/agent-loop/<date>.md` and `.json`, written by the script | Yes, script-written only (reports are never hand-edited) |
| Price table | `config/agent-loop/prices.yaml`, dated, with its source | Yes |

### What is never logged

Prompts, transcripts, subagent output text, document text, label values, file contents, local
paths, session ids or links, names or handles. The event holds our own tokens (ids, shas,
enums, counts, times). A test in A3 and A4 checks a sample event file against an allowlist of
keys and value shapes, and the session-link guard covers the committed reports.

## 6. The process graph

### The model

Built by `tools/agent_loop/` (planned, beside `tools/wiki/`) from the events in section 5.

- **Nodes** are roles at stages: `plan/orchestrator`, `build/implementer`, `build/scoped-worker`,
  `build/runner`, `first_pass/sonnet`, `required_review/opus`, `bot/codeant`, `bot/coderabbit`,
  `bot/bugbot`, `external`, `fix/orchestrator`, `merge`, `learn`. Each node carries: steps,
  tokens, estimated cost, median minutes, and outcomes by kind.
- **Edges** are hand-offs (a card passed) and feedback (a finding sent back). Each edge carries:
  count, median wait, and for feedback edges the findings by severity and root-cause stage.
- **Rework loops** are edges back to an earlier stage (`fix → build`, `required_review → fix`
  more than once, `bot → fix`), drawn dashed and counted per PR.
- **Escapes** are edges from a later reviewer to an earlier one that missed the finding
  (`bot → required_review`, `required_review → first_pass`), the data the ledgers learn from.

### The outputs

- `graph.json`: nodes and edges with their annotations, for agents to read (like the wiki's
  graph exports).
- A Mermaid diagram in the weekly report, which GitHub renders: edge labels carry counts, rework
  edges are dashed, a node's label carries its cost share.
- A per-PR graph on request (`tools/agent_loop/agent_loop.py graph --pr <n>`, planned), for a
  retro on one PR.

An illustrative shape, from the section 1 counts (bot findings are raised, not confirmed, and
no step cost exists yet):

```mermaid
flowchart LR
  O[Opus pre-PR review<br/>12 PRs] -->|push| BOT[Bots<br/>127 threads raised]
  BOT -.->|escapes: unmeasured| O
  BOT -->|126 resolved| FIX[Fix]
  FIX -.->|51 resolved, line unchanged| GAP{{no recorded reason}}
```

### Bottleneck signals

Each signal is computed per PR and per week; each has a starting band, to be refit after four
weeks of data (decision D4). A signal outside its band becomes a retro item, not an automatic
change.

| Signal | Definition | Starting band | What it suggests when out of band |
|:--|:--|:--|:--|
| Escape rate, Opus | confirmed valid findings first raised after the Opus review ÷ PRs | ≤ 0.5 per PR | A ledger line or checklist item for the Opus reviewer |
| Sonnet recall | Opus-confirmed MAJOR or BLOCKING findings that the first pass also raised on the same head ÷ all such findings | ≥ 50% after 20 PRs | Ledger lines for the first pass; if it stays low, drop the first pass for that PR kind |
| Sonnet precision | first-pass findings the orchestrator confirmed ÷ first-pass findings | ≥ 70% | Prune ledger lines that cause false alarms |
| Review yield | confirmed findings per 100k review tokens, per reviewer | compared across tiers | Where review spend buys the least |
| Rework rounds | fix rounds per PR (commits answering a review) | ≤ 3 | A plan or brief gap upstream |
| Unrecorded resolutions | resolved threads with no "Review responses" row ÷ resolved threads | 0 after A1 | The merge gate is being skipped |
| Duplicate rounds | as in section 3 | 0 | A fix-lease gap |
| Tier misroutes | runner or scoped-worker tasks re-briefed to an implementer ÷ their tasks | ≤ 10% | Briefs that underestimate the task, or a tier too low |
| Brief gaps | build reports answering "no" to "was the brief right?" ÷ build reports | ≤ 15% | A brief checklist line |
| Cost per merged PR | estimated cost by tier, median and p90 | trend only | Where the spend is, and whether the first pass pays for itself |

## 7. Self-diagnosis: the retro and the loop doctor

The loop is recursive in one bounded way: the agents read their own graph and propose changes to
their own prompts, tiers and rules, and those proposals go through the same plan, build and
review loop as any other change.

- **At merge** (every PR, Opus orchestrator, no subagent): fill the loop record, tag findings,
  record misses. About five minutes of work; no extra model call.
- **Weekly retro** (A6): a `runner` (Haiku) runs the harvester and the graph build and returns
  the digest; the orchestrator (Opus) reads the out-of-band signals and proposes **at most three
  changes**, each with the signal and PRs behind it, as one ordinary PR. Changes can be: a
  ledger line added or retired, a brief checklist line, a tier route (for example "docs-only PRs
  under 40 lines skip the first pass"), or a rule edit.
- **Guardrails:**
  - Proposals never loosen a gate: no lower coverage, no skipped test, no dropped review, no
    weaker evidence rule. A tier move down (Opus to Sonnet) needs two weeks of data showing no
    rise in escapes, and the owner's go-ahead.
  - No agent edits a prompt, rule or ledger outside a PR. The hook and settings stay owner-gated
    governance files, and their changes get the adversarial review.
  - A reviewer prompt change ships only after the replay set (section 4).
  - The weekly retro is skipped when fewer than three PRs merged that week, to save spend.

## 8. Cost

Estimates to check against A4's data, not measurements:

- **Added per PR:** one Sonnet first pass (smaller than an Opus pass, at Sonnet's lower price),
  and the loop record, which is orchestrator time with no extra call.
- **Expected savings:** fewer second Opus reviews and fewer fix rounds after bots, because the
  first pass and the ledgers catch the mechanical and recurring findings earlier; no duplicate
  fix rounds; bot triage moved from Opus reading to a Haiku sort plus Opus verification of only
  the MAJOR and BLOCKING ones.
- **Harvester and graph:** scripts, no model calls; the weekly retro is one Haiku run plus one
  short Opus read.
- **The test:** after four weeks, cost per merged PR and escapes per PR against the first week.
  If the first pass does not lower Opus fix rounds or escapes, D1 is revisited.

## 9. Landing in the instruction files

One new rule file carries the loop, and the existing files point to it, so a fact is written
once. Several open PRs edit the same governance files today, so each edit lands after them and
stays small (`.claude/rules/parallel-work.md`).

| File | Change | Step | Open PRs touching it (2026-12-04) |
|:--|:--|:--|:--|
| `.claude/rules/dev-loop.md` (new) | The loop: stages, cards, taxonomy, resolution integrity, fix lease, ledgers' rules, telemetry rules | A1 | none |
| `CLAUDE.md` | One line in "Binding on every task"; the subagent list names `first-pass-reviewer` | A1, A2 | #62, #63, #69, #32 |
| `AGENTS.md` | Section 9 (review tiers) rewritten for the Sonnet first pass and the weighting rules; a pointer to `dev-loop.md` | A2 | #62, #63, #67, #69, #32 |
| `.claude/rules/orchestration.md` | The tier table gains the first-pass reviewer; "One review per PR" becomes "one Sonnet pass and one Opus review"; briefs gain three fields | A1, A2 | none |
| `.claude/rules/pr-flow.md` | Step 3 splits into the first pass and the Opus review; step 5 adds bot triage and the review responses table; step 6 points at the ledgers; the merge gate gains the resolution check | A1 to A3 | #63 |
| `.claude/rules/parallel-work.md` | The fix lease and the 15-minute wait on another agent's PR | A1 | none |
| `.claude/rules/roadmap-trackers.md` | Adds #70 to the tracker table; adds the "fixing" state | A1 | none |
| `.claude/agents/first-pass-reviewer.md` (new) | Sonnet, effort high; the pre-PR checklist by reference plus its own ledger | A2 | none |
| `.claude/agents/pre-pr-reviewer.md` | Ledger line ids and hit counts on "Lessons from bot reviews"; root-cause stage in its return format | A2 | #63, #67, #69, #32 |
| `.claude/agents/implementer.md`, `scoped-worker.md`, `runner.md` | The build report's "was the brief right?" line | A1 | none |
| `.github/pull_request_template.md` | Review log gains the loop record; a "Review responses" table | A1 | none |
| `.claude/settings.json`, a hook under `.claude/hooks/` | The `SubagentStop` telemetry hook | A4 | none (governance change: adversarial review) |
| `.gitignore` | `.agent-loop/` | A4 | none |
| `tools/agent_loop/`, `config/agent-loop/`, `docs/reports/agent-loop/` (new) | Harvester, graph builder, price table, weekly reports | A3 to A5 | none; each needs a layout-map line in `README.md` (#61, #63, #67, #32 touch it) |
| `knowledge/` | A synthesis page for the loop once A1 lands; work-in-progress rows meanwhile | A1 | #61, #67, #68 |

Merge order that avoids conflicts: A1's new files first (no conflict), its one-line pointers in
`CLAUDE.md` and `AGENTS.md` after #62, #63 and #69 merge or by merging `origin/main` by hand; A2's
`pre-pr-reviewer.md` change after #63, #67, #69 and #32. #63 (the develop, staging and main
promotion pipeline) changes where PRs are based; if it merges first, A1 to A6 follow its flow.

## 10. Rollout

Each step is one PR, claimed on #70 before it starts, with its own issue opened once this plan is
approved. Model tiers per step follow the loop itself.

| Step | What ships | Acceptance check | Who builds | Depends on |
|:--|:--|:--|:--|:--|
| A0 | This design | The owner's approval and the decisions in section 12 | Orchestrator | none |
| A1 | `dev-loop.md`, the cards, taxonomy, review responses and loop record in the template, fix lease, pointers | Governance tests and the session-link guard pass; every path named exists; one real PR filled in by hand with the new template sections | Orchestrator drafts; `scoped-worker` (Sonnet) applies pointer edits | A0 |
| A2 | `first-pass-reviewer`, weighting rules, ledgers with ids, AGENTS.md section 9, ADR-0022 | Three PRs run the two-tier review, and each has a loop record | Orchestrator; adversarial review (governance) | A1; #63 and #69 merged |
| A3 | Harvester: events from GitHub, escapes, resolution check, duplicate rounds; tests on recorded fixtures (no network in tests) | Reproduces section 1's table from fixtures; a mutation in the resolution check turns a test red | `implementer` (Opus) for the design, `scoped-worker` for fixtures | A1 |
| A4 | Spike, then the `SubagentStop` hook and the local log, the key allowlist test, the price table | One task's events show model, effort, tokens and outcome per step; the allowlist test rejects a prompt-text key | `implementer`; adversarial review (hook) | A1; spike result |
| A5 | Graph builder, `graph.json`, Mermaid, signals, the weekly report | The report for one week rebuilds byte-identical from the same inputs; each signal has a test | `implementer`, `scoped-worker` for tests | A3, A4 |
| A6 | The retro procedure, the loop doctor brief, the reviewer replay set | One retro run end to end proposes changes as a draft PR; the replay set runs on a ledger change | Orchestrator; `runner` for runs | A5 |

## 11. Risks

- **More review steps, more spend.** Mitigated by the size cutoff (D1), by measuring cost per
  PR from A4, and by revisiting D1 after four weeks.
- **Gaming the metrics.** An agent could tag findings to look good. Tags are checked by the
  harvester where they can be (a `fixed` sha must touch the file), the Opus review reads the
  loop record, and the owner sees the weekly report.
- **Ledgers that grow into noise.** The cap, the retirement rule and the replay set bound them.
- **Telemetry leaks.** The allowlist test, the public-repository rules and the session-link
  guard; raw events never enter git.
- **Conflicts with parallel governance PRs.** The order in section 9.
- **The hook's fields change** between Claude Code versions. The A4 spike pins what is read, and
  the hook degrades to "tokens unknown" instead of failing a task.

## 12. Decisions needed

Consolidated for the owner; each has a recommendation, and work after A1 waits on them.

- **D1. When the Sonnet first pass runs.** Recommended: every PR over about 40 changed lines;
  docs-only PRs under that go straight to the Opus review. Other options: every PR; code PRs
  only.
- **D2. Which Opus agent runs the required review.** Recommended: keep `pre-pr-reviewer` as the
  one required Opus review and add the adversarial lens's "re-run the claimed evidence" step to
  its checklist, so every PR gets an adversarial-strength pass for the price of one review; the
  separate `adversarial-reviewer` stays for record schema, security and governance changes.
  Alternative: run `adversarial-reviewer` as the required review on every PR. Either way the
  cost is one Opus pass.
- **D3. Where raw telemetry goes in cloud threads.** Recommended: the project's shared files
  (private), with only digests in public PR text and script-written weekly reports in git.
  Alternative: digests only, no raw events kept.
- **D4. The starting bands in section 6.** Recommended: use them as written for four weeks,
  then refit from data in a retro PR.
- **D5. An ADR.** Recommended: ADR-0022, "the Sonnet first pass and the review weighting",
  written with A2, since it changes the one-review rule recorded in `AGENTS.md`, section 9.

## Not verified

- Which of the 127 bot threads were valid, and how many of the 51 unchanged-line resolutions
  were rebuttals (A3 measures both).
- What token fields Claude Code exposes to hooks or transcripts in this environment (A4's spike).
- The cost figures in section 8, which are reasoning, not measurements.
- That GitHub renders the Mermaid diagrams here (they use only `flowchart` syntax that GitHub
  documents as supported).
