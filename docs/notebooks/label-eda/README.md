# Label EDA and label review notebook

`label-eda.ipynb` explores the committed labels of one label revision for all five document
classes (`contract`, `merger_agreement`, `insurance_claim`, `correspondence`,
`corporate_record`), checks the extraction schemas of every class against them, and supports
label review: diffing two revisions and planning a new label set from a base. Environment and
rules: `../README.md`.

Every analysis is in `mailroom_labels.eda` (`packages/labels/src/mailroom_labels/eda/`, tested in
`packages/labels/tests/test_eda_*.py`). The same analyses for the `current` set are written as a
dated digest by `packages/labels/scripts/label_eda_report.py` to
`docs/reports/labels/label-eda-<date>.{json,md}`; the settings that shape them are
`config/clients/mailroom-dataset/label-eda.yaml`.

## Sections

1. **Setup and revision picker.** The catalog of label sets and committed snapshots (manifest
   ids, dates, hashes); a parameters cell picks `REVISION` (a set name or a snapshot id) and
   `COMPARE_WITH`.
2. **Full EDA per class.** Shape and grain, segments by subclass and set, the field profile
   (completeness and its band, distinct values, top values as tokens, dominant share, quality
   flags: placeholder, near-constant, format inconsistency, presence contradiction, never
   valued), and per-subclass presence.
3. **Extraction fields.** Each class's latest schema lineages (core, families, subclass schemas)
   beside the label evidence: core field status, the committed field evidence verdicts, the core
   test, family adds under the derivation's uniting rules.
4. **Co-occurrence and families.** Field presence pairs (phi, lift), clusters and within-subclass
   phi; CUAD clause shares, clause core test, clause pairs and clusters, subclass profiles; family
   scans and subclass-add checks with the thresholds of `derivation-rules.yaml`; the MAUD
   deal-point table (answers, forms, dominant share, Cramer's V against consideration with a
   small-cell flag).
5. **Label review.** A snapshot's verify and rebuild commands (`--check` form), the diff of two
   revisions (cells added, removed, changed per class and field), and a new label set planned from
   a base set, loaded and diffed in memory; it is appended to `label-sets.yaml` only when a person
   sets `WRITE_NEW_LABEL_SET = True`.
6. **Recommended follow-ups**, from the flags and checks by fixed rules.

## What it never does

- Count, show or return a `heldout` or `heldout-retired` document (the evidence rules'
  `pooled_exclude_sets`): the module loads them with the revision, drops them before any
  analysis, and refuses a request for those sets or documents.
- Show document, span or answer text, or names: outputs are counts, shares, names of fields and
  clauses, ids, hashes and value tokens.
- Edit a committed snapshot, call the network or a model.

## Caveats the notebook repeats

- Insurance-claim and corporate-record fields are offered per subclass in the profile, so their
  field co-occurrence mirrors the profile: lift is a check there, not a discovery.
- A contract without a CUAD annotation is unlabelled, never "clause absent".
- Cramer's V of MAUD deal points rests on small cells for most points; it is not evidence for a
  family. `Type of Consideration` is the merger subclass itself.
- Subclasses are the resolved ones (reviewed subclass corrections applied), so per-subclass
  counts can differ by a few documents from a read of the raw Hub snapshot.
