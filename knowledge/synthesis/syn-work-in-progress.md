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
GitHub listed them at 03:50 UTC; not reviewed by a person. The generated pages describe
`main` only (the last ingest is in `knowledge/_meta/log.md`); this page, with
[[syn-core-extraction-schemas]] for the schema work, is where the wiki describes work that is
not on `main` yet. #29's row and its schema paths were updated at 04:40 UTC after #26 merged. Paths below exist on the named branch, not on `main`, until that branch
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
| #29 | `claude/project-thread-rlxgeh` (`88bb42d`), base `main` | Gold gate G2: the v1 schema lineages (5 cores, 3 families, 54 subclasses), the family layer and its calibration, `subclass-names.yaml`, the held-out fix (`labelled_by_set`) and minimum, the 2026-12-04 field evidence report; continues `claude/project-thread-tujkjj`, whose files it supersedes | The owner's merge go-ahead and four calls: `heldout_min_labelled` 10, quorum 0.67, the auto `adjuster` sign-off, the sign-off format |
| #27 | `claude/project-thread-fhfulg` (`9e0a123`), base `main` | The silver gap catalog behind issue #25 (`docs/label-roadmap/2026-12-04/`): one row per class, subclass and field, the script that built it and its README | Its review, and the owner's merge go-ahead |
| #16 | `claude/sleepy-dijkstra-2psf0y` (`1df66dd`) | Engine plan and the `packages/engine` E1 scaffold, ADR-0013 and ADR-0014, the no-patch-layer check; the design integration notes and the archive integration design; dated update notes on the 2026-12-03 designs | Merge conflicts with `main` since #20 merged (the 2026-12-03 designs and plans, `docs/adr/README.md`, `docs/plans/2026-11-18-workspace-port-design.md`, `Makefile`, `README.md`); the owner's answers to Q1 and Q4 to Q8 of its integration notes |
| #18 | `claude/keen-cray-d18qgx` (`59a298e`) | Desk tasks D2 (case actions and resolve) and D3 (case view and label export); the review policy gains `lease` and `view` | Five design calls the PR lists for the owner to confirm |
| #17 | `claude/review-gateway-mcp-design` (`d8c1840`) | A draft design for an MCP review gateway in front of the desk | The owner fleshing it out; marked not for merge yet |

## Branches with no pull request yet

| Branch (head) | What it holds | State |
|:---|:---|:---|
| `claude/affectionate-noether-h53ah7-thresholds` (`8d52d05`) | Threshold method task 1: `mailroom_common.thresholds` and `config/thresholds.yaml` (49 entries, 44 provisional) | Fixing its final review's MAJOR findings, then a draft PR; G6 waits on it |
| `claude/project-thread-cnejpb` (local, stacked on #29) | Generated specialist prompts `config/prompts/core_v1/` (27: a core prompt and one per subclass for insurance, correspondence and corporate), `build_specialist_prompts.py` and `make prompts`, ADR-0018 and ADR-0019 (proposed), draft contracts for the MAUD and CUAD fields in `docs/handoff/2026-12-04-specialist-prompts.md` | Waits on the owner's review and push go-ahead; retarget to `main` after #29 merges |
| `claude/project-thread-83eej0` (`1a3c55e`) | Hand-written core specialist prompts (`config/prompts/core_v1/`) and the prompt-alignment check | Superseded by the generated set on `claude/project-thread-cnejpb` (ADR-0018); not to be merged |
| `claude/project-thread-x3dsfb-plan` (`f234237`) | The MAUD and CUAD build plan, tasks 1 to 11 | Written, in its last review; its base design is on `main` now (#22), so it needs `main` merged in before a pull request |

## What changes in the wiki when each merges

- **#27:** the ingest adds a source page for the catalog README.
- **#16:** new source pages for the engine plan, ADR-0013, ADR-0014 and the integration
  notes; [[planned-engine]] becomes a package page; [[syn-package-architecture]] and
  [[syn-requirements-map]] need a pass.
- **#18:** the desk tasks D2 and D3 move to done in [[syn-review-desk]]; [[cfg-review]]
  gains the two policy sections.
- **#17:** one new source page for the gateway design.
- **#29 (G2):** the extraction schema files appear under
  [[cfg-clients-mailroom-dataset]]; [[syn-core-extraction-schemas]] moves its paths from
  branch to `main`; the schema version goes into tracking issue #21.

After any of these merges: `git fetch origin`, `make wiki`, update the synthesis pages
named above, move the row out of this page, and append an `ingest` entry to
`knowledge/_meta/log.md`.
