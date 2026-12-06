---
title: Work in progress
type: synthesis
created: '2026-12-04'
updated: '2026-12-06'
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
GitHub listed them at about 05:50 UTC, refreshed at about 09:20 UTC, 17:30 UTC, 19:15 UTC and 21:30 UTC, and on 2026-12-05 at about 05:00 UTC after #61, #63, #62, #32, #67 and #68 merged; the open pull request rows were refreshed again at
about 09:40 UTC on 2026-12-05 from GitHub's open list (heads and draft states), after #71, #72, #76
and #77 merged; rows for pull requests first listed then (#80 to #89) are drawn from their titles
and bases only. On 2026-12-06 at about 01:30 UTC the whole page was refreshed from GitHub's open list
after #69, #74, #92, #93, #96 and #97 merged, with the wiki re-ingested from `main` at `e58e301`; the open pull request rows were refreshed again at about 05:40 UTC on 2026-12-06 from GitHub's open list, after #100, #73, #99, #95, #89, #98 and #88 merged. Not reviewed by a person. The generated pages describe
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

Heads as GitHub listed them on 2026-12-06 at about 22:00 UTC. "Merges cleanly" is
`git merge-tree` against `main` at `94be7f7`. Rows for #101, #103, #106, #107 and #108 are drawn
from their titles and bases only.

| PR | Branch (head) | What it holds | Waits on |
|:--|:--|:--|:--|
| #104 (draft) | `claude/zealous-euler-i86qh0` (`81bdd42`) | Synthetic claims source (`ideal-claims-machine`): the design `docs/plans/2026-12-06-synthetic-claims-source-design.md`, ADR-0027 (owner rulings 2026-12-06) and step S1, the Hub layer v2 with `source_corpus`, `group_role` and `matter_id` on the corpus index | Its review is done; the owner's merge go-ahead; merges cleanly at `94be7f7` |
| #105 (draft, stacked on #104) | `claude/zealous-euler-i86qh0-s2-document-roles` (`fa3b576`) | Step S2: `config/clients/mailroom-dataset/document-roles.yaml`, `mailroom_labels.document_roles`, the `unknown_group_role` and `package_beside_its_documents` checks, `--document-roles`; the design's sections 3.8 to 3.10 (Hub header re-pin R0, the larger corpus S9 and S10, the correspondence swap S11) | #104 merging first, then a retarget to `main`; its own reviews |
| #109 (draft, stacked on #105) | `claude/dfe-adr-design` (`f2ab84f`, then this row's commit) | Digital Forensics Expert, step DFE-1: ADR-0028 (proposed: a toggled expert, off by default, that adds attachment triage, archive packages and the `other` bin to the claim pipeline and never changes ADR-0027's scoring) and the design `docs/plans/2026-12-06-digital-forensics-expert-design.md` (steps DFE-2 to DFE-6 on S2 to S10 and #106; the generator's role tokens beyond `document-roles.yaml`) | #104 and #105 merging first, then a retarget to `main`; the owner's ruling on ADR-0028 |
| #108 (draft) | `claude/docs-sync-179653165118483` (`0216cb9`) | Scripts: `make docs-sync` keeps the wiki, changelog and docs in step | Its reviews and the owner's merge go-ahead |
| #107 (draft) | `claude/governance-fake-tool-python-17965410761901` (`35d35ce`) | Governance: the guard tests' fake tools start on the test's Python | Its reviews and the owner's merge go-ahead |
| #106 (draft) | `claude/project-thread-sjjltr` (`3ed8ba3`) | Dojo: `score_run` scores a whole sealed run from the record into a hashed scorecard (part of #52; closes #48 on merge) | Its reviews and the owner's merge go-ahead |
| #103 (draft) | `claude/intake-balanced-weights-179653222123630` (`999d553`) | Dojo: class-balanced training weights for the intake subclass model | Its reviews; merges cleanly |
| #101 | `claude/gold-gate-cells-sampler-packet` (`c0612e9`) | Dojo: prepare gold gate rounds (cells, audit sample, blind packet) | Its reviews and the owner's merge go-ahead; conflicts with `main` |
| #86 | `cursor/bundled-signatories-f3a6` (`86ca1a4`) | Prompts: read a signature on every record in a bundled filing (`config/prompts/core_v1/corporate_record/`) | Its reviews and the owner's merge go-ahead; merges cleanly |
| #82 | `cursor/review-feedback-nits-f3a6` (`9dd545b`, stacked on #73, which merged as `159500e`) | Governance: refuse an exact repeat in the review-feedback log | Conflicts with `main` |
| #80 | `cursor/release-tag-fetch-f3a6` (`a65e185`) | CI: skip the release suggestion when the tag fetch fails | Its reviews and the owner's merge go-ahead; merges cleanly |
| #17 | `claude/review-gateway-mcp-design` (`b49ded2`) | A draft design for an MCP review gateway in front of the desk | The owner fleshing it out; marked not for merge yet; the MCP gateway design on `main` (#44) widens it |

