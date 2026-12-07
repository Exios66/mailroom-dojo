# Synthetic claims as a second source of insurance ground truth: design and plan

**Status:** Draft, for the owner's review. The three rulings it rests on were taken on 2026-12-06
(ADR-0027); step S1 (#104) and S2 (#105) are on `main` since v0.1.0; sections 3.8
to 3.10 (the header revision, the larger corpus and the correspondence swap) were added on
2026-12-06 at the owner's request; the rest is not started.
**Decision records:** [ADR-0027](../adr/0027-synthetic-claims-are-ground-truth-reported-by-source-corpus.md); builds on [ADR-0009](../adr/0009-this-workspace-is-the-source-of-truth-for-schemas-and-scoring.md), [ADR-0010](../adr/0010-core-schema-per-class-and-derived-schema-per-subclass.md), [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md), [ADR-0019](../adr/0019-one-specialist-prompt-per-subclass-with-the-core-prompt-as-fallback.md), [ADR-0026](../adr/0026-label-tier-is-a-key-of-each-result.md)
**Trackers:** #21 (schemas: subclass tokens, evidence, lineages, prompts), #25 (labels: import, pins, splits), #52 (Dojo: results by source corpus)
**Inputs:** `Exios66/ideal-claims-machine`, its stacked pull requests #1 to #5 (none merged; newest head `ca4a85a`, `0039224` before the 2026-12-06 history scrub), in particular its `docs/handoff/mailroom-dojo-requirements.md` (seven requests of this workspace, read against `159500e`) and its design `docs/superpowers/specs/2026-12-03-claims-generation-suite-design.md` (sections 7, 10 and 10a).

## 1. What the generator delivers

- Rows in the mailroom-dataset format (`default` and `ground_truth`), class `insurance_claim`,
  with the 17 fields and types of this workspace's `scoring.yaml` and its label vocabularies. Every
  scored field of every document carries a decided presence (`populated`,
  `schema_documented_absence`, `not_applicable`); none is `pending_annotation`.
- Routing columns on every row: `source_corpus` (the generator), `expected_subclass` (the line),
  `group_role` (the document's place in its claim file), `matter_id` and `related_document_ids`.
- Claim files: a claim form with the documents that travel with it. In a 600-claim sample built
  from its `configs/phase3.yaml` (2,306 documents): 600 claim forms, 600 determination letters, 295
  cover letters, 194 adjuster's reports, 39 reservation of rights letters, and as attachments 168
  medical bills, 119 receipts, 102 repair estimates, 96 police reports and 93 contractor
  estimates. Lines: auto 472, workers' compensation 421, property 402, travel 388, liability 353,
  life 270.
- Packages: each claim again as `claim_submission` (what the claimant sends) and `claim_file`
  (the whole file), each one row whose text is its documents' texts joined by form feeds and
  whose labels are the claim's fields as the package states them; exported as their own Hub
  layout (1,200 rows in the same sample).
- PDFs and page images that share each row's `document_id`. This workspace scores text today;
  image input is the generator's phase 7 and needs a run spec here first (not in this design).
- Its contract test (`tests/test_mailroom_dojo.py` there) checks the pinned contract against this
  workspace, feeds the ground truth back as a prediction (score 1.0 under `field_scoring`, on the
  profile and on core v4) and imports the Hub export with no row refused. Re-run on 2026-12-06
  against `main` at `80cbf1d` and against this branch: 22 passed.

## 2. The rulings (ADR-0027)

1. **Tier.** Synthetic labels are ground truth: a released synthetic dataset imports as a `hub`
   snapshot of its own and takes the tier `ground_truth` through the profile's `tiers` map.
2. **Use.** They may feed calibration (threshold fits, judge bands) and schema evidence (field
   admission, subclass lineages); every score, count and fit input is reported by source corpus.
3. **Claim files.** The generator's proposal holds: every document of a claim file routes as
   `insurance_claim` with the claim's subclass and its `group_role`; packages are their own
   dataset revision. The owner added: attachments must be handled in the insurance schema so that
   claims with attachments route and score correctly, **and no claim is assumed to carry
   attachments the way the generated ones do.**

## 3. Design

### 3.1 Provenance travels with every document (step S1, built here)

The corpus index (`CorpusEntry`) keeps the dataset's three routing columns: `source_corpus`,
`group_role` and `matter_id`. The Hub layer schema moves to `mailroom-labels/hub/v2`; the importer
writes the three keys as the dataset gives them (an empty string as null), and a v1 snapshot is
upgraded at read time with all three null (ADR-0005). The committed `hub-ccd040f6` snapshot is v1
and stays byte-identical, so no existing label, report or lineage changes. The names are the
dataset's own, so there is no second spelling.

Measured on this branch with a scratch import of the sample above through `build_hub`: 2,306
documents, 39,202 labels (the generator's own count), 0 reader findings, 10 roles, 600 matters,
one source corpus; the package export: 1,200 rows, 20,400 labels, 0 findings, roles
`claim_submission` and `claim_file`.

### 3.2 Document roles: attachments without assuming them (step S2)

A client configuration file, `config/clients/<client>/document-roles.yaml`, sorts the role tokens
of each class into three groups:

| Group | `insurance_claim` roles today | What it means |
|:--|:--|:--|
| `claim_level` | `claim_form`, `determination_letter`, `adjuster_report`, `reservation_of_rights` | Speaks for the whole claim: carries the class core |
| `attachment` | `cover_letter`, `police_report`, `medical_bill`, `repair_estimate`, `contractor_estimate`, `receipts` | Values only what it prints; its absences are labelled |
| `package` | `claim_submission`, `claim_file` | Several documents read as one input |

- **No role means standalone.** A document whose `group_role` is null (every Hub claim and CMS
  record today) is read as `claim_level`. Nothing assumes a claim has attachments, a cover letter
  or a package; a claim file with none of them is a claim form alone.
- An unknown role token is a quality finding (`unknown_group_role`, error), as an unknown
  subclass is, so a new generator role cannot be read silently as claim-level.
- **Routing.** An attachment's expected route is the claim's: class `insurance_claim`, the
  claim's subclass, intent `other` (a cover letter: `claim_filing`). The Dojo scores the route of
  every document; it does not need a class per attachment kind.
- **Extraction.** The effective schema of an attachment is its subclass's schema, as for any
  claim document: the presence labels say which fields it values. A pipeline that invents a claim
  number on a police report is scored wrong against a documented absence; one that leaves it empty
  is right. Nothing in the schema lineages changes for this.
- **Evidence.** Class-core evidence (the share of claims that value a field) counts `claim_level`
  documents only; attachments and packages are counted in rows of their own. Without this, every
  police report that lacks a claim number would lower `claim_number`'s valued share and could
  demote a core field.

### 3.3 Packages are a separate revision (steps S2, S3)

A package snapshot is imported from the generator's `--bundles` export under its own snapshot id
and never sits in one label set with the documents snapshot of the same release (a package of one
document has the same text hash as that document, and a fit or an evidence count would read the
claim twice). The quality gate refuses a label set that holds a `package` row and a document row of
one `matter_id` (`package_beside_its_documents`, error). Packages are scored in runs of their own.

### 3.4 The new lines (steps S3, S4)

- **Labels profile.** The client's labels profile must list the generator's lines as subclasses
  of `insurance_claim`; today the quality gate refuses the scratch import's 1,432 documents of the
  four lines it does not list (liability 353, workers' compensation 421, life 270, travel 388) as
  `unknown_subclass` errors. `build_profile.py` takes its subclasses from the Hub rows; it gains a
  second, pinned source (the synthetic dataset) or a synthetic client profile is built the same
  way. Chosen in S3.
- **Scoring profile.** `insurance_claim.subclasses.tokens` gains the six tokens. Until then each
  folds onto the unknown label `other`, so a life claim routed as travel counts as a subclass match
  (probe: `normalize_subclass("insurance_claim", "life")` and `("insurance_claim", "travel")`
  both return `other`; a test showing it red before the tokens and green after was written in
  this work thread and held back with the change, below).
- **Why S4 is a schema round.** The field evidence report pins the sha256 of `scoring.yaml`, and
  every lineage pins the report's sha256, so any edit to `scoring.yaml` re-versions all 62
  lineages with no field changed (seen on this branch: `derive_schemas.py --check` went from
  `62 current` to `0 current, 62 problems`). The registration therefore lands with the first round
  that reads synthetic evidence, which re-derives the lineages anyway.
- **Lineages.** With synthetic evidence the new lines get subclass lineages from
  `derive_schemas.py` like any other (ruling 2). `adjuster` (blocked as auto-only, handoff item 5)
  is re-judged on the pooled evidence with the per-source columns beside it.
- **Prompts.** Once a line has a lineage, `build_specialist_prompts.py` gives it a prompt
  (ADR-0019); the generator can supply the label printed beside each core field per template for
  the contracts' `by_subclass` entries.
- The generator never emits `carrier`, `inpatient`, `outpatient` or `pde` (the CMS variant
  markers) and its audit refuses them; health claims will use `health_professional` and
  `health_institutional`.

### 3.4a What the Hub already publishes (measured 2026-12-06)

Read from the Hub's `ground_truth` parquet at `ccd040f6` and at `cb1e8c98` (counts only, 3,302
rows each): the Hub already carries the routing columns. `source_corpus` is set on every row (8
corpora). Its 1,100 insurance claims come from four of them: CMS DE-SynPUF 600 (carrier,
inpatient, outpatient, pde), a synthetic insurance dataset 200 (property), a motor claims dataset
150 and INSURBIAS 150 (auto), so a synthetic insurance corpus is already ground truth in the Hub.
`group_role` is empty on 3,279 rows and `correspondence` on 23 emails, which share 9 `matter_id`s
(email threads). The S1 importer copies these, so the next Hub import (3.8) carries them. S2 lists
`correspondence` as a claim-level role of its class, so those 23 pass `verify` and `coverage` run
with `--document-roles`. Every other reader of a label set (the field evidence report, schema
derivation, the EDA and `labels_report.py`) loads it without a roles file and would fail them as
`unknown_group_role`; R0 wires the client's roles file into those readers first (3.8, step 0).

### 3.5 Splits (step S5)

The synthetic set gets assignments of its own in the runbook layout (`pool`, `calibration`,
`dev`, `heldout`), drawn with a fixed seed **by matter**: every document of a claim, and both its
packages, land in one set. The generator's own `train`/`test` split (by `md5(filename)`, already
by matter) stays as row metadata. The held-out rules of `.claude/rules/label-work.md` apply
unchanged: no sampling, fitting or admission on the synthetic held-out set.

### 3.6 Results by source corpus (step S6)

ADR-0026 keys each result by its tier slice. The source corpus becomes a second key: a result is
reported per source corpus, and a pooled number (allowed by ruling 2 for fits and evidence) is
always shown beside its per-source parts, never alone. Field evidence and the EDA digest gain
per-source columns; fit inputs record their per-source row counts.

### 3.7 Pins and import (step S3)

A released synthetic dataset gets a pins file like `hub-revisions.yaml` (its `manifest.txt` and
shard hashes); `mailroom-labels import-hub` runs with a profile that names the synthetic
repository. The generator's export is deterministic, so a pin can be checked against a fresh
export. Publishing the dataset to the Hub is a hosted write: it needs the owner's go-ahead.

### 3.8 The pinned Hub revision must carry the email headers (step R0)

Correspondence entity extraction reads the sender, the recipients and the sent date from an
email's header. The revision this workspace pins does not have them in the text:

- `profile.yaml` pins the Hub at `ccd040f6` (`main`); the split assignments were drawn on
  `ff4ca546` (the `v9.3` tag). The two are the same dataset: the Hub's tree listing gives the
  same object id for each of their 23 files.
- The Hub branch `correspondence-headers-v9.3`, at `cb1e8c98` (2026-11-29, built on `ff4ca546`,
  not merged into `main` and not tagged), puts each of the 1,000 correspondence documents' email
  header back at the top of `doc_text` (`Date`, `From`, `To`, `Cc`, `Subject`, `X-From`, `X-To`,
  `X-cc`, verbatim from the source maildir, every file matched on `Message-ID` and body), and the
  same text on the 2 bundle and 8 stream rows that copy one. Its changelog says cleaning had
  removed the header, so most messages' sender, recipients and date were not in the text a model
  reads.
- Measured here (both revisions' `default` and `ground_truth` parquet, train and test): the same
  3,302 `document_id`s; 1,000 rows differ (915 train, 85 test): the 977 correspondence
  documents with no role and the 23 thread members. The 2 bundle and 8 stream rows are not
  rows of these four shards, so they are not in that count. In `default` only `doc_text`
  changed; in `ground_truth` only `content_sha256`, `normalized_text_sha256` and, inside
  `gt_fields`, `token_estimate` (1,000 rows) and `context_window_band` (4 rows). No label value,
  presence, class, subclass, split, `group_role` or `matter_id` changed.

So **R0 re-pins the Hub at `cb1e8c98`** (or at a tag the dataset's maintainers put on it):

0. **Every reader takes the roles file.** The field evidence report and derivation
   (`evidence_from_files`), the EDA loader and `labels_report.py` read the client's
   `document-roles.yaml`, as `verify` and `coverage` do with `--document-roles`, with a test that a
   v2 Hub row carrying `correspondence` loads in each. Without this the re-import fails every one
   of them on the 23 thread members. This changes what the evidence report reads, so it lands with
   the cascade in step 3.
1. `import-hub` at the new revision into a new snapshot `hub-cb1e8c98` (a committed snapshot is
   never edited), a new pins entry in `hub-revisions.yaml`, and `profile.yaml` rebuilt for the
   new revision and shard hashes. The split assignments stay valid (same ids); their manifest
   gains the text revision beside `drawn_on`. The owner, who maintains the dataset, approved
   tagging the header revision on 2026-12-06. The Hub's branch `corporate-labels-v9.2.1`
   (`0a2f8292`, on v9.2) is not ahead of `main`: `main` already holds every corporate label it
   carries, and the two differ only in `expected_specialist` on the 152 merger agreements (`main`'s
   later v9.3 amendment). So the revision to tag is `main` plus the header change, which is what
   `cb1e8c98`'s files are.
2. **Overlay labels on the 1,000 emails.** Interim, near-gold, review and rc.19 rows carry the
   `content_sha256` of the text they were made from; against the new corpus entries every such
   hash stops matching, and the reader treats the label as read from another text. That is the
   right default for the header fields (sender, recipients, sent date): a label made without the
   header may say absent where the header now states the value. A reconciliation list (old and
   new hash per document, from the Hub's `header_restoration.jsonl`) can carry the other fields
   over; whether it may is the owner's call (question 5).
3. **Cascade.** `profile.yaml`'s hash is pinned by the field evidence report and the report's by
   every lineage, so R0 re-versions all 62 lineages, as S4 does. R0 runs as a round of its own
   before S4, because every correspondence score at `ccd040f6` reads text without its header;
   S4 then builds on it.
4. **Cross-repo.** The sandbox repositories keep reading `ccd040f6` until cutover; scores here
   and there differ on correspondence from R0 on, and each report names its Hub revision.

### 3.9 A larger synthetic corpus, and a supplement drawn from it (steps S9 and S10)

The generator composes a **full corpus** much larger than the supplement this workspace scores:
every line, every role, the absences and the shapes the Hub lacks (attachments, multi-document
files, lines the Hub has no claims of), released as a versioned dataset of its own (publishing it
is a hosted write: the owner's go-ahead). This workspace then **draws the supplement** from it:

- The draw is deterministic: a fixed seed, **by matter** (a claim's documents and both its
  packages are drawn together), stratified by line and role toward written targets, and it reads
  only the generator's row metadata (line, role, matter, generator split), never a label value or
  a score, so it cannot be tuned to the pipeline.
- Its config and its output live here: a dated `synthetic-supplement` config under
  `config/clients/mailroom-dataset/` (targets, seed, the corpus revision it draws from) and a
  manifest of the drawn matter ids with the hashes of every input. The draw runs before the
  synthetic split assignments (S5), which are then made over the drawn matters.
- The undrawn rest of the corpus stays outside every score and fit, so a later, larger draw (or a
  fresh one for a held-out round the owner opens) has unseen claims to take.

### 3.10 Retiring weak correspondence for synthetic claims (step S11)

Correspondence documents that are weak as test material may be retired and their share of the
scored set given to synthetic claims. This workspace never edits the Hub dataset, so a retirement
is client configuration: a list of document ids with a reason code each, beside the splits'
`heldout-retired.ids`. Retired documents leave every score, fit and evidence count and are
counted in a bucket of their own, as `heldout-retired` documents are.

- **After R0, not before.** The known defect of these documents is the missing header; quality is
  judged on the restored text, or documents are retired for a fault the header fixes.
- **Criteria are written first** and read only text-level facts (length, duplicates, empty
  bodies, the share of fields `not_applicable`), never a model's score on them.
- **Never on `heldout`.** Choosing which held-out documents to retire is a decision on the held-out
  split: the retirement reads `pool`, `calibration` and `dev` only, unless the owner opens a
  held-out round (`.claude/rules/label-work.md`).
- Whether the scored set keeps its 1,000 correspondence documents' weight (each retired email
  replaced by a drawn claim) or simply shrinks is the owner's call (question 7); per-class
  results are unaffected either way, only pooled ones.

## 4. Plan

| Step | What | Tracker | Depends on | State |
|:--|:--|:--|:--|:--|
| S1 | Hub layer v2: `source_corpus`, `group_role`, `matter_id` on the corpus index; v1 upgrades with nulls | #21 (this claim) | none | **Built** (#104, on `main` since v0.1.0) |
| R0 | Re-pin the Hub at the header revision `cb1e8c98`: every label-set reader takes the roles file; new Hub snapshot, pins, profile; overlay labels on the 1,000 emails by question 5; lineages re-derived | #25 (snapshot), #21 (round) | question 5 | not started |
| S2 | `document-roles.yaml` per client; `unknown_group_role` and `package_beside_its_documents` quality checks; `--document-roles` on `verify` and `coverage` | #25 | S1 | **Built** (#105, on `main` since v0.1.0; evidence and the Dojo read the groups in S4 and S6) |
| S3 | Labels profile for the synthetic source (subclasses), a pins file, `import-hub` for the synthetic repository, documents and packages as separate snapshots | #25 | S2; a released dataset revision | not started |
| S4 | Schema round: six subclass tokens in `scoring.yaml` (with the regression test), core evidence on claim-level roles, per-source evidence columns, lineages re-derived; liability's family | #21 | S3, S5 | not started |
| S5 | Synthetic split assignments by matter | #25 | S3 | not started |
| S6 | Dojo results keyed by source corpus beside the tier slice | #52 | S1 | not started |
| S7 | Specialist prompts for the new lineages | #21 | S4 | not started |
| S8 | First scored run and calibration read on the synthetic set (any paid or real-model run needs the owner's go-ahead) | #52 | S4, S6 | not started |
| S9 | Generator: the full corpus, released as its own dataset (`ideal-claims-machine`) | generator | its stack #1 to #5 | not started |
| S10 | The supplement draw: config, seeded by-matter draw, manifest | #25 | S9, S3 | not started |
| S11 | Correspondence retirement list, criteria first, `heldout` excluded | #25 | R0, question 7 | not started |

On the generator's side (`ideal-claims-machine`, not this workspace): merge its stack #1 to #5,
publish a release (owner's go-ahead), bump its `MAILROOM_DOJO_COMMIT` pin after each step here
that changes the contract, and move the six tokens from `NEW_SUBCLASSES` to `KNOWN_SUBCLASSES`
after S4.

## 5. Open questions for the owner

1. Does `liability` join `property_casualty` with `auto` and `property` (handoff item 1)?
2. May a field enter a **class core** on synthetic evidence alone, or only a new line's subclass
   lineage? Ruling 2 allows evidence to read synthetic rows; this asks whether the core bar must
   also hold on the Hub's claims.
3. One labels profile for both sources (S3, a second pinned source in `build_profile.py`) or a
   client profile of its own for the synthetic set?
4. Travel claims carry `claim_type` `other`: keep, or add a `travel` claim type to the vocabulary
   (a vocabulary change, so also a schema round)?
5. R0, **answered 2026-12-06:** carry the interim, near-gold, review and rc.19 labels on the 1,000
   emails across the re-pin for the fields the header does not state (through the reconciliation
   list), and drop them for the header fields (sender, recipients, sent date), which a gate round
   re-reads.
6. R0, **answered 2026-12-06:** the owner maintains the dataset and approved tagging the header
   revision and bringing it onto the Hub's `main`. Pin the tagged commit's sha.
7. S11: does each retired email give its place to a drawn synthetic claim (the scored set keeps its
   size), or does the set just shrink? And how large is the supplement (S10's targets) beside the
   Hub's 1,100 insurance claims? The owner's direction (2026-12-06), for later work: consolidate the
   weakest correspondence subclasses (the Hub has 557 emails but only 3 attorney demands, and 53
   to 83 of each other subclass) and then add subclasses that generalize better or strengthen the
   kept ones, from correspondence variants of the generator (emails, memos, letters) and from open
   business-email corpora; a design of its own, after R0.

## 6. Not in this design

Image and PDF input (the generator's phase 7), changes to the frozen sandbox, and any merge of the
synthetic rows into the Hub dataset.
