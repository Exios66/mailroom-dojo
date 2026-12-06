# Subclass schemas, gold and silver labels, the gold gate and the labeling benchmark: design

**Decision records:** [ADR-0009](../adr/0009-this-workspace-is-the-source-of-truth-for-schemas-and-scoring.md), [ADR-0010](../adr/0010-core-schema-per-class-and-derived-schema-per-subclass.md), [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md), [ADR-0012](../adr/0012-the-gold-gate-and-the-labeling-benchmark.md); [ADR-0019](../adr/0019-one-specialist-prompt-per-subclass-with-the-core-prompt-as-fallback.md) (specialists also get a prompt per subclass, section 4b); [ADR-0026](../adr/0026-label-tier-is-a-key-of-each-result.md) (the tier as a result key, amending section 2's "own rows")

> **Amended 2026-12-04 for `contract` and `merger_agreement`.** `2026-12-04-merger-and-contract-schemas-from-maud-cuad-design.md` builds both classes' cores and subclass families from labels transformed from MAUD and CUAD, adds a family layer between core and subclass schemas, and adds two status words and ranks for transformed labels. Where this document differs for those two classes, that one wins.

Status: approved by the owner (2026-12-03), after a builder check and the owner's answers to it.
Decision records: ADR-0009 to ADR-0012 (`docs/adr/`). The build plan is
`2026-12-03-gold-gate-and-subclass-schemas-plan.md`. The sandbox's
pre-release v0.4.2 is the checkpoint of the state before this design. It extends two approved designs from the same
day, `2026-12-03-core-extraction-schema-design.md` (the core schema and its admission gate) and
`2026-12-03-threshold-method-design.md` (where every number lives), and it proposes an amendment
to the master design (`docs/specs/2026-11-18-lean-rewrite-design.md`, R6 and the labels
section). Every number below is provisional and becomes an entry in `config/thresholds.yaml`
under the threshold method.

## Intent and why

This workspace is the slimmed-down Mailroom that the project plans to move to. So it becomes the
**source of truth** for what is extracted and how it is scored. The older sandbox and its Dojo
pin follow it, not the other way round.

The owner wants three things on top of the core schema:

1. **Surgical schemas per document type and per subclass.** Each type and each subclass gets the
   few fields that matter most, derived from its type's core schema. Fields are added only where
   the subclass has a nuance we can label and score today. Each type and each subclass has its own
   version history (lineage). The current extraction and scoring are reworked to use these
   reduced profiles.
2. **A real gold standard.** A label is **gold** only after it passes a gold gate built on these
   schemas. A gold label is one that has not yet been merged into the dataset's ground truth.
   Every other label (review, interim and near-gold labels, and anything newer than the sandbox's
   staged overlay rc.19) is **silver**. Silver is still used, but never counted as gold.
3. **A calibration benchmark.** The distance between the model reviewer's verdicts and people's
   decisions is measured, kept and published as the standard that future labeling runs are
   compared and calibrated against.

rc.19 is the most reviewed body of labels for the dev set. The design harvests it, so the
coverage we already have is kept.

Owner decisions (2026-12-03):

- This workspace is the source of truth for scoring alignment (approach 1 of three).
- Gold gate option B: an independent model reviews every harvested label, and a person decides
  every label where the model disagrees.
- A person also reviews a random audit sample of the labels the model accepted: about 10% per
  document type, at least 20 per type, spread to match the type's subclass and field mix.
- The distance between the model's verdicts and the people's decisions is computed and published
  as a standard benchmark.
- rc.19's own dev-set values are imported as a new snapshot and are the gate's starting labels.
  Until a label is gated, rc.19's repaired value is used in place of the Hub's, marked silver.
  This adds one rank just above the Hub; the owner approved that change to the ranking.
- The audit is 10% or 59 labels per class, whichever is larger, against a 5% bar.
- Round one's model review is Claude agent sessions in the sandbox's labeling workflow, each in a
  fresh context and blind to where a label came from. Before the round, that workflow is repaired
  and refined from the mislabels still present in the Hub and in every top-tier label candidate,
  and aligned with the new schemas (section 4a).
- Each document type and each subclass gets a standalone labeler prompt, based on the Claude
  subagent briefs the existing workflow uses (section 4b).
- All documentation is updated to match (section 9).

## Goals

- A versioned schema per class (its core) and per subclass (derived from that core), each with
  its own lineage, id and hash. The engine asks for exactly the subclass schema, and the Dojo
  scores exactly it.
- Every label the Dojo reads carries a **tier**: `gold`, `ground_truth` (the published Hub
  dataset) or `silver`. Each score reports its tier, and headline scores never rest on silver.
- A gold gate that turns harvested rc.19 dev-set labels into gold. Its rounds are recorded,
  repeatable and signed with a person's initials.
- The dev set keeps the coverage rc.19 gives it on every field of the new schemas. Each harvested
  cell is either gold, or still present as silver or ground truth with a recorded reason.
- A labeling benchmark per gate round, written by a script. It reports agreement, wrong-accept,
  over-correction, kappa and calibration error, with sample sizes and intervals, per type,
  subclass and field. Future labeling runs are scored against it with the same code.

## Non-goals

- Merging gold into the Hub dataset. Gold stays a workspace layer until the owner publishes a
  dataset revision; that is a separate decision.
- Harvesting the calibration, held-out or test sets. The first rounds cover dev only.
- Writing engine code. The engine will read the schemas this design defines.
- Hosted publishing (Hugging Face, Langfuse). The benchmark is committed here. A hosted copy needs
  the owner's go-ahead.
- Reordering the existing ranks. Gold stays on top (R6). The one change is a new rank for the
  rc.19 snapshot just above the Hub, which the owner approved.

## Anti-goals (a failure even if it works)

- A silver label counted in a headline score, a fitted threshold or a calibration fit, without
  its tier shown.
- A model-accepted label promoted to gold when its stratum's audit did not pass.
- A benchmark measured only on the disputed labels. That sample is biased toward hard cases, and
  its wrong-accept rate would look better than the truth.
- A person deciding while seeing the model's verdict. Anchoring would shrink the measured
  distance.
- A harvested rc.19 cell that silently disappears.
- A subclass schema hand-edited outside its lineage, or a field that changes without an admission
  log entry.

## Constraints

- Master design R6: gold reviewer decisions stay on top; experiment runs, tests and calibration
  read the same committed snapshots. The existing ranks keep their order; one rank is added
  (section 2), by the owner's approval.
- Committed snapshots are never edited. Every import is a new snapshot, through the labels
  package's importers, with the source commit and file hashes.
- No real model call in tests. Round one's model review runs as Claude agent sessions, with no
  API spend. A later round on a paid provider runs only with the owner's go-ahead and through a
  spend gate with a person's initials.
- `docs/reports/` is written by scripts only.
- Package boundaries hold: labels never imports the Dojo.
- This repository never patches the sandbox or the older Dojo, and they never patch it. The
  sandbox follows these definitions through its own changes.
- Public repository: snapshots and reports carry our own tokens, values the dataset already
  publishes, and hashes. No new document text.

## Approaches considered

1. **This workspace's profile and schema files are the source of truth (chosen).** The
   definitions, tiers, gate and benchmark live here. The sandbox carries a pinned copy with a drift
   check. It costs a two-repository sequence and a small change to the profile and status
   vocabulary. In return, the workspace owns the definitions it scores with.
2. **Sandbox first, workspace copies it.** Faster for sandbox experiments, but the workspace would
   inherit definitions instead of owning them. That runs against the owner's direction.
3. **Tier only, no subclass schemas.** No format change, but every subclass's nuance is lost
   (corporate add-ons, the merger all-stock and subsidiary-list exclusions).

The gold gate had three options. (a) A person reviews every label. (b) A model reviews every
label and a person decides the disagreements. (c) Model agreement alone. The owner picked (b) and
added the stratified audit sample. The sample is what makes the wrong-accept rate measurable
without bias.

## Design

### 1. Schema lineages: class core and derived subclass schemas

This replaces the approved design's single `v1.yaml` with one lineage per class and one per
subclass. The rest of that design stands: evidence rules, contracts, the admission gate and the
hash-chained admission log.

- **Class core lineage**: `extraction-schema/<class>/core.v<N>.yaml`. Each core field has its Dojo
  type and a one-line reason.
- **Subclass lineage**: `extraction-schema/<class>/<subclass>.v<N>.yaml`. It names the core version
  it derives from (`base: <class>/core@v<N>#<hash>`) and two lists:
  - `exclude`: core fields this subclass does not carry. Each entry gives a reason and the
    evidence numbers.
  - `add`: fields of the subclass's own. Each entry gives the type, a reason and the evidence.
  - A subclass with neither list still gets a file. Its schema then equals the core, and it has an
    id of its own.
- **Effective schema**: core, minus `exclude`, plus `add`, in core order and then add order. This
  is what the engine asks for and what the Dojo scores. Its id is `<class>/<subclass>@v<N>`, and
  its hash is the canonical hash of the effective field list with types.
- **A core change** creates a new core version. Every subclass of that class then gets a new
  version by script (re-derivation, logged), never by hand.
- **Derivation rules**, as provisional policy entries:
  - *Exclude* a core field from a subclass when its valued share within that subclass is below
    `subclass_exclude_valued_share` (0.10) on at least `subclass_min_docs` (10) documents. For
    example, merger `all_stock` `per_share_cash_amount` is valued in 0 of 12, and corporate
    `subsidiary_list` `effective_date` in 2 of 53.
  - *Add* a field when it passes the approved subclass evidence rules (valued ≥ 15, dev ≥ 8, not
    near-constant, simple type) **and** has a field contract. The approved cap of one add per
    subclass stays as a policy limit (`subclass_max_adds: 1`). Raising it is an admission.
  - Candidate adds already measured are listed in section 6.
- **Profile changes**:
  - The labels client profile gains per-subclass field applicability, generated from the
    effective schemas.
  - The Dojo scoring profile's existing `FieldSpec.subclasses` is filled from them, and the Dojo
    **enforces** it. A field outside a document's effective schema is "not requested", never a
    miss.
  - A document the sorter misclassified is scored on its true subclass's effective schema, so an
    error there is a zero, never an unscored row.

### 2. Tiers: gold, ground truth and silver

A **tier** is added as a grouping of statuses, declared in the client profile. One status word
and one rank are new: `staged`, for the rc.19 snapshot (section 4).

```yaml
tiers:
  gold: [gold]
  ground_truth: [hub]
  silver: [interim, near_gold, staged]
precedence: [review:gold, interim:correction, staged, hub, review:near_gold,
             interim:gap_fill, interim:derived, hub:absent, near_gold]
```

- **The `staged` rank** sits just above `hub` and below `review:gold` and `interim:correction`.
  rc.19 already merges the interim, near-gold and reviewed layers, so on the cells it covers it
  is the workspace's best pre-gate value. A cell where rc.19 differs from the Hub resolves to the
  rc.19 value with tier silver. A document the Hub got wrong is then scored in the silver results,
  never in a headline score built on a value known to be wrong. A cell where the rc.19 value and
  presence equal the Hub label resolves as that Hub label, tier ground truth.
- The older ranks keep their relative order.

- **Gold** means a label that passed a gold gate round (section 3). Each gold row records its
  gate round id and how it passed:
  - `human_decision`: a person decided a disputed label;
  - `human_audit`: a person confirmed it in the audit sample;
  - `model_accept_in_passed_round`: the model accepted it, and its stratum's audit passed.
  - Every row carries the initials of the person who decided it or signed the round.
- **Ground truth** means the published Hub value. When gold disagrees with it, gold wins, as
  precedence already says.
- **Silver** covers everything else: the rc.19 snapshot (`staged`), interim, near-gold,
  model-only review decisions (`review:near_gold`), a person's review made outside a gate round,
  and every label imported after the rc.19 harvest that has not passed a gate.
- **The gate is the only route to gold.** A review row is `review:gold` only when its `gate`
  block names a signed round. A human row without one reads as `review:near_gold`.
- **Labels package**:
  - `FieldLabel` gains `tier`.
  - `DocumentLabels` gains per-tier field sets.
  - `scorable_fields` is unchanged, so silver is still scorable.
  - A new review row version (`mailroom-labels/review/v2`, an upgrade entry over v1, ADR-0005)
    adds `reviewer.id` and `reviewer.initials` (labels follow-up 3), plus a `gate` block
    `{round_id, basis}`.
  - A v1 human row reads as gold with `basis: legacy_human` (8 labels today). This is a call made
    without the owner; see the last section. It holds only for the committed pre-gate review
    snapshot, pinned by manifest hash in the client profile (`legacy_gold_reviews`); a review
    imported later is written as v2 with no gate and is silver.
- **Dojo**:
  - Every `Measure` gains `label_tier`: one tier, `mixed` or `none`.
  - Headline rows filter to `gold` plus `ground_truth`.
  - Silver results are reported in their own rows, never pooled into a headline.
  - `dojo fit` (the threshold method) reads gold and ground truth only.
  - Field evidence for choosing schema fields (section 1) may count silver labels, and the
    evidence report states which tiers each count rests on.
- **"Silver" is not a new status word**, so the three tests that reject `silver` as a status
  stay true. The new vocabulary is the tier, plus the one status word `staged`.
- **This replaces the 2026-11-18 decision** recorded in `measures/metrics.yaml` that gold comes
  from every layer. The `*_vs_gold` rows are computed per tier and say which tier they rest on.

### 3. The gold gate

A gate round is a recorded run over a set of (document, field) cells.

**Input (the harvest).**
- The cells: every dev-split document (runbook-v2 splits, approved design decision 4), crossed
  with every field of its subclass's effective schema.
- Each cell's candidate value is rc.19's value, from the `staged` snapshot (section 4). Documented
  absence counts as a value.
- A cell rc.19 has no label for is left out of the gate. It is listed as a gap for a separate
  labeling round.
- Hub cells are gated too. A Hub value that is correct as it stands (the model accepts it, or a
  person keeps it) stays ground truth and is marked confirmed in the round; it does not become
  gold. One a person corrects becomes gold (owner-confirmed). In resolution, a signed gate row
  whose value and presence equal the Hub label (populated or documented absence) resolves as
  that Hub label, tier ground truth, whatever its basis; one that differs, or where the Hub has
  no label, is gold.
- A document's subclass, which picks its effective schema, is rc.19's subclass with the sandbox's
  reviewed subclass corrections applied. Subclass labels are silver; gating them is a later round.
- Each cell records its source tier and rank.

**Model review.**
- Round one uses Claude agent sessions in the sandbox's labeling workflow, the way the near-gold
  labels were made, after that workflow's repair (section 4a) and with the standalone prompts
  (section 4b).
- Each session runs in a fresh context. It sees the document and the candidate value, never the
  candidate's source, tier or earlier verdicts.
- It returns one of `accept`, `correct` (with its value and evidence) or `unsure`, with a
  confidence between 0 and 1.
- The reviewer's model id, prompt id and prompt hash are recorded per cell.
- It is the same model family as the original labelers, so it may share their mistakes. The
  audit measures exactly that. A later round may use a different family through a paid provider;
  the benchmark then compares the two.
- Its decisions are exported as review rows and imported here as a new snapshot.

**Person review, blind.**
- *Disagreement queue*: every cell whose verdict is not `accept`. This is a census.
- *Audit queue*: a stratified random sample of the accepted cells.
  - Per class: `audit_rate` (0.10) of accepted cells or `audit_min_per_class` (59), whichever is
    larger, or all of them if fewer. 59 is the smallest sample that can pass the 5% bar below
    with no wrong accept; it is derived from the bar, not set separately.
  - The sample is spread over (subclass, field) strata in proportion to their share of the class's
    accepted cells. A stratum with at least `audit_stratum_min_cells` (5) accepted cells gets at
    least one; smaller strata are pooled per field, so a class with many small subclasses
    (contract) is not pushed far past its rate.
  - The draw is deterministic: sha256 of `{doc_id, field, round_seed}` ranks the cells in each
    stratum.
- A person sees the document and the candidate value only. They do not see the model's verdict,
  or which queue the cell came from.
- They answer `keep`, `correct` (with a value) or `unsure`. An `unsure` cell stays silver and is
  listed.

**Round outcome, per class.**
- Compute the audit's wrong-accept count: accepted cells the person corrected.
- Its Clopper-Pearson upper 95% bound must be at most `gate_wrong_accept_upper_95` (0.05).
  - **If it passes**, the class's model-accepted cells become gold.
  - **If it fails**, they stay silver. The round report names the strata that failed. The next
    round raises the audit rate for those strata (`audit_rate_on_fail`, 0.30), or sends them all
    to people.
- Person-decided cells (disagreements and audits) are gold either way.
- The owner signs the round with initials before its gold snapshot is committed. An unsigned
  round promotes nothing.

**Where people review.** The workspace's review desk queues documents within a run, and its
decision-to-label steps (D2 resolve, D3 export-labels) are not built. The sandbox's existing desk
log shows the model's verdict to the person, so it is not blind. So round one uses a small new
review tool in the sandbox: field-level, blind, driven by the round's cell list, recording
`keep`, `correct` or `unsure` with the reviewer's id and initials. Its log is exported as review
v2 rows. Once D2 and D3 land, gate rounds move to the workspace desk as a dedicated label-review
run with field-level items and the stratified sampler (a desk follow-up this design adds).

### 4. Harvesting rc.19 and keeping coverage

The rc.19 cut is the sandbox's merged master of the Hub, interim, near-gold and reviewed layers.
Its builder votes across sources, some of which no label layer holds (Hub CUAD spans, text
rules), and its newest fixes exist only in the builder. So the workspace cannot rebuild rc.19
from its parts, and imports its values directly.

1. **Import.**
   - The sandbox rebuilds or pulls the rc.19 cut and verifies its bytes against the pinned
     manifest sha256 (`8767d298…`).
   - A new labels importer (`import-staged`) reads the cut and writes a new snapshot of kind
     `staged` (`labels/staged-rc19/`, layer schema `mailroom-labels/staged/v1`): one row per
     dev-split document, holding rc.19's value and presence for each field of the document's
     effective schema, with the cut's version, manifest hash and source commit in the manifest.
   - Only dev documents and only schema fields are imported. Everything else in rc.19 stays in
     the sandbox.
2. **Label set.** A new `label-sets.yaml` entry, `rc19`, names the staged snapshot with
   `hub-ccd040f6` and the existing layers. This is in addition to step 0.1 of the core schema
   plan, which still imports the newer near-gold layer for field evidence.
3. **Coverage ledger.**
   - A script-written report lists, for every class, subclass and field: rc.19's dev cells, the
     cells in the harvest, and the outcome of each (gold, confirmed ground truth, still silver,
     unsure, gap).
   - A test fails if a harvested cell has no outcome, or if a schema field's dev coverage in the
     `rc19` set is below rc.19's own.

### 4a. Repairing the labeling workflow before round one

The model review reuses the sandbox's labeling workflow (`docs/gold-labels/NEAR_GOLD_PLAYBOOK.md`,
`PASS_BRIEF_TEMPLATE.md`, `LABELING_GUIDE.md`, `scripts/gold_labels.py`). Before round one it is
repaired and refined in the sandbox. The owner's direction: use the Claude skill doctor to
diagnose the gold-labeling skill itself (`.cursor/skills/near-gold-labels/SKILL.md` and its
`.claude/skills/` wrapper) and the documents and procedures it implements, and correct every
mistake found in them as they stand today.

