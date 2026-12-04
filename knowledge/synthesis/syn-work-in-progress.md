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
---

# Work in progress

Drafted by an agent on 2026-12-04 from the open pull requests and their branch heads as
GitHub listed them at about 05:50 UTC; not reviewed by a person. The generated pages describe
`main` only (the last ingest is in `knowledge/_meta/log.md`); this page, with
[[syn-core-extraction-schemas]] for the schema work, is where the wiki describes work that is
not on `main` yet. Paths below exist on the named branch, not on `main`, until that branch
merges. The branch and its pull request win over this page: check the head sha before you
rely on a line about it.

How to keep this page true is in `knowledge/_meta/SCHEMA.md`, "Keeping the wiki current".
Which design is current is in [[src-plans-readme]]; the step names below (G2, G5, threshold
tasks) come from [[src-plans-2026-12-03-gold-gate-and-subclass-schemas-plan]] and
[[src-plans-2026-12-03-threshold-method-plan]].
Tracking issue #21 (core extraction schemas) and #25 (label repair) hold the live-work
table, which says which work thread owns which branch.

## Open pull requests

| PR | Branch (head) | What it holds | Waits on |
|:---|:---|:---|:---|
| #53 | `claude/project-thread-5thpq2` (head as GitHub lists it) | Gold gate step G3 (#46): the Dojo scores each document on its effective extraction schema (`score_extraction(schema=...)`, `field_scoring/applicability.py`) and carries label tiers on fields and on every `Measure`; a labelled headline over silver is refused. Scoring refactor tracker #52 | Draft; the build note is confirmed (2026-12-04); the owner's merge order puts it after #18 and #34, once its reviews are resolved |
| #35 | `claude/project-thread-x3dsfb` (`a71b10f`) | The MAUD and CUAD build plan, tasks 1 to 11 (`docs/plans/2026-12-04-merger-and-contract-schemas-from-maud-cuad-plan.md`) and its row in `docs/plans/README.md` | A merge conflict with `main` in `docs/plans/README.md` since #33 merged; then the owner's merge go-ahead |
| #32 | `claude/project-thread-cnejpb` (`a6eaa7d`) | 27 specialist prompts generated from the v1 core schemas and field contracts (`config/prompts/core_v1/`), the builder and `make prompts` drift check, ADR-0018 and ADR-0019 (proposed), draft MAUD and CUAD field contracts | Merge conflicts with `main` in `docs/adr/README.md` and `docs/plans/README.md` since #33 merged, and in this page once the wiki refresh after #33 lands; the owner's call on ADR-0018 and ADR-0019 and the subclass descriptions |
| #16 | `claude/sleepy-dijkstra-2psf0y` (`aa68d12`) | Engine plan and the `packages/engine` E1 scaffold, ADR-0013 and ADR-0014, the no-patch-layer check; the design integration notes and the archive integration design; dated update notes on the 2026-12-03 designs | A merge conflict with `main` in `docs/adr/README.md` since #33 merged; its pre-PR review; the owner's answers to Q1 and Q4 to Q8 of its integration notes |
| #18 | `claude/keen-cray-d18qgx` (`59a298e`) | Desk tasks D2 (case actions and resolve) and D3 (case view and label export); the review policy gains `lease` and `view` | Merges with `main` cleanly; five design calls the PR lists for the owner to confirm |
| #44 | `claude/project-thread-8oh3m3` (design, `main` merged in after #34) | The Mailroom MCP gateway design (`docs/plans/2026-12-04-mailroom-mcp-gateway-design.md`): widens #17 to pipeline, scoring and archive tools, stage contracts, a seven-phase rollout | The owner's review; tracker #37 |
| #17 | `claude/review-gateway-mcp-design` (`d8c1840`) | A draft design for an MCP review gateway in front of the desk | The owner fleshing it out; marked not for merge yet |

Three PRs add a row to `docs/adr/README.md` or `docs/plans/README.md`, which #33 reorganised:
whichever lands later merges by hand (`.claude/rules/parallel-work.md`). ADR numbers: #16
uses 0013 and 0014, #32 uses 0018 and 0019.

## Branches with no pull request yet

| Branch (head) | What it holds | State |
|:---|:---|:---|
| `claude/affectionate-noether-h53ah7-thresholds` (`8d52d05`) | Threshold method task 1: `mailroom_common.thresholds` and `config/thresholds.yaml` (49 entries, 44 provisional) | Fixing its final review's MAJOR findings, then a draft PR; merges with `main` cleanly (`git merge-tree`); G6 waits on it |
| `claude/project-thread-83eej0` (`0c8bcd2`) | The earlier core specialist prompts checkpoint, built on the superseded G2 branch | Conflicts widely with `main` (`git merge-tree`: 71 conflicting files, mostly schema files); #32 says this branch is superseded by its generated set if ADR-0018 is accepted; ADR-0018 is still proposed, and the branch had commits at 05:18 UTC (its owner not asked) |
| `claude/project-thread-x3dsfb-plan` (`f234237`) | The first cut of the MAUD and CUAD build plan | Superseded by #35 (inferred: same plan, same thread); conflicts with `main` in 4 files |

## What changes in the wiki when each merges

- **#53:** [[syn-core-extraction-schemas]] says the Dojo scores on the effective schemas; the Dojo package page and the requirements map name `field_scoring/applicability.py` and `Measure.label_tiers` after the re-ingest.
- **#35:** a new source page for the build plan; [[syn-core-extraction-schemas]] names it
  beside the MAUD and CUAD design.
- **#34** (merged as `dde66ba` on 2026-12-04; re-ingest pending): a new source page for the
  roadmap-trackers rule; [[syn-workspace-overview]] lists nine binding rules.
- **#32:** `config/prompts/` appears in the layout map and gets a config entity page;
  source pages for ADR-0018 and ADR-0019; [[syn-core-extraction-schemas]] names the prompts
  beside each core.
- **#16:** new source pages for the engine plan, ADR-0013, ADR-0014 and the integration
  notes; [[planned-engine]] becomes a package page; [[syn-package-architecture]] and
  [[syn-requirements-map]] need a pass.
- **#18:** the desk tasks D2 and D3 move to done in [[syn-review-desk]]; [[cfg-review]]
  gains the two policy sections.
- **#17:** one new source page for the gateway design.

After any of these merges: `git fetch origin`, `make wiki`, update the synthesis pages
named above, move the row out of this page, and append an `ingest` entry to
`knowledge/_meta/log.md`.
