# Core extraction schema and field admission: design

**Decision records:** [ADR-0009](../adr/0009-this-workspace-is-the-source-of-truth-for-schemas-and-scoring.md), [ADR-0010](../adr/0010-core-schema-per-class-and-derived-schema-per-subclass.md) (replaces section 3), [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md) (admission reads gold and ground truth; silver only through a recorded consensus or bypass); [ADR-0018](../adr/0018-specialist-prompts-are-generated-from-the-core-schemas-and-field-contracts.md) (section 4, the specialist prompt is generated from the contracts), [ADR-0019](../adr/0019-one-specialist-prompt-per-subclass-with-the-core-prompt-as-fallback.md) (a specialist prompt per subclass)

> **Amended 2026-12-04 for `contract` and `merger_agreement`.** `2026-12-04-merger-and-contract-schemas-from-maud-cuad-design.md` builds both classes' cores and subclass families from labels transformed from MAUD and CUAD, adds a family layer between core and subclass schemas, and adds two status words and ranks for transformed labels. Where this document differs for those two classes, that one wins.

> **Amended 2026-12-03.** `2026-12-03-gold-gate-and-subclass-schemas-design.md` (ADR-0010, ADR-0011) replaces the single schema file of section 3 with one lineage per class core and one per subclass, adds the `staged` rc.19 import to section 0, and limits admission (section 5) to gold and ground truth, with silver only by recorded consensus or bypass. Where this document differs, that one wins. See `docs/plans/README.md` for what is current.

