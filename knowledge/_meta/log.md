---
title: Wiki log
type: synthesis
created: '2026-12-03'
updated: '2026-12-03'
status: draft
author: llm
summary: Append-only record of ingests, queries, lint passes and graph builds.
---

# Wiki log

Append-only. Newest entries at the bottom; never rewrite an entry. Format and workflows:
[[SCHEMA]].

## [2026-12-03] ingest | initial ingest of origin/main

- Ref `origin/main` at `bbe0d05` (`tools/wiki/build_wiki.py --ref origin/main`).
- 56 committed Markdown documents read; 118 pages written: 56 source, 14 entity, 48 concept.
- 499 wikilinks; 153 typed relations, 17 of them `mentions` edges marked `inferred`.
- No undeclared package imports; no unresolved relative links.
- Five source pages have no incoming edge: three hand-offs, `labels/README.md` and the
  labels coverage report.
- Safety scan (session links, machine paths): none.

## [2026-12-03] synthesis | first synthesis layer

- Six draft pages written by an agent from the generated pages and the docs they cite:
  [[syn-workspace-overview]], [[syn-package-architecture]], [[syn-run-record]],
  [[syn-review-desk]], [[syn-dojo]], [[syn-requirements-map]].

## [2026-12-03] lint | first lint pass

- `tools/wiki/wiki.py lint`: 127 pages found, `Total: 0 issue(s) found`.
- Every page is `status: draft`; inference rate 11% (17 of 153 relations).

## [2026-12-03] graph | first graph build

- `tools/wiki/wiki.py graph`: 124 nodes (48 concept, 14 entity, 56 source, 6 synthesis),
  854 edges, 0 dangling, 5 communities, 15 god nodes, 4 bridges.
- Wrote `graph.json`, `graph.graphml`, `GRAPH_REPORT.md` and `graph.html` under
  `knowledge/_meta/graph/`.

## [2026-12-03] ingest | re-ingest of origin/main after the review fixes

- Ref `origin/main` at `bbe0d05` (`git fetch origin main`, then `make wiki`), with the
  generator fixed after the pre-PR review.