0. **Doctor the skill.** Run the skill doctor over the near-gold-labels skill and keep its report.
   Check each claim, path, command and step in the skill, the playbook, the brief template and
   the labeling guide against what the scripts actually do. Every mismatch is a finding with its
   evidence. Fix the document or the procedure, whichever is wrong, and re-run the doctor until
   its report is clean. The before and after reports go in the pull request.

1. **Collect the known failures.** One script-written catalogue of mislabels, per class, subclass
   and field, from:
   - Hub values that rc.19 or a reviewed decision corrected;
   - near-gold and interim candidates a later review overturned;
   - the rc.18 and rc.19 audit findings (signer columns, the CUAD term and renewal split, appended
     instruments);
   - the scoring hotfix rows that exist because a label convention was unclear.
   Each entry names the failure pattern, not document text.
2. **Diagnose the workflow against them.** For each pattern, find which part of the workflow let
   it through (a brief, the guide, a builder rule, a missing check) and whether the
   workflow's own files have drifted from each other.
3. **Repair.** Fix the brief, guide entry or check, and add the pattern to the field's contract
   as a lesson with its source. A pattern is closed only when a planted example of it is caught
   by the repaired workflow's checks, or by the reviewer prompt on a synthetic case.
4. **Align with the schemas.** The workflow asks for and reviews exactly the effective schema's
   fields, and nothing else.

