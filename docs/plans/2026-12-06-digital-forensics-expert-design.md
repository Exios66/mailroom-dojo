# The Digital Forensics Expert, a toggled expert: design and plan

**Status:** Draft, for the owner's review. Nothing is built; step D1 is this document and its
record.
**Decision record:** [ADR-0028](../adr/0028-the-digital-forensics-expert-is-a-toggled-expert.md) (proposed)
**Builds on:** [the synthetic claims source design](2026-12-06-synthetic-claims-source-design.md) and [ADR-0027](../adr/0027-synthetic-claims-are-ground-truth-reported-by-source-corpus.md) (steps S1 to S11; S2's `document-roles.yaml`), pull request #106 (`score_run` and its document buckets), [ADR-0026](../adr/0026-label-tier-is-a-key-of-each-result.md), [ADR-0014](../adr/0014-no-patch-layer.md)
**Trackers:** #21 (schemas, overlay, roles, prompts), #25 (labels: import, splits), #52 (Dojo: measures, scoring scope)
**Inputs:** `Exios66/ideal-claims-machine`, its stacked pull requests #10 to #17 (none merged), in particular its `docs/handoff/adr-draft-digital-forensics-expert.md` (the source of ADR-0028) and `docs/handoff/mailroom-dojo-requirements.md` (items 9, 10 and 13).

## 1. What the generator writes for the DFE

All labelled by construction (ADR-0027: synthetic ground truth, reported by source corpus):

- **Attachment expectations** (`dfe.jsonl`): for each claim-file document that is not the claim
  form, its attachment kind (20 kinds), its key facts (verbatim, each with its span, `core` or
  `supporting`, and the claim field it bears on) and its forensic flags with a disposition.
- **Archive packages** (`packages.jsonl` there; called *archive packages* here, so as not to
  clash with ADR-0027's packages, `claim_submission` and `claim_file`): per claim file, the
  claim-level document as parent, its attachments nested, carrier documents beside them, strays
  and foreign mail detached.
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
  vocabularies), its specialist, its role assignments (the `attachment` group of each class), and
  the client `doc_classes` override entry for `other`.

Neither file is an input the field evidence report pins, so adding them changes no lineage.

### 2.2 Loading

- `mailroom_dojo.profile.load_scoring_profile(path, experts=…)` composes the overlay only when
  the expert is enabled; the default reads the client's `experts.yaml`. With every expert off the
  loaded profile is equal to today's (same hash), and so is the classifier's label set.
- The overlay is refused if it redefines a shipped class, names the residual token
  (`unknown_label`) as a class or subclass, or leaves `other` anywhere but last in
  `match_order` (the classifier matches `\bother\b`, so an earlier `other` would take any
  document that uses the word).
- `mailroom_labels.profile` composes the same overlay for the labels profile, so a label set with
  `other` rows passes the quality gate only when the expert is on; with it off those rows are
  out of scope (2.3), not `unknown_class` errors.
- `ScoringProfile.scope(doc_class, group_role)` returns `in`, or `out` with a reason such as
  `expert_off:digital_forensics_expert`. It is the one place that decides scope.

### 2.3 What the toggle changes in a run (with pull request #106)

`score_run` puts every document of a run in exactly one bucket, and the buckets must add up to
the run's documents. Step D6 adds one bucket, **`out_of_scope_expert_off`**, filled by `scope()`
before scoring. With the DFE off:

- an `other`-class document goes to that bucket: never scored, never in a denominator;
- an attachment stays in scope and is scored exactly as ADR-0027 rules (class `insurance_claim`,
  the claim's subclass, extraction against the subclass schema with its absences labelled);
- no DFE row is computed.

With it on, the `other` documents are scored and the DFE's rows (section 4) are added. The
toggle state joins the provenance a scorecard hashes, and is a key of each result beside the
tier slice and the source corpus (S6); a comparison across toggle states is refused.

### 2.4 Why not an ADR-0014 experiment toggle

G5 to G7 govern a behaviour an experiment wants: it expires into promotion or removal and counts
against `max_experimental`. The expert's switch is the client's scope, as its class list is, and
does not expire. It keeps G5's owner and test (each entry names an owner and a reason; a test runs
both states); the owner may rule otherwise (question 1).

## 3. Document roles: what the generator emits beyond `document-roles.yaml`

S2 lists, for `insurance_claim`, four claim-level roles, six attachment roles and two package
roles, and for `correspondence` the Hub's one role. Measured on the generator's current output
(its pull requests #10 to #17, `scripts/check.sh` sets), it emits more, and each would be an
`unknown_group_role` error:

| Class | Roles emitted that the file does not list | Proposal |
|:--|:--|:--|
| `insurance_claim` | `attorney_letter`, `beneficiary_form`, `contents_inventory`, `death_certificate`, `declarations_page`, `demand_letter`, `fire_report`, `incident_report`, `photos`, `physician_report`, `recorded_statement`, `summons_complaint`, `sworn_proof_of_loss`, `travel_itinerary`, `wage_statement` | `attachment` (they value only what they print), in D2 |
| `insurance_claim` | `claim_note` (a terse claim note, a must-not-be-`other` hard positive) | `claim_level`, in D2 |
| `correspondence` | the subclass token (`email`, `memo`, `letter`, …, and `dunning_letter`) | the generator changes: a thread member carries the Hub's role `correspondence`, its kind stays in `doc_kind` (the generator's stack 18) |
| `other` | `other_document` | listed in the DFE overlay (it exists only when the expert is on) |

The `insurance_claim` additions are client configuration (ADR-0027, ruling 3), not code, and do
not change what any existing row reads: no committed snapshot carries those roles.

## 4. Measures (step D3)

- A new agent status in the metric table, **`toggled`**: its rows exist and appear in default
  views only when the expert is on, so the live roster (16 agents) and the frozen agent families
  do not change.
- `digital_forensics_expert` joins the roster as `toggled`, with design rows read by a new reader,
  `forensics_report`: attachment kind accuracy, key fact F1, forensic flag F1, archive package
  structure accuracy, `other` triage action accuracy, reclaim accuracy, panning catch rate and
  false alarm rate (counted as the intake disagreement report counts), and backup triage action
  accuracy (the core specialists' own rows; the bin's scores stay the DFE's).
- The weak band's calibration reads the `other` rate on must-not-be-`other` documents and `other`
  recall on must-be-`other` documents, within `ambiguous_band`, on the calibration set only.

## 5. Schemas, prompts, data and splits

- **Schemas (step D4, with S4).** `other` and the attachment triage schema are admitted from the
  generator's evidence by `derive_schemas.py` in S4's schema round, the round that re-versions
  every lineage anyway, so the cascade runs once. S4's rule holds for the DFE too: class-core
  evidence counts `claim_level` documents; attachments are counted in rows of their own.
- **Prompts (D4, with S7).** Generated per ADR-0018 and ADR-0019 once the lineages exist; the
  generator's templates catalog feeds the attachment kinds' cue lines.
- **Data (step D5, with S3, S5 and S10).** The generator's corpus enters as S3's synthetic Hub
  snapshot (`hub/v2`: `source_corpus`, `group_role`, `matter_id`), its archive packages and DFE
  expectations as a layer beside it, and S10's supplement draw takes `other` and correspondence
  matters as well as claims. Packages stay a separate revision (ADR-0027).
- **Splits (D5, with S5).** S5 draws by matter with a fixed seed. The generator's own sets
  (`icm-v1`) also reserve whole document kinds, layouts and a handwriting hand for its held-out
  set, which a random draw would mix into calibration (question 2).

## 6. Runtime (engine plan steps E2, E6b, E6d and E9)

Live routing by role, the idle rotation (the DFE pans after `policy.dfe.idle_pan_minutes`, the
core specialists triage after `policy.dfe.backup_triage_idle_minutes`, both owner-set threshold
entries that D2 adds to `config/thresholds.yaml`) and archive nesting are contracts here; their code waits for the engine
(`docs/plans/2026-12-02-engine-plan.md`: the policy and its entries in E2, the specialists in E6b,
the archivist in E6d, the queue that knows a worker is idle in E9). Until a record
version bump is designed, the nesting travels in the event payload.

## 7. Plan

| Step | What | Tracker | Depends on | State |
|:--|:--|:--|:--|:--|
| D1 | ADR-0028 and this design | #21 | S2 (#105) | **This branch** |
| D2 | `experts.yaml`, the overlay, the two `policy.dfe.*` threshold entries, `load_scoring_profile(experts=)`, `scope()`, the labels profile's composition, the role additions of section 3; tests that the off state is byte-identical and both states run | #21 | D1, S2 | not started |
| D3 | The `toggled` status, the roster entry, the design rows and their reader; the metric table version, its fixtures and a score changelog entry | #52 | D1 | not started |
| D4 | `other` and attachment triage schemas, lineages and prompts | #21 | S4, S7 | not started |
| D5 | The generator's corpus imported (documents, archive packages, DFE expectations); splits | #25 | S3, S5, S10 | not started |
| D6 | `score_run` applies `scope()` and the `out_of_scope_expert_off` bucket; the toggle state as a result key | #52 | #106, S6, D2 | not started |

On the generator's side (`ideal-claims-machine`): its stack 18 aligns its roles with section 3,
and its handoff's item 6 is brought up to date with the 20 attachment kinds.

## 8. Open questions for the owner

1. Is the expert's switch the client's scope (section 2.4), or an ADR-0014 toggle with an expiry?
2. Does S5 keep the generator's held-out isolation (draw within its sets), or draw its own split
   over the generator's matters and lose the held-out-only kinds?
3. May the `other` class's core admit fields on synthetic evidence alone (the synthetic claims
   design's question 2, asked here for a class with no Hub documents at all)?
4. The fifteen attachment roles of section 3: one `attachment` group, or do some (a sworn proof of
   loss, a declarations page) speak for the claim and belong in `claim_level`?
