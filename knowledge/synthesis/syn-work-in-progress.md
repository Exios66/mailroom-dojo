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
GitHub listed them at 02:40 UTC; not reviewed by a person. The generated pages describe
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
| #24 | `claude/project-thread-ny2el5` (`1a9d088`), base `main` | Gold gate G5 part 1: `contracts.yaml` (45 provisional field contracts; `instrument_kind` removed; `urgency` gets its 4-level scale), `mailroom_labels.contracts` and its tests | Its one review and the owner's merge go-ahead. Retargeted from #20's branch after #20 merged; its diff is now its own 12 files |
| #22 | `claude/project-thread-x3dsfb` (`cd4b09b`), base `main` | The design for merger and contract schemas from MAUD and CUAD: a transformed snapshot, new merger and contract cores, consideration and contract families, a family layer between core and subclass; amendment notes on the two 2026-12-03 schema designs | Review; the owner's confirmation of the changes made after approval. Retargeted from `claude/gallant-knuth-pt23ag`; its diff is now its own 4 files. Its description still names an older head |
| #26 | `claude/affectionate-noether-h53ah7`, base `main` | The concise PR template with a blast map, the CodeRabbit and CodeAnt configs, the test-suite upkeep rule and its log, and this re-ingest | The owner's merge go-ahead (no CircleCI status reports yet, so the interim gate applies) |
| #16 | `claude/sleepy-dijkstra-2psf0y` (`1df66dd`) | Engine plan and the `packages/engine` E1 scaffold, ADR-0013 and ADR-0014, the no-patch-layer check; the design integration notes and the archive integration design; dated update notes on the 2026-12-03 designs | Merge conflicts with `main` since #20 merged (the 2026-12-03 designs and plans, `docs/adr/README.md`, `docs/plans/2026-11-18-workspace-port-design.md`, `Makefile`, `README.md`); the owner's answers to Q1 and Q4 to Q8 of its integration notes |
| #18 | `claude/keen-cray-d18qgx` (`59a298e`) | Desk tasks D2 (case actions and resolve) and D3 (case view and label export); the review policy gains `lease` and `view` | Five design calls the PR lists for the owner to confirm |
| #17 | `claude/review-gateway-mcp-design` (`d8c1840`) | A draft design for an MCP review gateway in front of the desk | The owner fleshing it out; marked not for merge yet |

## Branches with no pull request yet

| Branch (head) | What it holds | State |
|:---|:---|:---|
| `claude/project-thread-tujkjj` (`f5a6292`) | Gold gate G2: the v1 schema lineages (5 cores, 55 subclasses), `derive_schemas.py`, `mailroom_labels.extraction_schema`; the family layer for round 2 (`schema_families.py`, `schema_calibration.py`) | Its gates pass at `f5a6292` (labels tests, ruff, mypy, codespell, `derive_schemas.py --check`); the tracker's "tests and lint failing" predates `3f77dd1`. Built on #20's branch before its r4 re-import, so it needs #20's final head and `main` merged in before a pull request |
| `claude/project-thread-83eej0` (`1a3c55e`) | Core specialist prompts for insurance, correspondence and corporate (`config/prompts/core_v1/`), a manifest and the prompt-alignment check | Checkpoint; built on the G2 branch at `1d0e6fd`; candidate, unmeasured |
| `claude/project-thread-x3dsfb-plan` (`f234237`) | The MAUD and CUAD build plan, tasks 1 to 11 | Written, in its last review; stacked on #22's branch (now current with it) |
| `claude/project-thread-fhfulg` (`8886245`) | The silver gap catalog (`docs/label-roadmap/2026-12-04/`) behind issue #25 | Ready for a pull request; one commit on top of `main` before #20, so it needs `main` merged in |

## What changes in the wiki when each merges

- **#24:** the ingest adds a source page for its hand-off; [[syn-core-extraction-schemas]]
  points at `contracts.yaml` on `main`.
- **#22:** one new source page for the MAUD and CUAD design; [[syn-core-extraction-schemas]]
  points at it on `main`.
- **#16:** new source pages for the engine plan, ADR-0013, ADR-0014 and the integration
  notes; [[planned-engine]] becomes a package page; [[syn-package-architecture]] and
  [[syn-requirements-map]] need a pass.
- **#18:** the desk tasks D2 and D3 move to done in [[syn-review-desk]]; [[cfg-review]]
  gains the two policy sections.
- **#17:** one new source page for the gateway design.
- **The G2 branch:** the extraction schema files appear under
  [[cfg-clients-mailroom-dataset]]; [[syn-core-extraction-schemas]] moves its paths from
  branch to `main`.

After any of these merges: `git fetch origin`, `make wiki`, update the synthesis pages
named above, move the row out of this page, and append an `ingest` entry to
`knowledge/_meta/log.md`.