The catalogue is also the benchmark's first slice: the report shows the model reviewer's
agreement on cells with a known failure pattern separately from the rest.

### 4b. Standalone labeler prompts

Each document type and each subclass gets a standalone labeler prompt, generated, never
hand-assembled:

- **Source.** The Claude subagent briefs the existing workflow uses (`PASS_BRIEF_TEMPLATE.md` and
  the per-round briefs built from it), the labeling guide and the field contracts.
- **Shape.** `config/clients/mailroom-dataset/labeler-prompts/<class>/<subclass>.v<N>.md`, with a
  class-level `core.v<N>.md`. A subclass prompt is the class prompt plus the subclass's own
  section: its excluded fields, its add-on fields and the nuances that tell it apart.
- **Content.** The task and output format, then for each field of the effective schema its
  contract: what it is, where the value comes from, what empty means, the normalisation and the
  known failure patterns from section 4a.
- **Standalone** means a prompt needs nothing else to run: no pointer to a guide the model must
  open, no repository path, no field outside the schema.
- **Lineage.** A prompt's version, id and hash are recorded with every label or verdict it
  produces. A schema or contract change regenerates the prompts it touches; a check fails on
  drift.
- **Two roles from one source.** The labeler prompt (produce a value) and the reviewer prompt
  (judge a candidate value) are generated from the same contracts, so they cannot disagree on a
  convention.
