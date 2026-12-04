---
title: Work in progress
type: synthesis
created: '2026-12-04'
updated: '2026-12-04'
status: draft
author: llm
summary: Every open pull request and unmerged branch, what it holds, what it waits on, and which wiki pages change when it merges.
tags:
- status
- roadmap
sources:
- "[[src-specs-2026-11-18-lean-rewrite-design]]"
- "[[src-plans-readme]]"
- "[[src-plans-2026-11-18-review-desk-plan]]"
- "[[src-plans-2026-12-03-gold-gate-and-subclass-schemas-plan]]"
- "[[src-plans-2026-12-03-threshold-method-plan]]"
- "[[src-adr-readme]]"
- "[[src-claude-rules-roadmap-trackers]]"
---

# Work in progress

Drafted by an agent on 2026-12-04 from the open pull requests and their branch heads as
GitHub listed them at about 05:50 UTC, refreshed at about 09:20 UTC, 17:30 UTC and 19:15 UTC; not reviewed by a person. The generated pages describe
`main` only (the last ingest is in `knowledge/_meta/log.md`); this page, with
[[syn-core-extraction-schemas]] for the schema work, is where the wiki describes work that is
not on `main` yet. Paths below exist on the named branch, not on `main`, until that branch
merges. The branch and its pull request win over this page: check the head sha before you
rely on a line about it.

How to keep this page true is in `knowledge/_meta/SCHEMA.md`, "Keeping the wiki current".
Which design is current is in [[src-plans-readme]]; the step names below (G2, G5, threshold
tasks) come from [[src-plans-2026-12-03-gold-gate-and-subclass-schemas-plan]] and
[[src-plans-2026-12-03-threshold-method-plan]].
The roadmap trackers #21 (core extraction schemas), #25 (label repair), #52 (scoring
refactor) and #37 (MCP gateway) each hold a live-work table, which says which work thread
owns which step and branch; #45 is the evidence map ([[src-claude-rules-roadmap-trackers]]).

## Open pull requests

| PR | Branch (head) | What it holds | Waits on |
|:--|:--|:--|:--|
| (PR to open) | `claude/project-thread-t8m8q2` | A draft design for the agent development loop (plan, build, review, learn) for the agents that build this repository, separate from the production loop: `docs/plans/2026-12-04-agent-development-loop-design.md` and its row in `docs/plans/README.md`; tracker #70 | The owner's decisions D1 to D5 (its section 12) and iteration; not for merge until approved |
| #68 | `claude/project-thread-36za03-judge-band` (`4d7aeae`) | The judge band fitted per class and subclass with a judge quality bar, instead of one cutoff per class | Stacked on #67; retarget to `main` after #61 and #67 merge; then conflicts with `main` in `docs/plans/README.md`, `docs/test-strategy-dojo-core.md`, `packages/dojo/README.md`, `packages/dojo/docs/score-changelog.md` and this page |
| #67 | `claude/project-thread-36za03-fit` (`6487a74`) | Threshold method tasks 2 to 6 and the L3 signal check (#57): cost-minimising cutoffs with a review ceiling (`mailroom_dojo/fit.py`, `statistics/cost.py`, `statistics/signal_check.py`) | Stacked on #61; retarget to `main` after #61 merges; then conflicts with `main` in `docs/test-strategy-dojo-core.md`, `packages/dojo/README.md`, `packages/dojo/docs/score-changelog.md` and this page |
| #63 | `claude/project-thread-ehh6rp` (`1fedfaf`) | ADR-0021: a develop, staging and main promotion pipeline, the `promotion-flow` rule and template, a `promotion-path` CI check, CI wired to the full session-link guard and the governance tests | Its reviews and the owner's merge go-ahead; merges with `main` cleanly (`git merge-tree`) |
| #66 | `claude/wiki-refresh-179637552315831` | This refresh: the wiki re-ingested from `main` at `90651bc` and this page brought current | Its checks; the owner gave the merge go-ahead |
| #69 | `claude/heldout-replication-exception-1796408809` (`84af989`) | Rules: the held-out replication test of subclass schema derivation documented as the one sanctioned held-out use (`.claude/rules/label-work.md`) | Its review and the owner's merge go-ahead |
| #62 | `claude/project-thread-70wcxi` (`b5a13d3`) | `.claude/project-memory.md`, a running catalog of the owner's preferences, rulings and gotchas, pointed to from `CLAUDE.md` and `AGENTS.md` | A merge conflict with `main` in `CLAUDE.md` since #34 merged; then the owner's merge go-ahead |
| #61 | `claude/project-thread-36za03-thresholds` (`837c664`) | Threshold method task 1: `mailroom_common.thresholds` and `config/thresholds.yaml` (58 entries), taken over from the earlier thresholds branch | Its reviews and the owner's merge go-ahead; conflicts with `main` in this page (`git merge-tree`), so it needs a manual merge; touches `README.md` and `packages/common/README.md`, which #65 also changed (merged as `90651bc`) |
| #35 | `claude/project-thread-x3dsfb` (`8c5220f`) | The MAUD and CUAD build plan, tasks 1 to 11 (`docs/plans/2026-12-04-merger-and-contract-schemas-from-maud-cuad-plan.md`) and its row in `docs/plans/README.md` | The owner's merge go-ahead; merges with `main` cleanly (`git merge-tree`) |
| #32 | `claude/project-thread-cnejpb` (`c3ffa28`) | 27 specialist prompts generated from the v1 core schemas and field contracts (`config/prompts/core_v1/`), the builder and `make prompts` drift check, ADR-0018 and ADR-0019 (proposed), draft MAUD and CUAD field contracts | The owner's call on ADR-0018 and ADR-0019 and the subclass descriptions; now merges with `main` cleanly (`git merge-tree`) |
| #16 | `claude/sleepy-dijkstra-2psf0y` (`main` merged in on 2026-12-04, after #66) | Engine plan and the `packages/engine` E1 scaffold, ADR-0013 and ADR-0014, the no-patch-layer check, the engine test strategy (`docs/test-strategy-engine.md`); the design integration notes and the archive integration design; dated update notes on the 2026-12-03 designs | Its review fixes; the owner's go-ahead to merge (Q1 and Q4 to Q8 of its integration notes were answered on 2026-12-04, as recommended) |
| #17 | `claude/review-gateway-mcp-design` (`d8c1840`) | A draft design for an MCP review gateway in front of the desk | The owner fleshing it out; marked not for merge yet; the MCP gateway design on `main` (#44) widens it |