- 56 documents read; 118 pages written: 56 source, 14 entity, 48 concept. 499 wikilinks.
- 152 generated typed relations (was 153): `req-r8 -> pkg-record` (`involves`, read from a
  file name in the spec table's Where cell) is gone; five `documents` edges are now
  `inferred` (four hand-offs and `src-test-strategy-desk -> pkg-record`, where the package
  appears below the title and first paragraph). 22 inferred: 17 `mentions`, 5 `documents`.
- Synthesis: [[syn-run-record]] now carries its three inferred `serves` links
  (R4, R7, R8, through the record plan) as `relations`; [[syn-requirements-map]] agrees
  with it; [[syn-dojo]] no longer says the Dojo imports the record or labels today;
  [[syn-package-architecture]] checks the four `depends-on` edges against the table.
- `tools/wiki/wiki.py lint`: 127 pages, `Total: 0 issue(s) found`; inference rate 16%
  (25 of 155 relations, 3 of them from synthesis).
- `tools/wiki/wiki.py graph`: 124 nodes, 858 edges, 0 dangling, 5 communities.
- Safety scan: none.

## [2026-12-03] ingest | re-ingest of origin/main after the second review

- Ref `origin/main` at `bbe0d05` (`git fetch origin main`, then `make wiki`), with the
  generator fixed after the second pre-PR review (every rule now has a test that a mutation
  turns red; slug clashes, bad TOML and bad synthesis YAML are one-line input errors).
- 56 documents read; 118 pages written: 56 source, 14 entity, 48 concept. 499 wikilinks.
  No slug changed (no two documents on the ref share a short slug).
- 152 generated typed relations (unchanged count): `src-plans-2026-11-18-labels-plan` to
  [[req-r2]] and [[req-r3]] (`serves`) are now `inferred`, because the plan's Serves line
  names them only in a parenthetical that calls them indirect. 24 inferred: 17 `mentions`,
  5 `documents`, 2 `serves`.
- Synthesis: [[syn-run-record]] names R4, R7 and R8 in its "Inferred" sentence without
  wikilinks, so its three inferred `serves` relations are no longer shadowed by extracted
  wikilink edges, and says no record ADR (0001 to 0006) names a requirement (ADR-0007 cites
  R4 and R9). [[syn-requirements-map]] marks the labels plan's R2 and R3 inferred and names
  every table heading the generator reads.
- Inferred pairs that still also carry a wikilink: 7 (the 5 inferred `documents` edges,
  whose docs name the package, and the 2 indirect `serves` edges, whose doc names the
  requirement). The wikilinks have their own evidence; SCHEMA says why they stay.
- `tools/wiki/wiki.py lint`: 127 pages, `Total: 0 issue(s) found`; inference rate 17%
  (27 of 155 relations, 3 of them from synthesis).
- `tools/wiki/wiki.py graph`: 124 nodes, 855 edges (was 858: the three synthesis wikilinks
  above), 0 dangling, 5 communities.
- Safety scan: none.

## [2026-12-04] synthesis | work in progress and the core extraction schemas

- Two draft pages written by an agent from the open pull requests (#16, #17, #18, #19, #20)
  and the unmerged branches at their head shas: [[syn-work-in-progress]] and
  [[syn-core-extraction-schemas]]. Neither branch content is on `main`, so both name
  branch paths in backticks, not wikilinks.
- `SCHEMA.md` gains "Keeping the wiki current" (events, the regular check, repairs);
  `.claude/rules/wiki-upkeep.md` makes the wiki every agent's first resource reference.

## [2026-12-04] ingest | re-ingest of origin/main for the new synthesis pages

- Ref `origin/main` at `bbe0d05` (`git fetch origin main`, then `make wiki`); `main` has not
  moved since the last ingest, so only the index changed (two synthesis rows).
- 56 documents read; 118 pages written: 56 source, 14 entity, 48 concept. 499 wikilinks.
- `tools/wiki/wiki.py lint`: 129 pages, `Total: 0 issue(s) found`.
- `tools/wiki/wiki.py graph`: 126 nodes (8 synthesis), 0 dangling; 155 typed relations,
  inference rate 17%.
- Safety scan: none.

## [2026-12-04] lint | status pages checked against GitHub after the pre-PR review

- Fetched every branch and listed the open PRs from GitHub: #16, #17, #18, #19, #20, #22.
- [[syn-work-in-progress]]: #20 at `a5a813c` (near-gold r4), #22 added (MAUD and CUAD
  design, draft, stacked on `claude/gallant-knuth-pt23ag`), #16 waits on its archive design
  and review, G2 branch at `1d0e6fd`, tracking issue #21 named.
- [[syn-core-extraction-schemas]]: heads updated, #21 named as the authoritative roadmap,
  #22 path added, r3 follow-ups removed. [[syn-workspace-overview]] names the status pages.
- `make wiki` from `origin/main` at `bbe0d05`: lint `Total: 0 issue(s) found` (129 pages);
  graph 126 nodes, 879 edges, 0 dangling.

## [2026-12-04] ingest | re-ingest after #19 merged

- #19 squash-merged as `03fd30d`; this branch merged `origin/main`.
- Ref `origin/main` at `03fd30d` (`git fetch origin main`, then `make wiki`).
- 57 documents read; 119 pages written: 57 source, 14 entity, 48 concept. 518 wikilinks.
  New: `src-tools-wiki-readme` (`tools/wiki/README.md` is on `main` now). The other
  generated pages change only in the commit they name.
- [[syn-work-in-progress]]: the #19 row is gone; #23 has a row.
- `tools/wiki/wiki.py lint`: `Total: 0 issue(s) found`. Graph: 127 nodes, 0 dangling.
- Safety scan: none.

## [2026-12-04] ingest | re-ingest after #20 merged; status pages checked against GitHub

- #20 squash-merged as `8a54d80`; the last ingest was at `03fd30d`.
- Ref `origin/main` at `8a54d80` (`git fetch origin main`, then `make wiki`).
- 71 documents read; 135 pages written: 71 source, 16 entity, 48 concept. 691 wikilinks.
  New: source pages for ADR-0009 to ADR-0012, the three 2026-12-03 designs and their plans,
  `docs/plans/README.md`, the 2026-12-03 hand-off, the field evidence report and
  `.claude/rules/wiki-upkeep.md`; entity pages for the near-gold r4 snapshot and the
  subclass corrections at `df4dfd1`.
- `tools/wiki/wiki.py lint`: `Total: 0 issue(s) found`. Graph: 143 nodes, 1090 edges, 0
  dangling; 174 typed relations, inference rate 22%.
- Safety scan: none.
- Open PRs listed from GitHub: #16, #17, #18, #22, #24. #24 and #22 were retargeted to
  `main` after their branches merged #20's final head and `main` (heads `1a9d088` and
  `cd4b09b`; each diff against `main` is now only its own files).