- The prompts name no provider or model (a workspace hard rule). The sandbox carries a pinned
  copy for its workflow.

### 4c. Using silver for a field admission: consensus and recorded bypass

Admission of a new field reads gold and ground truth by default. Silver may be used only through
one of two recorded routes, both written to the hash-chained admission log:

- **Consensus route.** The admission report shows the field's label availability and coverage by
  tier on the committed snapshots. If gold and ground truth are below the evidence rules and
  silver is enough, the report proposes "admit on silver". It takes effect only when a person
  agrees, with initials and a comment. The entry is marked `provisional_on_silver`.
- **Bypass route.** Any other departure from a rule (a threshold, the tier filter, the add cap)
  needs a `bypass` entry: the rule bypassed, the numbers at the time, the reason, the reviewer's
  initials, a comment, and a `revisit_when` condition (for example "gold valued ≥ 15 on dev").
  A bypass without initials and a comment is refused.

**Looking back and revising.**
- `dojo admission history` prints every provisional and bypass entry, with who decided, why, the
  numbers then and the numbers now, and whether its `revisit_when` condition has been met. The
  same table is written by script to `docs/reports/dojo/admission-history.md`.
- A check lists entries whose condition is now met, so they are re-decided rather than forgotten.
- Revising one is a new log entry that points at the old one (`supersedes`), with initials and a
  comment. Nothing is edited in place.

