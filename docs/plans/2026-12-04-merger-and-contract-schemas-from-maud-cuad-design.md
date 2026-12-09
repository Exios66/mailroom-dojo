# Merger and contract schemas built from MAUD and CUAD: design

**Decision records:** [ADR-0010](../adr/0010-core-schema-per-class-and-derived-schema-per-subclass.md) (this design adds a family layer to it for contract and merger), [ADR-0011](../adr/0011-label-tiers-gold-ground-truth-silver.md), [ADR-0017](../adr/0017-transformed-labels-from-expert-label-sets.md) (the transform layer, written with the plan's Task 1).

Status: **approved by the owner (2026-12-04)**, after a builder check. The owner chose the
approach (section 1, a transformed label snapshot) first, then approved the design as written,
including the calls then listed in its last section.

**Changed after approval (2026-12-04), then answered by the owner.** The pre-PR reviews found that
the approved text contradicted its own rules in places, so five changes were made after the
approval and put to the owner: (1) `per_share_cash_amount` stays in the merger core and the stock
family excludes it; (2) `exchange_ratio` is a stock and mixed family candidate; (3) the place of
the heuristic rank; (4) an annotated CUAD contract with no span for a field is a documented
absence, and that absence outranks silver values; (5) only `yes` counts toward the enough-truth
bars for presence fields. The owner's answers (2026-12-04): (4) confirmed; on (2), a new scorer is
added wherever a field needs one, so `exchange_ratio` gets a `ratio` scorer and
`matching_right_period` an `ordinal` one (section 5a); on (3), the rank is evaluated before it is
fixed, and until then the heuristic rank is the lowest (section 1e); on (5), the family and
subclass derivation is calibrated to the number of subclasses (section 2), with yes-only counting
kept as part of it. On (1), the owner chose the other way: `per_share_cash_amount` leaves the core
and is a provisional add of the cash and mixed families (section 3b), since the core holds only
what the large majority of a class shares. The owner also asked that every subclass add be
validated and justified before it enters (section 2, "What each level must show"). Everything else
changed since approval is a correction of counts or wording.

**Amended 2026-12-08 (owner ruling).** The `matching_right_period` exact term `none` is renamed
`no_matching_right` (section 5a): `none` is a null word, so a label holding it was skipped as
empty before any scorer ran. The build plan's Task 2 and the Dojo's
`MATCHING_RIGHT_PERIOD_EXACT_TERMS` follow; the scale and its credits are unchanged.

It extends
`2026-12-03-core-extraction-schema-design.md` and `2026-12-03-gold-gate-and-subclass-schemas-design.md`
and, where it differs from them for `contract` and `merger_agreement`, amends them
(see "What this changes in approved documents"). Every number below is provisional and becomes an
entry in `config/thresholds.yaml` under the threshold method. A new decision record, written with
the first build step, records the transform layer: ADR-0017, the next number free across branches
(0013 and 0014 are taken by the engine ADRs in pull request #16, and 0015 and 0016 are reserved for
its archive design; not verifiable from this branch).

## Intent and why

The owner wants new, bare-bones entity extraction schemas for merger agreements and for
contracts, each with subclass families, that:

1. use the expert MAUD (mergers) and CUAD (contracts) labels as the **gold reference** they are
   built and scored from;
2. are **their own schemas**: the specialist is never asked to answer MAUD's question format or
   to return the exact clause text CUAD asks for;
3. can be **scored with the help of those labels while staying independent of them**: a scored
   value can be traced back to the exact MAUD answer or CUAD annotation it was derived from, and
   a later truth source (the gold gate) can replace them without changing the schema;
4. follow the **family of features** approach for subclasses: the class core holds what every
   subclass shares; a family of related subclasses shares a few further fields that set it apart
   from the other subclasses; a subclass may add its own nuance on top.

Why now: in the committed labels, MAUD and CUAD are the **only** expert labels for these two
classes. Every other merger and contract label is silver (model-made). Under the evidence rules
(`evidence-rules.yaml`, rule `unconfirmed_by_truth`) no merger or contract field passes today
(`docs/reports/labels/field-evidence-2026-12-03.md`), so both cores would be wholly provisional.
Turning the expert answers into labels for simple fields is what lets these cores rest on
ground truth.

## What the committed labels hold (survey, 2026-12-04)

Method: one read-only script over `labels/hub-ccd040f6/documents.jsonl` (Hub revision
`ccd040f6`), `labels/near-gold-2026-11-30-r3/` and the runbook-v2 split assignments. The builder
re-derives every number with a committed script (section 8); none of these numbers is a gate
result.

**CUAD (contract, 600 documents, 26 raw subclass spellings, 25 canonical subclasses):**

- 509 contracts carry CUAD answers for all 41 categories. **91 carry none at all** (Supply 29,
  Consulting 27, IP 18, License 10, Service 6, Affiliate 1; dev 37, heldout 45, calibration 9).
  They are not CUAD contracts. For them "no annotation" must mean **unlabelled**, never "clause
  absent".
- On the 509, five categories are near-universal: Document Name 509 (100%), Parties 508 (100%),
  Agreement Date 469 (92%), Governing Law 436 (86%), Expiration Date 412 (81%). Effective Date is
  76% and Anti-Assignment 73%.
- The other categories vary strongly by subclass (section 4 has the family numbers).
- A value can be parsed from a span for some categories. Agreement Date: 358 of 469 spans yield
  exactly one date with a simple parser. Governing Law: 374 of 436 yield exactly one
  jurisdiction from a gazetteer. Document Name: 498 of 509 have one distinct name. Parties spans
  mix legal names and defined terms (212 documents have five or more spans).
- Where both exist, the silver near-gold `agreement_date` agrees with the CUAD-derived date in
  55 of 60 documents.

**MAUD (merger_agreement, 152 documents):**

- The Hub stores **22 deal points**, one closed-choice answer each (between 11 and 20 per
  document), not MAUD's full question list. There are no party names, dates or amounts.
- The merger **subclass is MAUD's Type of Consideration**: all_cash 57, all_stock 24,
  mixed_cash_stock 13, mixed_cash_stock_election 1. The 57 `other` documents are the deals where
  that question has no answer (dev 20, heldout 20, calibration 17), not deals with an unusual
  consideration.
- Some deal points mix two of MAUD's sub-questions under one key: the stored answer is sometimes
  a bare `Yes` or `No` from a different sub-question than the deal point's answer list (for
  example 76 of 139 Superior Offer answers, 98 of 139 Knowledge answers). Without the
  sub-question's text these answers cannot be turned into a value.