- [[syn-work-in-progress]]: the #20 and #23 rows are gone; #24 added; #16 marked as
  conflicting with `main`; the branches with no PR refreshed (G2 at `f5a6292`, core prompts,
  the MAUD and CUAD plan, the silver gap catalog).
- [[syn-core-extraction-schemas]]: the designs, ADRs and evidence report point at `main`;
  field contracts point at #24.

## [2026-12-04] ingest | re-ingest after #24 and #22 merged; #26 brought up to date with main

- #24 squash-merged as `558c8b0` and #22 as `35e744a`; the last ingest was at `8a54d80`.
  This branch merged `origin/main` (no conflicts).
- Ref `origin/main` at `35e744a` (`git fetch origin main`, then `make wiki`).
- 73 documents read; 137 pages written: 73 source, 16 entity, 48 concept. 710 wikilinks.
  New: `src-handoff-2026-12-04-field-contracts` and
  `src-plans-2026-12-04-merger-and-contract-schemas-from-maud-cuad-design`.
- `tools/wiki/wiki.py lint`: no orphan pages, no relation issues; 148 pages. Safety scan: none.
- Open PRs listed from GitHub at 03:50 UTC: #16, #17, #18, #26, #27. #16 still conflicts
  with `main` (`git merge-tree` exit 1).
- [[syn-work-in-progress]]: the #24 and #22 rows are gone; #27 added (the silver gap
  catalog, which had no PR before); the G2 branch at `5477cbc`; the threshold registry
  branch added; the MAUD and CUAD plan branch now needs `main` merged in.
- [[syn-core-extraction-schemas]]: field contracts and the MAUD and CUAD design point at
  `main`; G2 at `5477cbc`; threshold task 1 named.

## [2026-12-04] lint | G2 rows after #26 merged and #29 opened

- No re-ingest: `origin/main` is at `d9a38e5` (#26); the generated pages are left for the
  next ingest so this pull request does not collide with others.
- [[syn-work-in-progress]]: the #26 row and its merge note are gone; #29 added (G2, the v1
  schema lineages), replacing the `claude/project-thread-tujkjj` row it supersedes.
- [[syn-core-extraction-schemas]]: the v1 files, rules, code and hand-off point at #29;
  the evidence report row names the 2026-12-04 report; the add status says what each
  candidate waits on.

## [2026-12-04] ingest | main after #26, #28, #29 and #30

- #26 squash-merged as `d9a38e5`, #28 as `b56b57e`, #30 as `93bb5bf` and #29 as `5b481c0`;
  the last ingest was at `35e744a`.
- Ref `origin/main` at `5b481c0` (`git fetch origin main`, then `make wiki`).
- 84 documents read; 148 generated pages: 84 source, 16 entity, 48 concept. 785 wikilinks.
  New: source pages for the file-organization, label-work, parallel-work and test-suite
  rules, the two upkeep logs, the round-one gold gate packet README and reviewer prompt,
  the schema-lineages hand-off, and the 2026-12-04 field evidence and schema calibration
  reports.
- `tools/wiki/wiki.py lint`: 0 issues, no orphan pages; 159 pages. Safety scan: none.
- Open PRs listed from GitHub at about 04:45 UTC: #16, #17, #18, #27. `git merge-tree` against
  `main`: #16 and #27 conflict (#27 in `README.md` only, since #28), #17 and #18 merge cleanly.
- [[syn-work-in-progress]]: the #29 row is gone; #27 at `22c2967` with its conflict; the
  specialist prompts and MAUD and CUAD plan branches marked as conflicting with `main`.
- [[syn-core-extraction-schemas]]: the v1 files, rules, code, reports and hand-off point at
  `main` (`5b481c0`); the four open defaults from #29 named; the round-one packet draft (#28).
- [[syn-workspace-overview]]: all eight binding rules and the six label snapshots.

## [2026-12-04] ingest | main after #27 and #33