### 5. The labeling benchmark

Each gate round produces `docs/reports/labeling-benchmark/<round_id>.json` and `.md`, both written
by a Dojo script (`mailroom_dojo.labeling_benchmark`). Every number is a `Measure` with n, an
interval and `label_tier: gold`.

**Measures**, per class, subclass, field and field type, and pooled:
- **Agreement**: the share of person-reviewed cells where the model's final value scores as a
  match under the Dojo's own field scorer, with a Wilson interval.
- **Distance**: 1 minus the field score, averaged.
- **Wrong-accept rate**: from the audit, with a Clopper-Pearson upper bound.
- **Over-correction rate**: from the disagreement queue, among cells the person kept.
- **Verdict agreement**: Cohen's kappa. This is new to the statistics module and gets a property
  test.
- **Calibration of the model's confidence** against the person's decision: ECE, Brier and
  reliability bins, using the existing statistics module.
- The benchmark gets its own metric rows (`labeling_*`). The planned rows
  `audit_disagreement_rate`, `reviewer_wrong_accept_upper_95` and `reviewer_confidence_ece` belong
  to the pipeline's reviewer agents and are left alone.
- Cells with a known failure pattern (section 4a) are also reported as their own slice.

**Population estimates.** The disagreement queue is a census and the audit is a sample. Rates
that cover all reviewed cells weight each audited cell by the inverse of its stratum's sampling
rate, and the report states the weights.

