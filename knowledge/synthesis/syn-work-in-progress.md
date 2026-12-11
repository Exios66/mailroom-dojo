---
title: Work in progress
type: synthesis
created: '2026-12-04'
updated: '2026-12-10'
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
after #69, #74, #92, #93, #96 and #97 merged, with the wiki re-ingested from `main` at `e58e301`. Not reviewed by a person. The generated pages describe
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

Heads as GitHub listed them on 2026-12-09. Since 2026-12-07 the ADR-0021 pipeline is live:
`develop`, `staging` and `main` all start at the v0.1.0 release commit `47e5f17`, and every open
pull request below targets `develop`. `make docs-sync DOCS_SYNC_ARGS=--github` compares this table
with GitHub's open list.

| PR | Branch (head) | What it holds | Waits on |
|:--|:--|:--|:--|
| #130 | `claude/project-thread-ez39mn` (base `develop`; this page's own edit, so no head) | Docs: the live-run launcher design and ADR-0029 (proposed): the `mailroom run` commands, spec, preflight and spend gate are built before the engine, with a temporary `sandbox-bridge` backend; steps LR1 to LR6 on #75 | The review and the owner; then LR1 (launcher scaffold) |
| #131 | `claude/project-thread-ez39mn-lr1` (stacked on `claude/project-thread-ez39mn`; this page's own edit, so no head) | Launcher step C1 on #75 (LR1): the `mailroom-launcher` package, the one `mailroom` command, the command registry with effect classes, the agent gate, the `mailroom.cli/v1` envelope and `mailroom commands check` | The LR0 design PR, then the review and the owner |
| #128 | `claude/evidence-report-scoring-types-hash` (base `develop`; this page's own edit, so no head) | Labels: the field evidence report hashes only the scoring field types and offering subclasses it reads (`scoring_fields`), and the label EDA digest records the same hash, not `scoring.yaml`'s whole file (owner ruling 2026-12-09), so a scoring-only edit re-versions no lineage; its report step writes the 2026-12-09 reports and re-versions the 62 lineages once with no field changed | The bots and the merge into `develop`; then #113 drops its own re-derivation and re-runs its report step on top |
| #113 | `claude/project-thread-vw00az` (`261860c`, base `develop`) | Dojo: ground entity names by phrase, not token coverage (owner ruling 2026-12-07) | Its review fixes and the 2026-12-09 cut-off re-fit; after the evidence-report hash PR merges, it drops its own re-derivation and re-runs the report step on top |
| #126 | `claude/project-thread-9esajb` (`5a236d9`, draft, base `develop`) | Docs: the v0.2.0 cut in the changelog | Its owner thread and the owner |
| #17 | `claude/review-gateway-mcp-design` (`b49ded2`, base `develop`) | A draft design for an MCP review gateway in front of the desk | The owner settling its section 10; marked not for merge yet |

Closed unmerged on 2026-12-08: #82 (the review-feedback repeat check, which `main` already held)
and #80 (the release tag-fetch skip, carried by #111 into v0.1.0).

## Released in v0.1.0 (2026-12-07)

On `main` since the release merge commit `47e5f17` (#116, `staging` into `main`), tagged
`v0.1.0`: #107 (`0b1626f`), #86 (`36e10a5`), #103 (`1e60f9c`), #106 with #110 (`b9cc8ce`),
#108 (`586d11b`), #104 (`36e9a49`), #105 (`9ce9d14`), #109 (`14391aa`), #111, carrying #80
(`3cbc0d0`), #112 (`e69dd93`), and #114 (`feb613b`, the v0.1.0 cut and the release plan, on
`develop`), promoted to `staging` by #115 (`e1f0d6a`). `make check` on the released tree
(`feb613b`) exit 0 (6897 passed, 18 skipped).

