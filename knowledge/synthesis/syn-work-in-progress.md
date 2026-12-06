---
title: Work in progress
type: synthesis
created: '2026-12-04'
updated: '2026-12-05'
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
and #77 merged; and again at about 18:55 UTC (heads, bases and draft states; #92 to #94 added from
their titles, #69 moved to merged; #93 and #92 merged at about 19:20 and 19:45 UTC); rows for pull requests first listed then (#80 to #89) are drawn from their titles
and bases only; not reviewed by a person. The generated pages describe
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
| #94 | `claude/project-thread-tujkjj` (`c02c6bf`) | Labels: extraction schema lineages with the gold gate derivation, step G2 (from its title) | Not read beyond its title |
| #89 | `claude/wonderful-ride-uvy58x` (`41f9dfd`) | Dojo: per-tier metric rows, with headlines read from gold and ground truth (from its title) | Not read beyond its title |
| #88 | `claude/project-thread-pr4xng` (`1add34a` as GitHub listed it on 2026-12-06 at about 01:25 UTC, before this row's commit) | The offline intake classifier in the Dojo (`mailroom_dojo.intake_classifier`, `mailroom-dojo intake-classifier train`, `diagnose`, `disagree`; settings in `config/intake-classifier.yaml`): diagnostics and a class-level disagreement check against a sorter run, never a prompt input; a documents or sorter file naming a held-out document is refused; tracked on issue #79 | Its review and the owner's merge go-ahead |
| #87 | `cursor/readme-overhaul-f3a6` (`7b96af9`) | `README.md`: what the workspace does today (from its title) | Not read beyond its title |
| #86 | `cursor/bundled-signatories-f3a6` (`6e01e29`) | Prompts: read a signature on every record in a bundled filing (from its title) | Not read beyond its title |
| #82 | `cursor/review-feedback-nits-f3a6` (`9dd545b`, base `claude/project-thread-ct08gq`) | Governance: refuses an exact repeat in the review-feedback log; stacked on #73 (from its title) | #73 |
| #80 | `cursor/release-tag-fetch-f3a6` (`1ac9074`) | CI: skips the release suggestion when the tag fetch fails (from its title; retargeted to `main` after #74 merged) | Not read beyond its title |
| #73 | `claude/project-thread-ct08gq` (`9deb2a4`) | ADR-0023: a self-improvement loop for review-bot rules and project memory (`docs/review-feedback/`) | Its reviews |
| #17 | `claude/review-gateway-mcp-design` (`274f19d`) | A draft design for an MCP review gateway in front of the desk | The owner fleshing it out; marked not for merge yet; the MCP gateway design on `main` (#44) widens it |

`git merge-tree` against `main` at `bb8414b` (about 05:10 UTC on 2026-12-05, before the 09:40
refresh): every PR then open merged cleanly; not re-run for the heads above. Merged since:
#71 (`3bade75`), #72 (`1f00ec4`), #76 (`9245565`), #77 (`79135bc`) and #78 (`463aea1`,
with #84 merged into it), read from `origin/main` fetched at about 16:00 UTC; then #90
(`6393a42`) and #74 (`6c1112b`), read at about 17:50 UTC; then #69 (`81ad5be`), read at
about 18:55 UTC, when every open row above was checked against GitHub's open list; then #93
(`fbabda0`), read at about 19:20 UTC, and #92 (`13ae222`), read at about 19:45 UTC; then #97 (`408949e`), read on 2026-12-06 at about
00:45 UTC, and #96 (`e58e301`), read at about 01:25 UTC. ADR numbers: 0013 and 0014 (#16), 0018 and 0019 (#32) and 0021 (#63) are
on `main`, and 0025 since #77; #73 uses 0023 and #74 uses 0024.

## Branches with no pull request yet

| Branch (head) | What it holds | State |
|:---|:---|:---|
| `claude/affectionate-noether-h53ah7-thresholds` (`8d52d05`) | The first cut of threshold method task 1 | Superseded by #61, merged as `b325bb7` (inferred: #61 says it took this work over) |
| `claude/project-thread-83eej0` (`0c8bcd2`) | The earlier core specialist prompts checkpoint, built on the superseded G2 branch | Conflicts widely with `main` (`git merge-tree` against `2b94334`: 72 conflicting files, mostly schema files); #32 (merged as `7b5cdef`, ADR-0018 accepted) says its generated set supersedes this branch, and the branch had commits at 05:18 UTC (its owner not asked) |
| `claude/project-thread-x3dsfb-plan` (`f234237`) | The first cut of the MAUD and CUAD build plan | Superseded by #35, merged as `2b94334` (inferred: same plan, same thread); conflicted with `main` at `2b94334` in 5 files |

## What changes in the wiki when each merges

- **#73** and **#74 (merged, `6c1112b`):** source pages for ADR-0023 and ADR-0024 (ADR-0024's waits for the next ingest);
  [[syn-workspace-overview]] names the changelog and the release check.
- **#88:** the next ingest adds a config page for `config/intake-classifier.yaml` and lists the
  `intake_classifier` subpackage on [[pkg-dojo]].
- **#17:** one new source page for the gateway design.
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