- The consideration type fixes which price fields exist, and the silver near-gold labels agree:
  `per_share_cash_amount` is valued in 11 of 11 all_cash and 0 of 12 all_stock documents;
  `exchange_ratio` in 7 of 7 all_stock and 0 of 20 all_cash.

## Goals

1. A **transform layer**: versioned, hashed rules that turn MAUD answers and CUAD annotations
   into labels for the new simple fields, written as a new committed label snapshot in which
   every cell carries a trace to its source.
2. A **merger schema v1**: a bare-bones core, consideration families, and subclass schemas.
3. A **contract schema v1**: a bare-bones core shared by all subclasses, evidence-derived
   families of subclasses with shared clause features, and at most one subclass nuance each.
4. **Scoring with a trace**: the Dojo scores these fields like any other. Each score row can be
   followed to the transformed label, the rule that made it and the expert answer behind it.
   Measures state whether they rest on transformed labels.
5. The cases a rule cannot settle (ambiguous answers, unparsed spans, party names) go to the gold
   gate as candidates, so nothing is silently dropped.

## Non-goals

- Asking any specialist MAUD's questions or for CUAD clause text. The MAUD question track stays
  its own track, as the approved design says.
- Changing the Dojo's existing field scorers. New fields use the existing types (`name`, `date`,
  `money`, `label`, `entity_list:name`) where those score them correctly, and get a new scorer
  where they do not (section 5a; owner, 2026-12-04).
- New labeling. Gate rounds over the candidate cells are separate work with their own go-ahead.
- Re-importing MAUD or CUAD from outside the workspace. Everything in v1 reads the committed Hub
  snapshot. Recovering the mixed MAUD sub-questions from the public MAUD release is a follow-up
  (section 9).
- Changing `local-mailroom-sandbox` or the older Dojo.

## Anti-goals (a failure even if it works)

- A schema field that names MAUD or CUAD, or whose meaning only makes sense in their format.
- A transformed label with no trace, or one that cannot be rebuilt byte for byte from the Hub
  snapshot and the transform file.
- An unannotated contract read as "every clause absent", or an unanswered MAUD deal point read as
  "no".
- A heuristic transform (a parsed party name, a guessed jurisdiction) counted as ground truth.
- A family whose fields do not actually separate it from the other subclasses, or a family made
  by hand with no recorded evidence.
- A near-constant feature ("answer no and win"): every field still passes the evidence rules
  within the scope where it is asked.

## Constraints

- `CLAUDE.md` hard rules: tuning is configuration (`config/`, `labels/`), versioned and hashed;
  committed snapshots are never edited (every import is a new snapshot through the labels
  package's importers); labels never import the Dojo; no provider or model is named in a schema,
  rule or policy; no real model call in tests; reports under `docs/reports/` are written by
  scripts; public repository, so reports carry tokens, counts and hashes, never document text.
- MAUD and CUAD values the Hub already publishes may appear in snapshots. A trace carries span
  offsets and hashes, never span text.
- The G2 schema lineage work (`schema-selection.yaml`, `derive_schemas.py`, on its own branch)
  owns the lineage format. This design adds a family layer to it and replaces its merger and
  contract placeholders through a selection edit and a re-derivation, never a hand edit.
- Owner ruling of 2026-12-04: a core field that fails only `unconfirmed_by_truth` enters as
  `provisional`.
- Files named here that do not exist yet: `schema-selection.yaml`, `derive_schemas.py` and the
  `extraction-schema/<class>/` lineage files come from the G2 lineage work (not yet merged);
  `contracts.yaml` from G5 (not yet merged); `config/thresholds.yaml` from the threshold method
  plan (not started). The transform files, the transformed snapshot, the ledger, the family files
  and `maud_cuad_evidence.py` are new files this design proposes.

## Approaches considered

| Approach | Trade-off | Outcome |
|:--|:--|:--|
| **A. Transformed label snapshot** | A transform file and a new snapshot kind to build. The schema stays independent; every field gets confirmed truth now; every cell is traceable; the gate can later replace any cell | **Chosen by the owner, 2026-12-04** |
| B. Match raw answers at score time | Nothing new stored, but the new fields' scoring would read CUAD spans and MAUD answers directly (as the old schema's clause-presence measure does), tying the new schema to the old formats; no gate route | Rejected |
| C. Hints for the gold gate only | Most independent, but no field is confirmed until gate rounds run, and those need a go-ahead | Rejected; it survives as the route for cells a rule cannot settle (section 1d) |

## Design

### 1. The transform layer