Merged since the last refresh: #100 (`6ba5e04`), #73 (`159500e`), #99 (`b18f786`), #95
(`57ed5ab`), #89 (`78f5dc7`), #98 (`80cbf1d`) and #88 (`94be7f7`, the intake classifier); #87
closed unmerged. Earlier: #96 (`e58e301`), #74 (`6c1112b`), #69 (`81ad5be`), #93 (`fbabda0`), #92
(`13ae222`), #97 (`408949e`), #71, #72, #76, #77, #78 (with #84) and #90; #94 closed unmerged.
ADR numbers: 0013 and 0014 (#16), 0018 and 0019 (#32), 0021 (#63), 0023 (#73), 0024 (#74), 0025
(#77) and 0026 (#89) are on `main`.

## Branches with no pull request yet

| Branch (head) | What it holds | State |
|:---|:---|:---|
| `claude/affectionate-noether-h53ah7-thresholds` (`8d52d05`) | The first cut of threshold method task 1 | Superseded by #61, merged as `b325bb7` (inferred: #61 says it took this work over) |
| `claude/project-thread-83eej0` (`0c8bcd2`) | The earlier core specialist prompts checkpoint, built on the superseded G2 branch | Conflicts widely with `main` (`git merge-tree` against `2b94334`: 72 conflicting files, mostly schema files); #32 (merged as `7b5cdef`, ADR-0018 accepted) says its generated set supersedes this branch, and the branch had commits at 05:18 UTC (its owner not asked) |
| `claude/project-thread-kv1jgg` (`8a2a146`) | #92's branch (merged as `13ae222`, tree equal); #54 says L6 Part B (#91, the offline field risk study) restarts from `main` on it | Claimed on #54; no new commits yet |
| `claude/project-thread-x3dsfb-plan` (`f234237`) | The first cut of the MAUD and CUAD build plan | Superseded by #35, merged as `2b94334` (inferred: same plan, same thread); conflicted with `main` at `2b94334` in 5 files |

## What changes in the wiki when each merges

- **#73** and **#74 (merged, `6c1112b`):** source pages for ADR-0023 and ADR-0024 (ADR-0024's waits for the next ingest);
  [[syn-workspace-overview]] names the changelog and the release check.
- **#88 (merged, `94be7f7`):** the next ingest adds a config page for `config/intake-classifier.yaml` and lists the
  `intake_classifier` subpackage on [[pkg-dojo]].
- **#17:** one new source page for the gateway design.
- **#104 (`claude/zealous-euler-i86qh0`):** source pages for ADR-0027 and the synthetic claims source
  design; [[syn-core-extraction-schemas]] gains the synthetic source and its steps S2 to S8.
- **#109 (`claude/dfe-adr-design`, DFE-1):** source pages for ADR-0028 and the Digital Forensics Expert design.
- **#78 (merged, `463aea1`):** [[syn-core-extraction-schemas]] moved the Task 0 rules,
  reports and lineages to `main` by hand; the source pages for `field-evidence-2026-12-05` and
  `schema-calibration-2026-12-05` wait for the next ingest (`make wiki`).
- **#90 (merged, `6393a42`, the label EDA):** source pages for the EDA digest and the notebooks
  README wait for the next ingest (`make wiki`).
- **#93 (merged, `fbabda0`, the evidence bars):** [[syn-core-extraction-schemas]] reads its bars
  and contracts lines as on `main` at the next refresh.

After any of these merges: `git fetch origin`, `make wiki`, update the synthesis pages
named above, move the row out of this page, and append an `ingest` entry to
`knowledge/_meta/log.md`.
