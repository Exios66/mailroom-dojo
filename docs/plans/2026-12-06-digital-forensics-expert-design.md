# The Digital Forensics Expert, a toggled expert: design and plan

**Status:** Draft, for the owner's review. Nothing is built; step DFE-1 is this document and its
record. (Steps are numbered DFE-1 to DFE-6: tracker #52 and the engine plan already use D-numbers.)
**Decision records:** [ADR-0028](../adr/0028-the-digital-forensics-expert-is-a-toggled-expert.md) (proposed)
**Builds on:** [the synthetic claims source design](2026-12-06-synthetic-claims-source-design.md) and [ADR-0027](../adr/0027-synthetic-claims-are-ground-truth-reported-by-source-corpus.md) (steps S1 to S11; S2's `document-roles.yaml`), pull request #106 (`score_run` and its document buckets), [ADR-0026](../adr/0026-label-tier-is-a-key-of-each-result.md), [ADR-0014](../adr/0014-no-patch-layer.md) (narrowed by ADR-0028, pending the owner), [ADR-0005](../adr/0005-schema-versions-and-read-time-upgrades.md)
**Trackers:** #21 (schemas, overlay, roles, prompts), #25 (labels: import, splits), #52 (Dojo: measures, scoring scope)
**Inputs:** `Exios66/ideal-claims-machine`, its stacked pull requests #10 to #16 (none merged; measured on the head `5026189`), in particular its `docs/handoff/adr-draft-digital-forensics-expert.md` (the source of ADR-0028) and `docs/handoff/mailroom-dojo-requirements.md` (items 9, 10 and 13).

## 1. What the generator writes for the DFE

All labelled by construction (ADR-0027: synthetic ground truth, reported by source corpus):

- **Attachment expectations** (`dfe.jsonl`): for each attachment of a claim file (one of its 20
  attachment kinds; not the claim form, the cover letter or the carrier's claim-level letters),
  its attachment kind, its key facts (verbatim, each with its span, `core` or
  `supporting`, and the claim field it bears on) and its forensic flags with a disposition.
- **Archive packages** (`packages.jsonl` there; called *archive packages* here, so as not to
  clash with ADR-0027's packages, `claim_submission` and `claim_file`): per claim file, the
  claim form as parent, its attachments nested, the cover letter (as the claimant's
  correspondence) and the carrier's documents (the determination letter, the adjuster's report,
  a reservation of rights letter) beside it, strays and foreign mail detached.
- **The `other` bin** (`other_bin.jsonl`): documents of class `other`, subclass `other_kind`
  (`invoice`, `receipt`, `account_statement`, `purchase_order`, `shipping_notice`, `marketing`,
  `newsletter`, `spam`, `phishing`, `blank_or_illegible`, `personal`, `other`), each with its
  expected triage action (`discard_spam`, `archive`, `reclaim`, `review`) and, for a reclaim, the
  class it belongs to; must-not-be-`other` hard positives and boundary pairs for the weak band.
- **Panning seeds and foreign mail**: `other` documents inside correspondence threads and inside
  claim envelopes, so the DFE's catch rate is scored both ways.
- **A templates catalog and primer** (`icm primer`), generated from the generator's template
  registry.

## 2. The toggle (ADR-0028, decision 2)

### 2.1 Files

Both files are proposals, built in step DFE-2 (section 7); neither exists yet.

- `config/clients/mailroom-dataset/experts.yaml`:

  ```yaml
  schema: mailroom-dojo/experts/v1
  experts:
    digital_forensics_expert:
      enabled: false
      owner: <the owner>
      reason: <why it is on or off>
  ```

- `config/clients/mailroom-dataset/experts/digital_forensics_expert.yaml`, the overlay: the
  `other` class's scoring entry (subclasses from the `other_kind` vocabulary, fields and
  vocabularies), its specialist, its role assignments (the `attachment` group of each class but
  `cover_letter`), the `other` class's role `other_document`, and the client `doc_classes`
  override entry for `other`. The labels quality gate reads role groups from the
  `DocumentRoles` it is given, loaded from `document-roles.yaml`, not from this overlay, so the
  shared reader (2.2) adds the overlay's role groups to those `DocumentRoles` when the expert is
  on; otherwise every `other_document` row would fail as `unknown_group_role`.

Neither file is an input the field evidence report pins, so adding them changes no lineage. The
two threshold entries of section 6 are not in the overlay: every number lives in the threshold
registry, so they change `config/thresholds.yaml` once (2.3).

### 2.2 Loading

- `mailroom_dojo.profile.load_scoring_profile(path, experts=…)` composes the overlay only when
  the expert is enabled; the default reads the client's `experts.yaml`. With every expert off the
  loaded profile is equal to today's (same hash), and so is the classifier's label set.
- The overlay is refused if it redefines a shipped class or leaves `other` anywhere but last in
  `match_order` (the classifier matches `\bother\b`, so an earlier `other` would take any
  document that uses the word). The class is named `other` on purpose: it is the name the
  residual token (`unknown_label`) already gives such documents. Its subclass list follows the
  profile's convention: `correspondence` lists `other` among its subclass tokens (and its intent
  vocabulary lists `other` too), and an unknown value folds onto it, so "anything else" and
  "unknown" score alike. The `other` class does the same with its `other_kind` value `other`;
  telling the two apart is not asked of any class today.
- `mailroom_labels.profile` composes the same overlay for the labels profile, so a label set with
  `other` rows passes the quality gate only when the expert is on. With it off, `other` is not in
  the composed profile, and `load_label_set` checks every row before `score_run` scopes anything,
  so the gate itself must hold those rows back or they fail as `unknown_class`: given the expert
  state, the gate reports a document of a class that only a disabled overlay defines as
  `held_back_expert_off` (info, not an error), leaves its labels out of the resolved set and lists
  its id on the label set; a class no overlay defines is still `unknown_class`. Those are the
  documents `score_run` puts out of scope (2.3). The labels package imports only `record` and the
  Dojo imports `labels` (`AGENTS.md`, section 3), so the one reader of `experts.yaml` and the
  overlay lives in `mailroom_labels`, and the Dojo's `scope()` uses it: both decide scope from
  the same file through the same code.
- `ScoringProfile.scope(doc_class, group_role, agent)` returns `in`, or `out` with a reason such
  as `expert_off:digital_forensics_expert`. The agent argument says whose rows are asked about, so
  one attachment is in scope for the insurance claims specialist's rows and out of scope for the
  DFE's while the expert is off. This "out of scope" is the toggle's; it is not the review cause
  family `out_of_scope` (`review_cause_families.yaml`), which is a document the pipeline cannot
  handle at all.

### 2.3 What the toggle changes in a run (with pull request #106)

`score_run` puts every document of a run in exactly one bucket, and the buckets must add up to
the run's documents. Step DFE-6 adds one bucket, **`out_of_scope_expert_off`**, filled by
`scope()` (with the label set's held-back ids, 2.2) right after the contract gate and before any
label is looked up: before
`expected_values` (which raises for a class the profile does not have) and before the unverified
check. With the DFE off:

- an `other`-class document goes to that bucket: never scored, never in a denominator;
- an attachment stays in scope and is scored exactly as ADR-0027 rules (class `insurance_claim`,
  the claim's subclass, extraction against the subclass schema with its absences labelled);
- no DFE row is computed.

With it on, the `other` documents are scored and the DFE's rows (section 4) are added. The
toggle state joins the provenance a scorecard hashes, and is a key of each result beside the
tier slice and the source corpus (S6); a comparison across toggle states is refused.

**What changes once, whatever the toggle.** With the expert off, a run counts and scores the
same documents with the same values; but three things a result records change once while the
DFE is built, each with a score changelog entry:

| Step | Changes | Why |
|:--|:--|:--|
| DFE-2 | `config/thresholds.yaml` gains the two `policy.dfe.*` entries | a fit records the registry's hash, so the next fit names a new one |
| DFE-3 | the metric table's version and hash | the expert's rows are added (as `toggled`, section 4) |
| DFE-6 | `DOCUMENT_BUCKETS` gains `out_of_scope_expert_off`; the provenance gains the toggle state; `SCORECARD_FORMAT` goes from 1 to 2 | a format 1 scorecard reads as every expert off (ADR-0005), so it compares with a format 2 one made with every expert off |

### 2.4 ADR-0014's G5, narrowed

ADR-0014's G5 asks every toggle for an owner, a test and an expiry (the engine plan's G5: any
policy or run-spec key that switches behaviour on or off). ADR-0028 narrows it for this switch,
pending the owner (question 1): the switch is the client's scope, as its class list is, not an
experiment that ends in promotion or removal, so it has no expiry and does not count against
`max_experimental`. It keeps the owner (each entry names one and a reason) and the test (both
states run).

## 3. Document roles: what the generator emits beyond `document-roles.yaml`

S2 lists, for `insurance_claim`, four claim-level roles, six attachment roles and two package
roles, and for `correspondence` the Hub's one role. Measured on the generator's current output
(its pull requests #10 to #16 at `5026189`, the sets its `scripts/check.sh` writes), it emits
more, and each would be an `unknown_group_role` error:

| Class | Roles emitted that the file does not list | Proposal |
|:--|:--|:--|
| `insurance_claim` | `attorney_letter`, `beneficiary_form`, `contents_inventory`, `death_certificate`, `declarations_page`, `demand_letter`, `fire_report`, `incident_report`, `photos`, `physician_report`, `recorded_statement`, `summons_complaint`, `sworn_proof_of_loss`, `travel_itinerary`, `wage_statement` | `attachment` (they value only what they print), in DFE-2 |
| `insurance_claim` | `claim_note` (a terse claim note, a must-not-be-`other` hard positive) | `claim_level`, in DFE-2 |
| `correspondence` | the subclass token (`email`, `memo`, `letter`, …, and `dunning_letter`) | the generator changes: a thread member carries the Hub's role `correspondence`, its kind stays in `doc_kind` (the generator's stack 18, planned) |
| `other` | `other_document` | listed in the DFE overlay (it exists only when the expert is on); the shared reader adds it to the `DocumentRoles` the gate reads (2.1) |

The `insurance_claim` additions are client configuration (ADR-0027, ruling 3), not code, and do
not change what any existing row reads: no committed snapshot carries those roles.

`cover_letter` is in the file's `attachment` group, but the generator writes no DFE expectation
for it (it is not one of the 20 attachment kinds) and files it beside the claim form in the
archive package. The DFE's triage set is therefore the `attachment` group less `cover_letter`,
and a cover letter's archive place is "beside the parent" (question 5).

## 4. Measures (step DFE-3)

- A new agent status in the metric table, **`toggled`**: its rows exist and appear in default
  views only when the expert is on, so the live roster (16 agents) and the frozen agent families
  do not change. Today's `default_view(agent)` and `view_measures()` read static views with no
  expert state, so DFE-3 gives them the toggle state (every expert off by default, which leaves
  today's views unchanged) and leaves a `toggled` agent's rows out when its expert is off.
- `digital_forensics_expert` joins the roster as `toggled`, with design rows read by a new reader,
  `forensics_report`: attachment kind accuracy, key fact F1, forensic flag F1, archive package
  structure accuracy, `other` triage action accuracy, reclaim accuracy, panning catch rate and
  false alarm rate (counted as the intake disagreement report counts), and backup triage action
  accuracy (the core specialists' own rows; the bin's scores stay the DFE's).
- The weak band's calibration reads the `other` rate on must-not-be-`other` documents and `other`
  recall on must-be-`other` documents, within `ambiguous_band`, on the calibration set only.

## 5. Schemas, prompts, data and splits

- **Schemas (step DFE-4, with S4).** `other` and the attachment triage schema are admitted from the
  generator's evidence by `derive_schemas.py` in S4's schema round, the round that re-versions
  every lineage anyway, so the cascade runs once. S4's rule holds for the DFE too: class-core
  evidence counts `claim_level` documents; attachments are counted in rows of their own.
- **Prompts (DFE-4, with S7).** Generated per ADR-0018 and ADR-0019 once the lineages exist; the
  generator's templates catalog feeds the attachment kinds' cue lines.
- **Data (step DFE-5, with S3, S5 and S10).** The generator's corpus enters as S3's synthetic
  Hub snapshot (`hub/v2`: `source_corpus`, `group_role`, `matter_id`), its archive packages and
  DFE expectations as a layer beside it, and S10's supplement draw takes `other` and
  correspondence matters as well as claims. Packages stay a separate revision (ADR-0027).
  **No `other`-class row is imported before DFE-2 and DFE-6:** until the overlay exists the
  labels gate refuses it as `unknown_class`, and until `score_run` has the out-of-scope bucket
  it cannot place one (it has no expected values for a class the profile lacks). The claims and
  correspondence of the generator's corpus can be imported before; its `other` matters wait.
- **Splits (DFE-5, with S5).** S5 draws by matter with a fixed seed. The generator's own sets
  (`icm-v1`) also reserve whole document kinds, layouts and a handwriting hand for its held-out
  set, which a random draw would mix into calibration (question 2).

## 6. Runtime (engine plan steps E2, E6b, E6d and E9)

Live routing by role, the idle rotation (the DFE pans after `policy.dfe.idle_pan_minutes`, the
core specialists triage after `policy.dfe.backup_triage_idle_minutes`, both owner-set threshold
entries that DFE-2 adds to `config/thresholds.yaml`) and archive nesting are contracts here;
their code waits for the engine
(`docs/plans/2026-12-02-engine-plan.md`: the policy and its entries in E2, the specialists in E6b,
the archivist in E6d, the queue that knows a worker is idle in E9). Until a record
version bump is designed, the nesting travels in the event payload.

## 7. Plan

| Step | What | Tracker | Depends on | State |
|:--|:--|:--|:--|:--|
| DFE-1 | ADR-0028 and this design | #21 | S2 (#105) | **Built** (#109, on `main` since v0.1.0) |
| DFE-2 | `experts.yaml`, the overlay, the shared reader, the two `policy.dfe.*` threshold entries, `load_scoring_profile(experts=)`, `scope()`, the labels profile's composition, the overlay's role groups in the gate's `DocumentRoles`, the gate holding back a disabled overlay's class (`held_back_expert_off`), the role additions of section 3; tests that with the expert off the loaded profiles and label set are equal to today's and that both states run | #21 | DFE-1, S2 | not started |
| DFE-3 | The `toggled` status, the roster entry, the design rows and their reader; the toggle state in `default_view` and `view_measures`; the metric table version, its fixtures and a score changelog entry | #52 | DFE-1 | not started |
| DFE-4 | `other` and attachment triage schemas, lineages and prompts | #21 | S4, S7, DFE-2 | not started |
| DFE-5 | The generator's corpus imported (documents, archive packages, DFE expectations); splits. Its `other` matters only after DFE-2 and DFE-6 | #25 | S3, S5, S10; DFE-2 and DFE-6 for `other` | not started |
| DFE-6 | `score_run` applies `scope()` and the `out_of_scope_expert_off` bucket; the toggle state as a result key; `SCORECARD_FORMAT` 2 | #52 | #106, S6, DFE-2 | not started |

On the generator's side (`ideal-claims-machine`, planned as its stack 18): its correspondence
carries the role `correspondence`, and its handoff's item 6 lists the role additions of
section 3.

## 8. Open questions for the owner

1. Is the expert's switch the client's scope (section 2.4), or an ADR-0014 toggle with an expiry?
2. Does S5 keep the generator's held-out isolation (draw within its sets), or draw its own split
   over the generator's matters and lose the held-out-only kinds?
3. May the `other` class's core admit fields on synthetic evidence alone (the synthetic claims
   design's question 2, asked here for a class with no Hub documents at all)?
4. The fifteen attachment roles of section 3: one `attachment` group, or do some (a sworn proof of
   loss, a declarations page) speak for the claim and belong in `claim_level`?
5. The cover letter: outside the DFE's triage (section 3, as the generator writes it), or a
   triage row of its own with a new attachment kind?