> **Update 2026-12-04.** Three later requirements (`docs/plans/2026-12-03-design-integration.md`, section 11): a field that only some subclasses carry lives in their subclass or family schema, never in a class core (owner, 2026-12-04; `main`'s placeholder merger `core.v1` still lists `per_share_cash_amount` and is replaced by the MAUD and CUAD plan's Task 10; the plan is on `main` since #35, `2b94334`, the task not built); every score is reported per label tier and silver never enters a headline (G3, PR #53, on `main`); and the evidence rules are to count `pool`, `calibration` and `dev` only (Q9, re-answered by the owner on 2026-12-04; built for the pooled counts in #78, `463aea1`, and for the evidence bars and family member eligibility in #93), the one sanctioned held-out read being the replication test for a subclass `add` (`heldout_set` in `derivation-rules.yaml`).

Status: approved by the owner (2026-12-03), with every threshold in it provisional. The
numbers in the evidence rules and the admission bars (30 and 10 valued, 15 and 8, 0.90, 0.80,
-0.02) are placeholders until the workspace's threshold method (a separate design, to follow)
sets them; the build does not depend on them before the label import in section 0 lands. It
proposes an amendment to the master design (`docs/specs/2026-11-18-lean-rewrite-design.md`); see
"Amendment to the master design".

**Update 2026-12-03 (owner decision):** two review findings, decided as proposed, are in
`docs/plans/2026-12-03-design-integration.md`, section 10: F15, held-out labels in the
evidence counts (Q9: the rules count `pool`, `calibration` and `dev` only), and F16, the
admission bar for the core itself (Q10: each core field meets the candidate-accuracy bar on the
baseline run).

## Intent and why

Earlier attempts tried to extract and label every field at once. That produced a long tail of
problems: fields that were nearly always empty, fields whose truth came from a different place
than the model looked, absent-versus-unlabelled confusion, free-text fields with no simple right
answer, and per-field scores that moved for reasons no one could attribute. A carrier working on a
similar long-running document-intelligence problem has no field priorities for us yet and is
content with a deliberately bare-bones entity schema.

So this workspace **starts from a core extraction schema**. For each document class and, where
a subclass has fields of its own, each subclass, it holds the few fields with the strongest
signal that are simplest to extract. Specialists are asked for **only** these fields. Every
field added afterwards goes through an **admission gate**, one field at a time. A paired
measurement shows all of its effects, and a recorded decision admits or rejects it.

Owner decisions (2026-12-02 and 2026-12-03):

1. Fields with ground truth come first; fields that would matter but lack labels go on a
   separate gaps list.
2. The core lives in this workspace, chosen from this workspace's own label snapshots.
3. Only the core is required to start. Each later field is added incrementally, measured for all
   its effects, and admitted on that evidence.
4. Approach B (below): the core and every admission are decided from the same label evidence
   and the same gate.
5. The workspace's committed snapshots cannot yet support the core (section 0), so the
   sandbox's newer near-gold labels are brought in first as a new committed snapshot.
6. Splits: the sandbox's split assignments (dev, calibration, held-out) are committed into the
   client config as a versioned, hashed file with its provenance, so admission numbers stay
   comparable with the sandbox's history.

## Goals

1. **Field evidence**: a labels-package report giving, for every field the client profile
   defines, the numbers that decide whether it can be measured: type, labelled documents,
   valued (non-empty) documents, the share of the most common value, and each count per split.
2. **Core schema v1**: a versioned extraction schema per class in the client config. Its fields
   are named explicitly, each with a reason, and every one must pass the evidence rules.
3. **Field contracts**: for every core field, a short written contract covering where the value
   comes from, what an empty answer means, and how values are normalised. The contracts draw on
   what the sandbox learned.
4. **Admission gate**: a written, versioned admission policy (prerequisites, the paired
   measurement, the decision bars), an admission report the Dojo builds from two runs, and an
   append-only admission log. Each admitted field bumps the schema version.
5. **Gaps list**: every field not in the core, with the reason it is out and what would close
   the gap.
6. A recorded amendment to the master design, for the owner to sign off.

## Non-goals

- New labels. Closing a gap is label work under the labels package's own process. Bringing in
  labels that already exist (section 0) is in scope; creating labels is not.
- Running any admission. The engine does not exist yet; the first paired runs need it, and they
  go through the spend gate with a person's initials.
- Changing the Dojo's field scorers. Scoring stays score-for-score with the ported Dojo; the
  core is a field set, not a new scorer.
- The MAUD question track for mergers. It stays its own track (see the amendment).
- Changing `local-mailroom-sandbox`. The sandbox keeps shipping the 0.30 line; its earlier draft
  of this idea is marked superseded there.

## Anti-goals (a failure even if it works)

- A core or admitted field whose truth is nearly always the same value (usually empty), so a
  model that answers "none" scores well.
- A free-text field in the core. Bare bones means fields with a simple right answer.
- A field admitted on its own score alone while it quietly lowers another field, raises cost or
  breaks schema adherence. "All effects" is the point of the gate.
- Two fields admitted in one step, so their effects cannot be told apart.
- A hand-picked field with no recorded reason, or an admission decided on the held-out split.

## Constraints

- `CLAUDE.md` hard rules: tuning is configuration in `config/` and `labels/`, versioned and hashed
  into each run; dependencies point one way (labels, then the Dojo and the engine); no provider or
  model named in a schema or policy; no real model call in any test; paid runs only through the
  spend gate with a person's initials; public repository, so reports carry counts, field names
  and hashes, never document text.
- Gate and coverage reports under `docs/reports/` are written by scripts, never by hand.
- A new folder gets a line in the layout map (`README.md`).
- The master design is owner-approved; this document proposes an amendment and does not edit it.

## Approaches considered

| Approach | Trade-off | Outcome |
|:--|:--|:--|
| A. Hand-picked core, written admission checklist | Quick; the core's reasons are not reproducible and each admission is judged by hand, so the bar drifts | Rejected |
| **B. Core and admission share one evidence report and one gate** | More to build up front; every field, core or admitted, is held to the same evidence and the same bar | **Chosen by the owner** |

Two earlier shapes were dropped in conversation: a sandbox-only config scored on existing
extractions (the core belongs in the new workspace, which may not depend on sandbox files), and
asking specialists for the full schema while headlining only the core (the owner chose to ask
for the core only).

## Design

### 0. Prerequisites (before the core can be chosen)

A builder check against the workspace's own snapshots found that the committed labels cannot
support most of the proposed core: `near-gold-2026-11-17` has no merger file, none of the
corporate-record subclass add-ons has a label, and merger `agreement_date` is not in the
scoring profile (it was a sandbox schema extension). The workspace also has only the Hub's
train/test split; on Hub `test` several core fields have no values at all (contract `parties`
0, correspondence `communication_type` 0). So, in this order:

1. **Newer near-gold labels.** Import the sandbox's current near-gold labels as a new committed
   snapshot through the labels package's importers (a new snapshot, never an edit to an existing
   one), with its source commit and file hashes in the manifest, and add it to the client
   profile's snapshot list.