**Benchmark set.**
- `config/clients/mailroom-dataset/benchmarks/labeling-v<N>.yaml` names the round's gold snapshot,
  the cell list's hash, the schema versions and the reviewer prompt hash.
- A future labeling run is scored with `dojo labeling-benchmark --labels <snapshot> --benchmark
  labeling-v<N>`, which applies the same measures to the same cells. Its report says whether its
  confidence calibration holds there.
- A new benchmark version comes from a new gate round and never edits an older one.

### 6. Starting point: what the first lineage versions are expected to hold

These are re-derived by the evidence report; the table is a proposal, not a promise.

| Class | Core v1 (approved design) | Subclass changes expected in v1 |
|:--|:--|:--|
| insurance_claim | claim_number, policy_number, insured_party, date_of_loss, claimed_amount | Add-on candidates: auto `adjuster`; P&C `insurer`, `date_filed`. Medicare subclasses: CMS fields fail "fixed by subclass" |
| correspondence | sender, recipient, communication_date | Add-on candidate: `action_items` for demand (34 of 66) and meeting_request (34 of 53). It needs a contract and a simple-type decision (it is a list of free text) |
| contract | parties, document_name, agreement_date, signatories | Labels are thin per subclass (core fields have 1 to 38 labels per subclass), so most subclasses equal the core |
| corporate_record | entity_name, jurisdiction, effective_date | The six approved add-ons. subsidiary_list: exclude `effective_date`; add candidate `subsidiary_jurisdictions` (39 of 53) competes with `subsidiaries` under the one-add cap. indenture: `securities_series` (29 of 57) competes with `trustee` |
| merger_agreement | parties, agreement_date, per_share_cash_amount, target_termination_fee, outside_date | all_stock: exclude `per_share_cash_amount` |

