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
GitHub listed them at about 05:50 UTC, refreshed at about 09:20 UTC, 17:30 UTC, 19:15 UTC and 21:30 UTC, and on 2026-12-05 at about 05:00 UTC after #61, #63, #62, #32, #67 and #68 merged; the rows for #78 and the label EDA branch were added by
hand on 2026-12-05 from that thread's local refs, not re-read from GitHub; not reviewed by a person. The generated pages describe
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
| #78 | `claude/project-thread-zdwhvx` (`420b0cd`, draft) | The MAUD and CUAD plan's Task 0: evidence rules `2026-12-05.1` with `pooled_exclude_sets: [heldout, heldout-retired]`, so pooled evidence counts leave held-out out; `field-evidence-2026-12-05` and `schema-calibration-2026-12-05`; the 62 lineages re-derived from it (no field changes status); tracked on #21 | Draft; its review and the owner's merge go-ahead. The label EDA branch below is stacked on it |
| #77 | `claude/project-thread-aphw1p` | ADR-0025 (accepted by the owner 2026-12-05): one `mailroom` command owned by the launcher, over a registry where every command declares its effect class (read, network-read, write-local, write-config, spend, hosted-write, destructive) shared by the CLI, the TUI shell and the MCP gateway; build steps C1 to C6 on issue #75, linked from #37 | The owner's merge go-ahead (review done and fixed; four questions decided) |
| #76 | `claude/project-thread-2h4q17` | Insurance and corporate record schemas v2 (owner rulings 2026-12-05): insurance core adds `insurer` and `date_filed`; corporate core `entity_name` only plus the `governing_records` family; tracked on #21 | Nothing: the owner confirmed `board_resolution` in the family and gave the merge go-ahead (2026-12-05); MAUD and CUAD Task 0 re-derives if it merges after |
| #74 | `claude/project-thread-628upx` (`f5d3aba`) | `CHANGELOG.md` (every merged PR under 0.0.1), ADR-0024 (semantic version tags, amending ADR-0021's date tags) and a release suggestion check | Its reviews and the owner's merge go-ahead |
| #73 | `claude/project-thread-ct08gq` (`7543f52`, draft) | ADR-0023: a self-improvement loop for review-bot rules and project memory (`docs/review-feedback/`) | Draft; its reviews |
| #72 | `claude/project-thread-t8m8q2` | The agent development loop design (plan, build, review, learn; `docs/plans/2026-12-04-agent-development-loop-design.md`), tracked on #70; adds #70 to the tracker table in `.claude/rules/roadmap-trackers.md` | Owner decisions D1 to D5 taken 2026-12-05; its required adversarial review's fixes, then the owner's merge go-ahead |
| (this refresh) | `claude/docs-refresh-1796419560` | The wiki re-ingested from `main` at `bb8414b`, this page brought current, and the fit split marked decided (`calibration`) in the integration notes and the threshold design and plan | The owner gave the merge go-ahead (2026-12-05) |
| #69 | `claude/heldout-replication-exception-1796408809` (`6a652e4`) | Rules: the held-out replication test of subclass schema derivation documented as the one sanctioned held-out use (`.claude/rules/label-work.md`) | Its review and the owner's merge go-ahead |
| #17 | `claude/review-gateway-mcp-design` (`815b20d`) | A draft design for an MCP review gateway in front of the desk | The owner fleshing it out; marked not for merge yet; the MCP gateway design on `main` (#44) widens it |

`git merge-tree` against `main` at `bb8414b` (about 05:10 UTC on 2026-12-05): every open PR
above merges cleanly. ADR numbers: 0013 and 0014 (#16), 0018 and 0019 (#32) and 0021 (#63) are
on `main`; #73 uses 0023, #74 uses 0024 and `claude/project-thread-aphw1p` uses 0025.

## Branches with no pull request yet

| Branch (head) | What it holds | State |
|:---|:---|:---|
| `claude/project-thread-zdwhvx-eda` (local; not pushed yet) | The label EDA: `mailroom_labels.eda`, `packages/labels/scripts/label_eda_report.py`, `config/clients/mailroom-dataset/label-eda.yaml`, the digest `docs/reports/labels/label-eda-2026-12-05.*` and the notebook `docs/notebooks/label-eda/`; see [[syn-core-extraction-schemas]] | Stacked on #78 (`claude/project-thread-zdwhvx`); its adversarial review's fixes made, PR not open yet; retarget to `main` once #78 merges |
| `claude/affectionate-noether-h53ah7-thresholds` (`8d52d05`) | The first cut of threshold method task 1 | Superseded by #61, merged as `b325bb7` (inferred: #61 says it took this work over) |
| `claude/project-thread-83eej0` (`0c8bcd2`) | The earlier core specialist prompts checkpoint, built on the superseded G2 branch | Conflicts widely with `main` (`git merge-tree` against `2b94334`: 72 conflicting files, mostly schema files); #32 (merged as `7b5cdef`, ADR-0018 accepted) says its generated set supersedes this branch, and the branch had commits at 05:18 UTC (its owner not asked) |
| `claude/project-thread-x3dsfb-plan` (`f234237`) | The first cut of the MAUD and CUAD build plan | Superseded by #35, merged as `2b94334` (inferred: same plan, same thread); conflicted with `main` at `2b94334` in 5 files |

## What changes in the wiki when each merges

- **#72**, **#73** and **#74:** source pages for the agent development loop design, ADR-0023 and
  ADR-0024; [[syn-workspace-overview]] names the changelog and the release check if #74 merges.
- **#17:** one new source page for the gateway design.
- **#78:** [[syn-core-extraction-schemas]] moves the Task 0 rules, reports and lineages from
  "ahead of `main`" to `main`; source pages for `field-evidence-2026-12-05` and
  `schema-calibration-2026-12-05`.
- **The label EDA branch:** [[syn-core-extraction-schemas]] moves its EDA row to `main`; source
  pages for the EDA digest and the notebooks README.

After any of these merges: `git fetch origin`, `make wiki`, update the synthesis pages
named above, move the row out of this page, and append an `ingest` entry to
`knowledge/_meta/log.md`.