2. **Split assignments.** Commit the sandbox's runbook-v2 split assignments as a versioned file
   in the client config, with the source commit and hash, and load it in the labels package so
   every document carries its set (`pool`, `calibration`, `dev`, `heldout`). The file is data
   copied with provenance; nothing in the workspace imports or reads the sandbox.
3. **Merger `agreement_date`.** Add it to the merger class in the scoring profile as a `date`
   field, with an entry in the score changelog (it changes what a merger run can score; the
   builder shows that no ported golden score case moves).

The v1 core in section 3 is then re-derived from the evidence report on the result. Known risk:
for some fields almost all valued truth sits in `dev`, so a held-out milestone check may be
unmeasurable for them until more labels exist; the evidence report shows this per field.

### 1. Field evidence (labels package)

Extend `mailroom_labels.coverage` (or add a sibling module) with a per-field evidence table,
computed from the label snapshots the client profile names and the committed split assignments
(section 0), over verified documents only (unverified documents are counted and listed, never
used):

- `type` (from the scoring profile), `labelled`, `valued` (truth is non-empty), each per split;
- `dominant_share`: the share of the most common truth value among labelled documents,
  computed whatever the count (no minimum, unlike the sandbox registry);
- `within_subclass_dominant_share`: for a class field, the document-weighted mean over
  subclasses of each subclass's dominant share (how far the subclass alone predicts the value);
- `scope`: `class` when every subclass of the class offers the field, `subclass:<key>` otherwise;
- for subclass-scoped fields, the same numbers per subclass.

Output is sorted, plain JSON plus a rendered markdown report under `docs/reports/labels/`,
byte-identical for the same input, with the snapshot hashes in its header.

### 2. Evidence rules (one rule set, used by the core and by every admission)

Rules live in a versioned policy file in the client config, not in code. Defaults:

| Rule | Class field | Subclass field | Why |
|:--|:--|:--|:--|
| Simple type | `name`, `date`, `money`, `id`, `label`, `entity_list:name` | same | Free text has no simple right answer |
| Not descriptive | not `intent`, `keywords`, `subject_matter` | same | Classification or summary output, not entities |
| Enough truth | `valued >= 30`, `valued` in dev `>= 10` | `valued >= 15`, dev `>= 8` | Count non-empty truth, not labels: merger `effective_date` has 69 labels but 11 values |
| Not near-constant | `dominant_share < 0.90` | same | Blocks "answer none and win" |
| Not fixed by subclass | `within_subclass_dominant_share < 0.90` | n/a | Blocks "echo the subclass and win": CMS claims are all `health` and all `approved` |

**Amended 2026-12-03 (owner rulings, rules schema v2).** The "enough truth" bars are scaled to
the class's (or subclass's) documents, `clamp(ceil(share x documents), floor, cap)`, so large
classes keep 30/10 (subclasses 15/8) and a small class gets lower bars; silver counts at half
weight; a field needs a minimum of gold or ground truth of its own (`unconfirmed_by_truth`), and a
field listed as needing a contract (correspondence `urgency`) fails until its contract defines an
ordered scale (`needs_contract`). The numbers are in `evidence-rules.yaml`.

The rules **gate**; they do not pick. A field that fails cannot enter the core or be admitted.
Which passing fields form the core is an explicit choice with a reason (section 3). This removes
the tie-break problem a ranked cap has (nine insurance fields tie at 1,100 labels).

**Re-checks never change the schema silently.** The test in section 7 re-runs the rules on the
committed snapshots. When a refreshed snapshot pushes a field of the current schema below a
rule, the check fails; the field leaves only through a logged eviction in the admission log,
which writes the next schema version. A field is never grandfathered without such an entry.

### 3. Core schema v1

A versioned schema file per client (format the builder's call, under
`config/clients/mailroom-dataset/`), listing per class the core fields with their Dojo field
types and a one-line reason, and per subclass at most one add-on. The run records the schema's id
and hash; the engine asks the specialist for exactly these fields; the Dojo scores exactly these
fields for a run on this schema version, and a field the schema did not request is "not requested",
never a miss.