**Amended 2026-12-04 (owner ruling).** rights_instrument `instrument_kind` is removed from the add-ons and has no field contract: it has silver values only (no gold or Hub label), fails the evidence rules, and many of its values hold a full title rather than the kind. The six approved add-ons below are now five. It can return through an admission once it has verified coverage and a kind-only relabel (`docs/handoff/2026-12-04-field-contracts.md`, ruling 4).

Every core and add-on field gets a contract (approved design section 4): what it is, where the
value comes from, what empty means and how it is normalised. The contracts are the single source
for specialist guidance and labeler guidance. The sandbox regenerates its `schema_guide`
descriptions and `LABELING_GUIDE.md` entries from them. Today those are missing for all insurance
core fields, four merger fields and the six corporate add-ons.

### 7. Sandbox alignment (the sandbox's own changes, in its repository)

- `core_fields` v2 in the sandbox is generated from a pinned copy of this workspace's effective
  schemas (commit and hashes in its header), and `core_fields check` fails on drift. v1 stays, so
  existing locks remain comparable.
- HF-064 and SHF-035 move from class schemas to effective subclass schemas. The core pair report
  and `rescore` key on the effective schema id.
- The sandbox's labeling workflow, repaired as in section 4a and using the prompts of section 4b,
  runs the gate round's model review. Its new blind review tool collects the people's decisions.
  Both are exported as review rows (section 3).
- These are the sandbox's own changes, made in its repository through its own pull requests.
  The owner asked for both repositories to be aligned, so they are in scope here. Nothing is
  patched from this workspace.
- The sandbox's core-only design (`docs/design/specs/2026-12-03-core-only-extraction-design.md`)
  is amended to name this design as its source of truth.

### 8. What can be tested before any paid run

- **Lineage**:
  - deriving every effective schema is deterministic and hashed;
  - a core change without re-derived subclass versions fails;
  - an exclude or add without evidence and a contract fails.
- **Tiers**:
  - each status maps to exactly one tier;
  - a headline `Measure` over a silver label is refused;
  - v1 review rows upgrade to v2.