- Ref `origin/main` at `551bcad` (`git fetch origin main`, then `make wiki`).
- The generator now keeps only the text of a relative Markdown link it quotes (the headers
  #33 added to ADRs and plans carried about 70 that broke on wiki pages).
- `make wiki` from `origin/main` at `551bcad`: 2 new source pages (the label roadmap
  catalog README from #27, and the record and store plan at its archived path from #33,
  replacing the page for its old path); the ADR, plan and test-strategy pages #33 edited
  refreshed. Lint: 0 issues, no orphan pages; 160 pages. Safety scan: none.
- [[syn-run-record]] and [[syn-requirements-map]] link the record and store plan at its
  archived path; [[syn-run-record]] says it is finished and archived.
- Open PRs listed from GitHub at about 05:50 UTC: #16, #17, #18, #32, #34, #35. `git
  merge-tree` against `main`: #16, #32 and #35 conflict in `docs/adr/README.md` or
  `docs/plans/README.md` since #33; #17, #18 and #34 merge cleanly.
- [[syn-work-in-progress]]: the #27 row is gone; rows for #32, #34 and #35; #16 at
  `aa68d12`; the first MAUD and CUAD plan branch marked as superseded by #35
  (inferred); the prompts checkpoint branch superseded only if ADR-0018 is accepted (#32).

## [2026-12-04] ingest | main after #64, #34, #53, #44 and #18

- Ref `origin/main` at `5a056bf` (`git fetch origin main`, then `make wiki`); the last
  ingest was at `551bcad`.
- `make wiki`: 2 new source pages (the roadmap-trackers rule from #34 and the Mailroom MCP
  gateway design from #44); the package, config, task, label and source pages refreshed to
  `5a056bf` (#53's Dojo changes and #18's desk D2 and D3). Lint: 0 issues.
- [[syn-review-desk]]: D2 and D3 done (#18). [[syn-workspace-overview]] names the
  roadmap-trackers rule. [[syn-dojo]]: a G3 line (#53). [[syn-core-extraction-schemas]]: G3 done (#53); threshold task 1
  is #61.
- Open PRs listed from GitHub at about 09:20 UTC: #16, #17, #32, #35, #60, #61, #62, #63,
  #65. `git merge-tree` against `main`: #16 conflicts in `docs/adr/README.md`, #35 in
  `docs/plans/README.md`, #62 in `CLAUDE.md`, #60 in this wiki's work-in-progress page;
  the rest merge cleanly. Against this refresh, #60 and #61 conflict in the
  work-in-progress page.
- [[syn-work-in-progress]]: rows for #18 and #44 gone (merged); rows added for #60, #61,
  #62, #63 and #65; the earlier thresholds branch marked superseded by #61 (inferred).

## [2026-12-04] ingest | main after #60

- Ref `origin/main` at `44336b3` (`git fetch origin`, `git merge origin/main`, then `make wiki`).
- `make wiki`: a source page for the predecessor lessons design; the dictionaries pages pick up
  `review_cause_families`.
- [[syn-work-in-progress]]: the #60 row gone (merged); rows added for #67 and #68 (stacked on
  #61 and #67); heads refreshed for #16, #35 and #65 from GitHub at about 17:30 UTC.
  `git merge-tree` against `main`: #16, #61, #67 and #68 conflict in this page; #62 in
  `CLAUDE.md`; #67 and #68 also in Dojo docs; #17, #32, #35, #63 and #65 merge cleanly.

## [2026-12-04] ingest | main after #65

- Ref `origin/main` at `90651bc` (`git fetch origin`, `git merge origin/main`, then `make wiki`).
- `make wiki`: pages pick up the stage contract checker `mailroom_common.contracts`, the
  `legacy` contract under `config/contracts/` and `scripts/check_stage_contracts.py` (#65).
- [[syn-work-in-progress]]: the #65 row gone (merged); rows added for #66 and #69; heads
  refreshed for #16, #61, #67 and #68 from GitHub at about 19:15 UTC; #68 is no longer a draft.

## [2026-12-04] ingest | main after #16 and #35

- Ref `origin/main` at `2b94334` (`git fetch origin`, a new branch from it, then `make wiki`).
- `make wiki`: source pages for the engine plan, ADR-0013, ADR-0014, the engine README and test
  strategy, the design integration notes, the archive integration design, the launcher operator
  tools plan (#16) and the MAUD and CUAD build plan (#35); `planned-engine` became [[pkg-engine]].
- [[syn-package-architecture]] and [[syn-workspace-overview]] point at [[pkg-engine]];
  [[syn-core-extraction-schemas]] names the build plan and its Task 0 and Task 10.
- [[syn-package-architecture]]: seven `depends-on` edges, the engine's three included.
  [[syn-requirements-map]]: the table re-read from the generated `serves` edges, adding the
  engine, launcher operator tools, core extraction schema and MCP gateway plans; fourteen ADRs.
- [[syn-work-in-progress]]: the #16, #35 and #66 rows gone (merged); heads refreshed from GitHub
  at about 21:30 UTC (#67 at `fef0c2a` reads `calibration`; #68 still `dev`). `git merge-tree`
  against `2b94334`: #61, #67 and #68 conflict in this page; #62 in `CLAUDE.md`; #63 in
  `docs/adr/README.md`; #32 in six files; #17 and #69 merge cleanly.

## [2026-12-05] ingest | main after #61, #63, #62, #32, #67 and #68

- Ref `main` at `bb8414b` (`git fetch origin main`, merged into the refresh branch, then `make wiki`).
- `make wiki`: source pages for ADR-0018, ADR-0019 and ADR-0021, the promotion-flow rule and
  template, the project memory catalog, the prompts README and hand-off; a config page for
  `config/prompts/`.
- [[syn-workspace-overview]] names the promotion-flow rule, the project memory catalog and the
  prompts; [[syn-core-extraction-schemas]] moves threshold tasks 1 to 6 and the prompts to done.
- [[syn-work-in-progress]]: rows for #61, #62, #63, #32, #67 and #68 gone (merged); rows added for
  #72, #73 and #74; heads from GitHub at about 05:00 UTC; every open PR merges cleanly.

## [2026-12-05] lint | work in progress after #71, #72, #76 and #77; G3b opened

- Last ingest `bb8414b`; `origin/main` at `79135bc`, four merges ahead (#71, #72, #76, #77). Not
  re-ingested here: a trial `make wiki` from `79135bc` rewrote 131 generated files, which belong in
  a refresh pull request of their own, not in a feature one. `make wiki-check` exit 0.
- [[syn-work-in-progress]]: rows for #72, #76, #77 and the refresh gone (merged); rows added for
  #78, #80, #82, #84, #86, #87 and the G3b branch (#47, tracker #52); heads from GitHub at about
  07:50 UTC (#73's head moved; #84, #82 and #80 are stacked on #78, #73 and #74); `git merge-tree`
  against `79135bc`: #78 conflicts in the v2 schema files and #74 in `docs/adr/README.md`; the rest
  merge cleanly, the stacked three into their own bases.

## [2026-12-05] lint | G3b row after the owner's tier decision (ADR-0026)

- [[syn-work-in-progress]]: the G3b row now names PR #89 and describes the reworked model (the
  tier as a key of each result, no `_vs_silver` rows, views and the archive gate on the trusted
  slice) and ADR-0026. `make wiki-check` exit 0.

## [2026-12-05] lint | Open pull requests against GitHub, before #89's second push

- [[syn-work-in-progress]]: heads from GitHub at about 09:20 UTC. #78 moved to `420b0cd` and #69
  to `8266358`; #87 is no longer a draft; #88 (an offline intake classifier in the Dojo) added.
  `git merge-tree` against `79135bc`: #78, #88 and #69 now merge cleanly; #88 and #89 conflict
  with each other only in `docs/test-strategy-dojo-core.md` and this page. The ADR-numbers line
  names 0026 for #89. `make wiki-check` exit 0.

## [2026-12-05] lint | after #78 (Task 0, with #84) merged

- [[syn-core-extraction-schemas]]: the Task 0 rules, field evidence and calibration reports and
  the re-derived lineages are on `main` (`463aea1`); the label EDA row names PR #90 on `main`.
- [[syn-work-in-progress]]: rows for #78 and #84 gone (merged), the label EDA branch moved to
  PR #90. No ingest: the generated pages still read `bb8414b`; the next `make wiki` adds the
  `2026-12-05` report source pages.

## [2026-12-05] lint | after #90 (label EDA) merged; evidence-bars branch

- [[syn-core-extraction-schemas]]: the label EDA row is on `main` (`6393a42`, #90); the rules
  `2026-12-05.2` (bars sized on the pooled sets' documents), the four cleared corporate subclass
  `too_little_truth` verdicts, the contracts' `officer_title` and `withheld` record (with
  `uncovered_fields`) and derivation rules `2026-12-05.1` are ahead of `main` on
  `claude/project-thread-zdwhvx-bars`.
- [[syn-work-in-progress]]: the #90 row gone (merged); a row for the evidence-bars branch (PR not
  opened yet). No ingest: the generated pages still read `bb8414b`.

## [2026-12-05] lint | open pull requests checked against GitHub (#88 branch)

- Ref `main` at `81ad5be`, then `fbabda0` after #93 merged (`git fetch origin`); generated pages still read `bb8414b`, so no ingest
  here: the next `make wiki` belongs in its own refresh PR.
- [[syn-work-in-progress]]: every open row checked against GitHub's open list at about 18:55 UTC.
  Heads updated (#73, #80, #82, #86, #89); #80 is now based on `main`; rows added for #92, #93
  and #94 from their titles; #69, #74, #90 and #93 moved to the merged line; a #88 merge note added.

## [2026-12-06] lint | #99 opened; #92, #93 and #97 merged

- [[syn-work-in-progress]]: the #92, #93 and #97 rows gone (merged, checked on GitHub); a row
  for #99 (one-member family guard). #94, the superseded G2 branch's PR, was closed unmerged:
  G2 reached `main` as #29. No ingest.

## [2026-12-06] ingest | main after #72, #76 to #78, #84, #90, #69, #93, #92, #97 and #96

- Ref `main` at `e58e301` (`git fetch origin main`, merged into the refresh branch, then `make wiki`).
- `make wiki`: source pages for ADR-0024 and ADR-0025, `CHANGELOG.md`, the agent development loop
  design, the field risk routing design and plan, the `legacy` stage contract v2 (#96, in [[cfg-contracts]]), the notebooks READMEs and the `2026-12-05`
  field evidence, schema calibration and label EDA reports; a config page for `config/release/`.
- [[syn-core-extraction-schemas]]: #93's evidence rules `2026-12-05.2`, contracts `2026-12-05.2`
  (46 contracts), derivation rules `2026-12-05.1` and the lineages (v3 and v4) moved to `main`
  (`fbabda0`).
- [[syn-dojo]]: the threshold fit (#61, #67, #68) and its AURC (#92) named.
- [[syn-workspace-overview]]: the changelog and release check (#74) and ADR-0025 (#77) named.
- [[syn-work-in-progress]]: rows for #69, #74, #92, #93, #96 and #97 gone (merged); every open PR's
  head from GitHub at about 01:20 UTC on 2026-12-06; `git merge-tree` against `408949e`: #82,
  #87, #89 and #98 conflicted, the rest merged cleanly.

## [2026-12-06] lint | #89 merged with main at `b18f786`

- [[syn-work-in-progress]]: the #89 row now says its branch has `main` merged in (conflicts
  resolved) and that its metric table is version 5, after #92's version 4. The other rows were
  not re-checked in this merge. `make wiki-check` result is in #89's evidence.

## [2026-12-06] lint | #98 retargeted to main after #95 merged

- [[syn-work-in-progress]]: the #95 row gone (merged as `57ed5ab`); the #98 row says its base
  merged, the PR is retargeted to `main` and `main` is merged into its branch. The other rows
  were not re-checked in this merge. `make wiki-check` result is in #98's evidence. Then #89
  merged (`78f5dc7`): its row gone too.

## [2026-12-06] lint | #101 merged with main at `94be7f7`

- [[syn-work-in-progress]]: the #101 row kept; rows for pull requests already on `main` (#88,
  #89, #95, #98, #99, #100) left out of the conflict. The other open rows were not re-checked
  in this merge. `make wiki-check` result is in #101's evidence.

## [2026-12-06] lint | open pull requests refreshed from GitHub at `94be7f7`

- Regular check: the last ingest is at `e58e301`; `origin/main` is at `94be7f7` (#100, #73,
  #99, #95, #89, #98 and #88 merged since), so the next ingest is due; not run in this branch.
- [[syn-work-in-progress]]: rows for #88 and #87 gone (#88 merged as `94be7f7`, #87 closed
  unmerged); rows for #101 and #103 added; every open PR's head from GitHub at about 05:40 UTC;
  `git merge-tree` against `94be7f7`: #82 and #101 conflict, the rest merge cleanly.

## [2026-12-06] ingest | main after #100, #73, #99, #95, #89, #98 and #88

- Ref `main` at `94be7f7` (`git fetch origin main`, then `make wiki`, re-run after the hand
  edits below so the graph exports carry them; a further `make wiki` left `git status --short`
  empty).
- `make wiki`: source pages for ADR-0024, the `2026-12-05` field evidence, schema calibration and
  label EDA reports and the notebooks READMEs (#78, #90, #74); [[pkg-dojo]] lists the
  `intake_classifier` subpackage (#88).
- [[syn-work-in-progress]]: rows for #88 (merged) and #87 (closed unmerged) gone; rows for #101,
  #103 to #108 added; #17, #80 and #86 heads updated, from GitHub at about 08:00 UTC;
  `git merge-tree` against `94be7f7`: #82 conflicts, the rest merge cleanly. Found by
  `make docs-sync DOCS_SYNC_ARGS=--github` (12 findings before, on the branch that adds it).

## [2026-12-07] lint | open pull requests and the new `staging` branch

- [[syn-work-in-progress]]: `staging` cut from `main` at `94be7f7`; nine pull requests
  squash-merged into it (#107, #86, #103, #106 with #110, #108, #104, #105, #109, and #111
  carrying #80), so their rows moved to a new section, "On `staging`, not on `main` yet"; open
  rows left for #101, #82, #80 and #17, heads from GitHub. The generated pages still describe
  `main` at `94be7f7`; the next ingest is due once `staging` reaches `main`.

## [2026-12-07] lint | #113 opened; the v0.1.0 cut

- [[syn-work-in-progress]]: row added for #113 (draft, base `main`), #112 added to the
  "On `staging`" list; heads from GitHub at about 05:45 UTC. Found by
  `make docs-sync DOCS_SYNC_ARGS=--github` (2 findings: #112's changelog line, #113's row).
  The generated pages still describe `main` at `94be7f7`.

## [2026-12-07] ingest | main at the v0.1.0 release commit

- Ref `main` at `47e5f17` (`release: 2026-12-07 (#116)`, tagged `v0.1.0`); `git fetch origin
  main`, then `make wiki`; a second `make wiki` left `git status --short` empty.
- `make wiki`: source pages for ADR-0027, ADR-0028, the synthetic claims and Digital Forensics
  Expert designs, the release plan and the docs-sync skill; the config page for `docs-sync`.
- [[syn-work-in-progress]]: the "On `staging`" section became "Released in v0.1.0"; #114's row
  gone (merged as `feb613b`); a row for this records PR (no head); the open rows now say that
  feature work targets `develop`.
- [[syn-dojo]]: the Dojo imports the record package since #106 (found by the release's combined
  review).

## [2026-12-08] lint | #101 retargeted to develop and merged with it at `882d85c`

- [[syn-work-in-progress]]: the #101 row says its base is `develop` and that `develop` at
  `882d85c` is merged in; the other rows were taken from `develop` and not re-checked in this
  merge. `make wiki-check` result is in #101's evidence.

## [2026-12-09] lint | work-in-progress page checked against GitHub for the v0.2.0 cut

- [[syn-work-in-progress]]: #101, #124 and #125 merged into `develop` and #80 and #82 closed
  unmerged, so their rows are gone; a section lists what `develop` holds for v0.2.0 with the
  squash shas; a row for the cut (#126, no head); #113's row moved to `261860c`, base
  `develop`. `make docs-sync DOCS_SYNC_ARGS=--github` is the check.

## [2026-12-11] lint | v0.2.0 released; work-in-progress page checked against GitHub

- [[syn-work-in-progress]]: the v0.2.0 list became "Released in v0.2.0" with the release merge
  commit `d52856f` (#133) and the promotion #132; the #126 row became this records PR's row.
  `make docs-sync DOCS_SYNC_ARGS=--github` is the check.

## [2026-12-11] ingest | main at the v0.2.0 release commit

- Ref `main` at `d52856f` (`release: 2026-12-11 (#133)`, tagged `v0.2.0`); `git fetch origin
  main`, then `make wiki`; a second `make wiki` left the tree unchanged.
- `make wiki`: 14 new pages, among them the config pages for backends, policies and prices,
  the source page for ADR-0017, the 2026-12-07 label-roadmap README and the 2026-12-08 and
  2026-12-09 label reports.
- [[syn-work-in-progress]]: #130 and #131 rows moved to GitHub's heads (`afdce0d`, `b1df15a`).
