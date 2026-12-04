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
GitHub listed them at about 05:50 UTC, refreshed at about 09:20 UTC; not reviewed by a person. The generated pages describe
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
| #65 (draft) | `claude/mcp-m1-stage-contracts-179637546412495` (`acbe496`) | MCP gateway M1 (#38): the stage contract checker `mailroom_common.contracts`, the `legacy` v1 contract (`config/contracts/stages/legacy/v1.yaml`, 11 rules, each integrity or output class) and `scripts/check_stage_contracts.py`; tracker #37 | An independent Opus adversarial review, then the owner's merge go-ahead; merges with `main` cleanly (`git merge-tree`); touches `README.md` and `packages/common/README.md` like #61 (they merge with each other cleanly) |
| #63 | `claude/project-thread-ehh6rp` (`1fedfaf`) | ADR-0021: a develop, staging and main promotion pipeline, the `promotion-flow` rule and template, a `promotion-path` CI check, CI wired to the full session-link guard and the governance tests | Its reviews and the owner's merge go-ahead; merges with `main` cleanly (`git merge-tree`) |
| #62 | `claude/project-thread-70wcxi` (`b5a13d3`) | `.claude/project-memory.md`, a running catalog of the owner's preferences, rulings and gotchas, pointed to from `CLAUDE.md` and `AGENTS.md` | A merge conflict with `main` in `CLAUDE.md` since #34 merged; then the owner's merge go-ahead |
| #61 | `claude/project-thread-36za03-thresholds` (`b40caee`) | Threshold method task 1: `mailroom_common.thresholds` and `config/thresholds.yaml` (58 entries), taken over from the earlier thresholds branch | Its reviews and the owner's merge go-ahead; merges with `main` cleanly (`git merge-tree`); touches `README.md` and `packages/common/README.md` like #65 (they merge with each other cleanly) and conflicts with this page (merge by hand) |
| #60 (draft) | `claude/project-thread-36za03` (`064da06`) | The predecessor lessons design (`docs/plans/2026-12-04-predecessor-lessons-design.md`: measured pain points, fixes L1 to L5, tracker #54) and L1: the `review_cause_families` dictionary and a `family` on every review cause | The owner's merge go-ahead (its adversarial Opus review ran and its fixes were verified, per its Review log; a later prose commit was outside that review); conflicts with this page (merge by hand) |
| #35 | `claude/project-thread-x3dsfb` (`a71b10f`) | The MAUD and CUAD build plan, tasks 1 to 11 (`docs/plans/2026-12-04-merger-and-contract-schemas-from-maud-cuad-plan.md`) and its row in `docs/plans/README.md` | A merge conflict with `main` in `docs/plans/README.md`; then the owner's merge go-ahead |
| #32 | `claude/project-thread-cnejpb` (`c3ffa28`) | 27 specialist prompts generated from the v1 core schemas and field contracts (`config/prompts/core_v1/`), the builder and `make prompts` drift check, ADR-0018 and ADR-0019 (proposed), draft MAUD and CUAD field contracts | The owner's call on ADR-0018 and ADR-0019 and the subclass descriptions; now merges with `main` cleanly (`git merge-tree`) |
| #16 | `claude/sleepy-dijkstra-2psf0y` (`aa68d12`) | Engine plan and the `packages/engine` E1 scaffold, ADR-0013 and ADR-0014, the no-patch-layer check; the design integration notes and the archive integration design; dated update notes on the 2026-12-03 designs | A merge conflict with `main` in `docs/adr/README.md`; its pre-PR review; the owner's answers to Q1 and Q4 to Q8 of its integration notes |
| #17 | `claude/review-gateway-mcp-design` (`d8c1840`) | A draft design for an MCP review gateway in front of the desk | The owner fleshing it out; marked not for merge yet; the MCP gateway design on `main` (#44) widens it |

Five PRs add a row to `docs/adr/README.md` or `docs/plans/README.md`, which #33 reorganised:
#16 and #63 (ADRs), #32 (both), #35 and #60 (plans). Whichever lands later merges by hand
(`.claude/rules/parallel-work.md`). ADR numbers: #16 uses 0013 and 0014, #32 uses 0018 and
0019, #63 uses 0021.

## Branches with no pull request yet

| Branch (head) | What it holds | State |
|:---|:---|:---|
| `claude/affectionate-noether-h53ah7-thresholds` (`8d52d05`) | The first cut of threshold method task 1 | Superseded by #61 (inferred: #61 says it took this work over) |
| `claude/project-thread-83eej0` (`0c8bcd2`) | The earlier core specialist prompts checkpoint, built on the superseded G2 branch | Conflicts widely with `main` (`git merge-tree`: 71 conflicting files, mostly schema files); #32 says this branch is superseded by its generated set if ADR-0018 is accepted; ADR-0018 is still proposed, and the branch had commits at 05:18 UTC (its owner not asked) |
| `claude/project-thread-x3dsfb-plan` (`f234237`) | The first cut of the MAUD and CUAD build plan | Superseded by #35 (inferred: same plan, same thread); conflicts with `main` in 4 files |

## What changes in the wiki when each merges

- **#35:** a new source page for the build plan; [[syn-core-extraction-schemas]] names it
  beside the MAUD and CUAD design.
- **#32:** `config/prompts/` appears in the layout map and gets a config entity page;
  source pages for ADR-0018 and ADR-0019; [[syn-core-extraction-schemas]] names the prompts
  beside each core.
- **#16:** new source pages for the engine plan, ADR-0013, ADR-0014 and the integration
  notes; [[planned-engine]] becomes a package page; [[syn-package-architecture]] and
  [[syn-requirements-map]] need a pass.
- **#17:** one new source page for the gateway design.
- **#65:** `config/contracts/` gets a config entity page; [[pkg-common]] names
  `contracts`; [[src-plans-2026-12-04-mailroom-mcp-gateway-design]] marks M1 done.
- **#61:** `config/thresholds.yaml` gets a config entity page; [[pkg-common]] names
  `thresholds`; [[syn-core-extraction-schemas]] moves threshold task 1 to done.
- **#60:** a new source page for the predecessor lessons design; [[pkg-dictionaries]]
  names `review_cause_families` (inferred from its file list).
- **#62** and **#63:** new source pages for the project memory catalog, ADR-0021 and the
  promotion-flow rule; [[syn-workspace-overview]] lists the new rule if #63 merges.

After any of these merges: `git fetch origin`, `make wiki`, update the synthesis pages
named above, move the row out of this page, and append an `ingest` entry to
`knowledge/_meta/log.md`.