**1a. Transform files.** One file per source, in the client config:
`config/clients/mailroom-dataset/label-transforms/maud.v1.yaml` and `cuad.v1.yaml`. Each entry
names a target field, its source and one rule:

```yaml
schema: mailroom-labels/label-transform/v1
source: {snapshot_kind: hub, field: maud_clause_labels}
fields:
  no_shop_standard:
    from: {deal_point: "No-Shop"}
    rule: map
    grade: exact
    map: {"Strict liability": strict_liability, "Reasonable standard": reasonable_standard}
    unmapped: unresolved_ambiguous      # bare Yes/No from another sub-question
```

Rule kinds: `map` (a closed answer map to a closed vocabulary), `presence` (a CUAD category's
annotation becomes `yes` or `no`), `parse_date`, `parse_jurisdiction`, `single_span_name` and
`span_candidates` (party names). Every rule has a **grade**:

- `exact`: the output follows from the expert label with no judgement. That means a closed map
  of a MAUD answer; a CUAD presence flag; a date span whose whole text, apart from punctuation, is
  one date; a governing-law span that names exactly one jurisdiction from the gazetteer, and
  names it after "laws of"; a document-name span set with one distinct text. Its cells are tier
  **ground truth**.
- `heuristic`: anything else a parser produces: a party name cut out of a span with defined
  terms, a date inside a longer clause, a jurisdiction in a clause that names more than one
  place. Its cells are tier **silver** and are gate candidates.

With these definitions the survey's scratch parser finds, for agreement date, 347 exact, 11
heuristic and 111 unresolved (no date parses; this includes placeholder spans such as a bracketed
blank, which never become a value); for governing law, 315 exact, 80 heuristic and 41 unresolved;
for effective date, 193 exact, 84 heuristic and 112 unresolved; and 498 exact document names. The
committed parser re-derives these counts. Exact cells still enter the gold gate's audit sample (section 7), so the
error rate of the exact rules is measured, not assumed.

**1b. Outcomes.** Each (document, field) the transform considers gets exactly one outcome:
`transformed_exact`, `transformed_heuristic`, `unresolved_ambiguous` (a bare Yes or No that
belongs to another sub-question), `unresolved_parse` (the span did not parse), or
`unlabelled_source` (the source has no annotation: the 91 non-CUAD contracts, an unanswered MAUD
deal point). Only the first two write a label. CUAD annotates every category exhaustively, so an
annotated contract with no span for a parse field (40 without an agreement date, 73 without
governing law, 1 without parties) gets `transformed_exact` with presence `schema_documented_absence`,
exactly as a presence flag gets `no`.

**1c. The transformed snapshot.** A new labels importer, `import-transformed`, reads the committed
Hub snapshot and the transform files and writes a new snapshot of kind `transformed`
(`labels/transformed-<hub-snapshot>-t<hash, 8 chars>/`, the hash taken over the hashes of every
file that decides the bytes, in a fixed order: the MAUD and CUAD transform files, then the
jurisdiction gazetteer; layer schema `mailroom-labels/transformed/v1`), with the Hub snapshot's
manifest hash and those file hashes in its manifest. Each row carries:

```json
{"doc_id": "DOC-…", "field": "agreement_date", "value": "2010-01-01", "presence": "populated",
 "status": "transformed_exact", "tier": "ground_truth",
 "trace": {"hub_snapshot": "hub-ccd040f6", "hub_manifest_hash": "9b4eec64…",
           "source_field": "cuad_clause_labels", "source_key": "Agreement Date",
           "spans": [{"start": 109, "chars": 15, "sha256": "…"}],
           "rule": "cuad.v1#agreement_date", "grade": "exact", "transform_hash": "…"}}
```

For MAUD the trace names the deal point, `label_idx` and the sha256 of the stored answer. The
importer is deterministic: running it again on the same inputs gives the same bytes, and a test
proves it. That is how anyone verifies a transformed label: rebuild it.

**1d. Where uncertain cells go.** Heuristic and unresolved cells are listed in a script-written
transform ledger (`docs/reports/labels/transform-ledger-<date>.json` and `.md`, counts and tokens
only). The gold gate takes the heuristic cells as candidates, like rc.19 cells. A person's
decision makes them gold; until then they are silver.

**1e. Tier and rank.** A tier is a fixed mapping from status word to tier (ADR-0011,
`tiers` in the client profile), so the two grades are two new status words, not one kind with a
tier per row: `transformed_exact` maps to `ground_truth` and `transformed_heuristic` to `silver`.
(The names avoid the existing `interim:derived` rank and leave the existing `basis` meanings
alone.) Every copy of the closed status, rank and layer lists changes with them, in one step,
with an ADR, as the `staged` change did: `StatusWord`, `RANK_STATUS`, `Layer` and `SnapshotKind`
in `mailroom_labels.models` (a new `transformed` kind); the profile's `scorable_statuses`
(`SCORABLE_STATUSES` in `build_profile.py`), without which the resolver never scores a
transformed label; in `mailroom_labels.layers`, a
`SNAPSHOT_SCHEMA` entry for the kind and its own branch in `read_layer` (today an unknown kind
falls through to the review reader); the lock-hashed `label_statuses`
dictionary and the glossary's label-status entry in `packages/dictionaries`; and the Dojo's
`LABEL_STATUS_WORDS` (`measures/measure.py`), its labels-interface docstring and its README's
list of layer kinds. Existing tests pin these copies to each other
(`packages/labels/tests/test_status_copies.py`, `packages/dojo/tests/test_measure.py`). The
precedence gains two ranks. `transformed:exact` sits just above `staged` (an expert answer
outranks the rc.19 vote on the same cell) and below `interim:correction`. Gold gate decisions stay
on top. The Hub has no value for any of the new fields, so nothing published is overridden.