Open PRs that add a row to `docs/adr/README.md` or `docs/plans/README.md`, which #33 reorganised:
#63 (ADRs), #32 (both), #68, #71 and the agent development loop design's PR on
`claude/project-thread-t8m8q2` (plans); #16 and #35 have merged. Whichever lands later merges by hand
(`.claude/rules/parallel-work.md`). ADR numbers: #16 uses 0013 and 0014, #32 uses 0018 and
0019, #63 uses 0021.

## Branches with no pull request yet

| Branch (head) | What it holds | State |
|:---|:---|:---|
| `claude/affectionate-noether-h53ah7-thresholds` (`8d52d05`) | The first cut of threshold method task 1 | Superseded by #61 (inferred: #61 says it took this work over) |
| `claude/project-thread-83eej0` (`0c8bcd2`) | The earlier core specialist prompts checkpoint, built on the superseded G2 branch | Conflicts widely with `main` (`git merge-tree`: 71 conflicting files, mostly schema files); #32 says this branch is superseded by its generated set if ADR-0018 is accepted; ADR-0018 is still proposed, and the branch had commits at 05:18 UTC (its owner not asked) |
| `claude/project-thread-x3dsfb-plan` (`f234237`) | The first cut of the MAUD and CUAD build plan | Superseded by #35 (inferred: same plan, same thread); conflicts with `main` in 4 files |

## What changes in the wiki when each merges

- **The agent development loop design** (`claude/project-thread-t8m8q2`, PR to open): a new
  source page for the design; tracker #70 joins the tracker list in
  [[src-claude-rules-roadmap-trackers]].
- **#35:** a new source page for the build plan; [[syn-core-extraction-schemas]] names it
  beside the MAUD and CUAD design.
- **#32:** `config/prompts/` appears in the layout map and gets a config entity page;
  source pages for ADR-0018 and ADR-0019; [[syn-core-extraction-schemas]] names the prompts
  beside each core.
- **#16:** new source pages for the engine plan, ADR-0013, ADR-0014, the integration
  notes and the engine test strategy; [[planned-engine]] becomes a package page; [[syn-package-architecture]] and
  [[syn-requirements-map]] need a pass.
- **#17:** one new source page for the gateway design.
- **#61:** `config/thresholds.yaml` gets a config entity page; [[pkg-common]] names
  `thresholds`; [[syn-core-extraction-schemas]] moves threshold task 1 to done.
- **#62** and **#63:** new source pages for the project memory catalog, ADR-0021 and the
  promotion-flow rule; [[syn-workspace-overview]] lists the new rule if #63 merges.

After any of these merges: `git fetch origin`, `make wiki`, update the synthesis pages
named above, move the row out of this page, and append an `ingest` entry to
`knowledge/_meta/log.md`.