- **Sampler**:
  - allocation meets the rate, the minimum and at least one cell per stratum (a property test);
  - the same seed gives the same draw;
  - a stratum smaller than its allocation is taken whole.
- **Gate outcome**:
  - planted audits at a wrong-accept rate just above and just below the bound give fail and pass;
  - an unsigned round promotes nothing.
- **Benchmark**:
  - kappa and agreement on hand-worked fixtures;
  - inverse-probability weights on a planted population;
  - a mutation shown to turn each test red.
- **Coverage ledger**: a cell with no outcome fails.

### 9. Documentation to bring into line

Each is updated in the pull request that lands the part it describes:

- **Master design** (`docs/specs/`): the amendment below.
- **Core extraction schema design and plan**: the single `v1.yaml` becomes per-class and
  per-subclass lineages; step 0.1 gains the staged import; admission reads silver only through the consensus
  or bypass route (section 4c).
- **Threshold method design and plan**: the new policy entries (audit rate, audit minimum, the
  gate bar, the subclass derivation limits).
- **Labels plan, labels README and `labels/README.md`**: the `staged` kind, rank and status, the
  tiers, review v2 and the gate-only route to gold.
- **Dojo docs and `measures/metrics.yaml`**: `label_tier`, the per-tier `*_vs_gold` rows, the
  `labeling_*` rows and the superseded 2026-11-18 decision.
- **Review desk plan**: the field-level label-review follow-up.
- **`AGENTS.md`, `CLAUDE.md` and the layout map in `README.md`**: the new folders and the gold
  definition.
- **Sandbox**: its core-only design and plan, `docs/extraction/`, the near-gold playbook, the
  labeling guide and the brief template.

## Amendment to the master design

- **R6 and the labels section.**
  - "Gold" means a label that passed a gold gate round. A person's initials are on every
    person-decided label and on every round that promotes model-accepted labels.
  - Labels carry a tier (gold, ground truth, silver), and headline scores, fitted thresholds and
    calibration read gold and ground truth only.
  - "Precedence does not change" becomes: the existing ranks keep their order, and one rank,
    `staged` (the rc.19 snapshot), is added just above the Hub. The owner approved this on
    2026-12-03.
- **Extension points.** "Extraction schemas: a schema per class, versioned" becomes "a core schema
  per class and a derived schema per subclass, each versioned in its own lineage".

## Left to the builder

- The file format of the schema lineage files and the admission log entries for re-derivation.
- How the per-subclass applicability is generated into the labels profile (a generator input, as
  for `profile-extensions.yaml`).
- The reviewer prompt's wording, within its recorded id and hash.
- The report layout, provided every number is a `Measure`.

## Calls made without the owner (correct if wrong)

1. Silver is a tier over statuses, not a status word. The only new status word is `staged`.
2. A v1 human review decision made before the harvest (8 today) counts as gold with basis
   `legacy_human`. After the harvest, only a signed gate round makes gold.
3. Silver may count as evidence when choosing schema fields. In a field's admission it is used
   only through the consensus or bypass route of section 4c (owner direction). It never counts in
   headline scores, fitted thresholds or calibration.
4. People review blind to the model's verdict and to which queue a cell came from.
5. The class passes or fails as a whole on its audit's upper bound (0.05). The failing strata are
   named and re-audited at a higher rate.
6. Hub cells are gated. A correct one stays ground truth; a corrected one becomes gold
   (owner-confirmed).
7. Cells rc.19 has no label for are left out of the gate and listed as gaps.
8. A document's subclass is rc.19's with the reviewed subclass corrections applied, as silver.
9. The new gold definition replaces the 2026-11-18 "gold from every layer" decision; the
   `*_vs_gold` rows are computed per tier.
10. The benchmark gets its own `labeling_*` metric rows.
11. Round one's blind review tool is built in the sandbox and moves to the workspace desk later.
12. Small audit strata (under 5 accepted cells) are pooled per field.
13. The one-add cap per subclass stays as approved. Competing candidates are decided by admission.
14. Which doctor tool produces the skill report is the builder's choice among what the session
    offers; the report and its fixes are required either way (section 4a, step 0).
