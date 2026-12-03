# Subclass schemas, gold and silver labels, the gold gate and the labeling benchmark: design

Status: draft for the owner's review (2026-12-03). It extends two approved designs from the same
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
- Changing label precedence. Gold already sits on top (R6), and nothing here moves it.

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

- Master design R6: precedence is unchanged; gold reviewer decisions stay on top; experiment runs,
  tests and calibration read the same committed snapshots.
- Committed snapshots are never edited. Every import is a new snapshot, through the labels
  package's importers, with the source commit and file hashes.
- No real model call in tests. A gate round's model review is paid work. It runs only with the
  owner's go-ahead and through a spend gate with a person's initials.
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

Status words and precedence stay as they are. A **tier** is added as a grouping of statuses,
declared in the client profile:

```yaml
tiers:
  gold: [gold]
  ground_truth: [hub]
  silver: [interim, near_gold]
```

- **Gold** means a label that passed a gold gate round (section 3). Each gold row records its
  gate round id and how it passed:
  - `human_decision`: a person decided a disputed label;
  - `human_audit`: a person confirmed it in the audit sample;
  - `model_accept_in_passed_round`: the model accepted it, and its stratum's audit passed.
  - Every row carries the initials of the person who decided it or signed the round.
- **Ground truth** means the published Hub value. When gold disagrees with it, gold wins, as
  precedence already says.
- **Silver** covers everything else: interim, near-gold, model-only review decisions
  (`review:near_gold`), and every label imported after the rc.19 harvest that has not passed a
  gate.
- **Labels package**:
  - `FieldLabel` gains `tier`.
  - `DocumentLabels` gains per-tier field sets.
  - `scorable_fields` is unchanged, so silver is still scorable.
  - A new review row version (`mailroom-labels/review/v2`, an upgrade entry over v1, ADR-0005)
    adds `reviewer.id` and `reviewer.initials` (labels follow-up 3), plus a `gate` block
    `{round_id, basis}`.
  - A v1 human row reads as gold with `basis: legacy_human` (8 labels today). This is a call made
    without the owner; see the last section.
- **Dojo**:
  - Every `Measure` gains `label_tier`: one tier, `mixed` or `none`.
  - Headline rows filter to `gold` plus `ground_truth`.
  - Silver results are reported in their own rows, never pooled into a headline.
  - `dojo fit` (the threshold method) reads gold and ground truth only.
  - Field evidence for choosing schema fields (section 1) may count silver labels, and the
    evidence report states which tiers each count rests on.
- **"Silver" is not a new status word**, so the three tests that reject `silver` as a status
  stay true. The new vocabulary is the tier.

### 3. The gold gate

A gate round is a recorded run over a set of (document, field) cells.

**Input (the harvest).**
- The cells: every dev-split document (runbook-v2 splits, approved design decision 4), crossed
  with every field of its subclass's effective schema.
- Each cell's candidate value is the workspace's resolved label (section 4). Documented absence
  counts as a value.
- Each cell records its source tier and rank.

**Model review.**
- An independent reviewer model, from a different model family than the labelers that produced
  near-gold, sees the document and the candidate.
- It returns one of `accept`, `correct` (with its value and evidence) or `unsure`, with a
  confidence between 0 and 1.
- The reviewer's model id, prompt id and prompt hash are recorded per cell.
- The round runs as paid work through the sandbox's labeling tooling, which has a spend gate,
  until the workspace's launcher exists. Its decisions are exported as review rows and imported
  here as a new snapshot.

**Person review, blind.**
- *Disagreement queue*: every cell whose verdict is not `accept`. This is a census.
- *Audit queue*: a stratified random sample of the accepted cells.
  - Per class: `audit_rate` (0.10) of accepted cells, at least `audit_min_per_class` (20), or all
    of them if fewer.
  - The sample is spread over (subclass, field) strata in proportion to their share of the class's
    accepted cells, with at least one cell per stratum that has any. Rounding favours the smallest
    strata.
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
decision-to-label steps (D2 resolve, D3 export-labels) are not built. So the first rounds use
the sandbox's existing human review desk, whose log the labels package already imports
(`import-review --desk`). Once D2 and D3 land, gate rounds move to the workspace desk, as a
dedicated label-review run with field-level items and a stratified sampler (a desk follow-up this
design adds).

### 4. Harvesting rc.19 and keeping coverage

The rc.19 cut is the sandbox's merged master of the Hub, interim, near-gold and reviewed layers,
stored as a per-document delta. The workspace does not import the merged cut as a layer: that
would put the same truth in twice and need a new rank. Instead:

1. Import the sandbox's interim, near-gold and review layers **at the commit rc.19 was cut from**
   as new snapshots. This updates step 0.1 of the core schema plan, which named an earlier
   commit. A new `label-sets.yaml` entry, `rc19`, names them with `hub-ccd040f6`.
2. **Reproduction check.**
   - The sandbox rebuilds rc.19 with its own builder and verifies the bytes against the pinned
     manifest sha256 (`8767d298…`).
   - It then exports, for every dev cell of the new schemas, `(doc_id, field, value hash)`.
   - The workspace compares this with its own resolved `rc19` set and commits only the
     comparison's hashes and counts.
   - Each mismatch is listed with a reason, and the list must be empty or owner-accepted before
     round 1.
3. **Coverage ledger.**
   - A script-written report lists, for every class, subclass and field: rc.19's dev cells, the
     cells in the harvest, and the outcome of each (gold, still ground truth, still silver,
     unsure).
   - A test fails if a harvested cell has no outcome.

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
- These fill the planned metric rows `audit_disagreement_rate`, `reviewer_wrong_accept_upper_95`
  and `reviewer_confidence_ece`, and add rows for kappa and distance.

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
- The sandbox's labeling tooling runs the gate round's model review and its person-review desk, and
  exports both as review rows (section 3).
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

## Amendment to the master design

- **R6 and the labels section.**
  - "Gold" means a label that passed a gold gate round. A person's initials are on every
    person-decided label and on every round that promotes model-accepted labels.
  - Labels carry a tier (gold, ground truth, silver), and headline scores, fitted thresholds and
    calibration read gold and ground truth only. Precedence is unchanged.
- **Extension points.** "Extraction schemas: a schema per class, versioned" becomes "a core schema
  per class and a derived schema per subclass, each versioned in its own lineage".

## Left to the builder

- The file format of the schema lineage files and the admission log entries for re-derivation.
- How the per-subclass applicability is generated into the labels profile (a generator input, as
  for `profile-extensions.yaml`).
- The reviewer prompt's wording, within its recorded id and hash.
- The report layout, provided every number is a `Measure`.

## Calls made without the owner (correct if wrong)

1. Silver is a tier over existing statuses, not a new status word, so precedence and the status
   vocabulary stay as they are.
2. A v1 human review decision (8 today) counts as gold with basis `legacy_human`.
3. Silver may count as evidence when choosing schema fields, but never in headline scores, fitted
   thresholds or calibration.
4. People review blind to the model's verdict and to which queue a cell came from.
5. The class passes or fails as a whole on its audit's upper bound (0.05). The failing strata are
   named and re-audited at a higher rate.
6. The first rounds use the sandbox's review desk and labeling tooling, until the workspace desk
   (D2, D3) and launcher exist.
7. rc.19 is harvested by importing its source layers and proving the workspace reproduces it, not
   by importing the merged cut.
8. The one-add cap per subclass stays as approved. Competing candidates are decided by admission.