Merged into `main` before that (from `e58e301` to `94be7f7`): #100 (`6ba5e04`,
the README and wiki refresh, which carried #87's README), #73 (`159500e`, the review-feedback
loop), #99 (`b18f786`, the one-member family guard), #95 (`57ed5ab`, the rc.19 silver promotion
queue), #89 (`78f5dc7`), #98 (`80cbf1d`, the core-field review list) and #88 (`94be7f7`, the
offline intake classifier). Earlier: #96, #74, #69, #93, #92, #97, #71, #72, #76, #77, #78 (with
#84) and #90. Closed unmerged: #87 (its README carried by #100) and #94. ADR numbers: 0013 and
0014 (#16), 0018 and 0019 (#32), 0021 (#63), 0023 (#73), 0024 (#74), 0025 (#77) and 0026 (#89)
are on `main`; 0027 (#104) and 0028 (#109) reached `main` in v0.1.0.

## Branches with no pull request yet

| Branch (head) | What it holds | State |
|:---|:---|:---|
| `claude/affectionate-noether-h53ah7-thresholds` (`8d52d05`) | The first cut of threshold method task 1 | Superseded by #61, merged as `b325bb7` (inferred: #61 says it took this work over) |
| `claude/project-thread-83eej0` (`0c8bcd2`) | The earlier core specialist prompts checkpoint, built on the superseded G2 branch | Conflicts widely with `main` (`git merge-tree` against `2b94334`: 72 conflicting files, mostly schema files); #32 (merged as `7b5cdef`, ADR-0018 accepted) says its generated set supersedes this branch, and the branch had commits at 05:18 UTC (its owner not asked) |
| `claude/project-thread-kv1jgg` (`8a2a146`) | #92's branch (merged as `13ae222`, tree equal); #54 says L6 Part B (#91, the offline field risk study) restarts from `main` on it | Claimed on #54; no new commits yet |
| `claude/project-thread-x3dsfb-plan` (`f234237`) | The first cut of the MAUD and CUAD build plan | Superseded by #35, merged as `2b94334` (inferred: same plan, same thread); conflicted with `main` at `2b94334` in 5 files |

## What changes in the wiki when each merges

The ingest from `main` at `47e5f17` (v0.1.0) carried every item this section listed before the
release: source pages for ADR-0027, ADR-0028, the two 2026-12-06 designs, the release plan and
the docs-sync skill, and the config page for `config/docs-sync/` (`cfg-docs-sync`).
`config/intake-classifier.yaml` is a single file, so it gets no config page of its own (the
generator makes one per config folder).

- **#17:** one new source page for the gateway design.
- **Engine E2 (#122, merged into `develop` as `21c8528`):** a config page for `config/policies/` at the next
  ingest; the engine package page picks up its new modules.
- **#123 (merged into `develop` as `c8f737b`):** the Dojo scorer plug-ins page picks up `ratio` and
  `matching_right_period_ordinal` at the next ingest.
- **#121 (merged into `develop` as `882d85c`):** a new source
  page for ADR-0017; [[syn-core-extraction-schemas]] names the new lineage versions and the
  2026-12-08 evidence report.
- **D5 part 1 (#119, merged into `develop` as `63b7708`):** the new config folder `config/prices/`
  gets a config page at the next ingest from `main` (the generator makes one per config folder).
- **D5 part 2a (#124, merged into `develop` as `bf20460`):** the new config folder `config/backends/`
  gets a config page at the next ingest.
- **G6a with the G6d export (#101, merged into `develop` as `40fbb11`):** the Dojo package page
  picks up `mailroom_dojo/gold_gate/` at the next ingest.
- **#125 (merged into `develop` as `109daa3`):** no wiki page names the docs-sync placeholder rule.
- **#127 (merged into `develop` as `aa8f9fd`):** no new folder; the Dojo package page picks up the
  price loaders' walk budget at the next ingest.
- **The others:** their new docs and package changes appear at the next ingest; no synthesis
  page names them yet.

After any of these merges: `git fetch origin`, `make wiki`, update the synthesis pages
named above, move the row out of this page, and append an `ingest` entry to
`knowledge/_meta/log.md`.
