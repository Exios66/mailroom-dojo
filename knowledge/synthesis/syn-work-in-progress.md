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
and #77 merged; rows for pull requests first listed then (#80 to #89) are drawn from their titles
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
| #96 | `claude/project-thread-uvtaj1` (draft; check its head) | Stage contracts: run-scope rules and the `legacy` contract v2 (M1b of #38, tracker #37); an empty run is refused, an unlisted document leaves the headline, header provenance gaps warn. When it merges, [[cfg-contracts]] lists v2 after the next ingest | The owner's review |
| #92 | `claude/project-thread-kv1jgg` (`d75abc2` or later; check its head) | L6 Part A (#91 on #54): a risk-coverage curve and AURC in the Dojo, recorded beside every signal check in `mailroom-dojo fit` (fitted schema v3) and planned Measure rows; the approved field risk routing design and plan (`docs/plans/2026-12-05-field-risk-routing-design.md`) | Its Opus review, then the owner's merge go-ahead; Part B (the offline field risk study) follows on #91 |
| #97 | `claude/project-thread-dscvyj` (`0b525a6` or later; check its head) | Labels: the resolver's random-input invariant test no longer flakes on a Hub value plus Hub absence cell that a gold or staged label confirms; four pinned examples; test-only, resolver unchanged | The owner's merge go-ahead |
| #93 | `claude/project-thread-zdwhvx-bars` (check its head) | Evidence bars sized without held-out: evidence rules `2026-12-05.2`, a `withheld` record (`instrument_kind`, ruling 4) and an `officer_title` contract in `contracts.yaml` (`2026-12-05.2`), derivation rules `2026-12-05.1` (a comment), the report, lineages, EDA digest and prompt manifest rewritten by their scripts; see [[syn-core-extraction-schemas]] | Its reviews and the owner's merge go-ahead |
| #89 | `claude/wonderful-ride-uvy58x` (`55abb92`) | Dojo: per-tier metric rows, with headlines read from gold and ground truth (from its title) | Not read beyond its title |
| #88 | `claude/project-thread-pr4xng` (`10a3d1b`) | Dojo: an offline intake classifier, diagnostics and a sorter cross-check (from its title) | Not read beyond its title |
| #87 | `cursor/readme-overhaul-f3a6` (`7b96af9`) | `README.md`: what the workspace does today (from its title) | Not read beyond its title |
| #86 | `cursor/bundled-signatories-f3a6` (`78bfe40`) | Prompts: read a signature on every record in a bundled filing (from its title) | Not read beyond its title |
| #82 | `cursor/review-feedback-nits-f3a6` (`2f6e2cb`, base `claude/project-thread-ct08gq`) | Governance: refuses an exact repeat in the review-feedback log; stacked on #73 (from its title) | #73 |
| #80 | `cursor/release-tag-fetch-f3a6` (`2e37d0a`, draft, base `claude/project-thread-628upx`) | CI: skips the release suggestion when the tag fetch fails; stacked on #74 (from its title) | Draft; #74 |
| #74 | `claude/project-thread-628upx` (`6eaaf8e`) | `CHANGELOG.md` (every merged PR under 0.0.1), ADR-0024 (semantic version tags, amending ADR-0021's date tags) and a release suggestion check | Its reviews and the owner's merge go-ahead |
| #73 | `claude/project-thread-ct08gq` (`27e7354`) | ADR-0023: a self-improvement loop for review-bot rules and project memory (`docs/review-feedback/`) | Its reviews |
| #69 | `claude/heldout-replication-exception-1796408809` (`190ab8c`) | Rules: the held-out replication test of subclass schema derivation documented as the one sanctioned held-out use (`.claude/rules/label-work.md`) | Its Opus reviews are done and their fixes in; the owner's merge go-ahead |
| #17 | `claude/review-gateway-mcp-design` (`274f19d`) | A draft design for an MCP review gateway in front of the desk | The owner fleshing it out; marked not for merge yet; the MCP gateway design on `main` (#44) widens it |

`git merge-tree` against `main` at `bb8414b` (about 05:10 UTC on 2026-12-05, before the 09:40
refresh): every PR then open merged cleanly; not re-run for the heads above. Merged since:
#71 (`3bade75`), #72 (`1f00ec4`), #76 (`9245565`), #77 (`79135bc`) and #78 (`463aea1`,
with #84 merged into it), read from `origin/main` fetched at about 16:00 UTC, and #90 (`6393a42`, the label EDA). ADR numbers: 0013 and 0014 (#16), 0018 and 0019 (#32) and 0021 (#63) are
on `main`, and 0025 since #77; #73 uses 0023 and #74 uses 0024.

## Branches with no pull request yet

| Branch (head) | What it holds | State |
|:---|:---|:---|
| `claude/affectionate-noether-h53ah7-thresholds` (`8d52d05`) | The first cut of threshold method task 1 | Superseded by #61, merged as `b325bb7` (inferred: #61 says it took this work over) |
| `claude/project-thread-83eej0` (`0c8bcd2`) | The earlier core specialist prompts checkpoint, built on the superseded G2 branch | Conflicts widely with `main` (`git merge-tree` against `2b94334`: 72 conflicting files, mostly schema files); #32 (merged as `7b5cdef`, ADR-0018 accepted) says its generated set supersedes this branch, and the branch had commits at 05:18 UTC (its owner not asked) |
| `claude/project-thread-x3dsfb-plan` (`f234237`) | The first cut of the MAUD and CUAD build plan | Superseded by #35, merged as `2b94334` (inferred: same plan, same thread); conflicted with `main` at `2b94334` in 5 files |

## What changes in the wiki when each merges

- **#73** and **#74:** source pages for ADR-0023 and ADR-0024; [[syn-workspace-overview]] names the changelog and the release check if #74 merges.
- **#17:** one new source page for the gateway design.
- **#78 (merged, `463aea1`):** [[syn-core-extraction-schemas]] moved the Task 0 rules,
  reports and lineages to `main` by hand; the source pages for `field-evidence-2026-12-05` and
  `schema-calibration-2026-12-05` wait for the next ingest (`make wiki`).
- **#90 (merged, `6393a42`, the label EDA):** source pages for the EDA digest and the notebooks
  README wait for the next ingest (`make wiki`).
- **`claude/project-thread-zdwhvx-bars`:** [[syn-core-extraction-schemas]] moves its bars and
  contracts lines to `main`.

After any of these merges: `git fetch origin`, `make wiki`, update the synthesis pages
named above, move the row out of this page, and append an `ingest` entry to
`knowledge/_meta/log.md`.
