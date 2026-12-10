# Designs and plans: what is current

Read this before any design or plan in this folder. A document amended by a later one carries a
note at its top; where the two differ, the later one wins. Decision records are in `docs/adr/`;
each design and plan names its records on a **Decision records** line under its title, and each
record names its design on a **Design** line (`docs/adr/README.md`, "Links between records and
designs"). Documents that no longer guide any work are in `archive/` (below).

Last updated: 2026-12-10.

## Current designs (newest first)

| Design | Status | Decides | Records |
|:--|:--|:--|:--|
| `2026-12-10-live-run-launcher-design.md` | **Draft**; route chosen by the owner 2026-12-10 (bridge first, then native), ADR-0029 proposed; steps LR1 to LR6 not started; tracker #75 | The `mailroom run` commands, the `mailroom.run/v1` spec, preflight with launch freshness, the spend gate, a temporary `sandbox-bridge` backend before the engine's `native` one, and `score compare`; amends owner decision 5 of the workspace port design, the engine plan's section 3 and the launcher inventory's finding 4 | [ADR-0029](../adr/0029-live-runs-start-through-a-sandbox-bridge-before-the-engine.md), [ADR-0025](../adr/0025-one-command-surface-for-the-launcher-cli-tui-and-agents.md) |
| `2026-12-06-synthetic-claims-source-design.md` | **Draft**, for the owner's review; rulings taken 2026-12-06 (ADR-0027); steps S1 (#104) and S2 (#105) on `main` since v0.1.0, S3 to S8 not started; trackers #21, #25, #52 | How the `ideal-claims-machine` synthetic claims enter as a second source of insurance ground truth: provenance on the corpus index, document roles (attachments, packages; no role means standalone), the new lines' subclasses, splits by matter, results by source corpus | [ADR-0027](../adr/0027-synthetic-claims-are-ground-truth-reported-by-source-corpus.md) |
| `2026-12-06-digital-forensics-expert-design.md` | **Draft**, for the owner's review; step DFE-1 (this design and ADR-0028, #109) on `main` since v0.1.0, DFE-2 to DFE-6 not started; trackers #21, #25, #52 | The Digital Forensics Expert as a toggled expert, off by default: attachment triage by document role, archive packages, the `other` bin, idle panning; the overlay and `scope()`, the `out_of_scope_expert_off` bucket in `score_run`, the generator's role tokens beyond `document-roles.yaml` | [ADR-0028](../adr/0028-the-digital-forensics-expert-is-a-toggled-expert.md) |
| `2026-12-05-field-risk-routing-design.md` | **Approved** 2026-12-05; plan `2026-12-05-field-risk-routing-plan.md` (Parts A and B detailed, Part C after the study); Part A (AURC in the Dojo) on `main` since #92, issue #91; Part B not started | A per-field risk score from signals a run already records (after arXiv 2606.24420), offered to the existing fits as a second score `field_risk`; routing-quality measures (AURC) in the Dojo; a desk view ordered by field risk to cut reviewer minutes; a paid agreement call only if the evidence asks | none yet |
| `2026-12-04-agent-development-loop-design.md` | **Draft**; owner decisions D1 to D5 taken 2026-12-05; nothing built; tracker #70 | The plan, build and review loop for the agents that develop this repository (not the production pipeline): hand-off cards, a finding taxonomy, a Sonnet first pass under the required Opus review, reviewer lessons ledgers, telemetry and a process graph; rollout A1 to A6 | none yet (ADR-0022 proposed in its section 12) |
| `2026-12-04-judge-band-per-class-design.md` | Proposed 2026-12-04, not yet approved; built with the fit, on `main` since #67; the as-built notes are in `2026-12-03-threshold-method-plan.md` | A two-sided judge band per class and subclass, pooled only within a class, the judge's quality bar and false-alarm rate; extends the threshold method design for `fitted.route.judge_band` | [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md); no record of its own yet |
| `2026-12-04-predecessor-lessons-design.md` | Approved 2026-12-04; L1 (review cause families) built with it | The predecessor's measured pain points (review saturation, misroutes, nodes that change nothing), what is already decided for each, and fixes L1 to L5; amends nothing | none yet |
| `2026-12-04-mailroom-mcp-gateway-design.md` | **Draft**, for the owner's review; nothing built | Widens the MCP gateway draft (PR #17) to the pipeline, scoring and archive layers; stage contracts at every pipeline boundary; a seven-phase rollout | ADR-0026 (evidence checks on request); ADR-0020 proposed in its section 3 |
| `2026-12-04-merger-and-contract-schemas-from-maud-cuad-design.md` | Approved 2026-12-04; the owner answered the post-approval changes the same day (listed under its status); amended 2026-12-08 (owner ruling): the `matching_right_period` exact term `none` is renamed `no_matching_right`; plan `2026-12-04-merger-and-contract-schemas-from-maud-cuad-plan.md` (approved 2026-12-04 on three conditions, in its "Approval conditions") | Merger and contract cores, subclass families, the MAUD/CUAD transform layer and its trace; amends the two 2026-12-03 designs for these classes | [ADR-0010](../adr/0010-core-schema-per-class-and-derived-schema-per-subclass.md), [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md), [ADR-0017](../adr/0017-transformed-labels-from-expert-label-sets.md) |
| `2026-12-03-gold-gate-and-subclass-schemas-design.md` | Approved 2026-12-03, **amended** 2026-12-04 for contract and merger by the MAUD and CUAD design; plan `2026-12-03-gold-gate-and-subclass-schemas-plan.md` (the sandbox's half is `docs/design/plans/2026-12-03-gold-gate-sandbox-alignment.md` in `local-mailroom-sandbox`) | Schema lineages per class and subclass, label tiers, the rc.19 staged import, the gold gate, the labeling benchmark, labeler prompts, the labeling workflow repair, silver in admissions | [ADR-0009](../adr/0009-this-workspace-is-the-source-of-truth-for-schemas-and-scoring.md), [ADR-0010](../adr/0010-core-schema-per-class-and-derived-schema-per-subclass.md), [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md), [ADR-0012](../adr/0012-the-gold-gate-and-the-labeling-benchmark.md); [ADR-0019](../adr/0019-one-specialist-prompt-per-subclass-with-the-core-prompt-as-fallback.md) (sections 1 and 4b); [ADR-0026](../adr/0026-label-tier-is-a-key-of-each-result.md) (sections 2 and 5: the tier as a result key) |
| `2026-12-03-threshold-method-design.md` | Approved 2026-12-03; plan `2026-12-03-threshold-method-plan.md`; amended 2026-12-04 (owner ruling Q3, recorded in `2026-12-03-design-integration.md`, section 7): the fit reads the calibration set only | One registry for every decision number and the fit method. The gold gate design adds policy entries to it | [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md) (fitting reads gold and ground truth only), [ADR-0012](../adr/0012-the-gold-gate-and-the-labeling-benchmark.md) (the gate's numbers); no record of its own yet |
| `2026-12-03-core-extraction-schema-design.md` | Approved 2026-12-03, **amended** by the gold gate design and, for contract and merger, by the MAUD and CUAD design; plan `2026-12-03-core-extraction-schema-plan.md` | Core fields per class, evidence rules, field contracts, the admission gate and log | [ADR-0009](../adr/0009-this-workspace-is-the-source-of-truth-for-schemas-and-scoring.md), [ADR-0010](../adr/0010-core-schema-per-class-and-derived-schema-per-subclass.md), [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md); [ADR-0018](../adr/0018-specialist-prompts-are-generated-from-the-core-schemas-and-field-contracts.md) (section 4), [ADR-0019](../adr/0019-one-specialist-prompt-per-subclass-with-the-core-prompt-as-fallback.md) |
| `2026-12-03-design-integration.md` | Every call decided by the owner (Q2, Q3, Q9 and Q10 on 2026-12-03; Q1 and Q4 to Q8 on 2026-12-04); section 11 (2026-12-04) lists the later scoring requirements and the later call on where the fit reads (decided 2026-12-04: `calibration`) | Reconciles the engine go with the core extraction schema and threshold method: policies name registry ids, the `legacy` reproduced section, preflight, R-H fields, the `decision` event contract, the critical path to the first calibrated run; review findings F13 to F21 | [ADR-0013](../adr/0013-the-policy-file-is-the-graph.md), [ADR-0014](../adr/0014-no-patch-layer.md) |
| `2026-12-03-archive-integration-design.md` | **Draft**, for the owner; Q1 and Q3 decided 2026-12-03 | The replicated record (copy cycle, anchor, restore, erasure ledger) and the client archive hand-off (keys, versions, in-doubt attempts) | none yet (ADR-0015 and ADR-0016 planned) |
| `2026-11-18-workspace-port-design.md` | Current; owner decision 5 amended 2026-12-10 by ADR-0029 (the launcher's run commands start before the engine) | What is ported from the older repositories and in what order | [ADR-0006](../adr/0006-importing-sandbox-runs.md), [ADR-0007](../adr/0007-shared-leaf-packages.md) |
| `docs/specs/2026-11-18-lean-rewrite-design.md` | The master design, amended 2026-12-03 | Requirements R1 to R10 and the package layout | ADR-0001 to ADR-0008; amended by [ADR-0010](../adr/0010-core-schema-per-class-and-derived-schema-per-subclass.md) and [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md); [ADR-0018](../adr/0018-specialist-prompts-are-generated-from-the-core-schemas-and-field-contracts.md) ("Prompt optimization") |

## What the 2026-12-03 gold gate design changed in older documents

| Older document | What no longer holds | What holds now |
|:--|:--|:--|
| Core extraction schema design, section 3, and its plan, steps 3 and 4 | One `v1.yaml` for all classes; subclass add-ons as a list inside it | One lineage per class core and one per subclass, derived by `exclude` and `add` (gold gate design, section 1) |
| Core extraction schema plan, step 0.1 | The near-gold import is the only new snapshot | The `staged` rc.19 snapshot is imported as well (section 4) |
| Core extraction schema design, section 5 | Admission reads any scorable label | Admission reads gold and ground truth; silver only by recorded consensus or bypass (section 4c) |
| Master design R6 and the labels section; labels plan | "Precedence does not change"; gold is any decision a person made; every layer counts as gold for scoring | One rank, `staged`, is added above the Hub; gold is a label that passed a signed gate round; labels carry a tier (section 2) |
| Review desk plan | Decisions export as gold | A desk decision is gold only inside a signed gate round; a field-level label-review run is a new follow-up (section 3) |
| Dojo D2 measures plan and `measures/metrics.yaml` | `*_vs_gold` rows rest on every layer | Rows are computed per tier and state it; the benchmark has its own `labeling_*` rows (sections 2 and 5) |

## What ADR-0029 changes (proposed 2026-12-10, route chosen by the owner)

| Older document | What no longer holds | What holds now |
|:--|:--|:--|
| Workspace port design, owner decision 5 | The run driver waits for the engine; no legacy driver for llm-mailroom 0.30 | The launcher's run commands start before the engine through a temporary `sandbox-bridge` backend that drives a pinned sandbox checkout through its command line (live-run launcher design) |
| Engine plan, section 3 | The launcher project starts after E10 | The run commands, spec, preflight and spend gate start now; only the `native` backend waits for E7 |
| Launcher inventory, finding 4 | Decided as "no legacy driver" | Its option a returns as the temporary bridge |

## What ADR-0018 and ADR-0019 changed (accepted 2026-12-05)

Accepted by the owner on 2026-12-05 with pull request #32: the middle column no longer holds.

| Older document | What no longer holds | What holds now |
|:--|:--|:--|
| Core extraction schema design, section 4 | The specialist prompt is written against the field contracts | It is generated from the effective schema and the contracts (`config/prompts/core_v1/`, `build_specialist_prompts.py`); lessons stay in the labeler and reviewer prompts (ADR-0018) |
| Master design, "Prompt optimization" | Every variant is an overlay on the default set | The core set `core_v1` is a candidate set of its own, compared set against set before overlays apply to it; `deploy_v1` stays the default until the owner promotes a core set (ADR-0018) |
| Gold gate design, section 4b, and ADR-0010 | Per-subclass prompts are for labelers and reviewers | Specialists get one prompt per subclass too, chosen by the same effective schema lookup as the JSON schema, with the class core prompt as the fallback; scoring stays on the resolved subclass (ADR-0019) |

## Build plans by project

Current plans, each still guiding work on its package; the table above lists where a later design
overrides one:

| Plan | Package | Records |
|:--|:--|:--|
| `2026-11-18-labels-plan.md` | `labels` | [ADR-0009](../adr/0009-this-workspace-is-the-source-of-truth-for-schemas-and-scoring.md), [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md) |
| `2026-11-18-dojo-scoring-core-plan.md` | `dojo` (chunk 1, built in PR #7; its 2026-12-03 update still applies) | [ADR-0009](../adr/0009-this-workspace-is-the-source-of-truth-for-schemas-and-scoring.md) |
| `2026-11-18-dojo-d2-measures-plan.md` | `dojo` (D2, built in PR #8; amended for label tiers) | [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md), [ADR-0012](../adr/0012-the-gold-gate-and-the-labeling-benchmark.md), [ADR-0026](../adr/0026-label-tier-is-a-key-of-each-result.md) |
| `2026-11-18-review-desk-plan.md` | `desk` (D2 onward open) | [ADR-0008](../adr/0008-review-desk-is-event-sourced-on-the-record.md), [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md), [ADR-0012](../adr/0012-the-gold-gate-and-the-labeling-benchmark.md) |
| `2026-12-03-core-extraction-schema-plan.md` | `labels`, `dojo` | [ADR-0009](../adr/0009-this-workspace-is-the-source-of-truth-for-schemas-and-scoring.md), [ADR-0010](../adr/0010-core-schema-per-class-and-derived-schema-per-subclass.md), [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md) |
| `2026-12-03-gold-gate-and-subclass-schemas-plan.md` | `labels`, `dojo` (G3 amended 2026-12-04 by its build note, owner-confirmed: the Dojo takes the effective schema as an argument and `scoring.yaml` is unchanged) | [ADR-0009](../adr/0009-this-workspace-is-the-source-of-truth-for-schemas-and-scoring.md), [ADR-0010](../adr/0010-core-schema-per-class-and-derived-schema-per-subclass.md), [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md), [ADR-0012](../adr/0012-the-gold-gate-and-the-labeling-benchmark.md) |
| `2026-12-03-threshold-method-plan.md` | `common`, `dojo` | [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md), [ADR-0012](../adr/0012-the-gold-gate-and-the-labeling-benchmark.md) |
| `2026-12-02-engine-plan.md` | `engine` (E1 scaffold built in PR #16; E2, the policy compiler, in progress on branch `claude/engine-e2-policy-compiler`, not merged; E0 to E10) | [ADR-0013](../adr/0013-the-policy-file-is-the-graph.md), [ADR-0014](../adr/0014-no-patch-layer.md) |
| `2026-12-02-launcher-operator-tools-plan.md` | `launcher` (planned, project 6; the run commands and backends follow `2026-12-10-live-run-launcher-design.md`) | [ADR-0025](../adr/0025-one-command-surface-for-the-launcher-cli-tui-and-agents.md) |
| `2026-12-07-first-production-release-plan.md` | none (the release: `staging` to `main` as `v0.1.0`, then the rest of the cutover) | [ADR-0021](../adr/0021-development-staging-main-promotion.md), [ADR-0024](../adr/0024-semantic-versioning-and-a-changelog.md) |
| `2026-11-18-workspace-port-inventory.md` | reference inventory for the engine and launcher chunks (the workspace port design wins where they differ) | none |
| `2026-11-18-launcher-inventory.md` | reference inventory for the launcher chunks (the workspace port design wins where they differ) | none |
| `2026-11-18-dojo-scoring-port-inventory.md` | reference inventory for the Dojo scoring core plan, which names it its technical reference | none |

## Archived

`archive/` keeps documents that no longer guide any work: the project they planned is built, or
a later document took over everything they decided. Each carries an **Archived** note at its top
saying why and what replaced it. They are history: read them for background, never as current
instructions, and never edit their content (only the notes at the top, and a path that moved).

| Document | Archived because | Read instead |
|:--|:--|:--|
| `archive/2026-11-18-record-and-store-plan.md` | Project 1 is built (PRs #2 and #13) | `packages/record/README.md`, `docs/test-strategy-record.md`, ADR-0001 to ADR-0006 |

**When to archive.** Move a design or plan here, in a commit of its own (a `git mv` only), when its project is
built and nothing current relies on its text, or when later designs took over everything it
decided. Use `git mv` into `archive/` with the same file name, add the **Archived** note under
its title, move its row from the tables above to this one, update every path that named it
(`git grep` the old path; dated records such as `docs/handoff/` keep theirs), and re-ingest the
wiki once the move reaches `main`. An approved design that is only amended stays current; its
amendment note says what changed. The master design in `docs/specs/` is never archived.