**Where the heuristic rank goes is evaluated, not assumed** (owner, 2026-12-04). Until the
evaluation is done, `transformed:heuristic` is the lowest rank, below `near_gold`: it fills cells
no other layer has and changes no existing silver value. The candidate higher place is just below
`hub`, above `review:near_gold`, the interim fills and near-gold; there, on contract cells,
near-gold values (agreement_date 147 populated, parties 65, document_name 49, governing_law 28)
would give way to the transform where both exist. The evidence report (section 8) carries the
evaluation, from committed labels only:

- **Accuracy on known cells.** On every cell where an exact rule fired, the field's heuristic rule
  also runs on the same spans, and both the heuristic value and the existing silver value
  (near-gold or an interim fill) are compared with the exact label. Per field: the cell count,
  each source's agreement and its 95% Wilson interval.
- **Disagreement on heuristic cells.** On cells that are heuristic only, the report counts where
  the silver value agrees and where it differs. The differences are listed as gate candidates,
  since only a gate decision settles which side was right.
- **The rule put to the owner.** Move the heuristic rank up only if, on every field with at least
  30 known cells, the heuristic agreement is at least the silver agreement, and it is higher over
  all fields. The report states the limit: exact cells are the easier ones, so the first measure
  overstates the heuristic's accuracy on heuristic-only cells until gate decisions on the listed
  differences exist. The owner decides the move; it changes the rank list and gets its own ADR
  entry.

Wherever the heuristic rank sits, the ledger lists every difference between the transform and the
silver layers. Absences follow the exact rank (confirmed by the owner, 2026-12-04):
unlike a Hub absence, which ranks low (`hub:absent`), a CUAD absence is an exhaustive expert
annotation, so a `transformed_exact` absence outranks a populated silver value. Today that touches
4 cells (near-gold `agreement_date` populated where CUAD has no Agreement Date span); the ledger
lists them as gate priorities. One layer outranks both new
ranks: 32 interim `parties` corrections already made from CUAD party spans
(`interim-2026-11-01`, rank `interim:correction`). They keep their rank; the ledger lists where
they differ from the transform.