**Proposed v1** (passes on the sandbox registry's numbers, dataset revision `ff4ca546`, which
rest on the labels section 0 imports; the builder re-derives every field from the workspace's
own evidence report after section 0, and a field that fails there is dropped and reported, not
overridden):

| Class | Core fields | Notes |
|:--|:--|:--|
| insurance_claim | claim_number, policy_number, insured_party, date_of_loss, claimed_amount | About 1,100 valued each in the workspace's Hub labels already. insurer and date_filed are the first admission candidates; claim_type and coverage_determination fail "fixed by subclass" and go on the gaps list until their truth varies within a subclass |
| correspondence | sender, recipient, communication_date | communication_type fails "fixed by subclass" (the subclass is the communication type); urgency is 0.88 one value; both are gaps |
| contract | parties, document_name, agreement_date, signatories | contract_value (93 valued) and effective_date (42) are candidates; governing_law fails (28 valued) |
| corporate_record | entity_name, jurisdiction, effective_date | Shared by the 10 subclasses with documents (certificate_of_formation has none). record_type fails "fixed by subclass" |
| merger_agreement | parties, agreement_date, per_share_cash_amount, target_termination_fee, outside_date | 31 to 50 valued each in the sandbox; none is labelled in the workspace before section 0. effective_date fails (11 valued, 0 in dev) |

If, after section 0, a class has no field that passes, the class has no core: the sorter still
classifies it, the specialist is not called for extraction, and the Dojo reports the class as
"no core schema" rather than as zero.

Corporate-record subclass add-ons (one each): subsidiary_list `subsidiaries`; indenture
`trustee`; officer_certificate `certifying_officer`; rights_instrument `instrument_kind`;
articles_of_incorporation `registered_agent`; powers_of_attorney `principal`. Bylaws, charter
amendment, board resolution and certificate of formation get none (too little non-empty truth).
Contract and merger subclasses have no fields of their own (their "salient" lists are CUAD and
MAUD categories), and insurance and correspondence subclasses have none either.

**Amended 2026-12-04 (owner ruling).** rights_instrument `instrument_kind` is removed from the add-ons and has no field contract: it has silver values only (no gold or Hub label), fails the evidence rules, and many of its values hold a full title rather than the kind. Five corporate add-ons remain. It can return through an admission once it has verified coverage and a kind-only relabel (`docs/handoff/2026-12-04-field-contracts.md`, ruling 4).

### 4. Field contracts

