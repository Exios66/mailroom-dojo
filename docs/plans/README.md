# Designs and plans: what is current

Read this before any design or plan in this folder. A document amended by a later one carries a
note at its top; where the two differ, the later one wins. Decision records are in `docs/adr/`.

Last updated: 2026-12-04.

## Current designs (newest first)

| Design | Status | Decides | Records |
|:--|:--|:--|:--|
| `2026-12-04-merger-and-contract-schemas-from-maud-cuad-design.md` | Approved 2026-12-04; the owner answered the post-approval changes the same day (listed under its status); build plan to follow | Merger and contract cores, subclass families, the MAUD/CUAD transform layer and its trace; amends the two 2026-12-03 designs for these classes | ADR-0017 (to write) |
| `2026-12-03-gold-gate-and-subclass-schemas-design.md` | Approved 2026-12-03, **amended** 2026-12-04 for contract and merger by the MAUD and CUAD design; plan `2026-12-03-gold-gate-and-subclass-schemas-plan.md` (the sandbox's half is `docs/design/plans/2026-12-03-gold-gate-sandbox-alignment.md` in `local-mailroom-sandbox`) | Schema lineages per class and subclass, label tiers, the rc.19 staged import, the gold gate, the labeling benchmark, labeler prompts, the labeling workflow repair, silver in admissions | ADR-0009 to ADR-0012; ADR-0019 (proposed, sections 1 and 4b) |
| `2026-12-03-threshold-method-design.md` | Approved 2026-12-03; plan `2026-12-03-threshold-method-plan.md` | One registry for every decision number and the fit method. The gold gate design adds policy entries to it | |
| `2026-12-03-core-extraction-schema-design.md` | Approved 2026-12-03, **amended** by the gold gate design and, for contract and merger, by the MAUD and CUAD design; plan `2026-12-03-core-extraction-schema-plan.md` | Core fields per class, evidence rules, field contracts, the admission gate and log | ADR-0010; ADR-0018 (proposed, section 4) |
| `2026-11-18-workspace-port-design.md` | Current | What is ported from the older repositories and in what order | |
| `docs/specs/2026-11-18-lean-rewrite-design.md` | The master design, amended 2026-12-03 | Requirements R1 to R10 and the package layout | ADR-0001 to ADR-0008; ADR-0018 (proposed, "Prompt optimization") |

## What the 2026-12-03 gold gate design changed in older documents

| Older document | What no longer holds | What holds now |
|:--|:--|:--|
| Core extraction schema design, section 3, and its plan, steps 3 and 4 | One `v1.yaml` for all classes; subclass add-ons as a list inside it | One lineage per class core and one per subclass, derived by `exclude` and `add` (gold gate design, section 1) |
| Core extraction schema plan, step 0.1 | The near-gold import is the only new snapshot | The `staged` rc.19 snapshot is imported as well (section 4) |
| Core extraction schema design, section 5 | Admission reads any scorable label | Admission reads gold and ground truth; silver only by recorded consensus or bypass (section 4c) |
| Master design R6 and the labels section; labels plan | "Precedence does not change"; gold is any decision a person made; every layer counts as gold for scoring | One rank, `staged`, is added above the Hub; gold is a label that passed a signed gate round; labels carry a tier (section 2) |
| Review desk plan | Decisions export as gold | A desk decision is gold only inside a signed gate round; a field-level label-review run is a new follow-up (section 3) |
| Dojo D2 measures plan and `measures/metrics.yaml` | `*_vs_gold` rows rest on every layer | Rows are computed per tier and state it; the benchmark has its own `labeling_*` rows (sections 2 and 5) |

## What the proposed ADR-0018 and ADR-0019 change (2026-12-04)

Proposed, not yet approved by the owner; the older text holds until they are accepted.

| Older document | What would no longer hold | What would hold |
|:--|:--|:--|
| Core extraction schema design, section 4 | The specialist prompt is written against the field contracts | It is generated from the effective schema and the contracts (`config/prompts/core_v1/`, `build_specialist_prompts.py`); lessons stay in the labeler and reviewer prompts (ADR-0018) |
| Master design, "Prompt optimization" | Every variant is an overlay on the default set | The core set `core_v1` is a candidate set of its own, compared set against set before overlays apply to it; `deploy_v1` stays the default until the owner promotes a core set (ADR-0018) |
| Gold gate design, section 4b, and ADR-0010 | Per-subclass prompts are for labelers and reviewers | Specialists get one prompt per subclass too, with the class core prompt as the fallback (ADR-0019) |

## Build plans by project

`2026-11-18-record-and-store-plan.md`, `2026-11-18-labels-plan.md`,
`2026-11-18-dojo-scoring-core-plan.md`, `2026-11-18-dojo-d2-measures-plan.md`,
`2026-11-18-review-desk-plan.md`, and the inventories beside them. Each still describes how its
package was or will be built; the table above lists where a later design overrides it.
