# ADR-0023: Review feedback is logged, and a regular round refines the bot rules and project memory from it

**Status:** Proposed (accepted when the owner merges it)
**Date:** 2026-12-04
**Deciders:** proposed by an agent at the owner's request of 2026-12-04; the owner decides at merge
**Design:** none; a governance process, written as `.claude/rules/review-feedback.md`
**Related:** [ADR-0021](0021-development-staging-main-promotion.md) (the footer exemption the first round found CodeAnt fighting), the agent development loop design of PR #72 (a wider loop over plan, build and review; this record's log can serve as its data), `.coderabbit.yaml`, `.codeant/review.json`, `.cursor/BUGBOT.md`, `.claude/agents/pre-pr-reviewer.md`

## Context

Three review bots (CodeRabbit, CodeAnt, Cursor Bugbot) are set up to review every pull request, beside
the one pre-PR review and the owner. Their rule files were written once (PR #26) and changed
only when an agent happened to notice a problem. Nothing recorded which findings were right,
which kept firing on decisions the owner had already made, or which bot did not review at all.
Across PRs #14 to #64, nearly all opened on 2026-12-03 and 2026-12-04: CodeAnt asked twelve times, on two PRs, to remove the footer exemption the
owner had approved, and CodeRabbit's footer check failed on twelve PRs; CodeRabbit hit its free
review limit on fourteen PRs; CodeAnt skipped every PR of more than 100 files (seven); Bugbot
found one real counting bug (PR #29); CircleCI posted no status.
The project memory (PR #62) and the reviewer's "Lessons from bot reviews" grow the same way, by
chance. The owner asked for a loop that improves these files from data collected over time.

## Options

1. **Keep editing the rule files ad hoc.** No cost; the same noise and the same escapes repeat,
   and no change is measured.
2. **Harvest bot comments automatically into a database or a hosted tracker.** Complete, but a
   hosted write needs the owner's go-ahead, verdicts still need a person or agent, and bot text
   in a public store breaks the "our own tokens" rule.
3. **An append-only log in the repository, written by the agent that handles each finding,
   checked by a script, and read on a regular round that refines the files.** Small, offline,
   reviewable in each PR, and countable across PRs.

## Decision

Option 3. Every handled bot finding, bot silence, missing CI status and agent mistake gets a
line in `docs/review-feedback/observations.jsonl` (closed vocabularies, our own words, no
links), checked by `scripts/check_review_feedback.py` in `make test`. A round, at least weekly
while work is active or when a trigger fires, runs the digest over the lines since the last
round, decides each trigger, records
itself in `docs/review-feedback/rounds.md`, and puts its refinements (bot rule files, reviewer
lessons, project memory, rule lines) in one pull request of its own. Owner rulings and accepted
ADRs outrank bot suggestions; a refinement never loosens a hard rule or a guard; every change
cites the digest counts. Bugbot gets its own rule file, `.cursor/BUGBOT.md`.

## Consequences

- Every PR that handles bot findings appends a few lines to one shared file; the union merge
  driver keeps both sides' lines in a local merge, and the test catches a bad merge.
- Rule changes are measured: each round compares a changed rule's counts before and after, and
  reverts a change that did not help.
- The log covers only what agents record. Verdicts not recorded stay `unknown`, so early counts
  undercount; the trigger thresholds are a starting point a round may tune.
- No hosted service, no bot text and no session links enter the log.