**Which subclass.** Family membership and the subclass schema follow the **resolved** subclass
(the Hub's, with the reviewed subclass corrections applied), as the gold gate design does for the
harvest. The MAUD presence rules follow MAUD's own consideration answer. Today the corrections
move 9 contracts from ip to consulting (all among the 91 without CUAD answers, so no CUAD
count changes, but consulting's bars now scale to its 47 documents, a bar of 15) and 2
mergers from `other` to all_cash and mixed_cash_stock; those 2 get their family's schema and no
presence rows.

**1f. Independence.** Schema fields, contracts and prompts never mention MAUD or CUAD. The
transform points one way, from the source to the schema field. Replacing the source (a gate
round, or a better MAUD import) changes labels, never the schema.

### 2. The family layer in the schema lineages

The approved lineage design has a class core and subclass schemas, with at most one subclass add
(`subclass_max_adds: 1`). Families need a level between them:

- **Family file**: `extraction-schema/<class>/families/<family>.v<N>.yaml`, with
  `base: <class>/core@v<N>#<hash>`, its member subclasses, `add` (the family's shared fields, each
  with type, reason and evidence) and `exclude`.
- **Subclass file**: unchanged in shape. Its base becomes its family
  (`base: <class>/families/<family>@v<N>#<hash>`). Its own `add` keeps the one-field cap.
- **Effective schema**: core, minus excludes, plus family adds, plus subclass adds, in that order.
- **Membership** is recorded in the selection input with the evidence for it (section 4b). A
  subclass belongs to exactly one family. A subclass with no family uses the core as its base, as
  today.
- **Family derivation rules** (provisional policy entries): a family feature must pass the
  evidence rules at family scope (the subclass bars, scaled to the family's documents); its
  family share must exceed the share in all other subclasses by at least
  `family_min_share_gap` (0.15) with a lift of at least `family_min_lift` (1.5); it must reach
  `family_member_min_share` (0.30) in at least half of the member subclasses with three or more
  documents (it unites the family); at most `family_max_adds` (3) in v1, ranked by member
  coverage and then by lift times share. A family add needs a field contract, like a subclass add.
- "Family" here is a group of subclasses. It is not the `cuad_family` vocabulary, which despite
  its name lists the 25 contract subclasses themselves (plus `other`).
- **How a presence field counts.** For a `clause_presence` field, `valued` in the enough-truth
  bars counts `yes` labels only; a `no` is still a label (it counts as labelled and in the
  dominant share). Without this every annotated contract would count as valued and the bars would
  mean nothing. Today's evidence code counts any populated value (`mailroom_labels.evidence`), so
  the rule set gains a per-vocabulary setting for it and the evidence code reads that setting
  when it counts `valued`; both change in one build step, with a test that a `no` is not
  counted.

**Calibrated to the number of subclasses** (owner, 2026-12-04). The aim is one core that unites
every contract, families that carry what groups of subclasses share, and a subclass add only for
a granular difference the evidence shows, never one schema per subclass. So the derivation
thresholds (`family_min_share_gap`, `family_min_lift`, `family_member_min_share`, the
half-of-members rule, `family_max_adds` and `subclass_max_adds`) are calibrated, not fixed:

- `derive_schemas.py` runs a small sweep around the values above. For each setting it reports how
  many distinct effective schemas result, how many subclasses need an add of their own, which
  family adds survive, and how stable each add is: the share of 200 bootstrap resamples of
  documents (drawn within each subclass) that select it.
- The chosen setting is the one with the fewest distinct effective schemas that keeps every add
  selected in at least 80% of the resamples; an add below 80% stays a candidate. The sweep and the
  choice go into the evidence report, and the chosen values into the policy entries.
- The bars scale to each subclass's documents, so a small subclass (non_compete_no_solicit has 3
  documents in the Hub snapshot) cannot earn an add of its own and uses its family's schema.
- The calibration re-runs whenever the subclass list or the labels change (a gate round, a
  subclass correction, the consideration labeling of the `other` mergers).

**What each level must show** (owner, 2026-12-04). The core holds only fields that the large
majority of a class's documents share. A field that only some subclasses have goes to the family
it unites. A subclass add is the exception, and passing the bars is not enough for one. Each
subclass add must also:

1. hold up in the calibration (selected in at least 80% of the resamples);
2. replicate outside the documents that chose it: its share and lift, measured on the held-out
   split alone, still pass the family gap and lift rules;
3. not be better placed in the family: it fails the family rules for its family, so it does not
   unite the members;
4. carry a written rationale in the selection (what in that kind of agreement makes the clause
   characteristic, in a sentence or two, with the evidence numbers), which the owner signs off.

Until all four hold, an add is `proposed`: listed in the subclass file's candidates, not asked of
the model. The six subclass adds in section 4c are proposed on this basis.

With the values above, the 25 contract subclasses resolve to 12 distinct effective schemas (the
core alone for collaboration, joint_venture and non_compete_no_solicit; five family schemas; six
subclass variants, once their proposed adds are signed off), and 19 of the 25 subclasses carry no
add of their own. The mergers form four consideration families with two distinct effective schemas
today (the core for the stock and `other` families, and the core plus `per_share_cash_amount` for
the cash and mixed families). The sweep may move these counts.

### 3. Merger agreement schema v1

**3a. Core.** Four entity fields and three deal terms, all shared by merger agreements whatever
the consideration.

| Field | Type | Truth | Evidence (merger bars: 11 valued, 5 in dev) |
|:--|:--|:--|:--|
| parties | entity_list:name | silver until gated (provisional) | 50 valued, 50 in dev |
| agreement_date | date | silver until gated (provisional) | 43 valued, 43 in dev |
| target_termination_fee | money | silver until gated (provisional) | 44 valued, 43 in dev |
| outside_date | date | silver until gated (provisional) | 31 valued, 31 in dev |

| matching_right_period | ordinal | MAUD "matching rights in connection with COR", exact | 139 transformed, 55 in dev, dominant share 0.68 |
| no_shop_standard | label | MAUD "No-Shop", exact | 89 transformed (45 ambiguous), 38 in dev, dominant 0.58 |
| fiduciary_out_standard | label | MAUD "Fiduciary exception to COR covenant", exact | 99 transformed (50 ambiguous), 40 in dev, dominant 0.47 |

COR is a change of recommendation. The matching-rights and fiduciary-exception deal points for a
fiduciary termination right, and the no-shop board determination, are separate deal points and are
not used in v1.

Vocabularies (new closed vocabularies in the dictionaries package):

- `matching_right_period`: continuous, le_2_business_days, 3_business_days, 4_business_days,
  5_business_days, none (the answers the COR deal point uses; the four business-day values are
  ordered, for the `ordinal` scorer).
- `no_shop_standard`: strict_liability, reasonable_standard.
- `fiduciary_out_standard`: inconsistent, reasonably_likely_inconsistent, breach_or_violation (the
  five breach and violation wordings folded together), none, other (MAUD's own "None" and "Other
  specified standard" answers).

MAUD cannot confirm the entity fields (it holds no names, dates or amounts). They stay provisional
and go through the gold gate, as the owner ruled. `per_share_cash_amount` is not in the core: an
all-stock deal has no cash price, so the field does not belong to the class as a whole (section
3b).

**3b. Families by consideration.** The consideration type decides which price fields exist.

| Family | Members | Add | Add candidate | Why |
|:--|:--|:--|:--|:--|
| cash | all_cash | per_share_cash_amount (provisional) | none | per_share_cash_amount valued in 11 of 11 near-gold all_cash documents |
| stock | all_stock | none | exchange_ratio | per_share_cash_amount valued in 0 of 12 all_stock; exchange_ratio in 7 of 7 all_stock, 0 of 20 all_cash |
| mixed | mixed_cash_stock, mixed_cash_stock_election | per_share_cash_amount (provisional) | exchange_ratio | Both price fields valued in mixed deals (5 of 5; 3 of 4) |
| none | other | none | none | Consideration unanswered by MAUD: the subclass is unknown, so only the core is asked |

**`per_share_cash_amount` is a provisional family add by the owner's ruling (2026-12-04).** It
unites the cash and mixed families and is absent by definition from the stock family, but its
silver values fall short of the family volume bars today (11 in the cash family against a bar of
15, 5 in the mixed family against 6), and none is confirmed by truth. The owner extended the
provisional ruling to this one family add: it enters v1 marked `provisional`, and a gold gate
round on cash and mixed deals confirms or evicts it through the admission log (section 9). The
family rules otherwise stay as they are: no other family add is provisional.

`exchange_ratio` is `free_text` in today's profile and so fails the evidence rules. It becomes
type `ratio`, scored by a new `ratio` scorer (section 5a), with a contract that asks for a plain
decimal (for example `0.4512`). It is a
family add candidate, not an add: with 7 silver values in the stock family (bar 8) and 4 in the
mixed family (bar 6) it does not pass yet, and it needs a field contract (G5). More labels, or a
gate round, decide it.

**MAUD presence rules** (exact): the consideration type sets presence for the price fields:
all_cash means `exchange_ratio` is documented absent; all_stock means `per_share_cash_amount` is
documented absent. These rows are complete truth (absence is a value). They let the ledger flag
every silver price value that contradicts the consideration type, and they back the price fields'
family placement with expert evidence.

**3c. Candidates and gaps.**

- Class candidates (pass the bars, not in v1): superior_offer_threshold (63 transformed, dominant
  0.49), antitrust_efforts_standard (98, dominant 0.86, close to the near-constant bar),
  knowledge_standard (41, dominant 0.44), ordinary_course_efforts (33, dev 8), target, acquirer.
- Gaps: tail_period (dominant 0.94), specific_performance (0.92) and covenant_compliance (0.92)
  are near-constant; Breach of No Shop, Breach of Meeting Covenant and FTR Triggers have a single
  answer; the MAE definition and the R&W bring-down condition are multi-select answers with 17 and
  21 forms and need a contract before they can be simple fields; Absence of Litigation has 11
  answers.

### 4. Contract schema v1

**4a. Core** (on the 509 CUAD contracts; class bars 30 valued, 10 in dev):

| Field | Type | Truth | Evidence |
|:--|:--|:--|:--|
| document_name | name | CUAD, exact where one distinct span (498), else heuristic | 509 valued, 210 in dev |
| parties | entity_list:name | CUAD spans, heuristic (gate candidates); provisional | 508 annotated |
| agreement_date | date | CUAD, exact where the span is one date (347), else heuristic (11) or unresolved (111) | 469 annotated, 196 in dev |
| governing_law | name | CUAD, exact where one jurisdiction follows "laws of" (315), else heuristic (80) or unresolved (41) | 436 annotated, 175 in dev |

Each is present in at least half of the documents of every subclass with five or more
CUAD contracts, apart from governing law in joint_venture (0.39, pulled down by the
joint-venture filings). These are the fields that unite
all contract subclasses. `signatories` (silver only; CUAD has no such category) moves from the
G2 placeholder core to the class candidates. `effective_date` (76%) and expiration (81%, but its
spans are term clauses, not dates) are class candidates.

**4b. Families.** The 25 canonical subclasses (the raw `Joint Venture _ Filing` folds into
`joint_venture`) form seven families. The grouping started from an average-linkage clustering of
the subclasses' CUAD clause profiles and was then fixed by contract purpose; each family's adds
pass the family rules in section 2. Clause features are `label` fields with the closed vocabulary
`clause_presence: [yes, no]`, from CUAD presence (exact).

| Family | Members (CUAD contracts) | Adds (family share vs rest; lift) |
|:--|:--|:--|
| licensing_ip | license, ip (50) | has_license_grant (0.88 vs 0.46; 1.9), has_non_transferable_license (0.56 vs 0.24; 2.4), has_covenant_not_to_sue (0.40 vs 0.17; 2.3) |
| channel | distributor, reseller, franchise, agency (72) | has_exclusivity (0.56 vs 0.32; 1.7), has_minimum_commitment (0.51 vs 0.29; 1.8), has_post_termination_services (0.51 vs 0.33; 1.6) |
| supply_chain | supply, manufacturing, outsourcing, transportation (66) | has_insurance_requirement (0.59 vs 0.28; 2.1), has_minimum_commitment (0.58 vs 0.29; 2.0), has_renewal_notice_period (0.44 vs 0.19; 2.4) |
| services | service, maintenance, hosting, consulting (93) | has_termination_for_convenience (0.49 vs 0.33; 1.5) |
| brand_marketing | marketing, promotion, co_branding, endorsement, sponsorship, affiliate (116) | has_revenue_profit_sharing (0.46 vs 0.28; 1.6) |
| partnership | collaboration, strategic_alliance, joint_venture, development (109) | none pass; candidates has_rofr_rofo_rofn, has_ip_ownership_assignment |
| restrictive_covenant | non_compete_no_solicit (3) | none (too few documents) |

Further passing features stay candidates under the cap of three: licensing_ip
has_ip_ownership_assignment, has_affiliate_license_licensee, has_irrevocable_or_perpetual_license;
channel has_renewal_term, has_non_compete, has_covenant_not_to_sue; supply_chain
has_audit_rights, has_renewal_term, has_warranty_duration.

**4c. Subclass nuance** (at most one add each, passing the subclass bars, distinct within the
family): distributor has_warranty_duration (19 of 32), endorsement has_volume_restriction (15 of
24), ip has_affiliate_license_licensee (12 of 17), development has_joint_ip_ownership (11 of 28),
strategic_alliance has_no_solicit_of_employees (14 of 32), franchise has_covenant_not_to_sue (9 of
15). They are proposed adds until the checks in section 2 ("What each level must show") pass and
the owner signs off each one. Others carry none in v1. Two more are strong within the CUAD
contracts but fail the bars, which scale to all of a subclass's documents, CUAD or not: consulting
has_no_solicit_of_employees (6 valued against a bar of 15: on the resolved subclass consulting has
47 documents, 36 of them without CUAD answers) and supply has_warranty_duration (11 against 15; it
stays a supply_chain family candidate). Counts here are `yes` counts (section 2). They stay
candidates. No core exclusions are needed (no core field is under 10% in any subclass of ten or
more CUAD contracts).

**4d. The 91 non-CUAD contracts** are classified and asked for their effective schema like any
other contract. They have no transformed truth, so their cells count only where silver or later gold
labels exist, and every measure states it.

### 5. Scoring and the trace back to MAUD and CUAD

- The Dojo reads transformed rows through the labels interface like any label row; the existing
  scorers do not change (new ones are in 5a). The labels interface and `Measure.label_status` pick
  up the two new status words through `LABEL_STATUS_WORDS` (section 1e); `label_tier` is the gold
  gate plan's addition and has not landed.
- Each per-cell score row already names its label row; the trace in that row leads to the deal
  point or category, the span offsets and the rule. A `trace` command (labels package CLI) prints
  that chain for any (document, field), with hashes, not text.
- A measure already states the status its labels rest on (`label_status`: one status word, or
  `mixed`, `none` or `unverified`). A field whose cells are all exact (a MAUD deal term) says
  `transformed_exact`; a field with both exact and heuristic cells (`agreement_date`,
  `governing_law`) says `mixed` until the measure is split by tier. That split is the gold gate
  plan's `label_tier` (build step 5): then headline rows rest on the `transformed_exact` cells and
  the heuristic cells are reported in the silver rows. Until it lands, no headline row rests on a
  `mixed` field.
- The Dojo already scores CUAD category presence against the spans for the old schema's clause
  list (`field_scoring/category_presence.py`). It stays as it is for runs on the old schema and for
  parity. A run on the new schema is scored on its `has_*` label fields instead, so nothing is
  measured twice.
- **Support measures** (reported apart, never headline): for `parties`, the share of predicted
  names whose tokens fall inside a CUAD Parties span (the existing containment scorer), so the
  field is measured against the experts even before its candidates are gated.
- **Silver audit for free**: the ledger compares every silver label with the transformed exact label
  on the same cell (55 of 60 near-gold agreement dates agree today) and lists contradictions as
  gate priorities.

**5a. New scorers** (owner, 2026-12-04: add a scorer wherever a new field needs one). Each new
field was checked against the existing scorers; two need new ones. Both ship as bundled Dojo
plug-ins (`field_scoring/plugins/`, enabled by name in the profile's `scorer_plugins`), each with
a score-changelog entry:

- **`ratio`** for `exchange_ratio`. It reads a decimal, a fraction (`3/4`) or a decimal with a
  unit word (`0.4512 shares`, `1.25x`), and scores 1 when the two values are equal at the
  precision the label gives, else 0. There is no partial credit: a near miss is a different price,
  as with `money`. A range or a collar (two ratios) does not parse: it scores 0 as a prediction and
  is unresolved as a label. Under `id`, a correct `0.45120` would fail against `0.4512`.
- **`ordinal`** for `matching_right_period`, whose business-day values are ordered
  (`le_2_business_days` < `3_business_days` < `4_business_days` < `5_business_days`). A near miss
  earns distance-based partial credit, 1 minus the step distance over the scale's three steps, as
  the owner ruled for urgency; `continuous` and `no_matching_right` sit outside the scale and score
  exactly. Under `label`, a 4-day answer against 5 days scores the same as `no_matching_right`.
  (That term was `none` until the owner ruling of 2026-12-08 renamed it: `none` is a null word, so
  its label would be skipped as empty.)

`no_shop_standard`, `fiduciary_out_standard` and the `has_*` presence flags are unordered labels
and stay on `label`; dates, money, names and parties keep their scorers. A field added later is
checked the same way.

### 6. Vocabularies, profile and evidence report

- New closed vocabularies in `packages/dictionaries` (versioned, lock-hashed): `clause_presence`,
  `matching_right_period`, `no_shop_standard`, `fiduciary_out_standard`, and the candidates'.
- The new fields join the client profile (through `profile-extensions.yaml` and
  `build_profile.py`) and the Dojo scoring profile, with a score-changelog entry; no ported
  golden case moves.
- The field evidence report counts the transformed snapshot (a new `label-sets.yaml` entry) and gains
  family scope, so `derive_schemas.py` reads family evidence from the committed report.

### 7. Relation to the gold gate

Transformed exact cells are like Hub cells in a gate round: confirmed ones stay ground truth and a
corrected one becomes gold. Heuristic and contradicting cells are the round's first candidates.
The audit sample covers transformed cells at the class's rate, so the benchmark measures the
transform's error rate too.

### 8. What can be tested before the engine exists

- The transform: unit tests on synthetic Hub rows for each rule kind and outcome (an ambiguous
  `Yes`, an unparsable span, an unannotated contract, an unanswered deal point); a
  rebuild-is-identical test; one deliberate mutation (read an empty CUAD list as `no` for an
  unannotated contract) turns a test red.
- The snapshot verifies against its manifest; every trace resolves to a Hub row and its hash.
- A survey script (`packages/labels/scripts/maud_cuad_evidence.py`) writes the family and deal
  point report under `docs/reports/labels/`; the numbers in this design are re-derived there.
- The lineage derivation: family files derive from the core; effective schemas match section 3
  and 4 or differ with a logged reason. The calibration sweep is deterministic for a fixed seed,
  and its choice is written into the evidence report by the script.
- The heuristic-rank evaluation (section 1e) is written into the evidence report by
  `maud_cuad_evidence.py`, never by hand.
- The two scorers: unit tests for each parse form and each step distance, and one deliberate
  mutation (the `ordinal` scorer giving every miss 0) turns a test red.

### 9. Follow-ups this design names

- Recover the mixed MAUD sub-questions (the bare Yes and No answers) from the public MAUD release,
  imported as a new snapshot with its source hashes. It would add about 45 no-shop, 50
  fiduciary-out and 76 superior-offer cells. It needs a download, so it is its own task.
- A gold gate round on `per_share_cash_amount` over cash and mixed deals, which confirms or evicts
  the provisional family add (only 57 of the 152 mergers have a value today, 7 of them held out).
- Label the consideration type of the 57 `other` mergers (a subclass labeling round), which would
  move them into the cash, stock or mixed families.

### 10. Build order

1. Labels package, on the schema groundwork branch: the transform files, `import-transformed`, the
   two status words, ranks and the `transformed` layer kind with every copy of them across labels,
   dictionaries and the Dojo (section 1e, with the ADR), the transformed snapshot, the ledger and
   the survey script with the heuristic-rank evaluation. This needs nothing from the lineage work.
2. Dictionaries, profiles and scorers: the new vocabularies and fields, the `ratio` and `ordinal`
   scorer plug-ins, and the score-changelog entry.
3. Once the G2 lineage work has landed: the family layer and its calibration sweep in
   `derive_schemas.py`, the family
   policy entries (in `evidence-rules.yaml` until the threshold registry exists), and the
   selection edit that replaces the merger and contract placeholders and writes their next
   versions.
4. Field contracts for every new field (G5's format).
5. Dojo: headline and silver rows for transformed labels, once the gold gate plan's `label_tier`
   lands.

Each step is its own pull request with its own review.

## What this changes in approved documents

| Document | What no longer holds | What holds now |
|:--|:--|:--|
| Core schema design, section 3 | Contract and merger subclasses have no fields of their own; contract core includes signatories | Families and subclass adds as in sections 3 and 4; the merger core gains three MAUD deal terms; signatories is a class candidate |
| Core schema design, amendment item 3 | A MAUD answer joins the extraction schema only through admission | The question track stays separate; MAUD-derived deal terms are simple fields of the merger core, chosen by the same evidence rules |
| Gold gate design, section 1 | Subclass schemas derive directly from the core, one add each | A family layer between core and subclass, up to three family adds; the subclass cap stays one |
| Gold gate design, section 2 | Precedence and tiers as listed | `transformed:exact` above `staged`; `transformed:heuristic` lowest until the evaluation in section 1e places it; two new status words, `transformed_exact` (tier ground truth) and `transformed_heuristic` (silver) |
| Gold gate design, section 6 | Contract row (core with signatories, most subclasses equal the core) and merger row (core and the all_stock exclude only) | Sections 3 and 4 here; `per_share_cash_amount` leaves the merger core and is a provisional add of the cash and mixed families, so no exclude is needed |
| Master design (`docs/specs/2026-11-18-lean-rewrite-design.md`), R6 and the labels section | `staged` is the one new status word and rank | See "Amendment to the master design" below |

## Amendment to the master design

Proposed text changes for the owner's sign-off, then to mirror into `docs/specs/` (this pull
request does not edit the spec):

1. **R6 and the labels section, status words and ranks**: add `transformed_exact` (tier ground
   truth) and `transformed_heuristic` (silver), the labels a versioned transform derives from an
   expert label set; `transformed:exact` ranks just above `staged`; `transformed:heuristic` ranks
   lowest until an evaluation against the exact labels places it.
2. **Labels and mergers, schema**: the merger core carries simple deal-term fields derived from
   MAUD answers; the MAUD question track stays separate and is never asked of the specialist.
3. **Extension points, extraction schemas**: a schema per class starts from the core; families of
   subclasses share up to three further fields; a subclass may add one, once it is validated and
   justified. The thresholds that decide these are calibrated to the number of subclasses.

## Left to the builder

- Module layout, the transform file's exact format, the gazetteer and date parser.
- The vocabulary keys' spelling and the contract wording for each new field (G5 style, each lesson
  naming its source).
- How the trace command prints.

## Calls made without the owner (correct if wrong)

- Transformed exact labels are tier ground truth (status `transformed_exact`), and heuristic ones
  silver (`transformed_heuristic`).
- The rank of `transformed:exact` above `staged` (and below `interim:correction`). The heuristic
  rank is the owner's to set after the evaluation; that evaluation's rule (30 known cells, not
  worse on any field, better over all) is a call.
- An annotated CUAD contract with no span for a field is a documented absence (ground truth), and
  it outranks a populated silver value (4 cells today). Confirmed by the owner, 2026-12-04.
- The calibration's stability rule (200 bootstrap resamples, an add kept at 80%) and choosing the
  setting with the fewest distinct effective schemas.
- The two new scorers: `ratio` strict, `ordinal` with step-distance partial credit; the other new
  fields stay on the existing scorers.
- For presence fields, only `yes` counts as valued in the enough-truth bars.
- A family layer, rather than raising the one-add cap per subclass; up to three family adds.
- The seven contract families and their members; the consideration families for mergers, with
  `other` as a core-only family.
- The merger core: four provisional entity fields plus three MAUD deal terms
  (per_share_cash_amount a provisional cash and mixed family add, the owner's ruling);
  exchange_ratio a stock and mixed family candidate of type `ratio`.
- The contract core: document_name, parties, agreement_date, governing_law; signatories out.
- Clause features as yes/no presence labels, without asking the model for the clause.
- Unanswered MAUD deal points and unannotated contracts are unlabelled, never "no".
- Bare Yes and No MAUD answers are unresolved until the sub-questions are recovered.
- Families and subclass schemas follow the resolved subclass (corrections applied); MAUD presence
  rules follow MAUD's own consideration answer.
- What counts as an exact parse (section 1a), and that exact cells are still audited by the gate.
