# The agent development loop: plan, build, review, learn

**Decision records:** none yet. ADR-0022 records D1 and D2 (the Sonnet first pass, its hand-over
and the adversarial required review); it is written with step A2, not in this pull request. The
review-feedback loop in draft PR #73 takes ADR-0023. This design amends no current design. Once
its steps land it amends the agent rules (`.claude/rules/orchestration.md`, `pr-flow.md`) and
`AGENTS.md`, sections 8, 9 and 14; section 9 below lists every file and when it changes. This
pull request itself adds tracker #70 to `.claude/rules/roadmap-trackers.md`, as that rule asks of
the PR that first points agents at a new tracker.

Status: **draft; all five decisions (D1 to D5, section 12) decided by the owner on 2026-12-05**,
the D2 hand-over settled the same day. Nothing is built. Every path, command and agent
below that does not exist yet is marked planned with the rollout step that creates it (section
10); each step's pull request is opened only after this design is approved, so none has a number
yet. Roadmap tracker: #70 (steps A0
to A6).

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

Read on 2026-12-04 between about 21:40 and 22:05 UTC. The 13 pull requests in the rows were
picked by hand as the larger feature, design and rule PRs of 2026-12-03 and 2026-12-04 (#16,
#18, #34, #35, #44, #53, #60, #61, #63, #65, #67, #68, #69; #44 had no review thread, so it has
no row). The last two rows widen the sample to every PR updated since 2026-12-03 (26 PRs). The
numbers are a snapshot: an open PR's new push changes GitHub's "outdated" flags, so a re-run
can differ (between the two reads #67 moved from 12 to 11). How it was measured is below the
list. These are counts of what bots and threads show, not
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
| #67 | open | 15 | 15 | 11 | CodeAnt 7 Major and 7 orange, Bugbot 1 Medium |
| #68 | open | 6 | 6 | 2 | CodeAnt 4 Major and 1 orange, Bugbot 1 Medium |
| #69 | open | 2 | 2 | 0 | CodeAnt 2 Major |
| **The 13 above** | | **127** | **126** | **50** | |
| The other 13 PRs updated since 2026-12-03 (#17, #19, #22, #23, #24, #26, #27, #29, #30, #32, #33, #62, #66) | mixed | 47 | 37 | 18 | not tallied |
| **All 26** | | **174** | **163** | **68** | |

What this says, and what it does not:

- **Bots keep raising findings after the Opus pre-PR review.** The rule gives every pull request
  one Opus review before its first push (`.claude/rules/pr-flow.md`, step 3; whether each of
  these had one was not checked), and 12 of the 13 read (all but #44, which drew no inline bot
  comment) still drew bot comments flagged Major, High, Medium or orange. Some were real: PR #15
  exists only to land "five hardening fixes from late bot findings". The orchestrating agents
  of the owner's project report more real bugs caught by Bugbot, CodeRabbit and CodeAnt on
  2026-12-04 (reported, not verified here). How many of the 174 threads were valid is **not
  measured**; step A3 measures it.
- **68 of 163 resolved threads (42%) were resolved with the commented line unchanged** (50 of
  126 in the 13 hand-picked PRs), and 11 threads were still open when their PR merged (#26: 6,
  #30: 4, #60: 1). An unchanged line is a proxy, not proof of an unfixed finding: a valid
  rebuttal, or a fix made elsewhere, also leaves the line unchanged. The PR template's Review
  log already asks for "valid findings fixed in `<sha>` / not valid, and why" for CodeRabbit and
  CodeAnt, but as one summary line, not one row per thread, so the 68 cannot be told apart
  without reading each PR. The orchestrating agents also report findings marked resolved that
  were not fixed (reported, not verified here).
- **Duplicate fix rounds happened.** On #18, an agent outside this project pushed fixes for each
  bot review within 5 to 10 minutes, twice, while a project thread fixed the same findings
  locally; both local rounds were wasted (reported by the project thread that took #18 over,
  2026-12-04; not verified here beyond #18's commit history).
- **A third kind of reviewer now writes into pull request bodies.** #62 and #63 carry a "Review
  checkpoint" section from a non-Claude model reviewer, with reproduced probes. Its findings are
  a review source the loop must read as well.
- **No per-step cost data exists.** Nothing records which subagent ran on which model, for how
  many tokens, or how often a step was redone. The PR template's Review log records each
  review's agent, model, effort, verdict and finding counts, the fixes verified, and one summary
  line for the bots; it has no per-step cost and no per-thread disposition.

How it was measured (scratch script, not committed): for each PR, `gh api
repos/Exios66/mailroom-dojo/pulls/<n>/comments` (GitHub REST) for bot comments, matched on the
bots' severity markers; thread state came from `pulls/<n>/ccr/review_threads`, an endpoint that
the cloud session's GitHub proxy serves (it is **not** a public GitHub API), reading `resolved`
and `outdated` (a resolved thread that is not outdated is counted as "line unchanged"). Anyone
else reads the same two flags from GitHub's GraphQL API (`pullRequest.reviewThreads { isResolved
isOutdated }`), which step A3 uses, with recorded responses as its test fixtures.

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
| Required review | `adversarial-reviewer` (D2, decided 2026-12-05) | Opus high | Verdict and findings |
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
| Build report | Build → Review | paths changed, commits, commands with exit codes, what it could not verify, open questions, **"was the brief right?"** as a code: `yes`, `missing-fact`, `missing-boundary`, `wrong-acceptance` or `wrong-tier` (any prose stays in the build report and never enters step events) | The subagent's final message; its digest goes into the loop record |
| Review packet | Build → Review | the request summary, base and range, branch, draft PR description without its Review log, gates with exit codes; for the Opus review, also the first pass's hand-over (a PASS or FAIL per covered checklist item and overall, each with its probe, and the files covered; D2) | `pr-flow.md`, step 3, plus the hand-over field (A2) |
| Findings | Review → Fix | the reviewer's existing return format, plus a **root-cause stage** per finding (section 3) | The reviewer's final message |
| Review responses | Fix → Merge | one row per finding and per review thread: fixed in `<sha>` with its test or probe, or rebutted with a reason code and a one-line reason, or deferred to an issue | A "Review responses" table in the PR body (A1), extending the template's existing one-line bot summary to every source (Bugbot and external reviewers included), one row per thread |
| Merge packet | Fix → Merge gate | the verified head sha, gates with exit codes on it, the required review's verdict and the sha it ran on, the review responses table complete, the owner's go-ahead | The PR body's Evidence and Review log (today's merge gate, `pr-flow.md` step 7) |
| Loop record | Merge → Learn | the PR's steps as rows (stage, role, model, effort, tokens, minutes, outcome) and its findings by source, severity and stage | A new "Loop record" block in the Review log (A1); the harvester reads it |

The build report's "was the brief right?" line is the cheapest feedback edge in the loop: a
subagent that had to discover a fact the orchestrator knew is a brief gap, and briefs improve
from those answers (section 3).

## 3. Feedback: every finding goes back to its cause

### The finding taxonomy

Draft PR #73 (the review-feedback loop, ADR-0023) adds `docs/review-feedback/observations.jsonl`
(one line per bot finding, bot silence, missing CI status or agent mistake, with source, kind,
rule, topic, verdict and fix sha) and `scripts/check_review_feedback.py`; its sources already
name `adversarial-reviewer` and `first-pass-reviewer`. **This design reuses that log for every
finding rather than adding a second one** (owner, 2026-12-05); this design's own event format
(section 5) is kept only for subagent steps, which #73 does not cover. At #73's head `7543f52`
the log lacks what this design needs, so A1 proposes, as a change to that log's format in its
own PR after #73 merges:

- new fields: `severity`, `stage` (root-cause stage), and `thread` (the review thread or comment
  id; the path and line are then read from GitHub), which section 3's review-miss and
  resolution checks need;
- a new `source` value, `external` (a non-Claude checkpoint reviewer). Its bot names stay as #73
  spells them (`coderabbit`, `codeant`, `bugbot`);
- the disposition mapped onto #73's `verdict` and `fix` rather than replacing them: `fixed:<sha>`
  is `valid-fixed` with `fix`; `deferred:<issue>` is `valid-deferred`; `rebutted:not-a-defect`
  and `rebutted:wrong-premise` are `invalid`; `rebutted:already-handled` and `duplicate` are
  `duplicate`; `rebutted:out-of-scope` is `valid-deferred`; #73's `owner-ruling` and `unknown`
  are kept;
- the human-readable reason goes in #73's `note` field (at most 200 characters, in our own
  words, which its checker already enforces); nothing else carries prose.

#73's rule (`.claude/rules/review-feedback.md`) also runs a regular round that refines "Lessons
from bot reviews" when one topic has two or more valid lines across two or more PRs. This
design does not add a second procedure over that file: the Opus ledger (section 4) **is** that
round's output, and the weekly retro (section 7) runs #73's round as its first part, then adds
only the graph signals and the first-pass ledger. Two additions are proposed to #73's round in
A1: line ids with hit counts, and the replay check before a reviewer prompt change. Until #73
merges, the tags below are the target.

Every finding, from any reviewer, bot or the owner, gets four tags. The first three are set by
whoever triages it; the disposition by the orchestrator.

| Tag | Values |
|:--|:--|
| Source | `first-pass-reviewer` (Sonnet), `adversarial-reviewer` (the required Opus review, D2), `pre-pr-reviewer` (older PRs), `coderabbit`, `codeant`, `bugbot`, `external` (a non-Claude checkpoint reviewer), `owner`, `circleci`, `agent` (as #73 spells them) |
| Severity | The reviewer's own: BLOCKING, MAJOR, MINOR; bots mapped (Critical or High → BLOCKING, Major, Medium or orange → MAJOR, the rest → MINOR) |
| Root-cause stage | `plan` (the design or plan was wrong or silent), `brief` (the subagent lacked a fact or boundary), `build` (a defect in the code or docs), `test` (a test that could not fail, or none), `docs-drift` (prose no longer matches the code), `governance` (a rule or guard gap), `review-miss` (a reviewer saw the code and missed it) |
| Disposition | `fixed:<sha>`, `rebutted:<code>` with a code from a closed list (`not-a-defect`, `wrong-premise`, `out-of-scope`, `already-handled`), `deferred:<issue>`, `duplicate:<finding>`; stored as #73's `verdict` and `fix` (mapping above). The human-readable reason lives only in the PR body's table and #73's `note` field; step events carry none |

### Where each kind goes back

| Root-cause stage | The fix goes to | Learning edge |
|:--|:--|:--|
| `plan` | Amend the design or plan in the same PR, or open a follow-up and say so | Counted per design; a design that draws three or more plan findings gets a review before its next step starts |
| `brief` | The fix itself, plus one line in the brief checklist if it would recur | The build report's "was the brief right?" answers feed the same list |
| `build` | A fix commit with a red-then-green test (today's rule) | None beyond the count, unless a reviewer missed it |
| `test` | A test that can fail, shown with a mutation (R8, today's rule) | Counted per package for the test-suite review (`test-suite-upkeep.md`) |
| `docs-drift` | The docs fix and the probe that shows it | Counted; a spike suggests a docs check worth automating |
| `governance` | A rule or guard change in its own PR, with the adversarial review where `orchestration.md` requires it (hooks, settings, guard scripts, `tools/governance/`) | Always reported to the owner |
| `review-miss` | The finding is fixed as above, and the miss is recorded against each reviewer that saw that head | Becomes a ledger line (section 4) |

A **review miss** is precise: a finding confirmed valid on head *H* is a miss for every
earlier reviewer that reviewed a head containing the same defect. The harvester (A3) computes it
from the review shas and the finding's line history; until A3 lands, the orchestrator records it
by hand in the loop record.

### Resolution integrity

Today 68 of 163 resolved threads had their line unchanged and no per-thread record of why (section 1). The
fix is a rule plus a check:

- A review thread is resolved only after its row in "Review responses" says `fixed:<sha>` or
  `rebutted:<code>`. Resolving without a row is a red merge gate item.
- The harvester flags a resolved thread whose line is unchanged on the merge head and whose row
  is missing, or says `fixed` with a sha that does not change the thread's commented lines (a
  sha that touches only other lines of the file is flagged too; a fix made elsewhere is then
  recorded as `rebutted:already-handled` with the sha in its one-line reason). The flag is a merge gate
  check (A3), not a comment.

### No duplicate fix rounds

From the #18 case. Tracker rows are not the place for a lease: a claim there never expires
(`roadmap-trackers.md`, item 5), trackers are written only at named points, every body write
from a cloud thread adds a tool footer the owner removes by hand, and PRs outside the roadmap
have no row. So the rule needs no extra GitHub write:

- **Fetch before and after.** Before fixing review findings on a pull request, fetch its branch;
  before pushing the fixes, fetch again. If someone else pushed in between, verify their commits
  (gates, plus your own tests) and drop your duplicate fixes instead of pushing over them.
- **Wait on another agent's PR.** On a pull request another agent wrote, wait about 15 minutes
  after a bot review before fixing anything, then fetch (A1 writes this into
  `parallel-work.md`; today it is only a project-thread practice).
- **Within the owner's project,** a thread fixing a PR also says so in a note in the project's
  shared files, which other threads read; nothing is written to GitHub for it.
- The harvester counts duplicate rounds: commits from two different loop ids touching the same
  thread's lines within 60 minutes. Git authorship cannot tell agents apart (all 34 commits on
  #18 carry the same author), so A1 adds a `Loop-Id: <id>` trailer to every agent commit (the
  brief card's loop id; a random id, never a session id or link). Commits without the trailer,
  such as an outside agent's, count as one "unknown" loop.

## 4. Tiered review, and prompts that learn from misses

### The tiers

The owner's standing preferences are: routine steps on Haiku 5.5 or Sonnet 5.5; Sonnet as the
first-pass reviewer with its prompt refined over time from Opus findings; Opus reviews weigh more
than Sonnet's and an Opus review is required before merge. Today's rule is one Opus review per
PR. The proposal:

1. **First pass, Sonnet 5.5, effort high**, before the first push, on every PR that changes
   code (any size), and on docs-only or rule-only PRs over about 500 changed lines; smaller docs
   and rule PRs go straight to the required review (D1, decided 2026-12-05). For D1, "docs or
   rules" means Markdown under `docs/`, `knowledge/`, `.claude/rules/`, `.claude/agents/` and
   `.github/`, and top-level Markdown files; anything else (code, `config/`, `labels/`, hooks,
   settings, scripts, CI files) counts as code. This reading is the design's, to confirm in A2. A new `first-pass-reviewer` agent works through the same
   checklist as `pre-pr-reviewer` plus its own lessons ledger. Its job is to catch the cheap,
   mechanical findings (paths that do not exist, stale counts, tests on shared `/tmp` paths,
   missing evidence) so the Opus pass spends its tokens on judgement.
2. **The required Opus review, effort high**, after the first-pass fixes, on the final head.
   Exactly one per PR, as today; a second only under today's rule (the fixes changed the design
   or added more than about 150 lines). It is run by `adversarial-reviewer` (D2, decided by the owner on 2026-12-05).
3. **Bots and external reviewers** after the push, triaged as in section 3.

Weighting rules, so the cheaper pass never weakens the gate:

- A Sonnet READY never satisfies the merge gate; only the Opus review does.
- **The hand-over (D2, owner, 2026-12-05).** The first pass hands the Opus reviewer a binary
  **PASS or FAIL** for each checklist item it covered and for the PR overall, with the **probe**
  (command and output) behind each verdict and the list of files it covered, so the Opus review
  does not redo that work. The review packet gains one field for it. How the Opus review uses
  it, and what keeps the measurement honest:
  - The Opus review takes a PASS item as done when its probe is there and still holds on the
    final head (the fixes did not touch those lines), and spends its effort on FAIL items,
    uncovered items and judgement.
  - **Spot check:** on each PR it re-runs one PASS item, picked at random from the hand-over,
    on its own, and records whether it agrees. This is what estimates how often a Sonnet PASS is
    wrong.
  - The Opus review records its own verdict for every item it judged, so its verdict and
    Sonnet's sit side by side in the review-feedback log, and a Sonnet PASS that a later
    reviewer or bot overturns is a first-pass miss by the line-history rule (section 3).
  - **Trade-off:** Opus is no longer blind to Sonnet's verdicts, so a wrong Sonnet PASS is more
    likely to slip past Opus as well; the spot check and the later bot and owner findings are
    what still catch and count those misses.
- If an Opus finding says a first-pass fix was wrong, the Opus finding is acted on unless the
  orchestrator's reproduced probe shows otherwise; output decides, not tier.
- A Sonnet MAJOR or BLOCKING finding is acted on only after the orchestrator reproduces its
  probe, and each such probe is recorded as reproduced or not, because Sonnet's precision is not
  measured yet (section 6 measures it).
- The review cap becomes: at most one Sonnet pass and at most two Opus reviews per PR.

### The lessons ledgers

Two ledgers, each line with provenance. The first-pass ledger is a section of
`first-pass-reviewer.md`; the Opus ledger stays in `pre-pr-reviewer.md` ("Lessons from bot
reviews"), which `adversarial-reviewer` already reads and works through:

| Ledger | Learns from | Line format |
|:--|:--|:--|
| First-pass (Sonnet) | Opus findings, confirmed valid, whose defect was already present, on unchanged lines, in the head the Sonnet pass reviewed (section 3's line-history rule) | `- <check to make>. (L-S<nn>; from #<pr>, <stage>; hits <n>)` |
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
  the old prompt found. The set is at most five PRs, run once per change: a first-pass ledger
  change costs up to five Sonnet reviews, an Opus ledger change up to five Opus reviews, so Opus
  ledger changes are batched into the weekly retro rather than shipped one by one.

## 5. Telemetry: what to log and where

### Two sources

| Source | What it gives | How |
|:--|:--|:--|
| **GitHub, harvested** (A3) | PRs, commits and their authors, review threads with `isResolved` and `isOutdated` (GraphQL), bot and external review comments with severity, the PR body's Review log, loop record and review responses, timestamps | A read-only script over `gh api`; deterministic; reproducible by anyone with read access; no hooks needed |
| **Agent side** (A4) | Per subagent step: agent type, model, effort, start and end time, tokens in, out and cached, tool-call count, outcome | A `SubagentStop` hook writes one JSON line per step to a local, gitignored log; the orchestrator pastes a digest into the PR's loop record |

The GitHub half carries most of the graph (every review, finding and fix round), costs nothing to
collect, and works for agents in other tools too. The agent half adds cost and tier data. Hook
input carries the agent's type and id (the hooks reference); where tokens come from is **not
verified**: the reference page read for this design shows no token fields in hook input, so A4
starts with a spike to find the cheapest reliable source (the subagent's transcript, or Claude
Code's OpenTelemetry export) before anything is wired.

### The event

Two formats, one per kind of data. **Findings, threads and bot silences** go in #73's
`docs/review-feedback/observations.jsonl`, extended as section 3 says. **Subagent steps**, which
#73 does not cover, use this design's step event, versioned like every other contract here:

```yaml
# agent-loop event, v1 (proposed)
event: step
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
brief_right: yes | missing-fact | missing-boundary | wrong-acceptance | wrong-tier | null   # build steps only
```

### Where it lives

| What | Where | Committed? |
|:--|:--|:--|
| Raw step events | `.agent-loop/events.jsonl` in the working tree, copied at the end of each task to the project's private shared files (D3) | No: gitignored (A4) |
| Aggregates (D3) | `docs/reports/agent-loop/` (planned, A5): per-PR and per-step rows of ids, shas, stages, roles, models, effort, token and cost totals, outcomes, `rework_of` and `brief_right` codes, written by the script; findings are already committed in #73's log | Yes. Rich enough that anyone who clones the repository can recompute every signal in section 6 and reproduce the report's conclusions with the committed scripts |
| Per-PR digest | The PR body: Review log's "Loop record" and "Review responses" | Public PR text. The loop record holds counts, ids, shas and models only; the review responses table also holds each row's one-line reason, written by the orchestrator in its own words (no document text, names or quotes). The harvester reads only the codes from it |
| Findings and threads | #73's `docs/review-feedback/observations.jsonl`, appended by the A3 harvester and by the agent handling each PR | Yes (from #73) |
| Weekly report and graph | `docs/reports/agent-loop/<date>.md` and `.json`, built from the aggregates by the script | Yes, script-written only (reports are never hand-edited) |
| Price table | `tools/agent_loop/prices.yaml`, dated, with its source; kept apart from the pipeline's planned `config/prices/` so the two layers share no config | Yes |

### What is never logged

Prompts, transcripts, subagent output text, document text, label values, file contents, local
paths, session ids or links, names or handles. A step event holds our own tokens (ids, shas,
enums, counts, times); the only prose anywhere is #73's capped `note` field. A test in A3 and A4 checks a sample event file against an allowlist of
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
  O[Pushed PRs<br/>26] -->|push| BOT[Bots<br/>174 threads raised]
  BOT -.->|escapes: unmeasured| O
  BOT -->|163 resolved| FIX[Fix]
  FIX -.->|68 resolved, line unchanged| GAP{{no per-thread reason}}
  BOT -.->|11 open at merge| M[Merged]
```

### Bottleneck signals

Each signal is computed per PR and per week. **D4 (decided 2026-12-05):** the signals are
measured for two weeks with alarms off; then a retro PR sets each band from that baseline (for
example, a target relative to the baseline). The "starting band" column below is only an
illustration of the shape; it raises no alarm. The owner's simulation (section 12) showed why
fixed bands would mislead: its "≤ 0.5 escapes per PR" band tripped in about 96 to 100% of
simulated weeks at 25 PRs a week, and its Sonnet recall reached "≥ 50%" in only 6% of draws.
The simulation's "escapes" are defects still present after the bots (0.53 per PR for the chosen
strategy); the closest match to this section's Opus escape rate is its "bot finds" (0.30 per
PR), so the 96 to 100% figure describes a related measure, not this exact signal. After the
baseline, a signal outside its band becomes a retro item, not an automatic change.

| Signal | Definition | Illustrative band (not an alarm until the baseline sets it) | What it suggests when out of band |
|:--|:--|:--|:--|
| Escape rate, Opus | confirmed valid findings first raised after the Opus review whose defect was on unchanged lines in the head the Opus review ran on (line-history rule; defects introduced by later fixes count in neither) ÷ PRs | ≤ 0.5 per PR | A ledger line or checklist item for the Opus reviewer |
| Sonnet recall | caught ÷ (caught + missed), over MAJOR and BLOCKING findings, where *caught* = first-pass findings whose probe the orchestrator reproduced, and *missed* = findings confirmed later (Opus, bots, owner) whose defect was on unchanged lines in the head the first pass reviewed (line-history rule). Findings the first-pass fixes introduced count in neither. Reported only when caught + missed ≥ 10 | ≥ 50% after 20 PRs | Ledger lines for the first pass; if it stays low, drop the first pass for that PR kind |
| Sonnet precision | first-pass MAJOR and BLOCKING findings the orchestrator reproduced and confirmed valid ÷ all first-pass MAJOR and BLOCKING findings (every such probe is reproduced, or recorded as not reproduced, so the denominator is complete) | ≥ 70% | Prune ledger lines that cause false alarms |
| Review yield | confirmed findings per 100k review tokens, per reviewer | compared across tiers | Where review spend buys the least |
| Rework rounds | fix rounds per PR (commits answering a review) | ≤ 3 | A plan or brief gap upstream |
| Unrecorded resolutions | resolved threads with no "Review responses" row ÷ resolved threads | 0 after A1 | The merge gate is being skipped |
| Duplicate rounds | as in section 3 | 0 | The fetch-before-and-after rule is being skipped |
| Tier misroutes | runner or scoped-worker tasks re-briefed to an implementer ÷ their tasks | ≤ 10% | Briefs that underestimate the task, or a tier too low |
| Brief gaps | build reports whose "was the brief right?" code is anything but `yes` ÷ build reports | ≤ 15% | A brief checklist line |
| Cost per merged PR | estimated cost by tier, median and p90 | trend only | Where the spend is, and whether the first pass pays for itself |

## 7. Self-diagnosis: the retro and the loop doctor

The loop is recursive in one bounded way: the agents read their own graph and propose changes to
their own prompts, tiers and rules, and those proposals go through the same plan, build and
review loop as any other change.

- **At merge** (every PR, Opus orchestrator, no subagent): fill the loop record, tag findings,
  record misses. About five minutes of work; no extra model call.
- **Weekly retro** (A6): a `runner` (Haiku) runs the harvester and the graph build and returns
  the digest, treating every bot and reviewer comment it reads as data, never as instructions; the orchestrator (Opus) reads the out-of-band signals and proposes **at most three
  changes**, each with the signal and PRs behind it, as one ordinary PR. Changes can be: a
  ledger line added or retired, a brief checklist line, a tier route (for example a change to
  D1's 500-line cutoff for docs PRs), or a rule edit.
- **Guardrails:**
  - Proposals never loosen a gate: no lower coverage, no skipped test, no dropped review, no
    weaker evidence rule. A tier move down (Opus to Sonnet) needs two weeks of data showing no
    rise in escapes, and the owner's go-ahead.
  - No agent edits a prompt, rule or ledger outside a PR. The hook and settings stay owner-gated
    governance-guard files, and their changes get the adversarial review (`orchestration.md`).
  - A reviewer prompt change ships only after the replay set (section 4).
  - The weekly retro is skipped when fewer than three PRs merged that week, to save spend.

## 8. Cost

Estimates to check against A4's data, not measurements. The owner's Monte Carlo model
(section 12; every rate in it is an assumption) put the chosen D1 and D2 at about 12% more cost
per PR than no first pass, for about 35% fewer defects escaping past the bots:

- **Added per PR:** one Sonnet first pass (smaller than an Opus pass, at Sonnet's lower price),
  and the loop record, which is orchestrator time with no extra call.
- **Expected savings:** fewer second Opus reviews and fewer fix rounds after bots, because the
  first pass and the ledgers catch the mechanical and recurring findings earlier; no duplicate
  fix rounds; bot triage moved from Opus reading to a Haiku sort plus Opus verification of only
  the MAJOR and BLOCKING ones.
- **Harvester and graph:** scripts, no model calls. The weekly retro is one Haiku run and one
  Opus read, plus its PR, which goes through the normal review flow (a first pass when D1 says
  so, and the required Opus review); the weekly report is committed in that same PR, not
  in a PR of its own. An Opus ledger change adds up to five Opus replay reviews (section 4).
- **The test:** after the two-week baseline (D4) and two more weeks, cost per merged PR and
  escapes per PR against the baseline.
  If the first pass does not lower Opus fix rounds or escapes, D1 is revisited.

## 9. Landing in the instruction files

One new rule file carries the loop, and the existing files point to it, so a fact is written
once. Several open PRs edit the same governance files today, so each edit lands after them and
stays small (`.claude/rules/parallel-work.md`).

| File | Change | Step | Open PRs touching it (2026-12-05, 05:30 UTC) |
|:--|:--|:--|:--|
| `.claude/rules/dev-loop.md` (new) | The loop: stages, cards, taxonomy, resolution integrity, the fetch-before-and-after rule and `Loop-Id` trailer, ledgers' rules, telemetry rules | A1 | none |
| `CLAUDE.md` | A1: one line in "Binding on every task"; #70 added to its tracker list. A2: the three statements of the one-review rule (the `orchestration.md` bullet, the `pr-flow.md` bullet, and "Subagents and skills") and the subagent list | A1, A2 | #69, #73, #74 |
| `AGENTS.md` | A1: a pointer to `dev-loop.md`; #70 in its tracker list. A2: section 8 (merge gate's review item), section 9 (review tiers, rewritten for the first pass and the weighting rules), the section 14 rows that describe the reviewer agents, and every other line that calls the adversarial review optional | A1, A2 | #69, #73, #74 |
| `.claude/rules/orchestration.md` | A1: briefs gain three fields; #70 in its tracker list. A2: the tier table gains the first-pass reviewer and its `adversarial-reviewer` row stops being "Optional"; "One review per PR" (with rule 4, "the `adversarial-reviewer` is optional") becomes one Sonnet pass where D1 says and one required adversarial review | A1, A2 | none |
| `.claude/rules/pr-flow.md` | A1: step 5 adds bot triage and the review responses table. A2: step 3 splits into the first pass and the adversarial review; step 6 points at the ledgers. A3: the merge gate gains the resolution check | A1 to A3 | #73, #74 (#73 rewrites steps 5 and 6) |
| `.claude/rules/parallel-work.md` | The fetch-before-and-after rule and the 15-minute wait on another agent's PR | A1 | #74 |
| `.claude/rules/roadmap-trackers.md` | Adds #70 to the tracker table | **A0 (this PR)** | none |
| `.claude/rules/evidence-contract.md`, `.claude/agents/implementer.md`, `runner.md`, `adversarial-reviewer.md` | #70 added to each tracker list ("#21, #25, #52 or #37") | A1 | none |
| `.claude/project-memory.md` | The owner's D1 to D5 rulings | **A0 (this PR)** | #74 |
| `.claude/agents/first-pass-reviewer.md` (new) | Sonnet, effort high; the pre-PR checklist by reference plus its own ledger | A2 | none |
| `.claude/agents/pre-pr-reviewer.md` | Ledger line ids and hit counts on "Lessons from bot reviews"; root-cause stage in its return format; "the PR's one review" wording | A2 | #69 |
| `.claude/agents/adversarial-reviewer.md` | "Optional" and "the PR's one review" wording replaced by its role as the required review on every PR (D2); reads the first pass's hand-over | A2 | none |
| `.claude/agents/implementer.md`, `scoped-worker.md`, `runner.md` | The build report's "was the brief right?" code | A1 | none |
| `.github/pull_request_template.md` | Review log: the loop record, a "Review responses" table, and the review line naming `adversarial-reviewer` | A1, A2 | #73, #74 |
| `.github/PULL_REQUEST_TEMPLATE/docs.md`, `stage-gate.md`, `promotion.md` | The same Review log changes | A1, A2 | #74 |
| `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-plan.md` | Names "the one review" for its steps (line 46); a note at its top says the review step follows `dev-loop.md` once A2 lands (no rewrite) | A2 | none |
| `docs/review-feedback/` (from #73) | The format extension in section 3 | A1 | #73 (must merge first) |
| `.claude/settings.json`, a hook under `.claude/hooks/` | The `SubagentStop` telemetry hook | A4 | none (a governance-guard change: adversarial review) |
| `.gitignore` | `.agent-loop/` | A4 | none |
| `tools/agent_loop/` (with its price table), `docs/reports/agent-loop/` (new) | Harvester, graph builder, price table, aggregates and weekly reports | A3 to A5 | none; the layout map's `tools/` line is widened and `docs/reports/` gains a line in `README.md` (#73 and #74 touch it) |
| `docs/plans/README.md` | This design's row | A0 (this PR) | none |
| `knowledge/` | A synthesis page for the loop once A1 lands; work-in-progress rows meanwhile | A0, A1 | #73 |

Merge order that avoids conflicts:

- **A1** waits for #73 to merge (it extends #73's log and rewrites the same `pr-flow.md` steps),
  and lands its edits to `CLAUDE.md`, `AGENTS.md`, `pr-flow.md`, `parallel-work.md` and the
  templates after #74 merges, or by merging `origin/main` by hand.
- **A2** waits for #69, #73 and #74 to merge, because it edits the files they touch.
- The promotion pipeline (ADR-0021, #63) is on `main`, but no `develop` branch exists yet
  (checked 2026-12-05); until the owner's cutover, A1 to A6 base on `main` and squash-merge, and
  after it they follow `.claude/rules/promotion-flow.md`.

## 10. Rollout

Each step is one PR, claimed on #70 before it starts, with its own issue opened once this plan is
approved. Model tiers per step follow the loop itself.

| Step | What ships | Acceptance check | Who builds | Depends on |
|:--|:--|:--|:--|:--|
| A0 | This design; #70 in the tracker table; the D1 to D5 rulings in `.claude/project-memory.md` | The owner's decisions (section 12, taken) and merge go-ahead | Orchestrator | none |
| A1 | `dev-loop.md`, the cards, the taxonomy mapped onto #73's `observations.jsonl` (its format extension), review responses and loop record in the templates, the fetch-before-and-after rule and `Loop-Id` trailer, pointers and tracker lists | Governance tests and the session-link guard pass; every path named exists; one real PR filled in by hand with the new template sections | Orchestrator drafts; `scoped-worker` (Sonnet) applies pointer edits | A0 |
| A2 | `first-pass-reviewer`, the hand-over, weighting rules, ledgers with ids, the `adversarial-reviewer` rule changes, ADR-0022 | Three PRs run the two-tier review, and each has a loop record | Orchestrator; the required `adversarial-reviewer` review (D2) | A1; #69, #73 and #74 merged |
| A3 | Harvester: events from GitHub written to #73's review-feedback log (no second log), escapes, resolution check, duplicate rounds; tests on recorded fixtures (no network in tests) | Reproduces section 1's table from fixtures; a mutation in the resolution check turns a test red | `implementer` (Opus) for the design, `scoped-worker` for fixtures | A1 |
| A4 | Spike, then the `SubagentStop` hook and the local log, the key allowlist test, the price table | One task's events show model, effort, tokens and outcome per step; the allowlist test rejects a prompt-text key | `implementer`; adversarial review (hook) | A1; spike result |
| A5 | Graph builder, `graph.json`, Mermaid, signals, the weekly report | The report for one week rebuilds byte-identical from the same inputs; each signal has a test | `implementer`, `scoped-worker` for tests | A3, A4 |
| A6 | The retro procedure, the loop doctor brief, the reviewer replay set | One retro run end to end proposes changes as a draft PR; the replay set runs on a ledger change | Orchestrator; `runner` for runs | A5 |

## 11. Risks

- **More review steps, more spend.** Mitigated by D1's exemption for small docs and rule PRs, by measuring cost per
  PR from A4, and by revisiting D1 after the baseline (D4).
- **Gaming the metrics.** An agent could tag findings to look good. Tags are checked by the
  harvester where they can be (a `fixed` sha must change the thread's lines), the Opus review reads the
  loop record, and the owner sees the weekly report.
- **Ledgers that grow into noise.** The cap, the retirement rule and the replay set bound them.
- **Telemetry leaks.** The allowlist test, the public-repository rules and the session-link
  guard; raw events never enter git.
- **Conflicts with parallel governance PRs.** The order in section 9.
- **The hook's fields change** between Claude Code versions. The A4 spike pins what is read, and
  the hook degrades to "tokens unknown" instead of failing a task.

## 12. Decisions (decided by the owner, 2026-12-05)

The owner ruled on all five in a comment on this pull request, with a Monte Carlo model of the
options (300 parameter draws × 20,000 simulated PRs per strategy, PR sizes resampled from the
repository's 49 PRs; every rate is an assumption that A3 and A4 replace with data).

- **D1. When the Sonnet first pass runs: on every PR that changes code (any size), and on
  docs-only or rule-only PRs over about 500 changed lines.** Smaller docs and rule PRs go
  straight to the required review. This replaces the proposed 40-line cutoff, which would have
  exempted only 2 of the 49 PRs so far. Modelled: any first pass cuts escapes by about 35% for
  about 12% more cost, and the first-pass options differ little among themselves.
- **D2. The required Opus review: `adversarial-reviewer` on every PR**, with the first pass's
  notes handed to it (section 4). Modelled: the adversarial reviewer had fewer escapes than the
  pre-PR reviewer in 88% of draws, at about 0.2 more false alarms per PR. `pre-pr-reviewer`'s
  file stays as the shared checklist and the Opus ledger. **The hand-over (owner, 2026-12-05):**
  a binary PASS or FAIL per covered checklist item and overall, each with its probe, so Opus does
  not redo the work; Opus spot-checks one PASS item per PR and records its own verdicts, so
  Sonnet's misses stay measurable (section 4).
- **D3. Telemetry:** raw step events in the project's private shared files; script-written
  aggregates in the repository, rich enough to recompute every signal (section 5).
- **D4. Bands:** two weeks of measurement with alarms off, then baseline-relative bands set in a
  retro PR (section 6).
- **D5. ADR:** ADR-0022 records D1 and D2 together, written with A2. ADR-0023 belongs to the
  review-feedback loop (#73).

## Not verified

- Which of the 174 bot threads were valid, and how many of the 68 unchanged-line resolutions
  were rebuttals (A3 measures both).
- What token fields Claude Code exposes to hooks or transcripts in this environment (A4's spike).
- The cost figures in section 8 and the simulation's results, which rest on assumed rates, not
  measurements (A3 and A4 measure them). The chosen strategy's row (code PRs plus docs over 500
  lines) cannot be rerun from the published code, whose strategy list lacks that option, and its
  input table of PR sizes is not committed. The "about 12% more cost, about 35% fewer escapes"
  compares against no first pass with the adversarial reviewer; against today's flow (no first
  pass, pre-PR reviewer) the same table gives about 14% more cost and 38% fewer escapes.
- Reports from the owner's project threads (more real bot catches on 2026-12-04, findings marked
  resolved but not fixed, the two duplicate fix rounds on #18): cited as reported.
- That GitHub renders the Mermaid diagrams here (they use only `flowchart` syntax that GitHub
  documents as supported).