One short contract per core field, kept with the schema: what the field is, **where the value
comes from** (for template documents, the printed line; for example inpatient `date_of_loss`
is the claim-period start, not the admission date), **what empty means** (documented absent
versus not stated), and **normalisation** (ISO dates, legal names rather than defined terms,
currency as a number). The specialist prompt is written against the contract; the planned engine
test that each prompt names every field of its schema (`AGENTS.md`, "Adding a prompt set or a
variant") covers it.

**Amended 2026-12-05 (ADR-0018, accepted).** The specialist prompt is generated from the
effective schema and these contracts, not written against them: `config/prompts/core_v1/`, built
and checked by `packages/labels/scripts/build_specialist_prompts.py` (`make prompts`). Lessons stay
in the labeler and reviewer prompts. ADR-0019 adds one prompt per subclass.

Sources to mine (read-only, summarised, never copied): the sandbox's extraction-gate vetting
(`docs/EXTRACTION_GATE_VETTING.md`), its scoring hotfix table (`docs/scoring-hotfixes.md`,
SHF rows), its labeling guide (`docs/gold-labels/LABELING_GUIDE.md`) and the field `guide`
strings in its subclass registry. Each lesson used names its source.

### 5. Admission gate

**Prerequisites** (checked by script before any run): the candidate passes the evidence rules on
the current snapshot; it has a written contract; it is one field.

**Measurement**: a paired run on the dev split: arm A is the current schema version, arm B adds
exactly the candidate; same draw, same prompt set apart from the field's added lines, same
model map and policy. The held-out split is not read for admissions; it is read only when the
owner calls a milestone check over a schema version.

**Admission report** (a Dojo report builder over the two runs' records, using
`mailroom_dojo.statistics.paired`), every effect side by side:

| Effect | Measure |
|:--|:--|
| The candidate itself | per-field accuracy and coverage in B, with a bootstrap interval |
| Every existing field | paired per-document delta, B minus A, with its interval, per field |
| Class headline | paired delta of the mean field score over the fields common to both arms |
| Schema adherence | share of documents with a valid extraction, flips by McNemar |
| Cost and speed | tokens, cost and latency per document, paired deltas |
| Confidence | how well reported confidence tracks field scores, A and B |
| Outcomes | wrong-archive and review rates, once the engine routes (absent until then, recorded as absent) |

**Decision bars** (in the admission policy file; defaults are proposals for the owner):
admit when the candidate's accuracy lower bound is at least 0.80, no existing field's paired
delta has a lower bound below -0.02, schema adherence does not drop, and the cost rise is within
the policy's budget. Anything else is rejected, or deferred with a reason. The decision, the two
run ids, the report hash and the bars' version go in an append-only admission log; an admission
writes the next schema version.

**Order**: one candidate at a time against the current version. Screening several single-field
arms against the same version in one run is allowed; only the best is admitted, and the others
are re-measured against the new version before they can be admitted.

### 6. Gaps list

Generated with the evidence report: every profile field not in the current schema, with its
reason (`free_text`, `descriptive`, `too_little_truth`, `near_constant`, `no_truth`,
`not_yet_admitted`) and its counts, plus a hand-kept list of fields an insurer would plausibly
want that are not in the profile at all (for example vehicle and loss-location fields for auto
and property claims, provider and service dates for the health claim templates, denial reasons).

### 7. What can be tested before the engine exists

- The evidence report and rules: unit tests on synthetic snapshots, including the
  valued-versus-labelled case and a field with fewer than 20 values; one deliberate mutation
  (disable the near-constant rule) turns a test red.
- The core schema: a test that every field of the current schema version passes the rules on the
  committed snapshots (or has a logged eviction), and that every field has a contract.
- The imports: the new snapshot and the split file verify against their manifests and source
  hashes; every document in a snapshot has a set.
- The admission report: built over synthetic records and over sandbox runs brought in by the
  record importer. Imported runs extracted the full schema, so they test the report's
  mechanics and give today's numbers on the core fields; they are not admission evidence.
- The synthetic document type end-to-end test (`AGENTS.md`, "Adding a document type") gains a
  core schema and a contract.

## Amendment to the master design

Proposed text changes for the owner to approve, then to mirror into `docs/specs/`:

1. **R2, extraction quality success metric**: "per-field accuracy and coverage at or above
   today's on every class" is measured on the fields of the run's schema version (the core, plus
   each admitted field), against today's pipeline scored on the same fields and the same draw.
2. **Extension points, extraction schemas**: a schema per class starts from the core and grows
   only through the admission gate.
3. **Labels and mergers, schema**: the merger specialist starts from the core merger fields, not
   the 21-field v2 schema. The MAUD closed-choice questions stay a separate track, measured as
   they are today; a MAUD answer becomes part of the extraction schema only through admission.

## Left to the builder

- File formats and module layout (`AGENTS.md`, "Configuration, not code"), and the layout-map
  lines for any new folder.
- Contract wording, provided each lesson names its source.
- Which build plan carries which part: the evidence report and the core schema fit the labels
  and Dojo projects; the admission report fits the Dojo's report work; running the gate waits for
  the engine.

## Calls made without the owner (correct if wrong)

- The thresholds (30 and 10 valued per class, 15 and 8 per subclass, 0.90 near-constant) and
  dropping `intent`, `keywords` and `subject_matter` as descriptive.
- The "fixed by subclass" rule, which takes `claim_type`, `coverage_determination`,
  `communication_type` and `record_type` out of v1 (five insurance core fields, not seven).
- The proposed v1 field lists in section 3.
- A class with no passing field has no core and no extraction call, reported as such.
- Evictions are logged decisions; a snapshot refresh never changes the schema by itself.
- Merger `agreement_date` joins the scoring profile with a score-changelog entry.
- One subclass add-on at most in v1.
- The admission bars (0.80 accuracy lower bound, -0.02 non-inferiority margin) and deciding
  admissions on dev only.
- Allowing several single-field arms to be screened in one run, with re-measurement before a
  second admission.
